"""Crosstalk from a neighboring lane, in the simulation and in the window."""

from dataclasses import replace

import numpy as np
import pytest

from main import PCIeTxEqSimulator
from pcie_eq.auto_tune import auto_dfe_taps, auto_pam4_dfe_taps, auto_sampling_phase
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.crosstalk import FAR_END, NEAR_END, Crosstalk, worst_crosstalk
from pcie_eq.gui.settings_summary import settings_rows
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.pipeline import run_simulation
from pcie_eq.reference_ctle import ReferenceCtle

SPB = 32
RNG = np.random.RandomState(4)
NRZ = NrzSimulationConfig(symbols=2.0 * RNG.randint(0, 2, 512) - 1)
PAM4 = Pam4SimulationConfig(symbols=RNG.choice([-1, -1 / 3, 1 / 3, 1.0], 512))
LOSSLESS = ChannelConfig(mode="none")


def _added(config, stage="ch_wave"):
    """What crosstalk adds to a wave, and the sampling phase."""
    result, without = run_simulation(config), run_simulation(replace(config, crosstalk=None))
    phase = config.sampling_phase if isinstance(config, NrzSimulationConfig) else result.t_center_phase
    return getattr(result, stage) - getattr(without, stage), phase


@pytest.mark.parametrize("config, sizes", [(NRZ, [0, 2]), (PAM4, [0, 2 / 3, 4 / 3, 2])])
def test_only_transitions_of_the_neighbor_couple(config, sizes):
    added, phase = _added(replace(config, crosstalk=Crosstalk(NEAR_END, 0.05)))
    # Each pulse lasts for a quarter of 1 UI, and the samples are in it. Between the pulses there is nothing.
    rows = added[phase:][:SPB * 500].reshape(-1, SPB)
    found = np.unique(np.round(np.abs(rows[:, 0]) / 0.05, 9))
    np.testing.assert_allclose(found, sizes, atol=1e-8)
    np.testing.assert_allclose(rows[:, :8], rows[:, :1] * np.ones(8), atol=1e-12)
    np.testing.assert_allclose(rows[:, 8:], 0.0, atol=1e-12)
    # The neighbor sends random data that does not follow the data of this lane.
    assert abs(np.corrcoef(rows[:, 0], config.symbols[:500])[0, 1]) < 0.15
    assert abs(np.mean(rows[:, 0])) < 0.02


@pytest.mark.parametrize("phase", [3, 16, 40])
@pytest.mark.parametrize("kind", [FAR_END, NEAR_END])
@pytest.mark.parametrize("ctle", [{}, {"ctle_gain": 0.5}, {"reference_ctle": ReferenceCtle("16 GT/s", -9)}])
def test_crosstalk_is_strongest_at_the_sampling_point(phase, kind, ctle):
    config = replace(NRZ, crosstalk=Crosstalk(kind, 0.05), sampling_phase=phase, **ctle)
    added = _added(config, "ctle_wave")[0][SPB * 20 + phase:][:SPB * 480].reshape(-1, SPB)
    rms = np.sqrt(np.mean(added ** 2, axis=0))
    # Chance makes the measured values differ a little from the calculated ones.
    assert rms[0] > 0.97 * rms.max()
    expected = np.sqrt(np.sum(worst_crosstalk(config)[0] ** 2))
    assert rms[0] == pytest.approx(expected, rel=0.1)


def test_far_end_crosstalk_is_weakened_by_the_channel():
    def rms(kind, **settings):
        return np.std(_added(replace(NRZ, crosstalk=Crosstalk(kind, 0.05), **settings))[0])

    assert rms(FAR_END, channel=LOSSLESS) == pytest.approx(rms(NEAR_END, channel=LOSSLESS))
    assert rms(NEAR_END, channel_alpha=0.04) == pytest.approx(rms(NEAR_END, channel_alpha=0.2))
    assert rms(FAR_END, channel_alpha=0.04) < 0.6 * rms(FAR_END, channel_alpha=0.2) < 0.6 * rms(NEAR_END)


@pytest.mark.parametrize("config", [NRZ, PAM4])
def test_strength_scales_the_same_pattern_and_equal_settings_give_equal_results(config):
    half, full = (_added(replace(config, crosstalk=Crosstalk(FAR_END, value)))[0] for value in (0.04, 0.08))
    np.testing.assert_allclose(2 * half, full, atol=1e-12)
    np.testing.assert_array_equal(full, _added(replace(config, crosstalk=Crosstalk(FAR_END, 0.08)))[0])
    np.testing.assert_array_equal(_added(replace(config, crosstalk=Crosstalk(FAR_END, 0.0)))[0], 0.0)


@pytest.mark.parametrize("kind", [FAR_END, NEAR_END])
def test_automatic_values_ignore_crosstalk(kind):
    crosstalk = Crosstalk(kind, 0.1)
    nrz = replace(NRZ, channel_alpha=0.05, jitter_rms=0.02)
    assert auto_sampling_phase(replace(nrz, crosstalk=crosstalk)) == auto_sampling_phase(nrz)
    assert auto_dfe_taps(replace(nrz, crosstalk=crosstalk)) == auto_dfe_taps(nrz)
    assert auto_pam4_dfe_taps(replace(PAM4, crosstalk=crosstalk)) == auto_pam4_dfe_taps(PAM4)
    first, second = run_simulation(PAM4), run_simulation(replace(PAM4, crosstalk=crosstalk))
    assert first.t_center_phase == second.t_center_phase
    assert [first.stages[name].thresholds for name in first.stages] == [
        second.stages[name].thresholds for name in second.stages
    ]


@pytest.mark.parametrize("kind, strength", [("both", 0.01), (FAR_END, -0.01), (FAR_END, 0.11), (FAR_END, float("nan"))])
def test_bad_values_are_rejected(kind, strength):
    with pytest.raises(ValueError):
        Crosstalk(kind, strength)


# ---------- Window ----------

@pytest.fixture
def win():
    window = PCIeTxEqSimulator()
    window.show()
    yield window
    window.close()


def _controls(win, is_pam4):
    if is_pam4:
        return win.pam4_crosstalk_menu, win.pam4_config, lambda: win.pam4_eye_metrics["minimum_eye"]
    return win.crosstalk_menu, win.nrz_config, lambda: win.eye_metrics["eye_height"]


@pytest.mark.parametrize("is_pam4", [False, True])
def test_menu_changes_its_own_tab_only(win, is_pam4):
    menu, config, height = _controls(win, is_pam4)
    _, other_config, other_height = _controls(win, not is_pam4)
    before, other = height(), other_height()
    assert config().crosstalk is None and menu.strength_widget.isHidden()

    menu.combo.setCurrentText("Near-end (NEXT)")
    assert config().crosstalk == Crosstalk(NEAR_END, 0.02) and not menu.strength_widget.isHidden()
    near = height()
    assert near < before
    menu.combo.setCurrentText("Far-end (FEXT)")
    assert config().crosstalk == Crosstalk(FAR_END, 0.02)
    assert near < height() < before
    menu.strength_row["slider"].setValue(60)
    assert menu.strength_row["edit"].text() == "0.060"
    assert config().crosstalk == Crosstalk(FAR_END, 0.06)
    assert dict(settings_rows(win, is_pam4, config()))["Crosstalk"] == "Far-end (FEXT), strength 0.060"

    # Hidden, but kept for the next time.
    menu.combo.setCurrentText("None")
    assert config().crosstalk is None and height() == before and menu.strength_widget.isHidden()
    assert dict(settings_rows(win, is_pam4, config()))["Crosstalk"] == "None"
    menu.combo.setCurrentIndex(1)
    assert config().crosstalk == Crosstalk(FAR_END, 0.06)
    assert other_config().crosstalk is None and other_height() == other


def test_box(win):
    menu, edit = win.crosstalk_menu, win.crosstalk_menu.strength_row["edit"]
    menu.combo.setCurrentIndex(2)
    for text, strength in (("0.055", 0.055), ("0.5", 0.1), ("x", 0.1), ("0", 0.0)):
        edit.setText(text)
        edit.committed.emit()
        assert (menu.state(), edit.text()) == ((NEAR_END, strength), f"{strength:.3f}")
        assert menu.strength_row["slider"].value() == round(strength * 1000)
    assert win.nrz_config().crosstalk is None


@pytest.mark.parametrize("is_pam4, reset, cleared", [
    (False, "action_reset_channel", True), (False, "action_reset_all", True), (False, "action_reset_rx", False),
    (True, "btn_pam4_reset_channel", True), (True, "btn_pam4_reset_rx", False),
])
def test_resets(win, is_pam4, reset, cleared):
    menu = _controls(win, is_pam4)[0]
    menu.restore_state((FAR_END, 0.07))
    control = getattr(win, reset)
    (control.click if is_pam4 else control.trigger)()
    assert menu.state() == (("none", 0.02) if cleared else (FAR_END, 0.07))


def test_dragging_the_strength_updates_the_plots_and_is_finished_on_release(win):
    menu = win.crosstalk_menu
    menu.combo.setCurrentIndex(2)
    slider, before = menu.strength_row["slider"], win.ch_curve.getOriginalDataset()[1].copy()
    slider.setSliderDown(True)
    slider.setValue(90)
    assert win.is_any_slider_down()
    assert not np.array_equal(win.ch_curve.getOriginalDataset()[1], before)
    slider.setSliderDown(False)
    assert not win.is_any_slider_down()
    assert win.eye_metrics == run_simulation(win.nrz_config()).channel_eye_metrics


@pytest.mark.parametrize("is_pam4", [False, True])
def test_undo_shows_the_tab_and_a_reference_restores_only_its_tab(win, is_pam4):
    menu, other = _controls(win, is_pam4)[0], _controls(win, not is_pam4)[0]
    start = win.undo_history.current_state()
    menu.combo.setCurrentIndex(1)
    win.tabs.setCurrentWidget(win.nrz_tab if is_pam4 else win.pam4_tab)
    win.action_undo.trigger()
    assert win.tabs.currentWidget() is (win.pam4_tab if is_pam4 else win.nrz_tab)
    assert menu.state()[0] == "none"

    menu.combo.setCurrentIndex(1)
    other.combo.setCurrentIndex(2)
    win.undo_history.restore_tab(start, is_pam4)
    assert (menu.state()[0], other.state()[0]) == ("none", NEAR_END)
