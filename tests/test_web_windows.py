"""The windows of the web page must show the same results as those of the desktop program."""

import json
import re
import time

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication, QMessageBox
from test_web import CHINESE_CHARACTER, ECHO, LINE, PAM4_REFERENCE, REFERENCE, WEB, _Desktop, _Page

from main import PCIeTxEqSimulator
from pcie_eq.channel_models import CASCADE, LOSSY_LINE
from pcie_eq.gui import compare_window, preset_table, rate_window, statistical_window, sweep_window, tdr_window
from pcie_eq.gui.help_language import english_tip
from pcie_eq.help_texts import MENU_TIPS
from pcie_eq.preset_compare import compare_nrz_presets, compare_pam4_presets, smallest_opening
from pcie_eq.eq_search import FoundSetting
from webapp import jobs, windows
from webapp import help as web_help

NRZ = [*REFERENCE, ["noise", 0.004], ["jitter", 0.01], ["dj", 0.03]]
PAM4 = [*ECHO, ["noise", 0.02], ["jitter", 0.01], ["view", "DFE"], ["auto_dfe", True]]
WINDOWS = {
    "Compare Presets": "preset_table", "Find Best Equalization": "eq_search", "Statistical Eye": "statistical",
    "Compare with Reference": "compare", "Parameter Sweep": "sweep", "Compare Data Rates": "rates", "TX Tap Map": "tap_map",
    "PAM4 Error Bursts": "error_bursts", "Jitter Breakdown": "jitter", "Impedance Profile (TDR)": "tdr",
}


class _WindowPage(_Page):
    """A page with a window, whose jobs run here."""

    def __init__(self, tab, *changes):
        super().__init__(tab)
        self.jobs = 0
        self.change(*changes)

    def ask(self, name, *changes, is_opened=False):
        text, self.sheet_arrays = self.simulator.window(name, self.name, json.dumps(changes), is_opened)
        self.sheet = json.loads(text)
        return self.sheet

    def show(self, name, *changes, is_opened=False):
        self.ask(name, *changes, is_opened=is_opened)
        while self.sheet["job"] is not None:
            number = self.sheet["job"]
            self.jobs += 1
            self.simulator.finish(number, jobs.run(self.simulator.job(number), lambda done, total: None))
            self.ask(name)
        return self.sheet

    def open(self, name):
        return self.show(name, is_opened=True)

    def choose(self, name, index):
        answer = json.loads(self.simulator.choose(name, self.name, index))
        self.name = answer["tab"]
        self.tab = self.simulator.tabs[self.name]
        self.change()
        return answer["message"]

    @property
    def rows(self):
        return [[cell["text"] for cell in row["cells"]] for row in self.sheet["table"]["rows"]]


def _view_actions(win):
    menu = win.action_density_eye.associatedWidgets()[0]
    return {action.text().replace("&", "").removesuffix("..."): action for action in menu.actions() if action.text()}


class _WindowDesktop(_Desktop):
    def open(self, name):
        self.win.tabs.setCurrentIndex(int(self.is_pam4))
        _view_actions(self.win)[name].trigger()
        window = getattr(self.win, f"{'pam4' if self.is_pam4 else 'nrz'}_{WINDOWS[name]}")
        self.wait(window)
        return window

    @staticmethod
    def wait(window):
        end = time.monotonic() + 100
        while hasattr(window, "is_busy") and window.is_busy():
            assert time.monotonic() < end, "The calculation did not finish."
            QApplication.processEvents()
            time.sleep(0.002)


@pytest.fixture
def make(monkeypatch):
    monkeypatch.setattr(QMessageBox, "warning", lambda *arguments: None)
    created = []

    def pair(tab, *changes):
        win = PCIeTxEqSimulator()
        created.append(win)
        win.show()
        win.units.is_physical = True
        win.units.redraw()
        return _WindowPage(tab, *changes), _WindowDesktop(win, tab).change(*changes)

    yield pair
    for win in created:
        win.close()


def _table(table):
    def text(item):
        return item.text() if item is not None else ""

    headers = [text(table.horizontalHeaderItem(column)) for column in range(table.columnCount())]
    return headers, [[text(table.item(row, column)) for column in range(table.columnCount())] for row in range(table.rowCount())]


def _assert_same(page, window):
    """Compare the table and the summary, without the word that marks the best row of the desktop program."""
    if hasattr(window, "table"):
        headers, rows = _table(window.table)
        own = [[*row, *[""] * (len(headers) - len(row))] for row in page.rows]  # A title is a short row.
        for row in (*own, *rows):
            row[:2] = row[0].removesuffix(" (best)"), row[1].split(". ")[0]  # The hint after "None." is only on the desktop.
        assert own == rows
        assert [column["text"] for column in page.sheet["table"]["columns"]] == headers
    if hasattr(window, "summary"):
        summary = window.summary.text()
        assert page.sheet["summary"] == (summary.split("\n") if summary else [])
    assert not page.sheet["is_busy"] and not page.sheet["status"]


def _choose(page, name, index, desktop, window):
    """Click a row in both programs, and compare the settings that they have then."""
    page.choose(name, index)
    window.table.cellClicked.emit(index, 0)
    desktop.wait(window)
    _assert_same_settings(page, desktop)


def _assert_same_settings(page, desktop):
    own, other = page.tab.config(), desktop.config
    taps = ("cm1", "cp1", "cm2") if desktop.is_pam4 else ("pre_db", "de_db", "sampling_phase")
    for name in (*taps, "dfe_taps", "noise_rms", "reference_ctle", "ctle_gain", "jitter_rms"):
        np.testing.assert_equal(getattr(own, name), getattr(other, name), err_msg=name)


# ---------- The same results ----------

@pytest.mark.parametrize("tab, changes", [("nrz", NRZ), ("nrz", [*LINE, ["view", "DFE"]]), ("pam4", PAM4)])
def test_presets(make, tab, changes):
    page, desktop = make(tab, *changes)
    page.open("Compare Presets")
    window = desktop.open("Compare Presets")
    _assert_same(page, window)
    page.show("Compare Presets", ["target", "1e-9"])
    window.target_combo.setCurrentText("1e-9")
    _assert_same(page, window)
    _choose(page, "Compare Presets", 3, desktop, window)
    page.ask("Compare Presets")
    # Using a preset does not change the results of the others.
    assert page.jobs == 1 and [row["is_current"] for row in page.sheet["table"]["rows"]].index(True) == 3


def test_find_best(make):
    page, desktop = make("pam4", *PAM4)
    page.open("Find Best Equalization")
    window = desktop.open("Find Best Equalization")
    _assert_same(page, window)
    _choose(page, "Find Best Equalization", 2, desktop, window)
    page.ask("Find Best Equalization")
    assert page.sheet["job"] is None and [row["is_current"] for row in page.sheet["table"]["rows"]].index(True) == 2
    # Another noise needs another search, which only the button starts.
    page.change(["noise", 0.03])
    sheet = page.ask("Find Best Equalization")
    assert sheet["job"] is None and sheet["message"][0] == "The settings have changed. Press Search Again."
    assert not any(row["choice"] is not None for row in sheet["table"]["rows"])
    assert page.ask("Find Best Equalization", ["search", True])["job"] is not None
    page.change(["noise", 0.02])
    assert page.ask("Find Best Equalization")["job"] is None  # The search would be for other settings.


@pytest.mark.parametrize("tab, changes, target", [("nrz", NRZ, "1e-9"), ("pam4", PAM4, "1e-12")])
def test_statistical_eye(make, tab, changes, target):
    page, desktop = make(tab, *changes)
    page.open("Statistical Eye")
    window = desktop.open("Statistical Eye")
    _assert_same(page, window)
    page.show("Statistical Eye", ["target", target])
    window.target_combo.setCurrentText(target)
    _assert_same(page, window)
    assert page.jobs == 1
    eye, bathtub = page.sheet["plots"]
    curves = [item for item in bathtub["items"] if item["kind"] == "line"]
    assert len(curves) == len(bathtub["legend"]) == (3 if tab == "pam4" else 1)
    units = page.tab.units
    for index, curve in enumerate(curves):
        np.testing.assert_allclose(page.sheet_arrays[curve["x"]], window.eye.offset_ui * units.time_scale, rtol=1e-5)
        np.testing.assert_allclose(page.sheet_arrays[curve["y"]], np.log10(window.eye.bathtub(index)), rtol=1e-5)
    image = next(item["image"] for item in eye["items"] if item["kind"] == "image")
    levels = page.sheet_arrays[image["name"]]
    assert levels.ndim == 1 and levels.size == image["rows"] * image["columns"] and levels.max() == 255


@pytest.mark.parametrize("tab, changes, change", [("nrz", NRZ, ["loss", 25]), ("pam4", PAM4, ["noise", 0.03])])
def test_compare_with_reference(make, tab, changes, change):
    name = "Compare with Reference"
    page, desktop = make(tab, *changes)
    assert page.open(name)["disabled"] == ["keep", "return"]
    window = desktop.open(name)
    _assert_same(page, window)
    page.simulator.units.swing_mv = desktop.win.units.swing_mv = 1000
    page.change(change)
    desktop.change(change)
    assert page.show(name)["disabled"] == []
    desktop.wait(window)
    _assert_same(page, window)
    assert page.ask(name, ["return", True])["is_page_changed"]
    assert page.simulator.units.swing_mv == 800 and page.change().settings[change[0]] != change[1]
    page.change(change)
    page.show(name)
    assert page.show(name, ["keep", True])["table"]["rows"][-1]["cells"][1]["text"] == "None"


@pytest.mark.parametrize("tab, changes, options", [
    ("nrz", NRZ, []),
    ("pam4", PAM4_REFERENCE, [["setting", "Line Loss"], ["auto_ctle", True]]),
    ("nrz", LINE[:0], [["setting", "Line Loss"]]),  # Without a lossy line.
    ("pam4", PAM4, [["setting", "Noise"], ["automatic", False], ["target", "1e-12"]]),
    ("pam4", PAM4_REFERENCE, [["setting", "Jitter"]]),
])
def test_sweep(make, tab, changes, options):
    page, desktop = make(tab, *changes)
    window = desktop.open("Parameter Sweep")
    names = [window.setting_combo.itemText(index) for index in range(window.setting_combo.count())]
    described = next(entry for entry in json.loads(page.simulator.describe())["windows"] if entry["name"] == "Parameter Sweep")
    rows = {row["name"]: row for row in described["tabs"][tab]["groups"][0]["rows"]}
    assert rows["setting"]["options"] == names
    options = [[key, next((name for name in names if name.startswith(value)), value) if key == "setting" else value]
               for key, value in options]
    page.show("Parameter Sweep", *options)
    for key, value in options:
        widget = {"setting": window.setting_combo, "target": window.target_combo, "automatic": window.automatic_box,
                  "auto_ctle": window.auto_ctle_box}[key]
        (widget.setChecked if isinstance(value, bool) else widget.setCurrentText)(value)
    desktop.wait(window)
    if window.missing.isVisible():
        assert page.sheet["message"] is not None and not page.sheet["plots"] and page.jobs == 0
        return
    _assert_same(page, window)
    assert ("auto_ctle" in page.sheet["hidden"]) != window.auto_ctle_box.isEnabled()
    units = page.tab.units
    # The axes of the desktop program convert the units, and not the data.
    for plot, line, scale in zip(page.sheet["plots"], window.lines, (units.voltage_scale, units.time_scale)):
        curve, (values, sizes) = next(item for item in plot["items"] if item["kind"] == "line"), line.getData()
        np.testing.assert_allclose(page.sheet_arrays[curve["x"]], values, rtol=1e-5)
        np.testing.assert_allclose(page.sheet_arrays[curve["y"]], sizes * scale, rtol=1e-5, atol=1e-4)


def _quick_find(config, target, report):
    """Only try the presets with the present CTLE."""
    report(0, 1)
    compare = compare_pam4_presets if hasattr(config, "cm2") else compare_nrz_presets
    result = compare(config, "DFE")[2]
    eye = preset_table.preset_statistical_eye(result)
    return FoundSetting(result, smallest_opening(eye, target))


@pytest.mark.parametrize("tab", ["nrz", "pam4"])
def test_rates(make, monkeypatch, tab):
    monkeypatch.setattr(jobs, "find_best", _quick_find)
    monkeypatch.setattr(rate_window, "_find_best", _quick_find)
    name = "Compare Data Rates"
    page, desktop = make(tab, *LINE, ["loss", 14], ["noise", 0.003])
    page.open(name)
    window = desktop.open(name)

    def compare():
        assert page.rows == _table(window.table)[1]
        texts = [*window.summary.text().split("\n"), *window.settings_label.text().split("\n")]
        assert page.sheet["summary"] == [text for text in texts if text]

    compare()
    assert page.jobs == 4
    page.show(name, ["noise", True])
    window.noise_box.click()
    desktop.wait(window)
    compare()
    page.show(name, ["noise", False])  # These results are kept.
    window.noise_box.click()
    desktop.wait(window)
    jobs_before = page.jobs
    page.show(name)
    assert page.jobs == jobs_before
    page.change(["noise", 0.004])
    assert page.ask(name)["message"][0] == "The settings have changed. Press Calculate." and page.sheet["disabled"] == []
    page.show(name, ["calculate", True])
    desktop.change(["noise", 0.004])
    desktop.wait(window)
    window.start_button.click()
    desktop.wait(window)

    index = 3 if tab == "nrz" else 0  # A data rate of the other tab.
    page.choose(name, index)
    window.table.cellClicked.emit(index, 0)
    desktop.wait(window)
    other = _WindowDesktop(desktop.win, page.name)
    assert page.name != tab and page.settings["model"] == LOSSY_LINE == other.menu.combo.currentText()
    assert page.settings["rate"] == other.menu.rate and page.tab.channel.line_loss_db == other.menu.line_loss_db
    _assert_same_settings(page, other)
    assert page.show(name)["table"]["rows"][index]["is_current"]


@pytest.mark.parametrize("tab, changes", [("nrz", [["alpha", 0.05], ["noise", 0.02]]), ("pam4", PAM4)])
def test_tap_map(make, tab, changes):
    name = "TX Tap Map"
    page, desktop = make(tab, *changes)
    page.open(name)
    window = desktop.open(name)
    _assert_same(page, window)
    targets = page.sheet["plots"][0]["targets"]
    assert [target["choice"] for target in targets] == list(range(len(window.result)))
    for index in (5, len(targets) - 1):  # A cell and a preset.
        measured = window.result[index]
        assert (targets[index]["x"], targets[index]["y"]) == (measured.cm1, measured.cp1)
        assert (targets[index]["half"] is None) == (measured.preset is not None)
        page.choose(name, index)
        (desktop.win.apply_mapped_pam4_taps if tab == "pam4" else desktop.win.apply_mapped_taps)(measured)
        _assert_same_settings(page, desktop)
        desktop.wait(window)
        page.show(name)
        _assert_same(page, window)


def test_error_bursts(make):
    page, desktop = make("pam4", *ECHO, ["noise", 0.09], ["auto_dfe", True])
    page.show("PAM4 Error Bursts", ["count", "1 million"], is_opened=True)
    window = desktop.open("PAM4 Error Bursts")
    window.count_combo.setCurrentText("1 million")
    desktop.wait(window)
    _assert_same(page, window)
    assert page.rows[0][1] != "none" and all(len(plot["legend"]) == 3 for plot in page.sheet["plots"])
    assert "nrz" not in page.simulator.windows["PAM4 Error Bursts"]


@pytest.mark.parametrize("tab, changes", [("nrz", NRZ), ("pam4", [["dcd", 0.05], ["view", "CTLE"]]), ("nrz", [])])
def test_jitter(make, tab, changes):
    page, desktop = make(tab, *changes)
    page.open("Jitter Breakdown")
    window = desktop.open("Jitter Breakdown")
    _assert_same(page, window)
    assert (page.sheet["message"] is not None) == (not changes) == window.head.answer.has_nothing


@pytest.mark.parametrize("tab", ["nrz", "pam4"])
def test_impedance_profile(make, tab):
    name = "Impedance Profile (TDR)"
    page, desktop = make(tab)
    assert page.open(name)["message"] and not page.sheet["plots"]
    assert desktop.open(name).head.answer.has_nothing
    page.change(["model", CASCADE])
    desktop.change(["model", CASCADE])
    window = desktop.open(name)
    for chosen in (window.rise_combo.itemText(index) for index in range(window.rise_combo.count())):
        window.rise_combo.setCurrentText(chosen)
        window.rise_combo.activated.emit(window.rise_combo.currentIndex())
        page.show(name, ["rise", chosen])
        _assert_same(page, window)
    assert page.jobs == 0 and len(page.sheet["plots"]) == 2


def test_density_eye(make):
    page, desktop = make("nrz", *NRZ)
    desktop.win.action_density_eye.trigger()
    page.change(["density", True])
    assert page.data["is_density"] and "eye" not in page.arrays and page.arrays["density"].max() == 255
    page.name = "pam4"
    assert page.change().data["eye_image"]["rows"] > 100  # In both tabs.
    page.change(["density", False])
    assert "density" not in page.arrays and "eye" in page.arrays


# ---------- Units ----------

def test_units_are_used_in_both_tabs(make):
    page, desktop = make("nrz", *NRZ)
    page.show("Units and Eye Limits", ["swing", 1000], ["limits", ["16 GT/s", 0, 90]], ["limits", ["16 GT/s", 1, 5]])
    assert page.sheet["is_page_changed"] and page.sheet["settings"]["swing"] == 1000
    units = page.tab.units
    assert (units.limit_mv, units.limit_ui) == (90, windows.MAX_WIDTH_UI)
    height = float(page.results["Eye Height"].split()[0])
    assert float(page.change().results["Eye Height"].split()[0]) == pytest.approx(1.25 * height, abs=0.1)

    page.show("Units and Eye Limits", ["defaults", True], ["unit", windows.UNIT_NAMES[0]])
    page.change()
    desktop.win.units.is_physical = False
    desktop.win.units.redraw()
    assert page.data["voltage_label"] == "Voltage" and "mV" not in json.dumps(page.data["results"])
    for name in ("Statistical Eye", "Jitter Breakdown"):
        page.open(name)
        _assert_same(page, desktop.open(name))
    page.name = "pam4"
    page.change()
    assert "mV" not in json.dumps(page.data["results"])
    assert page.show("Units and Eye Limits")["settings"]["unit"] == windows.UNIT_NAMES[0]


# ---------- Jobs ----------

def test_a_result_is_only_calculated_once():
    page = _WindowPage("pam4", *PAM4)
    first = page.ask("Statistical Eye", is_opened=True)["job"]
    assert page.ask("Statistical Eye")["job"] == first and page.sheet["is_busy"]
    other = page.ask("Jitter Breakdown", is_opened=True)["job"]
    assert other != first
    page.show("Statistical Eye")
    page.change(["noise", 0.03])
    sheet = page.ask("Statistical Eye")
    assert sheet["job"] not in (None, first, other) and sheet["plots"]  # The old result stays until then.
    # The result of an old job does not hide that the present one is missing.
    page.simulator.finish(other, None, "Stopped")
    page.simulator.finish(99, b"")
    assert page.ask("Statistical Eye")["job"] == sheet["job"]


def test_an_error_is_shown_and_not_repeated():
    page = _WindowPage("nrz")
    number = page.ask("Statistical Eye", is_opened=True)["job"]
    page.simulator.finish(number, b"", "MemoryError")
    sheet = page.ask("Statistical Eye")
    assert sheet["job"] is None and sheet["status"] == "MemoryError" and not sheet["is_busy"]
    page.change(["alpha", 0.1])
    assert page.show("Statistical Eye")["status"] == "" and page.sheet["plots"]


def test_an_outdated_row_is_not_used():
    page = _WindowPage("pam4", *PAM4)
    page.open("Compare Presets")
    page.change(["noise", 0.05])
    before = page.settings
    page.choose("Compare Presets", 4)
    assert page.settings == before


@pytest.mark.parametrize("name, change", [
    ("Statistical Eye", ["target", "1e-3"]), ("Parameter Sweep", ["setting", "Color"]), ("Units and Eye Limits", ["volume", 1]),
    ("Units and Eye Limits", ["swing", "x"]), ("PAM4 Error Bursts", ["target", "1e-12"]),
])
def test_unknown_options_are_refused(name, change):
    page = _WindowPage("pam4", *PAM4)
    assert page.ask(name, change)["refused"]


# ---------- Descriptions ----------

def test_the_list_is_that_of_the_view_menu(make):
    page, desktop = make("nrz")
    entries = json.loads(page.simulator.describe())["windows"]
    names = list(_view_actions(desktop.win))
    # A button of the channel opens the last one.
    channel = entries.pop()
    assert channel["name"] == windows.CHANNEL and channel["tip"] is None and list(channel["tabs"]) == ["nrz", "pam4"]
    assert [entry["name"] for entry in entries] == names == list(MENU_TIPS)
    scripts = {kind for kind in re.findall(r"^  (\w+)\(", (WEB / "static" / "controls.js").read_text(encoding="utf-8"), re.M)}
    for entry in entries:
        assert CHINESE_CHARACTER.search(entry["tip"][1])
        for window in entry["tabs"].values():
            rows = [row for group in window["groups"] for row in group["rows"]]
            assert CHINESE_CHARACTER.search(window["setup"][1]) and {row["kind"] for row in rows} <= scripts
            for row in rows:
                tips = [tip for *_, tip in row["actions"]] if row["kind"] == "buttons" else [row["tip"]]
                assert all(CHINESE_CHARACTER.search(chinese) for _, chinese in tips), row["name"]


def test_explanations_are_those_of_the_desktop_program(make):
    page, desktop = make("nrz")
    win = desktop.win
    for name in WINDOWS:
        if name != "PAM4 Error Bursts":
            desktop.open(name).close()
    widgets = {
        "Compare Presets": {"target": win.nrz_preset_table.target_combo},
        "Find Best Equalization": {"search": win.nrz_eq_search.search_button},
        "Compare with Reference": {"keep": win.nrz_compare.keep_button},
        "Parameter Sweep": {
            "setting": win.nrz_sweep.setting_combo, "automatic": win.nrz_sweep.automatic_box,
            "auto_ctle": win.nrz_sweep.auto_ctle_box, "target": win.nrz_sweep.target_combo,
        },
        "TX Tap Map": {"target": win.nrz_tap_map.target_combo},
        "Impedance Profile (TDR)": {"rise": win.nrz_tdr.rise_combo},
        "Compare Data Rates": {"calculate": win.nrz_rates.start_button, "noise": win.nrz_rates.noise_box},
        "Units and Eye Limits": {"defaults": win.units_window.default_button},
    }
    for entry in json.loads(page.simulator.describe())["windows"]:
        rows = [row for group in entry["tabs"].get("nrz", {"groups": []})["groups"] for row in group["rows"]]
        tips = {row["name"]: row["tip"] for row in rows if row["kind"] != "buttons"}
        tips |= {name: tip for row in rows if row["kind"] == "buttons" for name, _, tip in row["actions"]}
        for name, widget in widgets.get(entry["name"], {}).items():
            assert tips[name][0].split() == web_help.spoken(english_tip(widget))[0].split(), name


def test_colors_are_those_of_the_desktop_program():
    assert (windows.PASSED_COLOR, windows.FAILED_COLOR) == (statistical_window.PASSED_COLOR, statistical_window.FAILED_COLOR)
    assert windows.REFERENCE_COLOR == compare_window.REFERENCE_COLOR
    assert (windows.SWEEP_COLOR, windows.LIMIT_COLOR) == (sweep_window._COLOR, sweep_window._LIMIT_COLOR)
    assert windows.PART_COLOR == tdr_window.PART_COLOR
    for own, color in (
        (windows.BETTER, compare_window.BETTER_COLOR), (windows.WORSE, compare_window.WORSE_COLOR),
        (windows.BELOW_LIMITS_TEXT, preset_table.BELOW_LIMITS_COLOR),
        (windows.INPUT_COLOR, tdr_window.INPUT_PEN.color()), (windows.OUTPUT_COLOR, tdr_window.OUTPUT_PEN.color()),
    ):
        assert own == color.getRgb()[:3]
