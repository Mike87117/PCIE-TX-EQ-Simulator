"""The web page must use the same rules and show the same results as the desktop program."""

import importlib.util
import json
import re
import subprocess
import sys
import zipfile
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from conftest import as_upload
from PyQt5.QtWidgets import QAction, QMessageBox

from main import PCIeTxEqSimulator
from pcie_eq.cascade import EXAMPLES, MAX_PARTS, PART_FIELDS
from pcie_eq.channel_models import CASCADE, CUSTOM, LINE_REFLECTION, LOSSLESS, LOSSY_LINE, LOWPASS, REFLECTION, TOUCHSTONE
from pcie_eq.gui import constants, crosstalk_menu, nrz_controller, window
from pcie_eq.gui.help_language import english_tip
from pcie_eq.pipeline import run_simulation
from pcie_eq.result_texts import no_negative_zero

WEB = Path(__file__).parents[1] / "web"
sys.path.append(str(WEB))
from webapp import channel, simulator, tabs  # noqa: E402
from webapp import help as web_help  # noqa: E402

LINE = [["model", LOSSY_LINE], ["loss", 22]]
REFERENCE = [*LINE, ["ctle", "PCIe Reference"], ["adc", -9]]
SMALL_LINE = [["model", LOSSY_LINE], ["loss", 12]]
PAM4_REFERENCE = [*SMALL_LINE, ["ctle", "PCIe Reference"], ["adc", -8]]
ECHO = [["model", REFLECTION], ["reflection", 0.12], ["delay", 5.25]]
PCIE6 = "16 Taps (PCIe 6.0)"


class _Page:
    """Changes the settings of a tab like the page does."""

    def __init__(self, tab):
        self.simulator, self.name = simulator.Simulator(), tab
        self.tab = self.simulator.tabs[tab]
        self.change()

    def change(self, *changes):
        text, self.arrays = self.simulator.update(self.name, json.dumps(changes))
        self.data = json.loads(text)
        self.settings, self.message, self.notes = (self.data[name] for name in ("settings", "message", "notes"))
        self.results = {name: value for name, value, _ in self.data["results"]}
        return self


class _Desktop:
    """Changes the same settings in the desktop program."""

    def __init__(self, win, tab):
        self.win, self.is_pam4 = win, tab == "pam4"
        prefix = "pam4_" if self.is_pam4 else ""

        def widget(name):
            return getattr(win, prefix + name)

        self.menu, self.crosstalk, self.ctle = widget("channel_menu"), widget("crosstalk_menu"), widget("ctle_menu")
        self.eye_curve, self.dfe_plot, self.view_combo = widget("eye_curve"), widget("dfe_plot"), widget("rx_view_combo")
        self._sliders = {name: widget(f"slider_{name}") for name in (
            "cm1", "cp1", "alpha", "noise", "jitter", "dj", "dcd"
        )} | {
            "boost": widget("slider_ctle"), "adc": self.ctle.adc_row, "loss": self.menu.loss_row,
            "reflection": self.menu.strength_row, "delay": self.menu.delay_row, "strength": self.crosstalk.strength_row,
        }
        self._combos = {
            "model": self.menu.combo, "rate": self.menu.rate_combo, "port_pairs": self.menu.pairs_combo,
            "ctle": self.ctle.combo, "crosstalk": self.crosstalk.combo,
        }
        self._buttons = {"auto_ctle": self.ctle.auto_button}
        if self.is_pam4:
            self._sliders |= {"cm2": win.pam4_slider_cm2, **{
                f"dfe{number}": row for number, row in enumerate(win.pam4_slider_dfe, 1)
            }}
            self._combos |= {
                "preset": win.gen6_preset_combo, "eye_mode": win.pam4_eye_mode_combo, "tap_count": win.pam4_tap_count_combo,
            }
            self._buttons |= {
                "new_waveform": win.btn_pam4_new_wave, "reset_transmitter": win.btn_pam4_reset_eq,
                "reset_channel": win.btn_pam4_reset_channel, "reset_receiver": win.btn_pam4_reset_rx,
                "auto_dfe": win.btn_pam4_auto_dfe,
            }
        else:
            self._sliders |= {"phase": win.slider_phase, "dfe1": win.slider_dfe1, "dfe2": win.slider_dfe2, "dfe3": win.slider_dfe3}
            self._combos |= {"preset": win.preset_combo, "pattern": win.pattern_combo}
            self._buttons |= {
                "new_waveform": win.btn_new_wave, "reset_transmitter": win.action_reset_no_eq,
                "reset_channel": win.action_reset_channel, "reset_receiver": win.action_reset_rx, "reset": win.action_reset_all,
                "auto_dfe": win.btn_auto_dfe, "auto_phase": win.btn_auto_phase,
            }

    def change(self, *changes):
        for name, value in changes:
            if name in self._buttons:
                control = self._buttons[name]
                (control.trigger if isinstance(control, QAction) else control.click)()
            elif name in self._combos:
                assert self._combos[name].findText(value) >= 0, value
                self._combos[name].setCurrentText(value)
            elif name == "view":
                self.view_combo.setCurrentIndex(tabs.VIEWS.index(value))
            elif name == "keep_line":
                self.menu.keep_box.setChecked(value)
            elif name in ("csv", "s21"):
                getattr(self.menu, "load_csv" if name == "csv" else "load_sparameters")(value["path"])
            elif name == "parts":
                self._change_parts(**value)
            else:
                edit = self._sliders[name]["edit"]
                edit.setText(str(value))
                edit.committed.emit()
        return self

    def _change_parts(self, action, row=0, field="", value=None, path="", name=""):
        self.menu.parts_button.click()
        parts = self.win.pam4_parts if self.is_pam4 else self.win.nrz_parts
        parts.table.setCurrentCell(row, 0)
        if action == "example":
            parts.example_combo.setCurrentText(value)
            parts.example_combo.activated.emit(parts.example_combo.currentIndex())
        elif action == "value":
            edit = parts.frequency_edit if field == "loss_frequency_ghz" else parts.termination_edit
            edit.setText(value)
            edit.committed.emit()
        elif action == "cell":
            column = ["name", *(known for _, known, _ in PART_FIELDS)].index(field)
            parts.table.item(row, column).setText(value)
        elif action == "file":
            parts.load_file(path)
        else:
            if action == "add":
                parts.table.setCurrentCell(parts.table.rowCount() - 1, 0)
            {"add": parts.add_button, "delete": parts.delete_button, "up": parts.up_button, "line": parts.line_button}[action].click()

    def explained(self):
        """Return the widget with the tooltip of each setting and action."""
        return {name: row["slider"] for name, row in self._sliders.items()} | self._combos | self._buttons | {
            "view_channel": self.menu.chart_button,
            "view": self.view_combo, "keep_line": self.menu.keep_box, "csv": self.menu.load_button,
            "s21": self.menu.s21_button, "parts": self.menu.parts_button,
        }

    @property
    def config(self):
        return self.win.pam4_config() if self.is_pam4 else self.win.nrz_config()


@pytest.fixture
def warnings(monkeypatch):
    """Texts of the message boxes, which nobody would close here."""
    texts = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text, *others: texts.append(text))
    return texts


@pytest.fixture
def make(warnings):
    windows = []

    def pair(tab):
        win = PCIeTxEqSimulator()
        windows.append(win)
        win.units.is_physical = True
        win.units.redraw()
        return _Page(tab), _Desktop(win, tab)

    yield pair
    for win in windows:
        win.close()


@pytest.fixture
def page():
    return _Page("nrz")


# ---------- The same rules and results as in the desktop program ----------

def test_constants_are_those_of_the_desktop_program():
    for name in ("PLOT_BITS", "EYE_UI", "MAX_EYE_TRACES"):
        assert getattr(tabs, name) == getattr(constants, name)
    assert tabs.SYMBOL_COUNT == constants.BIT_COUNT == constants.PAM4_SYMBOL_COUNT
    assert channel.SPB == constants.SPB
    assert tabs.CTLE_ALPHA == nrz_controller.CTLE_ALPHA
    assert simulator.PATTERN_SEED == window.INITIAL_PATTERN_SEED
    assert tabs.DEFAULT_CROSSTALK == crosstalk_menu.DEFAULT_STRENGTH


def _assert_same(page, desktop):
    """Compare everything that the page shows with the desktop program."""
    config = desktop.config
    result, own = run_simulation(config), page.tab.config()
    assert page.settings["view"] == tabs.VIEWS[desktop.view_combo.currentIndex()]
    for name in ("symbols", "dfe_taps"):
        np.testing.assert_allclose(getattr(own, name), getattr(config, name), atol=1e-12)
    for name in ("channel_alpha", "ctle_gain", "reference_ctle", "noise_rms", "jitter_rms", "jitter_dj", "jitter_dcd", "crosstalk"):
        assert getattr(own, name) == getattr(config, name), name
    wrong = {name for name, row in {
        "loss": desktop.menu.line_row, "keep_line": desktop.menu.line_row, "reflection": desktop.menu.reflection_rows,
        "csv": desktop.menu.custom_row, "s21": desktop.menu.s21_row, "parts": desktop.menu.parts_row,
    }.items() if (name in page.data["hidden"]) != row.isHidden()}
    assert not wrong
    assert ("alpha" not in page.data["hidden"]) == desktop.menu._alpha_row["slider"].isEnabled()

    shown = tabs.PLOT_BITS * channel.SPB
    for name, wave in (("tx", result.tx_wave), ("channel", result.ch_wave), ("ctle", result.ctle_wave)):
        if name in page.arrays:
            np.testing.assert_allclose(page.arrays[name], 400 * wave[:shown], atol=1e-3)
    if page.settings["view"] == "DFE":
        plot = desktop.dfe_plot
        assert page.data["dfe"]["note"] == plot.note.text
        for name, curve in (("before", plot.before), ("after", plot.after), ("all_after", plot.all_after)):
            np.testing.assert_allclose(page.arrays[name], 400 * curve.getData()[1], atol=1e-3)
        np.testing.assert_allclose(page.arrays["dfe_time"], plot.before.getData()[0], atol=1e-4)
        lines = [line.value() for line in plot.thresholds if line.isVisible()]
        np.testing.assert_allclose(page.data["dfe"]["thresholds"], np.multiply(lines, 400), atol=1e-9)
        texts = [item.toPlainText() for item in plot.decided if item.isVisible()]
        assert [str(number) for number in page.data["dfe"]["decided"]] == texts
    else:
        lines = desktop.eye_curve.getData()[1]
        np.testing.assert_allclose(page.arrays["eye"], 400 * lines[np.isfinite(lines)], atol=1e-3)
    (_assert_same_pam4_texts if desktop.is_pam4 else _assert_same_nrz_texts)(page, desktop.win)


def _assert_same_nrz_texts(page, win):
    assert page.settings["preset"] == win.current_preset and page.settings["pattern"] == win.pattern_combo.currentText()
    np.testing.assert_allclose((page.settings["cm1"], page.settings["cp1"]), (win.cm1_current, win.cp1_current), atol=1e-12)
    assert round(page.settings["phase"] * channel.SPB) == win.sampling_phase_current
    # The page shows the values after the selected stage, which the desktop program shows with the plot.
    units = win.units.for_tab(is_pam4=False)
    for name, field in (("Eye Height", "eye_height"), ("Center Spread", "center_spread")):
        assert page.results[name] == no_negative_zero(units.voltage(win.eye_metrics[field])), name
    assert bool(page.data["eye_problem"]) == win.is_nrz_eye_closed()
    if page.settings["view"] == "DFE":
        assert page.results["Wrong Bits"] == win.status_items["Wrong Bits"][1].text()


def _assert_same_pam4_texts(page, win):
    assert page.settings["preset"] == win.gen6_preset_current
    for name, field in (
        ("Symbol / Bit Errors", (0, 1)), ("Sampling Phase", (0, 3)), ("C-2 / C-1 / C0 / C+1", (1, 0)),
        ("Upper / Middle / Lower", (1, 1)), ("Min Eye", (1, 2)), ("Center Spread", (1, 3)),
    ):
        assert page.results[name] == win.pam4_status_items[field][1].text(), name
    assert page.data["eye_problem"] == win.pam4_eye_problem()
    assert ("eye_mode" in page.data["hidden"]) != win.pam4_eye_mode_combo.isEnabled()
    if "taps_note" not in page.data["hidden"]:
        assert re.findall(r"-?\d+\.\d+", page.notes["taps_note"])[:13] == [
            f"{round(tap, 3) + 0.0:.3f}" for tap in win.pam4_dfe_taps_current[3:]
        ]


@pytest.mark.parametrize("changes", [
    [],
    [["preset", "Preset 7"]],
    [["preset", "Preset 10"], ["alpha", 0.03]],
    [["cm1", -0.2], ["cp1", -0.3]],  # Above the limit of 0.49.
    [["cm1", -1], ["cp1", 0.1]],
    [["alpha", 0.05], ["noise", 0.03], ["jitter", 0.02], ["boost", 0.4]],
    [["dj", 0.1], ["dcd", 0.05], ["view", "CTLE"]],
    [["crosstalk", "Far-end (FEXT)"], ["strength", 0.04]],
    [["crosstalk", "Near-end (NEXT)"], ["strength", 0.0]],
    [["model", LOSSLESS], ["phase", 0.3]],
    [*ECHO, ["auto_dfe", True]],
    [["model", LINE_REFLECTION], ["loss", 9.3], ["delay", 2.1], ["reflection", -0.7]],  # Between steps, and too large.
    [*LINE, ["view", "CTLE"], ["phase", 1.2]],
    [*LINE, ["dfe1", 0.1], ["dfe2", -0.03], ["dfe3", 0.01]],
    [["model", CASCADE], ["view", "CTLE"]],
    [["model", CASCADE], ["rate", "32 GT/s"], ["crosstalk", "Near-end (NEXT)"]],
    REFERENCE,
    [*REFERENCE, ["rate", "32 GT/s"], ["adc", -14], ["rate", "8 GT/s"]],  # Below the lowest Adc of 8 GT/s.
    [*REFERENCE, ["rate", "5 GT/s"]],  # Without a reference CTLE.
    [*LINE, ["auto_phase", True]],
    [*LINE, ["auto_dfe", True]],
    [*REFERENCE, ["view", "DFE"], ["auto_ctle", True]],
    [*REFERENCE, ["auto_ctle", True], ["auto_phase", True]],
    [*REFERENCE, ["dfe1", 0.2], ["reset_receiver", True]],
    [["preset", "Preset 3"], *REFERENCE, ["reset", True]],
    [["noise", 0.1], ["dfe2", 0.1], ["rate", "8 GT/s"], ["reset", True], ["boost", 0.2]],
    [["pattern", "PRBS7"], ["view", "DFE"]],
    [["pattern", "Single Bit Pulse"], *LINE],
    [["pattern", "Alternating (0101)"], ["pattern", "Random"]],
    [["pattern", "Long Run (8 bits)"], ["reset", True]],
    [["pattern", "Single Transition"], ["preset", "Preset 2"], ["reset_transmitter", True]],
    [*ECHO, ["dj", 0.1], ["crosstalk", "Far-end (FEXT)"], ["loss", 20], ["reset_channel", True], ["model", LINE_REFLECTION]],
], ids=str)
def test_nrz_results_are_those_of_the_desktop_program(make, changes):
    page, desktop = make("nrz")
    _assert_same(page.change(*changes), desktop.change(*changes))


@pytest.mark.parametrize("changes", [
    [],
    [["new_waveform", True]],
    [["preset", "Q7"], ["view", "CTLE"]],
    [["cm2", 0.04], ["cm1", -0.2], ["cp1", -0.1]],
    [["cm2", 0.4], ["cp1", 0.1]],  # Outside of the limits.
    [["eye_mode", "Common t_center Eye"], ["alpha", 0.12]],
    [["noise", 0.01], ["jitter", 0.01], ["dj", 0.05], ["dcd", 0.03], ["boost", 0.3]],
    [["crosstalk", "Near-end (NEXT)"], ["view", "DFE"]],
    [*SMALL_LINE, ["rate", "128 GT/s"]],
    [["model", CASCADE], ["preset", "Q5"]],
    [*ECHO, ["auto_dfe", True]],
    [*ECHO, ["auto_dfe", True], ["tap_count", PCIE6]],  # The first three taps are set again.
    [*ECHO, ["dfe1", 0.05], ["tap_count", PCIE6]],  # They are kept.
    [*ECHO, ["tap_count", PCIE6], ["auto_dfe", True], ["tap_count", "3 Taps"]],
    [["model", REFLECTION], ["reflection", 0.4], ["delay", 4], ["tap_count", PCIE6], ["view", "CTLE"]],
    PAM4_REFERENCE,
    [*PAM4_REFERENCE, ["auto_ctle", True]],
    [*PAM4_REFERENCE, ["view", "DFE"], ["tap_count", PCIE6], ["auto_ctle", True]],
    [*PAM4_REFERENCE, ["rate", "128 GT/s"]],  # Without a reference CTLE.
    [["model", LOSSY_LINE], ["loss", 35], ["view", "DFE"]],  # All eyes are closed.
    [["tap_count", PCIE6], *PAM4_REFERENCE, ["reset_receiver", True]],
    [["preset", "Q3"], *ECHO, ["dcd", 0.1], ["reset_transmitter", True], ["reset_channel", True]],
], ids=str)
def test_pam4_results_are_those_of_the_desktop_program(make, changes):
    page, desktop = make("pam4")
    _assert_same(page.change(*changes), desktop.change(*changes))


@pytest.mark.parametrize("tab, rate", [("nrz", "32 GT/s"), ("nrz", "8 GT/s"), ("pam4", "128 GT/s")])
def test_a_kept_line_has_another_loss_at_another_rate(make, tab, rate):
    changes = [["model", LINE_REFLECTION], ["loss", 10], ["delay", 12], ["keep_line", True], ["rate", rate]]
    page, desktop = make(tab)
    _assert_same(page.change(*changes), desktop.change(*changes))
    assert page.settings["keep_line"]
    assert re.findall(r"\d+\.\d+", page.notes["line_note"]) == re.findall(r"\d+\.\d+", desktop.menu.keep_label.text())
    _assert_same(page.change(["keep_line", False]), desktop.change(["keep_line", False]))
    assert "line_note" in page.data["hidden"]


@pytest.mark.parametrize("tab", ["nrz", "pam4"])
def test_files_give_the_channel_of_the_desktop_program(make, tab, csv_file, s2p_file, s4p_file):
    page, desktop = make(tab)
    for changes in (
        [["model", CUSTOM]],  # Without a file, the low-pass channel is used.
        [["csv", csv_file]],
        [["model", TOUCHSTONE]],
        [["s21", s2p_file]],
        [["s21", s4p_file]],
        [["port_pairs", "1→2, 3→4"]],
        [["reset_channel", True], ["model", CUSTOM]],  # The files are kept.
    ):
        _assert_same(page.change(*changes), desktop.change(*changes))
        assert not page.message
        assert ("port_pairs" in page.data["hidden"]) == (desktop.menu.pairs_row.isHidden() or desktop.menu.s21_row.isHidden())
        assert page.notes["csv_note"] == desktop.menu.file_label.text()
        assert page.notes["s21_note"] == desktop.menu.s21_label.text()


def test_refused_files_keep_the_channel(page, tmp_path, csv_file, s2p_file):
    bad = tmp_path / "bad.csv"
    bad.write_text("1\noops\n")
    page.change(["model", CUSTOM], ["csv", csv_file])
    wave = page.arrays["channel"]
    page.change(["csv", as_upload(bad)])
    assert page.message.startswith("bad.csv was not loaded.") and np.array_equal(page.arrays["channel"], wave)
    assert page.change().message == ""
    page.change(["model", TOUCHSTONE], ["s21", as_upload(bad)])
    assert page.message.startswith("bad.csv was not loaded.") and page.notes["s21_note"].startswith("No file loaded")
    page.change(["s21", s2p_file], ["alpha", 0.05], ["s21", {"name": "gone.s2p", "path": str(tmp_path / "gone.s2p")}])
    assert page.message and page.settings["alpha"] == 0.05 and page.notes["s21_note"].startswith("line.s2p")


@pytest.mark.parametrize("model", [TOUCHSTONE, LOWPASS])
def test_a_file_that_ends_too_early_for_the_rate(make, tmp_path, s2p_file, warnings, model):
    path = tmp_path / "short.s2p"
    path.write_text("\n".join(Path(s2p_file["path"]).read_text().splitlines()[:330]))  # Up to 13 GHz.
    changes = [["model", TOUCHSTONE], ["s21", as_upload(path)], ["model", model], ["rate", "32 GT/s"]]
    page, desktop = make("nrz")
    _assert_same(page.change(*changes), desktop.change(*changes))
    assert len(warnings) == 1 and page.message.startswith("short.s2p cannot be used at 32 GT/s.")
    # A file that is not in use does not block the rate.
    assert page.settings["rate"] == desktop.menu.rate == ("16 GT/s" if model == TOUCHSTONE else "32 GT/s")
    assert page.notes["s21_note"] == desktop.menu.s21_label.text()


@pytest.mark.parametrize("tab", ["nrz", "pam4"])
def test_parts_are_changed_like_in_the_desktop_program(make, tab, s2p_file):
    page, desktop = make(tab)
    page.change(["model", CASCADE])
    desktop.change(["model", CASCADE])
    for change in (
        {"action": "example", "value": list(EXAMPLES)[0]},
        {"action": "cell", "row": 1, "field": "loss_db", "value": "3.12345"},
        {"action": "cell", "row": 1, "field": "name", "value": " Main <b>Board "},
        {"action": "cell", "row": 1, "field": "name", "value": ""},
        {"action": "value", "field": "loss_frequency_ghz", "value": "16"},
        {"action": "value", "field": "termination_ohm", "value": "90"},
        {"action": "add"},
        {"action": "up", "row": 2},
        {"action": "file", "row": 1, **s2p_file},
        {"action": "cell", "row": 1, "field": "c_in_ff", "value": "50"},
        {"action": "line", "row": 1},
        {"action": "delete", "row": 0},
    ):
        _assert_same(page.change(["parts", change]), desktop.change(["parts", change]))
        # The data of a file is another object, but gives the same channel.
        own, other = ([replace(part, data=None) for part in cascade.parts] for cascade in (
            page.tab.channel._cascade, desktop.menu.cascade
        ))
        assert own == other and not page.message, change
        assert page.notes["parts_note"] == desktop.menu.parts_label.text()
        window = desktop.win.pam4_parts if tab == "pam4" else desktop.win.nrz_parts
        parts = page.data["parts"]
        assert parts["summary"] == window.summary.text()
        assert [[*(cell["text"] for cell in row["cells"]), row["loss"]] for row in parts["rows"]] == [
            [window.table.item(row, column).text() for column in range(window.table.columnCount())]
            for row in range(window.table.rowCount())
        ]


@pytest.mark.parametrize("change", [
    {"action": "cell", "row": 0, "field": "loss_db", "value": "99"},
    {"action": "cell", "row": 0, "field": "delay_ps", "value": "abc"},
    {"action": "value", "field": "termination_ohm", "value": "nan"},
    {"action": "file", "row": 0, "name": "gone.s2p", "path": "gone.s2p"},
])
def test_refused_parts_keep_the_present_ones(page, change):
    before = page.change(["model", CASCADE]).data["parts"]
    page.change(["parts", change])
    assert page.message.startswith("The parts were not changed. ") and page.data["parts"] == before


def test_the_number_of_parts_is_limited(page):
    page.change(["model", CASCADE], *[["parts", {"action": "add"}]] * 9)
    assert len(page.data["parts"]["rows"]) == MAX_PARTS and page.message and not page.data["parts"]["can_add"]
    page.change(*[["parts", {"action": "delete", "row": 0}]] * 9)
    assert len(page.data["parts"]["rows"]) == 1
    assert page.change(["model", LOWPASS]).data["parts"] is None


# ---------- The page itself ----------

def test_new_waveform_draws_other_bits(page):
    before = page.arrays["tx"]
    page.change(["new_waveform", True])
    assert not np.array_equal(page.arrays["tx"], before)
    before = page.arrays["tx"]
    page.change(["pattern", "PRBS7"], ["reset", True], ["preset", "Custom"])
    assert np.array_equal(np.sign(page.arrays["tx"]), np.sign(before))


def test_the_tabs_do_not_share_settings():
    page = _Page("nrz")
    page.change(["alpha", 0.2], *REFERENCE)
    page.name = "pam4"
    page.change()
    assert page.settings["alpha"] == 0.08 and page.settings["model"] == LOWPASS


def test_a_late_phase_leaves_out_missing_samples(page):
    page.change(["view", "DFE"], ["phase", 1.469])
    assert page.arrays["before"].size == page.arrays["dfe_time"].size == len(page.data["dfe"]["decided"])


def test_wrong_bits_are_marked(page):
    page.change(["alpha", 0.01], ["dfe1", -0.4])
    assert int(page.results["Wrong Bits"]) == len(page.data["dfe"]["all_wrong"]) > 0
    assert page.data["eye_problem"] == "eye closed"


@pytest.mark.parametrize("change", [
    ["unknown", 1], ["preset", "Preset 11"], ["view", "Eye"], ["alpha", "x"], ["model", "None"], ["rate", "64 GT/s"],
    ["eye_mode", "Raw Eye"], ["pattern", "PRBS31"],
])
def test_unknown_changes_are_refused(page, change):
    before = page.settings
    page.change(change, ["noise", 0.05])
    assert page.message and page.settings == before | {"noise": 0.05}


@pytest.mark.parametrize("tab", ["nrz", "pam4"])
def test_every_described_control_works(tab):
    page = _Page(tab)
    described = json.loads(page.simulator.describe())["tabs"][tab]
    rows = {row["name"]: row for group in described["groups"] for row in group["rows"]}
    assert set(page.data["hidden"]) <= set(rows)
    script = (WEB / "static" / "controls.js").read_text(encoding="utf-8")
    for name, row in rows.items():
        assert re.search(rf"^  {row['kind']}\(", script, re.MULTILINE), row["kind"]
        if row["kind"] == "slider":
            for value in (row["low"], row["high"]):
                assert not page.change([name, value]).message
        elif row["kind"] == "choice":
            for value in row["options"]:
                assert not page.change([name, value]).message and page.settings[name] in row["options"]
        elif row["kind"] == "check":
            assert page.change([name, True]).settings[name] is True
        elif row["kind"] == "note":
            assert name in page.notes
        for action, *_ in row.get("actions", []) + ([[row["auto"]]] if row.get("auto") else []):
            assert not page.change([action, True]).message


def test_the_scripts_use_existing_elements():
    html = (WEB / "static" / "index.html").read_text(encoding="utf-8")
    for name in ("app.js", "help.js", "parts.js", "report.js", "windows.js"):
        script = (WEB / "static" / name).read_text(encoding="utf-8")
        assert set(re.findall(r'byId\("([\w-]+)"\)', script)) <= set(re.findall(r'\bid="([\w-]+)"', html))


# ---------- Explanations ----------

CHINESE_CHARACTER = re.compile("[\u4e00-\u9fff]")


@pytest.fixture(scope="module")
def described():
    return json.loads(simulator.Simulator().describe())


def _all_texts(value):
    """Find every pair of an English and a Chinese text."""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        if len(value) == 2 and all(isinstance(text, str) for text in value) and CHINESE_CHARACTER.search(value[1]):
            yield value
        else:
            for item in value:
                yield from _all_texts(item)


@pytest.mark.parametrize("tab", ["nrz", "pam4"])
def test_controls_have_the_explanations_of_the_desktop_program(make, described, tab):
    _, desktop = make(tab)
    widgets = desktop.explained()
    own = {"csv", "s21", "new_waveform"} if tab == "nrz" else {"csv", "s21"}
    rows = [row for group in described["tabs"][tab]["groups"] for row in group["rows"] if row["kind"] != "note"]
    tips = {row["name"]: row["tip"] for row in rows if row["kind"] != "buttons"}
    tips |= {row["auto"]: row["auto_tip"] for row in rows if row.get("auto")}
    tips |= {name: tip for row in rows if row["kind"] == "buttons" for name, _, tip in row["actions"]}
    assert set(tips) == set(widgets)
    for name, (english, chinese) in tips.items():
        assert english and CHINESE_CHARACTER.search(chinese), name
        if name not in own:
            assert english.split() == english_tip(widgets[name]).split(), name


def test_every_text_is_translated_line_by_line(described):
    pairs = list(_all_texts([described["guide"], described["parts"], described["tabs"], described["windows"]]))
    assert len(pairs) > 100
    for _, chinese in pairs:
        lines = [line for line in chinese.split("\n") if re.search("[a-z]{3}", line)]
        # Titles such as "NRZ: Channel" are names.
        assert all(CHINESE_CHARACTER.search(line) for line in lines), chinese
    for _, entries in described["guide"]["groups"]:
        assert entries and all(name and CHINESE_CHARACTER.search(chinese) for name, (_, chinese) in entries)


def test_explanations_do_not_name_what_the_page_does_not_have(described):
    missing = re.compile("View >|Edit >|File >|main window|主視窗|RX Eye/Wave View|選取的部分|the selected part|lick [^.]*twice|點兩下")
    texts = [text for pair in _all_texts([described["guide"], described["parts"], described["tabs"], described["windows"], described["header"]]) for text in pair]
    assert not [text for text in texts if missing.search(text)]


def test_a_sentence_has_no_line_break_inside():
    english, chinese = web_help.bilingual(web_help.TIPS["nrz"]["cm1"])
    assert "(preshoot), against interference" in english and english.count("\n") == 2
    assert "，\n" not in chinese
    assert web_help.bilingual("One.\n\nList:\n- a\n- b")[0] == "One.\n\nList:\n- a\n- b"


@pytest.mark.parametrize("tab", ["nrz", "pam4"])
def test_every_result_has_an_explanation(described, tab):
    page, shown = _Page(tab), set()
    for view in tabs.VIEWS:
        shown |= set(page.change(["view", view]).results)
    assert shown == set(described["tabs"][tab]["result_tips"])


def test_every_part_control_has_an_explanation(page, described):
    parts, tips = page.change(["model", CASCADE]).data["parts"], described["parts"]
    assert len(tips["columns"]) == len(parts["headings"])
    assert {value["field"] for value in parts["values"]} <= set(tips)
    script = (WEB / "static" / "parts.js").read_text(encoding="utf-8")
    assert set(re.findall(r"help\.(\w+)\b(?!\")", script)) | {"file", "line", "up", "delete"} <= set(tips)


def test_the_guide_names_every_control_once_per_group(described):
    for (title, _), entries in described["guide"]["groups"]:
        names = [name for name, _ in entries]
        assert len(names) == len(set(names)), title
    pam4 = dict(next(entries for (title, _), entries in described["guide"]["groups"] if title.startswith("PAM4: Diff")))
    assert "Gen6 Preset" in pam4 and "Crosstalk" not in pam4


def test_the_page_has_its_own_texts_in_both_languages():
    static = WEB / "static"
    script = (static / "help.js").read_text(encoding="utf-8")
    texts = dict(re.findall(r'^  (\w+): \[(.+?)\],$', script.split("PAGE_TEXTS = {")[1].split("};")[0], re.MULTILINE | re.DOTALL))
    others = {name: (static / name).read_text(encoding="utf-8") for name in (
        "index.html", "app.js", "worker.js", "parts.js", "python.js", "windows.js", "report.js", "files.js", "menu.js",
    )}
    used = set(re.findall(r'data-text="(\w+)"', others["index.html"]))
    used |= set(re.findall(r'say\(byId\("[\w-]+"\), "(\w+)"', others["app.js"] + others["report.js"]))
    used |= set(re.findall(r'report\("(\w+)"\)', others["python.js"]))
    used |= {"calculating", "second"}
    assert 'this.analysis.isReady ? "calculating" : "second"' in others["windows.js"]
    assert used == set(texts)
    for name, pair in texts.items():
        english, chinese = re.findall(r'"([^"]+)"', pair)
        assert CHINESE_CHARACTER.search(chinese) and not CHINESE_CHARACTER.search(english), name
        assert english.count("{}") == chinese.count("{}"), name
    assert not [name for name, text in others.items() if CHINESE_CHARACTER.search(text)]


def test_the_built_page_runs_without_the_desktop_interface(tmp_path):
    spec = importlib.util.spec_from_file_location("web_build", WEB / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    output = build.build(tmp_path / "web")
    assert {path.name for path in output.iterdir()} == {
        "index.html", "style.css", "app.js", "controls.js", "help.js", "parts.js", "plot.js", "worker.js", "python.js",
        "analysis.js", "windows.js", "report.js", "files.js", "menu.js", "python.zip",
    }
    with zipfile.ZipFile(output / "python.zip") as archive:
        archive.extractall(tmp_path / "python")
    code = (
        "import sys; from webapp.simulator import Simulator; s = Simulator(); "
        "[s.update(tab, '[]') for tab in s.tabs]; [s.window(name, tab) for name in s.windows for tab in s.windows[name]]; "
        "from webapp import jobs; jobs.run(s.job(s._jobs[-1][0]), print); "
        "assert not [name for name in sys.modules if name.startswith(('PyQt5', 'pyqtgraph', 'pcie_eq.gui'))]"
    )
    subprocess.run([sys.executable, "-c", code], cwd=tmp_path / "python", check=True, timeout=60)
