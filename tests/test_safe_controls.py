"""The mouse wheel, the plot zoom, and outdated Auto results."""

import numpy as np
import pytest
from PyQt5.QtCore import QPoint, QPointF, Qt
from PyQt5.QtGui import QWheelEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QComboBox, QSlider

from main import PCIeTxEqSimulator
from pcie_eq.gui.settings_file import collect_settings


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


# ---------- Mouse wheel ----------

def _wheel(widget, delta=-120):
    """Turn the wheel over a widget, and return whether the widget used it."""
    point = QPointF(widget.rect().center())
    event = QWheelEvent(
        point, QPointF(widget.mapToGlobal(point.toPoint())), QPoint(), QPoint(0, delta),
        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False,
    )
    QApplication.sendEvent(widget, event)
    return event.isAccepted()


def test_wheel_changes_no_setting(win):
    before = collect_settings(win)
    controls = win.findChildren(QComboBox) + win.findChildren(QSlider)
    assert len(controls) > 25
    for control in controls:
        if isinstance(control, QComboBox):
            control.setFocus()  # A menu keeps the focus after a choice.
        elif control.hasFocus():
            control.clearFocus()
        # Qt offers an unused wheel movement to the scroll area around the controls.
        assert not _wheel(control)
        assert not _wheel(control, 120)
        assert not _wheel(control)
    assert collect_settings(win) == before
    assert not win.action_undo.isEnabled()


def test_wheel_does_not_select_a_control(win):
    for control in win.findChildren(QComboBox) + win.findChildren(QSlider):
        assert not control.focusPolicy() & Qt.WheelFocus & ~Qt.StrongFocus


def test_wheel_adjusts_a_selected_slider(win):
    slider = win.slider_alpha["slider"]
    slider.setFocus()
    _wheel(slider, 120)
    assert win.channel_alpha_current > 0.08


# ---------- Zoom ----------

ZOOM = [[0.8, 1.2], [-0.2, 0.3]]


class Plots:
    def __init__(self, win, name):
        nrz = name == "NRZ"
        win.tabs.setCurrentIndex(0 if nrz else 1)
        prefix = "" if nrz else "pam4_"
        self.eye, self.wave = getattr(win, prefix + "eye_plot"), getattr(win, prefix + "wave_plot")
        self.eye_zoom, self.wave_zoom = getattr(win, prefix + "eye_zoom"), getattr(win, prefix + "wave_zoom")
        self.alpha = getattr(win, prefix + "slider_alpha")["slider"]
        self.ctle = getattr(win, prefix + "slider_ctle")["slider"]
        self.view = getattr(win, prefix + "rx_view_combo")


@pytest.fixture(params=["NRZ", "PAM4"])
def plots(win, request):
    return Plots(win, request.param)


def _zoom(plot, ranges=ZOOM):
    plot.setRange(xRange=ranges[0], yRange=ranges[1], padding=0)


def test_zoom_is_kept_while_settings_change(win, plots):
    for plot, zoom in ((plots.eye, plots.eye_zoom), (plots.wave, plots.wave_zoom)):
        assert not zoom.button.isVisible()
        _zoom(plot)
        assert zoom.button.isVisible()
        plots.alpha.setValue(plots.alpha.value() + 20)
        plots.ctle.setValue(plots.ctle.value() + 100)
        win.action_density_eye.toggle()
        np.testing.assert_allclose(plot.viewRange(), ZOOM)


def test_zoom_by_the_mouse_wheel_is_kept(plots):
    box = plots.eye.plotItem.vb
    box.scaleBy((0.5, 0.5))
    zoomed = plots.eye.viewRange()
    plots.alpha.setValue(120)
    np.testing.assert_allclose(plots.eye.viewRange(), zoomed)


def test_reset_zoom_follows_the_data_again(plots):
    _zoom(plots.eye)
    plots.ctle.setValue(1000)
    plots.eye_zoom.button.click()
    assert not plots.eye_zoom.button.isVisible()
    after = plots.eye.viewRange()
    # The same range as if there had been no zoom.
    plots.ctle.setValue(999)
    plots.ctle.setValue(1000)
    np.testing.assert_allclose(plots.eye.viewRange(), after)
    assert after[0][1] > 1.9 and after[1][1] > 1.3


@pytest.mark.parametrize("way", ["view all", "auto button"])
def test_the_plot_menu_also_resets_the_zoom(plots, way):
    plots.eye_zoom.reset()  # The automatic range depends a little on the size of the window.
    default = plots.eye.viewRange()
    _zoom(plots.eye)
    item = plots.eye.plotItem
    item.vb.menu.viewAll.trigger() if way == "view all" else item.autoBtn.clicked.emit(item.autoBtn)
    np.testing.assert_allclose(plots.eye.viewRange(), default)
    assert not plots.eye_zoom.button.isVisible()


def test_each_kind_of_plot_keeps_its_own_zoom(plots):
    _zoom(plots.eye)
    plots.view.setCurrentText("DFE (Sample Margin)")
    assert plots.eye.viewRange()[0][1] > 40
    assert not plots.eye_zoom.button.isVisible()
    _zoom(plots.eye, [[30, 60], [-1, 1]])
    plots.view.setCurrentText("CTLE")
    np.testing.assert_allclose(plots.eye.viewRange(), ZOOM)
    plots.view.setCurrentText("DFE (Sample Margin)")
    np.testing.assert_allclose(plots.eye.viewRange(), [[30, 60], [-1, 1]])


def test_a_zoomed_axis_keeps_its_unit(plots):
    _zoom(plots.eye, [[0.9, 0.99], [-0.05, 0.05]])
    for side in ("left", "bottom"):
        assert plots.eye.getAxis(side).autoSIPrefixScale == 1.0
        assert "0.001" not in plots.eye.getAxis(side).labelString()


def test_window_changes_are_not_a_zoom(win, qapp, plots):
    for size in ((1100, 600), (1500, 900)):
        win.resize(*size)
        qapp.processEvents()
        assert not plots.eye_zoom.is_zoomed() and not plots.wave_zoom.is_zoomed()


# ---------- Outdated Auto results ----------

@pytest.fixture(params=["phase", "nrz dfe", "pam4 dfe"])
def auto(win, request):
    nrz = request.param != "pam4 dfe"
    win.tabs.setCurrentIndex(0 if nrz else 1)
    button, hint = {
        "phase": (win.btn_auto_phase, win.phase_hint),
        "nrz dfe": (win.btn_auto_dfe, win.dfe_hint),
        "pam4 dfe": (win.btn_pam4_auto_dfe, win.pam4_dfe_hint),
    }[request.param]
    return button, hint, (win.slider_alpha if nrz else win.pam4_slider_alpha)["slider"]


def _settle(hint):
    if hint._timer.isActive():
        hint._timer.stop()
        hint.check()


def test_auto_is_marked_only_after_it_was_used(auto):
    button, hint, alpha = auto
    text = button.text()
    alpha.setValue(100)  # The default phase is still good enough here.
    _settle(hint)
    assert not hint.is_marked()
    button.click()
    _settle(hint)
    assert not hint.is_marked()
    alpha.setValue(20)
    _settle(hint)
    assert hint.is_marked() and button.text() != text and "Click to update" in button.toolTip()


def test_the_mark_is_true_and_pressing_auto_removes_it(auto):
    button, hint, alpha = auto
    tip = button.toolTip()
    button.click()
    for value in (150, 20, 300, 5, 80):
        old = hint._current()
        alpha.setValue(value)
        _settle(hint)
        marked = hint.is_marked()
        button.click()
        assert (hint._current() != old) == marked
        assert not hint.is_marked() and button.toolTip() == tip


def test_changing_back_removes_the_mark(auto):
    button, hint, alpha = auto
    button.click()
    start = alpha.value()
    alpha.setValue(20)
    _settle(hint)
    assert hint.is_marked()
    alpha.setValue(start)
    _settle(hint)
    assert not hint.is_marked()


def test_values_set_by_hand_are_not_marked(win):
    win.btn_auto_dfe.click()
    win.slider_dfe1["slider"].setValue(-77)
    win.slider_alpha["slider"].setValue(20)
    _settle(win.dfe_hint)
    assert not win.dfe_hint.is_marked()


def test_noise_and_new_bits_do_not_mark_the_nrz_dfe(win):
    win.btn_auto_dfe.click()
    win.slider_noise["slider"].setValue(50)
    win.btn_new_wave.click()
    _settle(win.dfe_hint)
    assert not win.dfe_hint.is_marked()


@pytest.mark.parametrize("action", ["action_reset_rx", "action_reset_all"])
def test_reset_forgets_the_auto_result_and_undo_brings_it_back(win, action):
    win.btn_auto_dfe.click()
    win.slider_alpha["slider"].setValue(20)
    _settle(win.dfe_hint)
    assert win.dfe_hint.is_marked()
    getattr(win, action).trigger()
    assert not win.dfe_hint.is_marked()
    win.action_undo.trigger()
    _settle(win.dfe_hint)
    assert win.dfe_hint.is_marked()


def test_the_mark_appears_by_itself(win):
    win.btn_auto_dfe.click()
    win.slider_alpha["slider"].setValue(20)
    for _ in range(40):
        QTest.qWait(50)
        if win.dfe_hint.is_marked():
            break
    assert win.dfe_hint.is_marked()


def test_applying_a_compared_preset_counts_as_auto(win):
    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    _, results = win.compare_presets_now()
    win.apply_compared_preset(results[0])
    _settle(win.dfe_hint)
    _settle(win.phase_hint)
    assert not win.dfe_hint.is_marked() and not win.phase_hint.is_marked()
    win.slider_alpha["slider"].setValue(20)
    _settle(win.dfe_hint)
    assert win.dfe_hint.is_marked()
