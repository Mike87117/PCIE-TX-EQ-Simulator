"""Undo, the marks on Auto buttons, the channel chart, settings files and reports of the web page."""

import json
import re
import time

import numpy as np
import pytest
from conftest import as_upload
from PyQt5.QtWidgets import QApplication, QMessageBox
from test_web import ECHO, LINE, PAM4_REFERENCE, PCIE6, REFERENCE, SMALL_LINE, _assert_same, _Desktop, _Page
from test_web_windows import _WindowPage

from main import PCIeTxEqSimulator
from pcie_eq.channel_models import CASCADE, CUSTOM, LINE_REFLECTION, LOSSLESS, TOUCHSTONE
from pcie_eq.gui.help_language import english_tip
from pcie_eq.gui.report_export import ReportExporter
from pcie_eq.settings_format import MAX_FILE_BYTES
from webapp import jobs, tabs, windows

PNG = b"\x89PNG"
MANY_NRZ = [
    *REFERENCE, ["preset", "Preset 6"], ["pattern", "PRBS7"], ["noise", 0.01], ["jitter", 0.02], ["dj", 0.05], ["dcd", 0.02],
    ["crosstalk", "Near-end (NEXT)"], ["strength", 0.03], ["dfe2", -0.04], ["phase", 0.75], ["view", "DFE"],
]
MANY_PAM4 = [
    *PAM4_REFERENCE, ["preset", "Q3"], ["noise", 0.005], ["jitter", 0.01], ["tap_count", PCIE6], ["auto_dfe", True],
    ["eye_mode", tabs.CENTERED_EYE], ["view", "CTLE"],
]


@pytest.fixture
def make(monkeypatch):
    monkeypatch.setattr(QMessageBox, "warning", lambda *arguments: None)
    monkeypatch.setattr(ReportExporter, "_offer_to_open", lambda self, name: None)
    created = []

    def pair(tab, *changes):
        win = PCIeTxEqSimulator()
        created.append(win)
        win.tabs.setCurrentIndex(int(tab == "pam4"))
        win.units.is_physical = True
        win.units.redraw()
        return _Page(tab).change(*changes), _Desktop(win, tab).change(*changes)

    yield pair
    for win in created:
        win.undo_history.mark_saved()
        win.close()


@pytest.fixture
def page():
    return _Page("nrz")


# ---------- Undo ----------

def _step(page, is_redo=False):
    page.name = json.loads(page.simulator.step(page.name, is_redo))["tab"]
    page.tab = page.simulator.tabs[page.name]
    return page.change()


def _other(page, name):
    page.name, page.tab = name, page.simulator.tabs[name]
    return page.change()


def _state(page):
    return page.simulator.save(page.name)


def _wait_a_moment(page):
    """The next change of the same setting is then not a part of the last one."""
    page.simulator.history.begin_step()


@pytest.mark.parametrize("tab", ["nrz", "pam4"])
def test_every_change_can_be_undone_and_repeated(tab, csv_file, s2p_file):
    page = _Page(tab)
    changes = [
        ["cm1", -0.05], ["preset", "Preset 7" if tab == "nrz" else "Q5"], ["model", CASCADE],
        ["parts", {"action": "value", "field": "termination_ohm", "value": "45"}], ["parts", {"action": "delete", "row": 1}],
        *LINE, ["rate", "32 GT/s" if tab == "nrz" else "64 GT/s"], ["model", CUSTOM], ["csv", csv_file], ["s21", s2p_file],
        ["noise", 0.02], ["dj", 0.05], ["crosstalk", "Far-end (FEXT)"], ["strength", 0.05], ["ctle", "PCIe Reference"],
        ["adc", -8], ["dfe1", 0.1], ["auto_dfe", True], ["new_waveform", True],
        ["reset_channel", True], ["reset_receiver", True], ["reset_transmitter", True],
    ]
    assert page.data["history"] == {"can_undo": False, "can_redo": False, "is_changed": False}
    states = [_state(page)]
    for change in changes:
        page.change(change)
        _wait_a_moment(page)
        if page.data["history"]["is_changed"]:
            states.append(_state(page))
            page.change()
    assert len(states) >= len(changes) - 1  # The data rate of PAM4 is not a change.
    for state in states[-2::-1]:
        assert _state(_step(page)) == state
    assert not page.data["history"]["can_undo"] and page.data["history"]["can_redo"]
    for state in states[1:]:
        assert _state(_step(page, is_redo=True)) == state
    assert not page.data["history"]["can_redo"]
    assert _state(_step(page, is_redo=True)) == states[-1]


def test_a_held_slider_is_one_step(page):
    page.change(["loss", 10], ["model", LINE_REFLECTION])
    page.change(["loss", 20, 1]).change(["loss", 25, 1])
    page.simulator.history._time = -1e9
    page.change(["loss", 28, 1])
    page.change(["loss", 30, 2])
    assert [_step(page).settings["loss"] for _ in range(2)] == [28, 10]


def test_equal_settings_and_other_views_are_no_step(page):
    page.change(["alpha", 0.08], ["view", "DFE"], ["density", True], ["preset", page.settings["preset"]])
    assert not page.data["history"]["can_undo"] and not page.data["history"]["is_changed"]
    page.change(["noise", 0.01], ["view", "CTLE"])
    assert page.data["history"] == {"can_undo": True, "can_redo": False, "is_changed": True}
    assert not _step(page).data["history"]["is_changed"]


def test_refused_changes_are_no_step(page, tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("no numbers")
    assert page.change(["csv", as_upload(path)]).message
    assert not page.data["history"]["can_undo"]


def test_undo_shows_the_tab_that_has_changed(page):
    page.change(["noise", 0.01])
    _other(page, "pam4").change(["alpha", 0.05])
    _other(page, "nrz")
    assert _step(page).name == "pam4"
    assert _step(page).name == "nrz" and page.settings["noise"] == 0
    assert _step(page, is_redo=True).name == "nrz"
    assert _step(page, is_redo=True).name == "pam4" and page.settings["alpha"] == 0.05


def test_windows_that_change_settings_can_be_undone():
    page = _WindowPage("nrz")
    page.ask(windows.UNITS, ["swing", 1000], ["limits", ["16 GT/s", 0, 40]])
    assert page.change().data["history"]["is_changed"]
    _step(page)
    assert page.simulator.units.swing_mv == 800 and page.simulator.units.limits["16 GT/s"][0] == 15
    page.open("Compare with Reference")
    page.change(["noise", 0.01], ["alpha", 0.05])
    page.show("Compare with Reference")
    page.ask("Compare with Reference", ["return", True])
    assert page.change().settings["alpha"] == 0.08
    assert _step(page).settings["alpha"] == 0.05
    page.open("Compare Presets")
    page.choose("Compare Presets", 2)
    assert page.settings["preset"] != "Custom" and _step(page).settings["preset"] == "Custom"


# ---------- Marks on Auto buttons ----------

def _marks(page, desktop):
    """Return the marks of both programs."""
    marks = json.loads(page.simulator.hints(page.name))["marks"]
    found = {}
    for hint in desktop.win.auto_hints:
        name = next((name for name, button in desktop._buttons.items() if button is hint._button), None)
        if name and (hint._advise is not None or hint.is_auto_result()):
            hint.check()
        if name and hint.is_marked():
            found[name] = [hint._button.text(), english_tip(hint._button)]
    return {name: [label, reason[0]] for name, (label, reason) in marks.items()}, found


def _words(marks):
    # The page has no line breaks inside of a sentence.
    return {name: (label, reason.split()) for name, (label, reason) in marks.items()}


@pytest.mark.parametrize("tab, changes, expected", [
    ("nrz", [["auto_dfe", True]], set()),
    ("nrz", [["auto_dfe", True], ["alpha", 0.03]], {"auto_dfe"}),
    ("nrz", [["auto_dfe", True], ["dfe1", 0.2], ["alpha", 0.03]], None),
    ("nrz", [*LINE, ["dfe1", 0.1], ["auto_phase", True], ["loss", 12]], {"auto_dfe", "auto_phase"}),
    ("nrz", [*LINE, ["view", "DFE"], ["auto_phase", True], ["loss", 12]], {"auto_phase"}),
    ("nrz", [*LINE, ["auto_phase", True], ["loss", 8], ["phase", 0.5]], None),
    ("nrz", [["auto_phase", True], *LINE, ["reset_receiver", True]], None),
    ("nrz", [["auto_phase", True], ["reset", True], *LINE], None),
    ("nrz", [*REFERENCE, ["view", "DFE"], ["auto_ctle", True], ["loss", 15]], None),
    ("pam4", [["auto_dfe", True], ["alpha", 0.05]], {"auto_dfe"}),
    ("pam4", [*SMALL_LINE, ["auto_dfe", True], ["tap_count", PCIE6]], set()),
    ("pam4", [*SMALL_LINE, ["tap_count", PCIE6], ["auto_dfe", True], ["dfe1", 0.0], ["loss", 9]], {"auto_dfe"}),
    ("pam4", [["auto_dfe", True], ["reset_receiver", True], ["alpha", 0.05]], set()),
])
def test_marks_are_those_of_the_desktop_program(make, tab, changes, expected):
    own, other = _marks(*make(tab, *changes))
    assert _words(own) == _words(other)
    assert expected is None or set(own) == expected


def test_undo_restores_what_auto_has_chosen(make):
    page, desktop = make("nrz", ["auto_dfe", True])
    _wait_a_moment(page)
    page.change(["reset_receiver", True])
    _step(page).change(["alpha", 0.03])
    desktop.change(["alpha", 0.03])
    own, other = _marks(page, desktop)
    assert _words(own) == _words(other) and "auto_dfe" in own


# ---------- Channel chart ----------

@pytest.mark.parametrize("tab, changes", [
    ("nrz", []),
    ("nrz", MANY_NRZ),
    ("nrz", [["model", LOSSLESS], ["phase", 0.2]]),
    ("pam4", ECHO),
    ("pam4", [*MANY_PAM4, ["model", CASCADE]]),
])
def test_the_channel_chart_is_that_of_the_desktop_program(make, tab, changes):
    page, desktop = make(tab, *changes)
    text, arrays = page.simulator.window(windows.CHANNEL, tab, "[]", True)
    sheet = json.loads(text)
    desktop.menu.chart_button.click()
    chart = desktop.menu._chart
    impulse, gain, cursors = sheet["plots"]
    assert sheet["summary"] == [chart.summary.text(), *chart.cursor_summary.text().split("\n")]
    assert sheet["summary_tip"][0].split() == english_tip(chart.cursor_summary).split()
    curves = [(impulse["items"][0], chart.impulse_curve)] + [
        (item, curve) for item, curve in zip(
            [item for item in gain["items"] if item["kind"] == "line"], (chart.gain_curve, chart.ctle_curve, chart.total_curve)
        )
    ]
    for item, curve in curves:
        x, y = curve.getData()
        np.testing.assert_allclose(arrays[item["x"]], x, atol=1e-5)
        np.testing.assert_allclose(arrays[item["y"]], y, atol=1e-4)
    assert (len(curves) == 4) == chart.total_curve.isVisible() == bool(gain["legend"])
    low, high = chart.gain_plot.viewRange()[1]  # With some room around the range that was set.
    assert low <= gain["y"][0] and gain["y"][1] <= high
    assert [name for name, *_ in cursors["legend"]] == list(chart.cursor_bars)
    for item, bars in zip(cursors["items"], chart.cursor_bars.values()):
        np.testing.assert_allclose(item["x"], bars.opts["x"])
        np.testing.assert_allclose(item["y"], bars.opts["height"])
        assert min(cursors["y"]) <= min(item["y"]) and max(item["y"]) <= max(cursors["y"])
    # They keep the name of the main cursor at 0.
    assert cursors["x_ticks"][3] == [0, "Main"]


# ---------- Settings files ----------

@pytest.mark.parametrize("tab, changes", [
    ("nrz", []), ("nrz", MANY_NRZ), ("nrz", [["cm1", -0.1], ["model", LINE_REFLECTION], ["keep_line", True], ["rate", "32 GT/s"]]),
    ("nrz", [["model", CASCADE], ["parts", {"action": "cell", "row": 0, "field": "loss_db", "value": "7"}]]),
    ("pam4", MANY_PAM4), ("pam4", [*ECHO, ["cm2", 0.05], ["view", "DFE"], ["dfe3", 0.02]]),
])
def test_files_go_to_the_desktop_program_and_back(make, tmp_path, tab, changes):
    page, desktop = make(tab)
    page.change(*changes)
    path, back = tmp_path / "page.json", tmp_path / "desktop.json"
    text = _state(page)
    path.write_text(text, encoding="utf-8")
    desktop.win.load_settings(str(path))
    _assert_same(page, desktop)
    desktop.win.save_settings(str(back))
    saved = json.loads(back.read_text(encoding="utf-8"))
    assert saved == json.loads(text)

    other = _Page("nrz")
    assert json.loads(other.simulator.open(str(back), "a.json")) == {"tab": tab, "message": ""}
    _other(other, tab)
    assert other.simulator.save(tab) == text
    for shown in (page, other):  # The page shows them only as a result, and they are not in the file.
        shown.settings.pop("decibels", None)
    assert other.settings == page.settings and other.results == page.results
    assert other.change().data["history"] == {"can_undo": other.simulator.history.can_undo, "can_redo": False, "is_changed": False}


@pytest.mark.parametrize("tab", ["nrz", "pam4"])
@pytest.mark.parametrize("model", [CUSTOM, TOUCHSTONE])
def test_files_keep_loaded_channels(make, tmp_path, tab, model, csv_file, s4p_file):
    page, desktop = make(tab, ["csv", csv_file], ["s21", s4p_file], ["port_pairs", "1→4, 2→3"], ["model", model])
    path = tmp_path / "settings.json"
    desktop.win.save_settings(str(path))
    assert json.loads(_state(page))[tab]["channel"] == json.loads(path.read_text(encoding="utf-8"))[tab]["channel"]
    other = _Page(tab)
    assert not json.loads(other.simulator.open(str(path), path.name))["message"]
    other.change()
    _assert_same(other, desktop)
    assert {**other.settings, "decibels": 0} == {**page.settings, "decibels": 0} and other.data["hidden"] == page.data["hidden"]


def test_a_pattern_that_only_files_have(make, tmp_path):
    page, desktop = make("nrz")
    path = tmp_path / "settings.json"
    path.write_text(_state(page).replace('"pattern": "Random"', '"pattern": "PRBS15"'), encoding="utf-8")
    desktop.win.load_settings(str(path))
    page.simulator.open(str(path), path.name)
    page.change()
    assert page.settings["pattern"] == "PRBS15"
    _assert_same(page, desktop)


def test_a_file_has_the_swing_and_the_limits(make, tmp_path):
    page, desktop = make("nrz")
    page.simulator.window(windows.UNITS, "nrz", json.dumps([["swing", 900], ["limits", ["32 GT/s", 1, 0.25]]]))
    path = tmp_path / "settings.json"
    path.write_text(_state(page), encoding="utf-8")
    desktop.win.load_settings(str(path))
    assert desktop.win.units.swing_mv == 900 and desktop.win.units.limits == page.simulator.units.limits


def test_opening_a_file_is_one_step_and_forgets_auto(page, tmp_path):
    page.change(*LINE, ["auto_dfe", True])
    path = tmp_path / "settings.json"
    path.write_text(_state(page), encoding="utf-8")
    page.change(["loss", 9], ["noise", 0.02])
    before = _state(page)
    page.simulator.open(str(path), path.name)
    assert page.change().settings["loss"] == 22
    assert "auto_dfe" not in json.loads(page.simulator.hints("nrz"))["marks"]
    _step(page)
    assert page.data["history"]["is_changed"] and _state(page) == before


@pytest.mark.parametrize("text, reason", [
    ("{}", "not a settings file"), ("{", "not valid JSON"), ('{"format": "pcie-tx-eq-simulator-settings", "version": 99}', "newer"),
])
def test_refused_files_change_nothing(page, tmp_path, text, reason):
    path = tmp_path / "upload.json"
    path.write_text(text)
    page.change(["noise", 0.01])
    before = page.data["history"]
    answer = json.loads(page.simulator.open(str(path), "mine.json"))
    assert answer["tab"] is None and answer["message"].startswith("Could not open mine.json. Nothing was changed. ")
    assert reason in answer["message"] and page.change().settings["noise"] == 0.01 and page.data["history"] == before


def test_the_page_reads_files_of_the_same_size():
    script = (windows.__file__).replace("webapp", "static").replace("windows.py", "app.js")
    with open(script, encoding="utf-8") as file:
        assert float(re.search(r"MAX_SETTINGS_BYTES = (\w+);", file.read()).group(1)) == MAX_FILE_BYTES


# ---------- Report ----------

def _without_pictures(text):
    return re.sub(r"data:image/png;base64,[\w+/=]*", "", re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d", "", text))


@pytest.mark.parametrize("tab, changes, target", [
    ("nrz", [*SMALL_LINE, ["noise", 0.01], ["view", "DFE"], ["auto_dfe", True]], "1e-9"),
    ("pam4", [*SMALL_LINE, ["noise", 0.004], ["view", "CTLE"]], None),
])
def test_the_report_is_that_of_the_desktop_program(make, tmp_path, tab, changes, target):
    page, desktop = make(tab, *changes)
    if target:
        page.simulator.window(windows.PRESETS, tab, json.dumps([["target", target]]))
        (desktop.win.pam4_preset_table if tab == "pam4" else desktop.win.nrz_preset_table).target_combo.setCurrentText(target)
    desktop.win.show()
    path = tmp_path / "report.html"
    exporter = ReportExporter(desktop.win, str(path))
    begun = json.loads(page.simulator.report(tab))
    job = page.simulator.job(begun["number"])
    page.change(["noise", 0.05])  # Later changes do not matter.
    page.simulator.finish(begun["number"], jobs.run(job, lambda done, total: None))
    end = time.monotonic() + 100
    while exporter.finished is None:
        assert time.monotonic() < end
        QApplication.processEvents()
        time.sleep(0.002)
    assert exporter.finished

    text, arrays = page.simulator.report_plots()
    plots = json.loads(text)
    assert not plots["error"] and [plot["title"].split(" (")[0] for plot in plots["plots"]] == ["Statistical Eye", "Bathtub Curve"]
    assert all(item["x"] in arrays for item in plots["plots"][1]["items"] if item["kind"] == "line")
    own = page.simulator.report_text([memoryview(PNG)] * 4)
    assert begun["name"] == f"pcie_eq_{tab}_report.html" and own.count("data:image/png;base64,iVBO") == 4
    assert _without_pictures(own) == _without_pictures(path.read_text(encoding="utf-8"))


def test_a_failed_report_gives_the_reason(page):
    begun = json.loads(page.simulator.report("nrz"))
    page.simulator.finish(begun["number"], b"", "It stopped.")
    assert json.loads(page.simulator.report_plots()[0]) == {"plots": [], "error": "It stopped."}
