"""Comparison of the current settings with a reference."""

import time

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.gui import compare_window
from pcie_eq.gui.channel_menu import CUSTOM
from pcie_eq.gui.compare_window import Measured, result_rows
from pcie_eq.gui.settings_file import collect_settings
from pcie_eq.gui.units import EyeUnits
from pcie_eq.preset_compare import SmallestOpening, smallest_opening
from pcie_eq.statistical_eye import calculate_statistical_eye


@pytest.fixture
def win():
    window = PCIeTxEqSimulator()
    window.show()
    yield window
    window.close()
    for item in (window.nrz_compare, window.pam4_compare):
        _wait(item)


def _wait(window):
    end = time.monotonic() + 60
    while window.is_busy():
        assert time.monotonic() < end, "The calculation did not finish."
        QApplication.processEvents()
        time.sleep(0.002)
    return window


def _open(win, tab=0):
    win.tabs.setCurrentIndex(tab)
    win.action_compare_settings.trigger()
    return _wait(win.pam4_compare if tab else win.nrz_compare)


def _table(window):
    """Return the rows of the results, and the rows of the changed settings."""
    table = window.table
    rows = [
        [item.text() if (item := table.item(row, column)) else "" for column in range(4)]
        for row in range(table.rowCount())
    ]
    title = next(index for index, row in enumerate(rows) if row[0] == "Changed Settings")
    return rows[:title], rows[title + 1:]


# ---------- Rows ----------

def _rows(monkeypatch, before, after, errors=(0, 0)):
    """before and after are (height, width, error rate)."""
    openings = iter([SmallestOpening(*before), SmallestOpening(*after)])
    monkeypatch.setattr(compare_window, "smallest_opening", lambda eye, target: next(openings))
    first, second = (Measured(None, simulated, count, 492) for simulated, count in zip((0.5, 0.4), errors))
    units = EyeUnits("8 GT/s", False, 800.0)
    return result_rows(first, second, 1e-6, False, units, units)


def test_difference_and_verdict(monkeypatch):
    rows = _rows(monkeypatch, (0.5, 0.4, 1e-8), (0.6, 0.3, 1e-10), errors=(3, 1))
    assert [row[3:] for row in rows] == [
        ("+0.1000", 1), ("-0.100", -1), ("100 times lower", 1), ("-0.1000", -1), ("-2", 1),
    ]
    assert rows[4][1:3] == ("3 of 492", "1 of 492")


@pytest.mark.parametrize("before, after, expected", [
    ((0.5, 0.4, 1e-9), (0.0, 0.0, 1e-3), ("now closed", -1)),
    ((0.0, 0.0, 1e-3), (0.5, 0.4, 1e-9), ("now open", 1)),
    ((0.0, 0.0, 1e-3), (0.0, 0.0, 1e-3), ("", 0)),
    ((0.50001, 0.4, 1e-9), (0.50003, 0.4, 1e-9), ("", 0)),
])
def test_closed_and_equal_eyes(monkeypatch, before, after, expected):
    assert _rows(monkeypatch, before, after)[0][3:] == expected


@pytest.mark.parametrize("before, after, expected", [
    (1e-3, 2.5e-3, ("2.5 times higher", -1)),
    (3e-2, 1e-9, ("3e+07 times lower", 1)),
    (1e-12, 1e-20, ("over 100 times lower", 1)),
    (1e-20, 1e-12, ("over 100 times higher", -1)),
    (1e-15, 1e-20, ("", 0)),
])
def test_error_rates_are_compared_as_a_factor(monkeypatch, before, after, expected):
    assert _rows(monkeypatch, (0, 0, before), (0, 0, after))[2][3:] == expected


# ---------- Window ----------

@pytest.mark.parametrize("tab", [0, 1])
def test_first_opening_keeps_the_reference(win, tab):
    window = _open(win, tab)
    other = win.nrz_compare if tab else win.pam4_compare
    assert window.isVisible() and not other.isVisible()
    results, settings = _table(window)
    assert settings == [] and [row[3] for row in results] == [""] * 6
    assert results[-1] == ["Eye Limits", "Passed", "Passed", ""]
    assert all(row[1] == row[2] for row in results)
    assert not window.keep_button.isEnabled() and not window.return_button.isEnabled()


def test_nrz_results_agree_with_the_program(win):
    window = _open(win)
    old_eye, old_height = calculate_statistical_eye(win.nrz_config(), "Channel"), win.eye_metrics["eye_height"]
    win.slider_noise["slider"].setValue(20)
    win.slider_ctle["slider"].setValue(200)
    _wait(window)
    results, settings = _table(window)
    openings = [smallest_opening(eye, 1e-12) for eye in (old_eye, calculate_statistical_eye(win.nrz_config(), "CTLE"))]
    assert results[0][1:3] == [f"{opening.height:.4f}" for opening in openings]
    assert results[1][1:3] == [f"{opening.width_ui:.3f}" for opening in openings]
    assert results[3][1:3] == [f"{old_height:.4f}", f"{win.eye_metrics['eye_height']:.4f}"]
    assert settings == [
        ["Measured After", "Channel", "CTLE", ""],
        ["RX Noise (RMS)", "0.000", "0.020 = 8.0 mV", ""],
        ["CTLE", "Simplified, boost 0.000", "Simplified, boost 0.200", ""],
    ]


def test_pam4_results_agree_with_the_program(win):
    window = _open(win, 1)
    old = win.pam4_eye_metrics["minimum_eye"], win.pam4_symbol_errors
    win.gen6_preset_combo.setCurrentText("Q4")
    win.pam4_slider_noise["slider"].setValue(win.pam4_slider_noise["slider"].maximum())
    win.pam4_slider_alpha["slider"].setValue(40)
    _wait(window)
    results, settings = _table(window)
    assert results[3][1:3] == [f"{old[0]:.4f}", f"{win.pam4_eye_metrics['minimum_eye']:.4f}"]
    assert results[4][1:3] == [f"{old[1]} of 492", f"{win.pam4_symbol_errors} of 492"]
    assert win.pam4_symbol_errors > 0
    assert ["TX Preset", "Q0", "Q4", ""] in settings


def test_plots_show_both_eyes_on_the_same_scale(win):
    window = _open(win)
    old = window.reference[1].eye
    win.slider_noise["slider"].setValue(40)
    _wait(window)
    for plot, eye in ((window.reference_plot, old), (window.current_plot, window.result.eye)):
        np.testing.assert_array_equal(plot.contours[0].getData(), eye.contour(0, 1e-12))
    np.testing.assert_array_equal(window.reference_contours[0].getData(), old.contour(0, 1e-12))
    assert window.reference_plot.viewRange()[1] == pytest.approx(window.current_plot.viewRange()[1])
    window.target_combo.setCurrentText("1e-4")
    np.testing.assert_array_equal(window.reference_contours[0].getData(), old.contour(0, 1e-4))


def test_scale_fits_the_larger_eye(win):
    win.slider_ctle["slider"].setValue(800)
    window = _open(win)
    win.slider_ctle["slider"].setValue(0)
    _wait(window)
    large, small = (
        np.abs(eye.voltage[eye.density.max(axis=0) > 1e-13]).max()
        for eye in (window.reference[1].eye, window.result.eye)
    )
    assert large > 1.2 * small
    assert window.reference_plot.viewRange()[1][1] >= large


def test_changes_during_the_first_calculation_do_not_move_the_reference(win):
    win.action_compare_settings.trigger()
    window = win.nrz_compare
    win.slider_alpha["slider"].setValue(50)
    window.update_now()
    _wait(window)
    assert ["Channel", "Low-pass, alpha 0.080", "Low-pass, alpha 0.050", ""] in _table(window)[1]


def test_reference_stays_until_another_is_kept(win):
    window = _open(win)
    win.slider_alpha["slider"].setValue(50)
    _wait(window)
    window.close()
    assert ["Channel", "Low-pass, alpha 0.080", "Low-pass, alpha 0.050", ""] in _table(_open(win))[1]
    window.keep_button.click()
    assert _table(window)[1] == [] and not window.keep_button.isEnabled()
    win.slider_alpha["slider"].setValue(60)
    _wait(window)
    assert ["Channel", "Low-pass, alpha 0.050", "Low-pass, alpha 0.060", ""] in _table(window)[1]


def test_buttons_wait_for_the_results_of_the_current_settings(win):
    window = _open(win)
    buttons = window.keep_button, window.return_button
    win.slider_alpha["slider"].setValue(50)
    _wait(window)
    assert all(button.isEnabled() for button in buttons)
    win.slider_alpha["slider"].setValue(60)
    assert not any(button.isEnabled() for button in buttons)
    window.update_now()
    assert not any(button.isEnabled() for button in buttons)
    _wait(window)
    assert all(button.isEnabled() for button in buttons)


def test_equal_descriptions_of_different_things_are_listed(win, tmp_path):
    for name, values in (("a", "0.5\n0.3\n"), ("b", "0.3\n0.5\n")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "channel.csv").write_text(values, encoding="utf-8")
    win.channel_menu.load_csv(str(tmp_path / "a" / "channel.csv"))
    win.channel_menu.combo.setCurrentText(CUSTOM)
    window = _open(win)
    win.btn_new_wave.click()
    win.channel_menu.load_csv(str(tmp_path / "b" / "channel.csv"))
    _wait(window)
    assert [(row[0], row[2]) for row in _table(window)[1]] == [
        ("Test Pattern", "Another random sequence"), ("Channel", "Another channel with the same description"),
    ]


# ---------- Return to the reference ----------

def _settings(win):
    settings = collect_settings(win)
    settings.pop("active_tab", None)
    return settings


@pytest.mark.parametrize("tab", [0, 1])
def test_return_changes_only_its_tab_and_is_one_undo_step(win, tab):
    names = ("nrz", "pam4")
    window = _open(win, tab)
    before = _settings(win)
    win.slider_ctle["slider"].setValue(200)
    win.preset_combo.setCurrentIndex(8)
    win.btn_new_wave.click()
    win.btn_auto_dfe.click()
    win.gen6_preset_combo.setCurrentText("Q6")
    win.pam4_slider_ctle["slider"].setValue(200)
    win.btn_pam4_auto_dfe.click()
    _wait(window)
    changed = _settings(win)
    hints = [hint.tuned for hint in win.auto_hints]
    window.return_button.click()
    _wait(window)
    now = _settings(win)
    assert now[names[tab]] == before[names[tab]] and now[names[1 - tab]] == changed[names[1 - tab]]
    kept = [hint.tuned for hint in win.auto_hints]
    assert (kept[2:] if tab == 0 else kept[:2]) == (hints[2:] if tab == 0 else hints[:2])
    assert kept != hints
    assert _table(window)[1] == [] and not window.return_button.isEnabled()
    win.action_undo.trigger()
    assert _settings(win) == changed
    win.action_redo.trigger()
    assert _settings(win) == now


def test_quick_return_is_a_step_of_its_own(win):
    """Quick changes of one setting are otherwise combined."""
    window = _open(win)
    win.slider_alpha["slider"].setValue(50)
    window.return_to_reference()
    assert win.slider_alpha["slider"].value() == 80
    win.action_undo.trigger()
    assert win.slider_alpha["slider"].value() == 50


def test_failed_calculation_is_shown(win, monkeypatch):
    window = _open(win)

    def fail(*args):
        raise ValueError("no eye")

    with monkeypatch.context() as patch:
        patch.setattr(compare_window, "calculate_statistical_eye", fail)
        win.slider_alpha["slider"].setValue(50)
        _wait(window)
        assert window.status.text() == "ValueError: no eye"
        assert window.table.rowCount() == 0 and not window.keep_button.isEnabled()
    win.slider_alpha["slider"].setValue(60)
    _wait(window)
    assert window.status.text() == "" and window.return_button.isEnabled()


def test_closed_window_calculates_nothing(win):
    win.slider_alpha["slider"].setValue(50)
    assert not win.nrz_compare.is_busy() and win.nrz_compare.layout() is None
    window = _open(win)
    window.close()
    win.slider_alpha["slider"].setValue(60)
    assert not window.is_busy()


def test_closing_the_program_closes_the_window(win):
    window = _open(win)
    win.close()
    assert not window.isVisible()
