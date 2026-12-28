"""The window must not let a user misread its results."""

import numpy as np
import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLabel, QLineEdit

from main import PCIeTxEqSimulator
from pcie_eq.gui.channel_menu import LOSSLESS
from pcie_eq.gui.status_panel import ALERT_COLOR
from pcie_eq.result_texts import no_negative_zero


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def win(qapp):
    window = PCIeTxEqSimulator()
    window.show()
    window.activateWindow()
    qapp.processEvents()
    yield window
    window.close()


def _type(row, text):
    edit = row["edit"]
    edit.setFocus()
    edit.selectAll()
    QTest.keyClicks(edit, text)
    QTest.keyClick(edit, Qt.Key_Return)


def _is_red(label):
    return ALERT_COLOR in label.styleSheet()


# ---------- A phase that hides an open eye ----------

def _heights(win):
    """The shown eye height at the current phase, and at the phase that Auto chooses."""
    phase = win.sampling_phase_current
    now = win.eye_metrics["eye_height"]
    win.on_auto_phase()
    best = win.eye_metrics["eye_height"]
    win.phase_hint.forget()
    win.slider_phase["slider"].setValue(phase)
    return now, best


@pytest.mark.parametrize("alpha", [200, 100, 80, 60, 50, 40, 30, 20, 10, 5])
def test_a_phase_is_marked_only_if_auto_shows_a_much_larger_eye(win, alpha):
    win.slider_alpha["slider"].setValue(alpha)
    now, best = _heights(win)
    win.phase_hint.check()
    assert win.phase_hint.is_marked() == (best > 0 and now < best / 2)
    if win.phase_hint.is_marked():
        tip = win.btn_auto_phase.toolTip()
        assert f"{now:.2f}" in tip and f"{best:.2f}" in tip


def test_the_closed_looking_eye_is_marked_and_auto_opens_it(win):
    win.slider_alpha["slider"].setValue(30)
    assert win.eye_metrics["eye_height"] < 0
    win.phase_hint.check()
    assert win.phase_hint.is_marked()
    win.btn_auto_phase.click()
    assert win.eye_metrics["eye_height"] > 0.5
    win.phase_hint.check()
    assert not win.phase_hint.is_marked()


def test_the_phase_is_never_changed_without_a_click(win):
    win.slider_alpha["slider"].setValue(20)
    win.phase_hint.check()
    assert win.sampling_phase_current == 16


def test_the_window_starts_without_a_mark(win):
    for hint in win.auto_hints:
        if hint._timer.isActive():
            hint.check()
        assert not hint.is_marked()


def test_a_bad_phase_chosen_by_hand_is_marked_by_itself(win):
    win.btn_auto_phase.click()
    win.slider_phase["slider"].setValue(3)
    for _ in range(40):
        QTest.qWait(50)
        if win.phase_hint.is_marked():
            break
    assert win.phase_hint.is_marked()


# ---------- Closed eyes ----------

@pytest.mark.parametrize("view", ["Channel (Before RX EQ)", "CTLE", "DFE (Sample Margin)"])
def test_nrz_shows_whether_the_eye_is_closed(win, view):
    win.rx_view_combo.setCurrentText(view)
    seen = set()
    for alpha in (80, 10, 80):
        win.slider_alpha["slider"].setValue(alpha)
        closed = win.eye_metrics["eye_height"] <= 0
        seen.add(closed)
        assert ("closed" in win.eye_plot.plotItem.titleLabel.text) == closed
        assert _is_red(win.status_items["Simulated Eye"][1]) == closed
        assert _is_red(win.status_items["Eye Height at 1e-12"][1]) == closed
    assert seen == {True, False}


@pytest.mark.parametrize("view", ["Channel (Before RX EQ)", "CTLE", "DFE (Sample Margin)"])
def test_pam4_names_the_closed_eyes(win, view):
    win.tabs.setCurrentIndex(1)
    win.pam4_rx_view_combo.setCurrentText(view)
    seen = set()
    for alpha in (150, 5, 150):
        win.pam4_slider_alpha["slider"].setValue(alpha)
        metrics = win.pam4_eye_metrics
        title = win.pam4_eye_plot.plotItem.titleLabel.text
        closed = [name for name in ("upper", "middle", "lower") if metrics[f"{name}_eye"] <= 0]
        seen.add(len(closed))
        assert ("closed" in title) == bool(closed) == _is_red(win.pam4_status_items[(1, 2)][1])
        assert "all eyes closed" in title if len(closed) == 3 else all(name in title for name in closed)
    assert {0, 3} <= seen


def test_the_mark_of_a_closed_eye_survives_a_smaller_text(win, qapp):
    win.pam4_slider_alpha["slider"].setValue(5)
    win.pam4_status_panel._use_size(11)
    assert _is_red(win.pam4_status_items[(1, 2)][1])
    assert not _is_red(win.pam4_status_items[(0, 0)][1])


def test_the_title_follows_a_drag(win):
    slider = win.slider_alpha["slider"]
    slider.setSliderDown(True)
    QTest.qWait(120)  # The eye is drawn at most every few milliseconds during a drag.
    slider.setValue(10)
    assert ("closed" in win.eye_plot.plotItem.titleLabel.text) == (win.eye_metrics["eye_height"] <= 0)
    slider.setSliderDown(False)
    win.on_slider_released()
    assert "closed" in win.eye_plot.plotItem.titleLabel.text


# ---------- Numbers that differ from the typed ones ----------

def test_a_reduced_tap_is_explained(win):
    for first, used, second, reduced in (("slider_cm1", "-0.24", "slider_cp1", "-0.3"), ("slider_cp1", "-0.3", "slider_cm1", "-0.24")):
        win.on_reset_all()
        rows = getattr(win, first), getattr(win, second)
        for row in rows:
            row["edit"]._explanation = ""
        _type(rows[0], used)
        assert rows[0]["edit"]._explanation == ""
        _type(rows[1], reduced)
        text = rows[1]["edit"]._explanation
        assert "0.49" in text
        assert rows[0]["edit"].text() in text and rows[1]["edit"].text() in text
        assert rows[1]["edit"].text() != f"{float(reduced):.4f}"


def test_a_tap_that_is_used_as_typed_is_not_explained(win):
    win.on_reset_all()
    for text in ("-0.2", "0.1", "-0.12345"):
        win.slider_cp1["edit"]._explanation = ""
        _type(win.slider_cp1, text)
        assert "0.49" not in win.slider_cp1["edit"]._explanation


# ---------- Plots ----------

def test_chart_axes_use_the_same_numbers_as_the_summary(win, qapp):
    win.channel_menu.chart_button.click()
    qapp.processEvents()
    chart = win.channel_menu._chart
    for plot in (chart.impulse_plot, chart.gain_plot, chart.cursor_plot):
        assert plot.getAxis("left").autoSIPrefixScale == 1.0
        assert "0.001" not in plot.getAxis("left").labelString()


@pytest.mark.parametrize("prefix", ["", "pam4_"])
def test_every_waveform_has_its_own_color(win, prefix):
    pens = [getattr(win, f"{prefix}{name}_curve").opts["pen"] for name in ("tx", "ch", "rx")]
    colors = [np.array(pen.color().getRgb()[:3], dtype=int) for pen in pens]
    for i in range(3):
        for k in range(i):
            assert np.abs(colors[i] - colors[k]).sum() > 150


# ---------- Negative zero ----------

@pytest.mark.parametrize("text, expected", [
    ("-0.0000", "0.0000"), ("-0", "0"), ("-0.0001", "-0.0001"), ("-0.05", "-0.05"), ("-10.0", "-10.0"),
    ("0.000 / -0.000 / 1.000 / -0.100", "0.000 / 0.000 / 1.000 / -0.100"), ("-0.00 / -3.50 dB", "0.00 / -3.50 dB"),
    ("0.080, -0.300 @ 3.00 UI", "0.080, -0.300 @ 3.00 UI"), ("", ""),
])
def test_no_negative_zero(text, expected):
    assert no_negative_zero(text) == expected


def test_no_negative_zero_is_shown_after_a_reset(win):
    win.action_reset_all.trigger()
    win.btn_pam4_reset_eq.click()
    win.gen6_preset_combo.setCurrentText("Q1")
    win.channel_menu.combo.setCurrentText(LOSSLESS)
    texts = [w.text() for w in win.findChildren(QLabel) + win.findChildren(QLineEdit)]
    assert len(texts) > 60
    assert [text for text in texts if no_negative_zero(text) != text] == []
