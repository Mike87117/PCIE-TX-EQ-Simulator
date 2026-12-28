"""Results in mV and ps, and the smallest eye that is allowed."""

import json
import time
from dataclasses import replace

import numpy as np
import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq import pcie6_dfe
from pcie_eq.gui import eq_search_window, preset_table, rate_window
from pcie_eq.gui.channel_menu import LOSSY_LINE
from pcie_eq.compare_view import _limit_row
from pcie_eq.gui.settings_file import check_settings, collect_settings
from pcie_eq.gui.statistical_window import FAILED_COLOR, PASSED_COLOR
from pcie_eq.gui.units import DEFAULT_LIMITS, RATES, EyeUnits
from pcie_eq.preset_compare import SmallestOpening, smallest_opening
from pcie_eq.statistical_eye import calculate_statistical_eye

RELATIVE = EyeUnits("16 GT/s", False, 800.0, 15.0, 0.3)
PHYSICAL = replace(RELATIVE, is_physical=True)


@pytest.fixture
def make_window():
    windows = []

    def make():
        windows.append(PCIeTxEqSimulator())
        windows[-1].show()
        return windows[-1]

    yield make
    for window in windows:
        window.close()
        for name in ("nrz_statistical", "pam4_statistical", "nrz_compare", "nrz_preset_table", "nrz_sweep", "nrz_tap_map"):
            _wait(getattr(window, name))


@pytest.fixture
def win(make_window):
    return make_window()


def _wait(window):
    end = time.monotonic() + 60
    while window.is_busy():
        assert time.monotonic() < end, "The calculation did not finish."
        QApplication.processEvents()
        time.sleep(0.002)
    return window


def _use(win, is_physical):
    """Choose the unit as a user does."""
    win.action_units.trigger()
    combo = win.units_window.unit_combo
    combo.setCurrentIndex(int(is_physical))
    combo.activated.emit(int(is_physical))


def _enter(edit, text):
    edit.setFocus()
    edit.selectAll()
    QTest.keyClicks(edit, text)
    QTest.keyClick(edit, Qt.Key_Return)


def _table(table):
    headers = [table.horizontalHeaderItem(column).text() for column in range(table.columnCount())]
    return headers, [[table.item(row, column).text() for column in range(len(headers))] for row in range(table.rowCount())]


# ---------- Conversion ----------

def test_the_usual_swing_agrees_with_the_dfe_limits():
    assert PHYSICAL.level_mv == 1000 * pcie6_dfe._FULL_SCALE_V == 400.0


@pytest.mark.parametrize("rate, ui_ps", [
    ("2.5 GT/s", 400.0), ("5 GT/s", 200.0), ("8 GT/s", 125.0), ("16 GT/s", 62.5), ("32 GT/s", 31.25),
    ("64 GT/s", 31.25), ("128 GT/s", 15.625),
])
def test_length_of_a_ui(rate, ui_ps):
    assert EyeUnits(rate, True, 800.0).ui_ps == ui_ps


def test_the_usual_limits_are_the_published_times():
    """The sources of docs/EYE_LIMITS.md name the width in ps."""
    times = {rate: width * EyeUnits(rate, True, 800.0).ui_ps for rate, (_, width) in DEFAULT_LIMITS.items()}
    assert times == pytest.approx({"16 GT/s": 18.75, "32 GT/s": 9.375, "64 GT/s": 3.125})


def test_texts():
    assert (RELATIVE.voltage(0.269), RELATIVE.time(0.312)) == ("0.2690", "0.312 UI")
    assert (PHYSICAL.voltage(0.269), PHYSICAL.time(0.312)) == ("107.6 mV", "19.50 ps (0.312 UI)")
    assert replace(PHYSICAL, swing_mv=1000.0).voltage(0.269) == "134.5 mV"
    assert EyeUnits("64 GT/s", True, 800.0).time(0.1) == "3.13 ps (0.100 UI)"
    assert PHYSICAL.voltage(-0.00001) == "0.0 mV" and RELATIVE.voltage(-0.00001) == "0.0000"
    assert PHYSICAL.opening_cells(SmallestOpening(0.0, 0.0, 1e-3)) == ("closed", "closed")


# ---------- Limits ----------

@pytest.mark.parametrize("height, width, passes", [
    (0.0375, 0.3, True), (0.0374, 0.3, False), (0.0375, 0.299, False), (0.0, 0.0, False),
])
def test_both_limits_must_be_reached(height, width, passes):
    opening = SmallestOpening(height, width, 1e-13)
    assert RELATIVE.passes(opening) == PHYSICAL.passes(opening) == passes
    assert RELATIVE.is_below_limits(opening, 1e-12) != passes


def test_verdict():
    good, narrow = SmallestOpening(0.2, 0.5, 1e-13), SmallestOpening(0.2, 0.25, 1e-13)
    assert PHYSICAL.verdict(good, 1e-12) == (
        "Limits at 16 GT/s: height 15.0 mV, width 18.75 ps (0.300 UI). "
        "Passed, with 65.0 mV of height and 12.50 ps (0.200 UI) of width to spare."
    )
    assert RELATIVE.verdict(narrow, 1e-12) == (
        "Limits at 16 GT/s: height 0.0375, width 0.300 UI. Not passed, 0.050 UI of width missing."
    )
    assert "the eye is closed" in RELATIVE.verdict(SmallestOpening(0.0, 0.0, 1e-3), 1e-12)


def test_limits_are_checked_only_at_their_own_error_rate():
    closed = SmallestOpening(0.0, 0.0, 1e-3)
    for rate, target, other in (("32 GT/s", 1e-12, 1e-6), ("64 GT/s", 1e-6, 1e-12)):
        units = EyeUnits(rate, False, 800.0, 6.0, 0.1)
        assert units.is_below_limits(closed, target) and not units.is_below_limits(closed, other)
        assert "not checked here" in units.verdict(closed, other)


def test_a_limit_of_zero_is_none():
    nothing, only_height = replace(RELATIVE, limit_mv=0.0, limit_ui=0.0), replace(RELATIVE, limit_ui=0.0)
    opening = SmallestOpening(0.01, 0.01, 1e-13)
    assert nothing.verdict(opening, 1e-12) == "" and not nothing.is_below_limits(opening, 1e-12)
    assert only_height.verdict(opening, 1e-12) == "Limits at 16 GT/s: height 0.0375. Not passed, 0.0275 of height missing."


def test_the_swing_moves_the_limit():
    opening = SmallestOpening(0.03, 0.5, 1e-13)
    assert not RELATIVE.passes(opening) and replace(RELATIVE, swing_mv=1200.0).passes(opening)


# ---------- Window ----------

def test_values_are_used_and_can_be_undone(win):
    win.action_units.trigger()
    window = win.units_window
    _enter(window.swing_edit, "1000")
    height, width = window.limit_edits["8 GT/s"]
    _enter(height, "20")
    _enter(width, "0.25")
    assert win.units.swing_mv == 1000.0 and win.units.limits["8 GT/s"] == (20.0, 0.25)
    assert win.undo_history.has_unsaved_changes()
    # The tab stays, because these settings belong to both.
    win.tabs.setCurrentIndex(1)
    win.action_undo.trigger()
    assert win.units.limits["8 GT/s"] == (20.0, 0.0) and width.text() == "0.000" and win.tabs.currentIndex() == 1
    win.action_undo.trigger()
    win.action_undo.trigger()
    assert win.units.swing_mv == 800.0 and window.swing_edit.text() == "800" and not win.action_undo.isEnabled()
    for _ in range(3):
        win.action_redo.trigger()
    window.default_button.click()
    assert win.units.swing_mv == 800.0 and win.units.limits["8 GT/s"] == (0.0, 0.0)
    win.action_undo.trigger()
    assert win.units.swing_mv == 1000.0 and win.units.limits["8 GT/s"] == (20.0, 0.25)


def test_untouched_boxes_keep_exact_values(win):
    win.units.swing_mv, win.units.limits["16 GT/s"] = 850.4, (15.04, 0.3004)
    win.action_units.trigger()
    _enter(win.units_window.limit_edits["8 GT/s"][0], "1")
    assert win.units.swing_mv == 850.4 and win.units.limits["16 GT/s"] == (15.04, 0.3004)


def test_the_unit_is_kept_for_the_next_start_and_is_no_setting(win, make_window):
    before = collect_settings(win)
    _use(win, True)
    assert collect_settings(win) == before
    assert not win.undo_history.has_unsaved_changes() and not win.action_undo.isEnabled()
    assert make_window().units.is_physical
    _use(win, False)
    assert not make_window().units.is_physical


# ---------- Settings file ----------

def test_settings_file_keeps_the_swing_and_the_limits(win, make_window, tmp_path):
    win.units.swing_mv, win.units.limits["128 GT/s"] = 1050.0, (4.5, 0.08)
    path = str(tmp_path / "units.json")
    win.save_settings(path)
    other = make_window()
    other.load_settings(path)
    assert other.units.swing_mv == 1050.0 and other.units.limits == win.units.limits
    assert not other.undo_history.has_unsaved_changes()


@pytest.mark.parametrize("change", [
    lambda data: data.update(tx_swing_mv=0.0), lambda data: data.pop("tx_swing_mv"),
    lambda data: data["eye_limits"].pop("8 GT/s"), lambda data: data["eye_limits"]["8 GT/s"].update(height_mv=-1.0),
    lambda data: data["eye_limits"]["8 GT/s"].update(width_ui=1.5), lambda data: data["eye_limits"].update({"9 GT/s": {}}),
])
def test_bad_values_in_a_file_are_rejected(win, change):
    data = json.loads(json.dumps(collect_settings(win)))
    check_settings(data)
    change(data)
    with pytest.raises(ValueError):
        check_settings(data)


# ---------- Results ----------

def test_main_window(win):
    QApplication.processEvents()
    win.units.redraw()  # The size of a plot is part of its range, and is known only now.
    height, spread = win.eye_metrics["eye_height"], win.eye_metrics["center_spread"]
    smallest = win.pam4_eye_metrics["minimum_eye"]
    shown = [win.status_items[name][1] for name in ("Simulated Eye", "Center Spread")]
    assert [value.text() for value in shown] == [f"{height:.4f}", f"{spread:.4f}"]
    ranges = [plot.viewRange()[1] for plot in (win.wave_plot, win.eye_plot, win.pam4_eye_plot)]
    _use(win, True)
    assert [value.text() for value in shown] == [f"{height * 400:.1f} mV", f"{spread * 400:.1f} mV"]
    assert win.pam4_status_items[(1, 2)][1].text() == f"{smallest * 400:.1f} mV"
    assert win.pam4_status_items[(1, 1)][1].text().endswith(" mV")
    for plot in (win.wave_plot, win.eye_plot, win.pam4_wave_plot, win.pam4_eye_plot):
        axis = plot.getAxis("left")
        assert (axis.scale, axis.labelText) == (400.0, "Voltage (mV)")
    # Only the numbers of the axis change.
    assert (win.eye_metrics["eye_height"], win.pam4_eye_metrics["minimum_eye"]) == (height, smallest)
    assert [plot.viewRange()[1] for plot in (win.wave_plot, win.eye_plot, win.pam4_eye_plot)] == ranges
    _use(win, False)
    assert win.eye_plot.getAxis("left").scale == 1.0 and win.eye_plot.getAxis("left").labelText == "Voltage"


def test_axis_numbers_of_small_signals(win):
    """pyqtgraph would show 0.1 as 100, and leave the label as it is."""
    for tab, view, alpha in ((0, win.rx_view_combo, win.slider_alpha), (1, win.pam4_rx_view_combo, win.pam4_slider_alpha)):
        win.tabs.setCurrentIndex(tab)
        alpha["slider"].setValue(20)
        view.setCurrentText("DFE (Sample Margin)")
    for is_physical in (True, False):
        _use(win, is_physical)
        for plot in (win.wave_plot, win.eye_plot, win.pam4_wave_plot, win.pam4_eye_plot):
            axis, scale = plot.getAxis("left"), 400.0 if is_physical else 1.0
            assert float(axis.tickStrings([0.25], axis.autoSIPrefixScale * axis.scale, 0.05)[0]) == 0.25 * scale


def test_statistical_eye_draws_the_limits_where_the_opening_is_measured(win):
    win.action_statistical_eye.trigger()
    window = _wait(win.nrz_statistical)
    opening, bars = window.eye.opening(0, 1e-12), window.eye_plot.limit_bars[0]
    assert opening.voltages[1] - opening.voltages[0] == opening.height
    assert opening.offsets_ui[1] - opening.offsets_ui[0] == opening.width_ui
    times, voltages = bars.getData()
    assert (times[1], times[3] - times[2]) == (0.0, pytest.approx(0.3))
    assert (voltages[1] - voltages[0], voltages[2]) == (pytest.approx(0.0375), opening.threshold)
    assert opening.voltages[0] < voltages[0] < voltages[1] < opening.voltages[1]
    assert opening.offsets_ui[0] < times[2] < times[3] < opening.offsets_ui[1]
    assert bars.opts["pen"].color().getRgb()[:3] == PASSED_COLOR
    assert "Passed, with" in window.summary.text()

    eye = window.eye
    _use(win, True)
    _enter(win.units_window.limit_edits["16 GT/s"][0], "900")
    _wait(window)
    np.testing.assert_array_equal(window.eye.errors, eye.errors)
    assert bars.opts["pen"].color().getRgb()[:3] == FAILED_COLOR
    assert f"height {opening.height * 400:.1f} mV   width {opening.width_ui * 62.5:.2f} ps" in window.summary.text()
    assert "Not passed, " in window.summary.text()
    for plot, side, label in (
        (window.eye_plot, "left", "Voltage (mV)"), (window.eye_plot, "bottom", "Time from Sampling Point (ps)"),
        (window.bathtub_plot, "bottom", "Time from Sampling Point (ps)"),
    ):
        assert plot.getAxis(side).labelText == label and plot.getAxis(side).scale == (400.0 if side == "left" else 62.5)
    window.target_combo.setCurrentText("1e-6")
    assert not bars.isVisible() and "not checked here" in window.summary.text()


def test_pam4_has_limits_for_each_eye(win):
    win.tabs.setCurrentIndex(1)
    win.action_statistical_eye.trigger()
    window = _wait(win.pam4_statistical)
    assert [bars.isVisible() for bars in window.eye_plot.limit_bars] == [True] * 3
    assert "Limits at 64 GT/s: height 0.0150, width 0.100 UI." in window.summary.text()
    # No limit is known for this rate.
    win.pam4_channel_menu.rate_combo.setCurrentText("128 GT/s")
    _wait(window)
    assert not any(bars.isVisible() for bars in window.eye_plot.limit_bars) and "Limits" not in window.summary.text()


def test_compare_presets(win):
    win.nrz_preset_table.show_table()
    window = _wait(win.nrz_preset_table)
    headers, rows = _table(window.table)
    assert headers[2:5] == ["Height", "Width (UI)", "Simulated Eye"]
    _use(win, True)
    _wait(window)
    headers, physical = _table(window.table)
    assert headers[2:5] == ["Height (mV)", "Width (ps)", "Simulated Eye (mV)"]
    is_open = [row for row, texts in enumerate(rows) if texts[2] != "closed"]
    assert is_open and [row for row, texts in enumerate(physical) if texts[2] != "closed"] == is_open
    for row in is_open:
        for column, scale in ((2, 400.0), (3, 62.5), (4, 400.0)):
            assert float(physical[row][column]) == pytest.approx(float(rows[row][column]) * scale, abs=0.08)
    # A height above the limit of one row and below that of another one.
    heights = [float(physical[row][2]) for row in is_open]
    limit = (min(heights) + max(heights)) / 2
    _enter(win.units_window.limit_edits["16 GT/s"][0], f"{limit:.1f}")
    _wait(window)
    for row, height in zip(is_open, heights):
        item = window.table.item(row, 2)
        assert (item.foreground().color() == preset_table.BELOW_LIMITS_COLOR) == (height < limit)
        assert ("Not passed" if height < limit else "Passed") in item.toolTip()


def test_find_best_equalization_follows_the_data_rate(win, monkeypatch):
    """With the simplified CTLE, the rate changes no result. Its unit and limits must change nevertheless."""
    search = eq_search_window.search_equalization
    monkeypatch.setattr(eq_search_window, "search_equalization", lambda config, target, report: search(
        replace(config, ctle_gain=0.0), target, report)[:2])
    _use(win, True)
    win.nrz_eq_search.show_window()
    window = _wait(win.nrz_eq_search)
    width = float(window.table.item(0, 4).text())
    for is_visible, rate, ratio in ((True, "8 GT/s", 2.0), (False, "32 GT/s", 0.5)):
        window.setVisible(is_visible)
        win.channel_menu.rate_combo.setCurrentText(rate)
        window.show_window()
        assert not window.is_busy()
        assert float(window.table.item(0, 4).text()) == pytest.approx(ratio * width, abs=0.02)


def test_sweep_and_tap_map(win, monkeypatch):
    from pcie_eq import sweep, tap_map
    monkeypatch.setattr(sweep, "_STEPS", 3)
    monkeypatch.setattr(tap_map, "map_taps", lambda is_nrz: [(0.0, 0.0), (0.0, -0.02), (-0.02, 0.0)])
    _use(win, True)
    win.action_parameter_sweep.trigger()
    window = _wait(win.nrz_sweep)
    assert [line.value() for line in window.limit_lines] == pytest.approx([0.0375, 0.3])
    assert all(line.isVisible() for line in window.limit_lines)
    assert [plot.getAxis("left").labelText for plot in window.plots] == ["Height (mV)", "Width (ps)"]
    assert [plot.getAxis("left").scale for plot in window.plots] == [400.0, 62.5]
    assert window._point_tip(0.01, 0.5, None).endswith(": 200.0 mV")
    assert window._point_tip(0.01, 0.5, None, is_width=True).endswith(": 31.25 ps (0.500 UI)")
    win.action_tap_map.trigger()
    window = _wait(win.nrz_tap_map)
    assert " mV at C-1" in window.summary.text() and "cells reach the limit of 15.0 mV at 16 GT/s" in window.summary.text()
    largest = max(cell.openings[1e-12].height for cell in window.result if cell.preset is None)
    assert window.color_bar.getAxis("left").labelText == "Height (mV)" and window.color_bar.getAxis("right").labelText == ""
    assert window.color_bar.levels()[1] == pytest.approx(largest * 400.0)


def test_compare_with_reference_keeps_the_rate_and_the_swing_of_the_reference(win):
    win.action_compare_settings.trigger()
    window = _wait(win.nrz_compare)
    height = smallest_opening(calculate_statistical_eye(win.nrz_config(), "Channel"), 1e-12).height
    _use(win, True)
    _enter(win.units_window.swing_edit, "1200")
    _enter(win.units_window.limit_edits["16 GT/s"][0], f"{height * 500:.1f}")
    _wait(window)
    rows = {window.table.item(row, 0).text(): row for row in range(window.table.rowCount())}

    def texts(name):
        return [window.table.item(rows[name], column).text() for column in (1, 2, 3)]

    assert texts("Statistical Eye Height (mV)") == [f"{height * 400:.1f}", f"{height * 600:.1f}", f"+{height * 200:.1f}"]
    assert texts("Eye Limits") == ["Not passed", "Passed", "now passed"]
    assert texts("TX Swing")[:2] == ["800 mV peak to peak", "1200 mV peak to peak"]
    # In mV, the eye of the reference is smaller than the same relative eye now.
    np.testing.assert_allclose(
        window.reference_contours[0].getData()[1] * 600, window.reference_plot.contours[0].getData()[1] * 400
    )
    limits = dict(win.units.limits)
    window.return_button.click()
    assert win.units.swing_mv == 800.0 and win.units.limits == limits
    win.action_undo.trigger()
    assert win.units.swing_mv == 1200.0


def test_verdicts_of_two_data_rates():
    old, new = RELATIVE, EyeUnits("8 GT/s", False, 800.0)
    good = SmallestOpening(0.5, 0.5, 1e-13)
    assert _limit_row(good, good, 1e-12, old, new) == ("Eye Limits", "Passed", "Not checked", "", 0)


def test_compare_data_rates_marks_eyes_below_the_limits(win, monkeypatch):
    search = rate_window.search_equalization
    monkeypatch.setattr(rate_window, "search_equalization", lambda config, target, report: _nearly_closed(search, config, target))
    win.channel_menu.combo.setCurrentText(LOSSY_LINE)
    win.action_compare_rates.trigger()
    window = _wait(win.nrz_rates)
    assert [window.table.item(row, 8).text() for row in range(4)] == [
        "Open at 1e-12", "Below limits at 1e-12", "Below limits at 1e-12", "Passes at 1e-6",
    ]
    colors = [window.table.item(row, 8).background().color() for row in range(4)]
    green, yellow = rate_window.BEST_COLOR, rate_window.BELOW_LIMITS_COLOR
    assert colors == [green, yellow, yellow, green]
    assert window.summary.text().endswith("It is below the limits at 16 GT/s, 32 GT/s.")
    _use(win, True)
    assert [window.table.item(row, 7).text() for row in range(4)] == ["31.25", "15.63", "7.81", "7.81"]


def _nearly_closed(search, config, target):
    """One real result, with an opening between the limits of 64 GT/s and those of the other rates."""
    from pcie_eq.eq_search import FoundSetting
    from pcie_eq.preset_compare import compare_nrz_presets, compare_pam4_presets
    is_nrz = target == 1e-12
    result = (compare_nrz_presets if is_nrz else compare_pam4_presets)(config, "DFE")[0]
    return [FoundSetting(result, SmallestOpening(0.02, 0.25, 1e-13))]


def test_report_and_its_limits(win, tmp_path, monkeypatch):
    from pcie_eq.gui.report_export import ReportExporter
    monkeypatch.setattr(ReportExporter, "_offer_to_open", lambda self, name: None)
    _use(win, True)
    win.slider_noise["slider"].setValue(10)
    path = tmp_path / "report.html"
    exporter = ReportExporter(win, str(path))
    end = time.monotonic() + 60
    while exporter.finished is None:
        assert time.monotonic() < end
        QApplication.processEvents()
        time.sleep(0.002)
    text = path.read_text(encoding="utf-8")
    height = smallest_opening(calculate_statistical_eye(win.nrz_config(), "Channel"), 1e-12)
    for part in ("800 mV peak to peak", "0.010 = 4.0 mV", "Height (mV)", "Width (ps)", "Eye Height (mV)",
                 "Limits at 16 GT/s: height 15.0 mV", "for an error rate of 1e-12"):
        assert part in text, part
    assert f"{height.height * 400:.1f}" in text


def test_every_rate_has_a_row(win):
    assert list(win.units_window.limit_edits) == list(RATES) == list(win.units.limits)
