"""The statistical eye window follows its tab and never blocks or outlives the main window."""

import sys
import time

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.gui import statistical_window
from pcie_eq.statistical_eye import calculate_statistical_eye


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


@pytest.fixture
def win(qapp):
    window = PCIeTxEqSimulator()
    window.show()
    yield window
    window.close()
    for item in (window.nrz_statistical, window.pam4_statistical):
        _wait(item)


def _wait(window):
    end = time.monotonic() + 60
    while window.is_busy():
        assert time.monotonic() < end, "The calculation did not finish."
        QApplication.processEvents()
        time.sleep(0.002)


def _open(win, tab=0):
    win.tabs.setCurrentIndex(tab)
    win.action_statistical_eye.trigger()
    window = win.pam4_statistical if tab else win.nrz_statistical
    _wait(window)
    return window


@pytest.mark.parametrize("tab", [0, 1])
def test_action_opens_the_eye_of_the_shown_tab(win, tab):
    window = _open(win, tab)
    other = win.nrz_statistical if tab else win.pam4_statistical
    assert window.isVisible() and not other.isVisible()
    config, stage = (win.pam4_config(), win.pam4_rx_stage()) if tab else (win.nrz_config(), win.nrz_rx_stage())
    np.testing.assert_array_equal(window.eye.errors, calculate_statistical_eye(config, stage).errors)
    assert window.target_combo.currentText() == ("1e-6" if tab else "1e-12")
    assert f"Measured after: {stage}" in window.summary.text()
    assert window.status.text() == ""


def test_open_window_follows_the_settings(win):
    window = _open(win)
    before = window.summary.text()
    win.slider_noise["slider"].setValue(win.slider_noise["slider"].maximum())
    assert window.is_busy() and window.status.text() == "Calculating..."
    _wait(window)
    assert window.summary.text() != before
    np.testing.assert_array_equal(
        window.eye.errors, calculate_statistical_eye(win.nrz_config(), win.nrz_rx_stage()).errors
    )


@pytest.mark.parametrize("tab, slider", [(0, "slider_noise"), (1, "pam4_slider_noise")])
def test_dragging_a_slider_updates_the_eye(win, tab, slider):
    window, slider = _open(win, tab), getattr(win, slider)["slider"]
    slider.setSliderDown(True)
    slider.setValue(7)
    assert window.is_busy()
    slider.setSliderDown(False)


def test_changes_during_a_calculation_are_not_lost(win):
    window = _open(win)
    window.update_now()
    win.slider_jitter["slider"].setValue(win.slider_jitter["slider"].maximum())
    window.update_now()
    _wait(window)
    np.testing.assert_array_equal(
        window.eye.errors, calculate_statistical_eye(win.nrz_config(), win.nrz_rx_stage()).errors
    )


def test_target_changes_the_result_without_a_new_calculation(win):
    win.slider_noise["slider"].setValue(win.slider_noise["slider"].maximum() // 3)
    window = _open(win)
    eye, heights = window.eye, []
    for name, target in statistical_window.TARGETS.items():
        window.target_combo.setCurrentText(name)
        assert window.eye is eye and not window.is_busy()
        found = eye.opening(0, target)
        heights.append(found.height)
        assert (f"height {found.height:.4f}" if found.height else "closed") in window.summary.text()
        assert window.target_line.value() == pytest.approx(np.log10(target))
    assert heights == sorted(heights, reverse=True) and heights[0] > heights[-1]


def test_closed_window_does_not_calculate(win, monkeypatch):
    monkeypatch.setattr(statistical_window, "calculate_statistical_eye", lambda *_: pytest.fail("Calculated"))
    win.slider_noise["slider"].setValue(3)
    assert not win.nrz_statistical.is_busy() and win.nrz_statistical.eye is None
    # The plots are created on the first use. Otherwise they would slow down every start of the program.
    assert win.nrz_statistical.layout() is None and win.pam4_statistical.layout() is None


def test_windows_close_with_the_main_window(win):
    window = _open(win)
    window.update_now()  # Also while a calculation is running.
    win.close()
    assert not window.isVisible()


def test_failed_calculation_is_shown(win, monkeypatch):
    def fail(*_):
        raise MemoryError("too large")

    monkeypatch.setattr(statistical_window, "calculate_statistical_eye", fail)
    window = _open(win)
    assert window.status.text() == "MemoryError: too large"
    assert window.summary.text() == "" and not window.eye_plot.image.isVisible()


def test_eye_next_to_the_sampling_point_is_mentioned(win):
    win.slider_phase["slider"].setValue(0)
    window = _open(win)
    time_ui = window.eye.nearest_open_time(0, 1e-12)
    assert time_ui > 0.0
    assert f"closed here, but open at {time_ui:+.2f} UI" in window.summary.text()
