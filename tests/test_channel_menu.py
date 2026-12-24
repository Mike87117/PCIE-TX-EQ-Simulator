"""Behaviour of the channel menu on the NRZ and PAM4 tabs."""

import sys

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.channel_config import apply_channel
from pcie_eq.gui.channel_menu import LOSSLESS, LOWPASS, REFLECTION, build_reflection_channel
from pcie_eq.gui.constants import PLOT_BITS, SPB

VIEW = PLOT_BITS * SPB
WARMUP = 20 * SPB


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


@pytest.fixture
def win(qapp):
    window = PCIeTxEqSimulator()
    yield window
    window.close()


class Tab:
    def __init__(self, win, kind):
        nrz = kind == "nrz"
        self.menu = win.channel_menu if nrz else win.pam4_channel_menu
        self.alpha = win.slider_alpha if nrz else win.pam4_slider_alpha
        self.tx = win.tx_curve if nrz else win.pam4_tx_curve
        self.ch = win.ch_curve if nrz else win.pam4_ch_curve
        self.reset = win.btn_reset_channel if nrz else win.btn_pam4_reset_channel
        self.status = win.status_items[0, 3] if nrz else win.pam4_status_items[0, 2]
        self.eye = lambda: win.eye_metrics["eye_height"] if nrz else win.pam4_eye_metrics["minimum_eye"]

    def wave(self, curve):
        return curve.getOriginalDataset()[1].copy()


@pytest.fixture(params=["nrz", "pam4"])
def tab(win, request):
    return Tab(win, request.param)


def test_defaults(tab):
    assert tab.menu.model == LOWPASS
    assert tab.menu.channel_config(0.08) is None
    assert tab.menu.reflection_rows.isHidden()
    assert tab.status[1].text() == "0.080"


def test_lossless_shows_the_tx_wave_and_disables_alpha(tab):
    tab.menu.combo.setCurrentText(LOSSLESS)
    np.testing.assert_array_equal(tab.wave(tab.ch), tab.wave(tab.tx))
    assert not tab.alpha["slider"].isEnabled() and not tab.alpha["edit"].isEnabled()
    assert tab.status[1].text() == LOSSLESS
    tab.menu.combo.setCurrentText(LOWPASS)
    assert tab.alpha["slider"].isEnabled() and tab.alpha["edit"].isEnabled()


def test_reflection_adds_a_delayed_copy_of_the_lowpass_wave(tab):
    lowpass, eye = tab.wave(tab.ch), tab.eye()
    tab.menu.combo.setCurrentText(REFLECTION)
    assert not tab.menu.reflection_rows.isHidden()
    delay = 3 * SPB
    expected = lowpass[WARMUP:] + 0.2 * lowpass[WARMUP - delay:VIEW - delay]
    np.testing.assert_allclose(tab.wave(tab.ch)[WARMUP:], expected, rtol=0, atol=1e-5)
    assert tab.eye() < eye
    assert tab.status[1].text() == "0.080, +0.200 @ 3.00 UI"


def test_zero_strength_reflection_equals_lowpass(tab):
    lowpass, eye = tab.wave(tab.ch), tab.eye()
    tab.menu.combo.setCurrentText(REFLECTION)
    tab.menu.strength_row["slider"].setValue(0)
    np.testing.assert_allclose(tab.wave(tab.ch)[WARMUP:], lowpass[WARMUP:], rtol=0, atol=1e-5)
    assert tab.eye() == pytest.approx(eye, abs=1e-5)


def test_alpha_still_applies_with_reflection(tab):
    tab.menu.combo.setCurrentText(REFLECTION)
    before = tab.wave(tab.ch)
    tab.alpha["slider"].setValue(200)
    assert not np.allclose(tab.wave(tab.ch), before)


def test_edit_boxes_update_the_sliders(tab):
    tab.menu.combo.setCurrentText(REFLECTION)
    for row, text, shown in ((tab.menu.strength_row, "-0.35", "-0.350"), (tab.menu.delay_row, "5.3", "5.25")):
        row["edit"].setText(text)
        row["edit"].editingFinished.emit()
        assert row["edit"].text() == shown
    assert (tab.menu.strength, tab.menu.delay_ui) == (-0.35, 5.25)
    tab.menu.strength_row["edit"].setText("")
    tab.menu.strength_row["edit"].editingFinished.emit()
    assert tab.menu.strength_row["edit"].text() == "-0.350"


def test_reset_channel_restores_the_original_wave(tab):
    original = tab.wave(tab.ch)
    tab.menu.combo.setCurrentText(REFLECTION)
    tab.menu.strength_row["slider"].setValue(-400)
    tab.menu.delay_row["slider"].setValue(40)
    tab.reset.click()
    assert (tab.menu.model, tab.menu.strength, tab.menu.delay_ui) == (LOWPASS, 0.2, 3.0)
    np.testing.assert_array_equal(tab.wave(tab.ch), original)


def test_nrz_reset_all_resets_the_channel_menu(win):
    win.channel_menu.combo.setCurrentText(LOSSLESS)
    win.btn_reset_all.click()
    assert win.channel_menu.model == LOWPASS
    assert win.slider_alpha["slider"].isEnabled()


def test_tabs_have_separate_channels(win):
    before = win.pam4_ch_curve.getOriginalDataset()[1].copy()
    win.channel_menu.combo.setCurrentText(LOSSLESS)
    assert win.pam4_channel_menu.model == LOWPASS
    np.testing.assert_array_equal(win.pam4_ch_curve.getOriginalDataset()[1], before)


def test_dragging_reflection_updates_nrz_in_real_time(win):
    win.channel_menu.combo.setCurrentText(REFLECTION)
    slider = win.channel_menu.strength_row["slider"]
    before = win.ch_curve.getOriginalDataset()[1].copy()
    slider.setSliderDown(True)
    assert win.is_any_slider_down()
    slider.setValue(450)
    assert not np.allclose(win.ch_curve.getOriginalDataset()[1], before)
    slider.setSliderDown(False)
    assert win.eye_curve.getOriginalDataset()[0].size > 60 * (2 * SPB + 1)


@pytest.mark.parametrize("alpha", [0.001, 0.08, 0.3])
@pytest.mark.parametrize("delay", [SPB, 16 * SPB])
def test_reflection_channel_matches_direct_calculation(alpha, delay):
    wave = np.zeros(200 * SPB)
    wave[0] = 1.0
    response = alpha * (1 - alpha) ** np.arange(wave.size)
    response[delay:] += -0.3 * response[:-delay].copy()
    result = apply_channel(wave, build_reflection_channel(alpha, -0.3, delay)).values
    # The low-pass tail is cut below 1e-6, or at 8192 points for very small alpha.
    np.testing.assert_allclose(result, response, rtol=0, atol=1e-6)


@pytest.mark.parametrize("alpha", [0.001, 0.0015, 0.08, 0.3])
def test_reflection_channel_stays_short_with_a_negligible_lost_tail(alpha):
    values = build_reflection_channel(alpha, 0.0, 16 * SPB).impulse_source.values
    assert len(values) <= 8192 + 16 * SPB
    assert sum(values) == pytest.approx(1.0, abs=3e-4)
