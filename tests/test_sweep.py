"""Statistical eye for many values of one setting, and its window."""

import time
from dataclasses import replace

import numpy as np
import pytest
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq import sweep as sweep_module
from pcie_eq.auto_tune import auto_dfe_taps, auto_pam4_dfe_taps, auto_sampling_phase
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.crosstalk import NEAR_END, Crosstalk
from pcie_eq.eq_search import ctle_choices
from pcie_eq.gui import sweep_window
from pcie_eq.gui.channel_menu import (
    LINE_REFLECTION, LOSSLESS, LOSSY_LINE, REFLECTION, build_line_reflection_channel, build_reflection_channel,
)
from pcie_eq.lossy_line import build_lossy_line
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.preset_compare import SmallestOpening, smallest_opening
from pcie_eq.reference_ctle import ReferenceCtle
from pcie_eq.statistical_eye import calculate_statistical_eye
from pcie_eq.sweep import (
    ALPHA, CROSSTALK, CTLE, DCD, DJ, JITTER, LINE_LOSS, NOISE, SWEEPS, Sweep, SweepPoint, calculate_sweep, make_sweep, sweep_key,
)

RNG = np.random.RandomState(3)
NRZ = NrzSimulationConfig(
    symbols=2.0 * RNG.randint(0, 2, 512) - 1, noise_rms=0.02, jitter_rms=0.01, ctle_gain=0.3, sampling_phase=20,
    crosstalk=Crosstalk(NEAR_END, 0.04), dfe_taps=[0.1, 0.0, 0.0],
)
PAM4 = Pam4SimulationConfig(symbols=RNG.choice([-1, -1 / 3, 1 / 3, 1.0], 512), noise_rms=0.005, dfe_taps=[0.1, 0.0, 0.0])


def _lowpass(alpha):
    return None


# ---------- Values ----------

@pytest.mark.parametrize("setting, read", [
    (CTLE, lambda config: config.ctle_gain), (ALPHA, lambda config: config.channel_alpha),
    (NOISE, lambda config: config.noise_rms), (JITTER, lambda config: config.jitter_rms),
    (DJ, lambda config: config.jitter_dj), (DCD, lambda config: config.jitter_dcd),
    (CROSSTALK, lambda config: config.crosstalk.strength),
])
def test_only_the_chosen_setting_changes(setting, read):
    sweep = make_sweep(setting, NRZ, _lowpass)
    assert sweep.current == read(NRZ) and len(sweep.values) == 21
    assert [read(config) for config in sweep.configs] == list(sweep.values) == sorted(set(sweep.values))
    last = sweep.configs[-1]
    names = {name for name in vars(NRZ) if name != "symbols" and getattr(last, name) != getattr(NRZ, name)}
    assert len(names) == 1 and last.symbols is NRZ.symbols


def test_reference_ctle_uses_its_own_steps():
    config = replace(NRZ, reference_ctle=ReferenceCtle("32 GT/s", -7))
    sweep = make_sweep(CTLE, config, _lowpass)
    assert sweep.values == tuple(range(-15, -4)) and sweep.current == -7
    assert [item.reference_ctle for item in sweep.configs] == [ReferenceCtle("32 GT/s", adc) for adc in sweep.values]


def test_alpha_changes_the_channel_only_if_the_channel_uses_it():
    sweep = make_sweep(ALPHA, NRZ, lambda alpha: build_reflection_channel(alpha, 0.2, 64))
    assert [config.channel for config in sweep.configs] == [build_reflection_channel(a, 0.2, 64) for a in sweep.values]
    assert make_sweep(ALPHA, NRZ, lambda alpha: ChannelConfig(mode="none")) is None
    assert make_sweep(CROSSTALK, replace(NRZ, crosstalk=None), _lowpass) is None
    with pytest.raises(ValueError):
        make_sweep("gain", NRZ, _lowpass)


def test_line_loss_changes_only_the_channel_of_a_lossy_line():
    assert make_sweep(LINE_LOSS, NRZ, _lowpass) is None
    config = replace(NRZ, channel=build_lossy_line(12.5))
    sweep = make_sweep(LINE_LOSS, config, lambda alpha: config.channel, 12.5)
    assert sweep.values == (3.0, *range(4, 41, 2)) and sweep.current == 12.5
    for loss, changed in zip(sweep.values, sweep.configs):
        assert changed.channel == build_lossy_line(loss)
        assert replace(changed, channel=config.channel, symbols=None) == replace(config, symbols=None)
    # The same results for every loss of the main window, so moving its slider needs no new calculation.
    other = make_sweep(LINE_LOSS, replace(NRZ, channel=build_lossy_line(30.0)), _lowpass, 30.0)
    assert sweep_key(sweep, "DFE", True) == sweep_key(other, "DFE", True)
    # Alpha has no influence on a line.
    assert make_sweep(ALPHA, config, lambda alpha: config.channel, 12.5) is None


# ---------- Calculation ----------

def _short(sweep, indexes):
    return Sweep(*(tuple(np.array(part, dtype=object)[indexes]) if type(part) is tuple else part for part in (
        sweep.values, sweep.current, sweep.configs)))


@pytest.mark.parametrize("config, stage", [(NRZ, "CTLE"), (NRZ, "DFE"), (PAM4, "CTLE"), (PAM4, "DFE")])
@pytest.mark.parametrize("is_automatic", [True, False])
def test_every_value_has_the_statistical_eye_of_its_settings(config, stage, is_automatic):
    sweep, reports = _short(make_sweep(ALPHA, config, _lowpass), [8, 16]), []
    openings = calculate_sweep(sweep, stage, is_automatic, (1e-4, 1e-9), lambda *values: reports.append(values))
    assert reports == [(0, 2), (1, 2)] and list(openings) == [1e-4, 1e-9]
    for index, tuned in enumerate(sweep.configs):
        if is_automatic and config is NRZ:
            tuned = replace(tuned, sampling_phase=auto_sampling_phase(tuned, stage))
        elif is_automatic:
            tuned = replace(tuned, phase_stage=stage)
        if is_automatic and stage == "DFE":
            tuned = replace(tuned, dfe_taps=(auto_dfe_taps if config is NRZ else auto_pam4_dfe_taps)(tuned))
        eye = calculate_statistical_eye(tuned, stage)
        for target in openings:
            assert openings[target][index] == SweepPoint(smallest_opening(eye, target))


@pytest.mark.parametrize("config, stage, reference, is_automatic", [
    (NRZ, "CTLE", None, False), (NRZ, "DFE", ReferenceCtle("16 GT/s", -6), True),
    (PAM4, "DFE", ReferenceCtle("64 GT/s", -6), True), (PAM4, "CTLE", ReferenceCtle("64 GT/s", -6), False),
])
def test_auto_ctle_finds_the_best_setting_for_every_value(monkeypatch, config, stage, reference, is_automatic):
    # Every third setting is enough, and saves time.
    monkeypatch.setattr(sweep_module, "ctle_choices", lambda config: ctle_choices(config)[::3])
    config, reports = replace(config, reference_ctle=reference, crosstalk=None, noise_rms=0.003), []
    sweep = _short(make_sweep(LINE_LOSS, config, _lowpass, 15.0), [2, 16])
    targets = (1e-4, 1e-12)
    points = calculate_sweep(sweep, stage, is_automatic, targets, lambda *step: reports.append(step), True)
    # A separate sweep for each setting of the CTLE.
    choices = [ctle_choices(item)[::3] for item in sweep.configs]
    single = [
        calculate_sweep(replace(sweep, configs=configs), stage, is_automatic, targets) for configs in zip(*choices)
    ]
    total = 2 * (len(single) + len(targets))
    assert reports == [(step, total) for step in range(total)]
    names = [item.ctle_gain if reference is None else item.reference_ctle.adc_db for item in choices[0]]
    for target in targets:
        for index, point in enumerate(points[target]):
            openings = [found[target][index].opening for found in single]
            assert point.opening == openings[names.index(point.ctle)]
            # The choice uses only the sampling point, which rounds a little differently.
            assert point.opening.height >= max(opening.height for opening in openings) - 2e-4
            if point.opening.height == 0.0:
                assert point.opening.error_rate <= 1.02 * min(opening.error_rate for opening in openings)
    assert points[1e-4][0].opening.height > 0.0
    if reference is not None and is_automatic:
        # More loss needs a stronger boost.
        assert points[1e-4][0].ctle > points[1e-4][1].ctle


def test_key_ignores_what_has_no_influence():
    def key(config, stage="CTLE", is_automatic=True, setting=NOISE):
        return sweep_key(make_sweep(setting, config, _lowpass), stage, is_automatic)

    assert key(NRZ) == key(replace(NRZ, noise_rms=0.05, sampling_phase=9, dfe_taps=[0.0, 0.0, 0.0]))
    assert key(NRZ) != key(replace(NRZ, jitter_rms=0.02))
    assert key(NRZ) != key(replace(NRZ, symbols=-NRZ.symbols))
    assert key(NRZ) != key(NRZ, "DFE") and key(NRZ) != key(NRZ, is_automatic=False)
    assert key(NRZ, is_automatic=False) != key(replace(NRZ, sampling_phase=9), is_automatic=False)
    # Auto CTLE replaces the setting, but not the type or the data rate.
    boost, line = replace(NRZ, ctle_gain=0.7), make_sweep(NOISE, NRZ, _lowpass)
    assert key(NRZ) != key(boost) and sweep_key(line, "CTLE", True, True) != sweep_key(line, "CTLE", True, False)
    first, second, other = (
        sweep_key(make_sweep(NOISE, replace(NRZ, reference_ctle=ReferenceCtle(*ctle)), _lowpass), "CTLE", True, True)
        for ctle in (("16 GT/s", -6), ("16 GT/s", -9), ("32 GT/s", -6))
    )
    assert sweep_key(line, "CTLE", True, True) == sweep_key(make_sweep(NOISE, boost, _lowpass), "CTLE", True, True)
    assert first == second and first != other and first != sweep_key(line, "CTLE", True, True)
    taps = replace(NRZ, dfe_taps=[0.2, 0.0, 0.0])
    assert key(NRZ, is_automatic=False) == key(taps, is_automatic=False)
    assert key(NRZ, "DFE", False) != key(taps, "DFE", False)
    assert key(NRZ, "DFE") == key(taps, "DFE")


# ---------- Window ----------

def _fake_openings(sweep, is_auto_ctle=False):
    """Height 1 at the first value, falling to 0 at the middle of the plot."""
    middle = (sweep.values[0] + sweep.values[-1]) / 2
    heights = [max(0.0, (middle - value) / (middle - sweep.values[0])) for value in sweep.values]
    ctle = [-6 - index // 4 for index in range(len(heights))] if is_auto_ctle else [None] * len(heights)
    return [SweepPoint(SmallestOpening(height, 0.5, 1e-9), chosen) for height, chosen in zip(heights, ctle)]


@pytest.fixture
def calls(monkeypatch):
    """Replace the slow calculation, and record what was calculated."""
    calls = []

    def calculate(sweep, stage, is_automatic, targets, report, is_auto_ctle):
        calls.append((sweep, stage, is_automatic, is_auto_ctle))
        report(0, len(sweep.values))
        return {target: _fake_openings(sweep, is_auto_ctle) for target in targets}

    monkeypatch.setattr(sweep_window, "calculate_sweep", calculate)
    return calls


@pytest.fixture
def win():
    window = PCIeTxEqSimulator()
    window.show()
    yield window
    window.close()
    for item in (window.nrz_sweep, window.pam4_sweep):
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
    win.action_parameter_sweep.trigger()
    return _wait(win.pam4_sweep if tab else win.nrz_sweep)


def _choose(window, setting):
    window.setting_combo.setCurrentIndex(SWEEPS.index(setting))
    return _wait(window)


@pytest.mark.parametrize("tab", [0, 1])
def test_window_shows_the_real_eye(win, tab, monkeypatch):
    monkeypatch.setattr(sweep_module, "_STEPS", 3)
    window = _open(win, tab)
    assert window.isVisible() and not (win.nrz_sweep if tab else win.pam4_sweep).isVisible()
    _choose(window, JITTER)
    config = win.pam4_config() if tab else win.nrz_config()
    if not tab:
        config = replace(config, sampling_phase=auto_sampling_phase(config))
    opening = smallest_opening(calculate_statistical_eye(config, "Channel"), 1e-6 if tab else 1e-12)
    for line, points, value in zip(window.lines, window.points, (opening.height, opening.width_ui)):
        assert line.isVisible() and line.getData()[1][0] == points.getData()[1][0] == value > 0.0
    assert f"Largest height: {opening.height:.4f} at 0.000" in window.summary.text()


def test_summary_and_current_value(win, calls):
    window = _choose(_open(win), NOISE)
    assert window.summary.text().split("\n") == [
        "Measured after: Channel, at an error rate of 1e-12", "Largest height: 1.0000 at 0.000, with a width of 0.500 UI",
        "The eye closes between 0.045 and 0.050.", "Limits at 16 GT/s: height 0.0375, width 0.300 UI.",
        "The eye falls below the limits between 0.045 and 0.050.", "Current value: 0.000",
    ]
    count = len(calls)
    # The swept setting only moves the line.
    win.slider_noise["slider"].setValue(30)
    assert not window.is_busy() and [marker.value() for marker in window.markers] == [0.03, 0.03]
    win.slider_noise["slider"].setValue(150)
    assert window.summary.text().endswith("Current value: 0.150, outside the plot")
    window.target_combo.setCurrentText("1e-6")
    assert "error rate of 1e-6" in window.summary.text() and len(calls) == count
    # Everything else needs a new calculation.
    win.slider_jitter["slider"].setValue(20)
    assert window.is_busy() and window.status.text() == "Calculating..." and window.progress.isVisible()
    _wait(window)
    assert len(calls) == count + 1 and calls[-1][0].configs[0].jitter_rms == 0.02
    assert not window.progress.isVisible() and window.status.text() == ""


@pytest.mark.parametrize("tab, slider, other", [
    (0, "slider_noise", "slider_jitter"), (1, "pam4_slider_noise", "pam4_slider_jitter"),
])
def test_window_follows_while_a_slider_is_dragged(win, calls, tab, slider, other):
    window = _choose(_open(win, tab), NOISE)
    swept, other = getattr(win, slider)["slider"], getattr(win, other)["slider"]
    swept.setSliderDown(True)
    swept.setValue(40)
    assert [marker.value() for marker in window.markers] == [0.04, 0.04]
    swept.setSliderDown(False)
    other.setSliderDown(True)
    other.setValue(25)
    _wait(window)
    assert calls[-1][0].configs[0].jitter_rms == 0.025
    other.setSliderDown(False)


def test_ctle_is_measured_after_the_ctle(win, calls):
    window = _open(win)
    assert calls[-1][1] == "CTLE" and window.plots[0].getAxis("bottom").labelText == "CTLE Boost"
    win.ctle_menu.combo.setCurrentIndex(1)
    _wait(window)
    assert window.plots[0].getAxis("bottom").labelText == "CTLE Adc (dB)"
    assert "Largest height: 1.0000 at -12 dB" in window.summary.text()
    assert "Current value: -6 dB" in window.summary.text()
    assert window._point_tip(-9.0, 0.5, None) == "-9 dB: 0.5000"
    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    _wait(window)
    assert calls[-1][1] == "DFE"


def test_automatic_box(win, calls):
    window = _open(win)
    assert calls[-1][2] is True
    window.automatic_box.click()
    _wait(window)
    assert calls[-1][2] is False
    count = len(calls)
    win.slider_phase["slider"].setValue(25)
    _wait(window)
    assert len(calls) == count + 1 and calls[-1][0].configs[0].sampling_phase == 25


def test_auto_ctle_box(win, calls):
    window = _open(win)
    # The sweep of the CTLE itself cannot choose it.
    assert not window.auto_ctle_box.isEnabled() and not window.auto_ctle_box.isChecked()
    _choose(window, NOISE)
    assert window.auto_ctle_box.isEnabled() and calls[-1][1::2] == ("Channel", False)
    assert "Auto CTLE" not in window.summary.text() and window._point_tip(0.01, 0.5, None) == "0.010: 0.5000"
    window.auto_ctle_box.click()
    _wait(window)
    assert calls[-1][1::2] == ("CTLE", True)
    assert "Auto CTLE: boost -8.000 to -6.000 where the eye is open." in window.summary.text()
    count = len(calls)
    win.slider_ctle["slider"].setValue(300)
    assert not window.is_busy() and len(calls) == count
    win.ctle_menu.combo.setCurrentIndex(1)
    _wait(window)
    assert len(calls) == count + 1
    # Only the open eyes count: the first ten points.
    assert "Auto CTLE: Adc -8 dB to -6 dB where the eye is open." in window.summary.text()
    assert [point.data() for point in window.points[0].points()][:5] == [-6, -6, -6, -6, -7]
    assert window._point_tip(0.01, 0.5, -7) == "0.010: 0.5000\nCTLE Adc: -7 dB"
    _choose(window, CTLE)
    assert not window.auto_ctle_box.isEnabled() and calls[-1][3] is False
    assert "Auto CTLE" not in window.summary.text()
    _choose(window, NOISE)
    assert window.auto_ctle_box.isEnabled() and calls[-1][3] is True


def test_settings_that_are_not_used(win, calls):
    window = _choose(_open(win), CROSSTALK)
    assert "Crosstalk is off" in window.missing.text() and not window.lines[0].isVisible()
    win.crosstalk_menu.combo.setCurrentIndex(1)
    _wait(window)
    assert "Current value: 0.020" in window.summary.text() and window.lines[0].isVisible()
    # The old curve stays until the new one is ready. It must not use the new settings.
    win.crosstalk_menu.combo.setCurrentIndex(0)
    window.target_combo.setCurrentText("1e-9")
    assert "error rate of 1e-9" in window.summary.text() and "Current value: 0.020" in window.summary.text()
    _wait(window)
    assert "Crosstalk is off" in window.missing.text() and not window.markers[0].isVisible()

    _choose(window, ALPHA)
    assert "Current value: 0.080" in window.summary.text()
    win.channel_menu.combo.setCurrentText(LOSSLESS)
    _wait(window)
    assert "does not use Low-pass Alpha" in window.missing.text()
    win.channel_menu.combo.setCurrentText(REFLECTION)
    _wait(window)
    assert "Current value: 0.080" in window.summary.text()
    channels = [config.channel for config in calls[-1][0].configs]
    assert channels[0] == win.channel_menu.channel_config(0.01) and channels[0] != channels[1]


@pytest.mark.parametrize("tab", [0, 1])
def test_line_loss_needs_a_lossy_line(win, calls, tab):
    window = _choose(_open(win, tab), LINE_LOSS)
    menu = win.pam4_channel_menu if tab else win.channel_menu
    assert "The channel is not a lossy line." in window.missing.text() and not window.lines[0].isVisible()
    (win.channel_menu if tab else win.pam4_channel_menu).combo.setCurrentText(LOSSY_LINE)
    assert "The channel is not a lossy line." in window.missing.text()
    count = len(calls)
    menu.combo.setCurrentText(LOSSY_LINE)
    _wait(window)
    assert len(calls) == count + 1 and window.lines[0].isVisible() and not window.missing.isVisible()
    assert window.plots[0].getAxis("bottom").labelText == (
        f"Line Loss at the Nyquist Frequency of {menu.rate} (dB)"
    )
    lines = window.summary.text().split("\n")
    assert lines[1].startswith("Largest height: 1.0000 at 3.0 dB")
    limits = "Limits at 64 GT/s: height 0.0150, width 0.100 UI." if tab else "Limits at 16 GT/s: height 0.0375, width 0.300 UI."
    assert lines[2:] == [
        "The eye closes between 20.0 dB and 22.0 dB.", limits,
        "The eye falls below the limits between 20.0 dB and 22.0 dB.", "Current value: 15.0 dB",
    ]
    slider = menu.loss_row["slider"]
    slider.setSliderDown(True)
    slider.setValue(57)
    assert [marker.value() for marker in window.markers] == [28.5, 28.5] and not window.is_busy()
    slider.setSliderDown(False)
    assert window.summary.text().endswith("Current value: 28.5 dB")
    _wait(window)
    assert len(calls) == count + 1
    # The reflection stays the same at every loss.
    menu.combo.setCurrentText(LINE_REFLECTION)
    menu.strength_row["slider"].setValue(-100)
    menu.delay_row["slider"].setValue(20)
    _wait(window)
    sweep = calls[-1][0]
    assert [config.channel for config in sweep.configs] == [
        build_line_reflection_channel(loss, -0.1, 160) for loss in sweep.values
    ]
    assert window.summary.text().endswith("Current value: 28.5 dB")
    # A kept line is swept at the selected rate, but its loss belongs to the first rate.
    first = menu.rate
    menu.keep_box.click()
    menu.rate_combo.setCurrentIndex(menu.rate_combo.currentIndex() + 1)
    _wait(window)
    assert [config.channel for config in calls[-1][0].configs] == [
        build_line_reflection_channel(loss, -0.1, 320, 2.0) for loss in sweep.values
    ]
    assert window.plots[1].getAxis("bottom").labelText == f"Line Loss at the Nyquist Frequency of {first} (dB)"
    menu.combo.setCurrentText(LOSSLESS)
    _wait(window)
    assert "The channel is not a lossy line." in window.missing.text()


def test_a_change_stops_the_old_calculation(win, monkeypatch):
    started, finished = [], []

    def calculate(sweep, stage, is_automatic, targets, report, is_auto_ctle):
        started.append(sweep.configs[0].jitter_rms)
        for step in range(100 if len(started) == 1 else 1):
            report(step, 100)
            time.sleep(0.05)
        finished.append(sweep.configs[0].jitter_rms)
        return {target: _fake_openings(sweep) for target in targets}

    monkeypatch.setattr(sweep_window, "calculate_sweep", calculate)
    win.action_parameter_sweep.trigger()
    window = win.nrz_sweep
    end = time.monotonic() + 10
    while not started and time.monotonic() < end:
        QApplication.processEvents()
    # This is already being calculated, and moving the swept setting must not start it again.
    win.slider_ctle["slider"].setValue(200)
    assert not window._background.is_stopped
    win.slider_jitter["slider"].setValue(30)
    _wait(window)
    assert started == [0.0, 0.03] and finished == [0.03]
    assert window.status.text() == "" and window.lines[0].isVisible()


def test_closing_stops_and_reopening_calculates_only_if_needed(win, calls):
    window = _open(win)
    count = len(calls)
    window.close()
    win.slider_ctle["slider"].setValue(100)
    _open(win)
    assert len(calls) == count and "Current value: 0.100" in window.summary.text()
    window.close()
    win.slider_noise["slider"].setValue(10)
    assert not window.is_busy()
    _open(win)
    assert len(calls) == count + 1
    win.slider_noise["slider"].setValue(20)
    window.update_now()
    window.close()
    assert window._background.is_stopped
    _open(win)
    assert "Current value: 0.100" in window.summary.text() and window.status.text() == ""


def test_closing_during_a_calculation_keeps_the_last_result(win, monkeypatch):
    """The stopped calculation is no error, and the curve of the last settings is still valid."""
    started = []

    def calculate(sweep, stage, is_automatic, targets, report, is_auto_ctle):
        started.append(sweep)
        for step in range(100 if len(started) == 2 else 1):
            report(step, 100)
            time.sleep(0.02)
        return {target: _fake_openings(sweep) for target in targets}

    monkeypatch.setattr(sweep_window, "calculate_sweep", calculate)
    window = _open(win)
    result = window.result
    win.slider_jitter["slider"].setValue(30)
    window.update_now()
    end = time.monotonic() + 10
    while len(started) < 2 and time.monotonic() < end:
        QApplication.processEvents()
    window.close()
    _wait(window)
    assert window.result is result and window.status.text() == "" and window.lines[0].isVisible()
    # The settings from before need no new calculation.
    win.slider_jitter["slider"].setValue(0)
    _open(win)
    assert len(started) == 2 and window.result is result
    # A change that still waits does not start behind a closed window.
    win.slider_jitter["slider"].setValue(40)
    assert window.is_busy()
    window.close()
    assert not window.is_busy()
    QTest.qWait(2 * window._timer.interval())
    assert len(started) == 2
    _open(win)
    assert len(started) == 3 and window.result is not result


def test_reopening_before_the_old_calculation_has_stopped(win, monkeypatch):
    started = []

    def calculate(sweep, stage, is_automatic, targets, report, is_auto_ctle):
        started.append(sweep)
        report(0, 2)
        time.sleep(0.2 if len(started) == 1 else 0.0)
        report(1, 2)
        return {target: _fake_openings(sweep) for target in targets}

    monkeypatch.setattr(sweep_window, "calculate_sweep", calculate)
    win.action_parameter_sweep.trigger()
    window = win.nrz_sweep
    end = time.monotonic() + 10
    while not started and time.monotonic() < end:
        time.sleep(0.002)
    window.close()
    _open(win)
    assert len(started) == 2 and window.status.text() == "" and window.lines[0].isVisible()


def test_error_is_shown(win, monkeypatch):
    def calculate(*arguments):
        raise ValueError("broken")

    monkeypatch.setattr(sweep_window, "calculate_sweep", calculate)
    window = _open(win)
    assert window.status.text() == "ValueError: broken" and not window.lines[0].isVisible()
