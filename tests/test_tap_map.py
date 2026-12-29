"""Statistical eye height for every combination of C-1 and C+1, and its window."""

import time
from dataclasses import replace

import numpy as np
import pytest
from PyQt5.QtCore import QPointF, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq import tap_map
from pcie_eq.gui import tap_map_window
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.preset_compare import (
    SmallestOpening, compare_nrz_presets, compare_pam4_presets, preset_statistical_eye, smallest_opening,
)
from pcie_eq.tap_map import MeasuredTaps, calculate_tap_map, map_presets, map_taps, tap_map_key
from pcie_eq.tx_eq import PCIE_GEN6_PRESET_TAP_TABLE, PCIE_PRESET_DB_TABLE

RNG = np.random.RandomState(3)
NRZ = NrzSimulationConfig(symbols=2.0 * RNG.randint(0, 2, 512) - 1, noise_rms=0.02, jitter_rms=0.01, ctle_gain=0.3)
PAM4 = Pam4SimulationConfig(symbols=RNG.choice([-1, -1 / 3, 1 / 3, 1.0], 512), noise_rms=0.005)


# ---------- Values ----------

def test_cells_reach_to_the_limits():
    nrz, pam4 = map_taps(True), map_taps(False)
    assert len(nrz) == len(set(nrz)) == 202 and len(pam4) == len(set(pam4)) == 16 * 13
    assert {(0.0, 0.0), (-0.24, 0.0), (0.0, -0.3), (-0.24, -0.24)} <= set(nrz)
    assert min(cm1 for cm1, _ in nrz) == -0.24
    assert max(abs(cm1) + abs(cp1) for cm1, cp1 in nrz) == pytest.approx(0.48)
    assert min(cm1 for cm1, _ in pam4) == -0.3 and min(cp1 for _, cp1 in pam4) == -0.24


def test_only_presets_with_the_same_c_minus_2_are_on_the_map():
    assert list(map_presets(NRZ)) == list(PCIE_PRESET_DB_TABLE)
    assert list(map_presets(PAM4)) == ["Q0", "Q1", "Q2", "Q3", "Q4"]
    assert map_presets(replace(PAM4, cm2=0.083)) == {
        name: PCIE_GEN6_PRESET_TAP_TABLE[name][1:] for name in ("Q7", "Q8", "Q9")
    }
    assert map_presets(replace(PAM4, cm2=0.02)) == {}


@pytest.mark.parametrize("config, compare, stage", [
    (NRZ, compare_nrz_presets, "Channel"), (NRZ, compare_nrz_presets, "DFE"),
    (PAM4, compare_pam4_presets, "CTLE"), (PAM4, compare_pam4_presets, "DFE"),
])
def test_presets_have_the_same_eye_as_in_the_comparison(config, compare, stage, monkeypatch):
    # The first cell has no equalization, as Preset 4 and Q0 have.
    monkeypatch.setattr(tap_map, "map_taps", lambda is_nrz: [(0.0, 0.0)])
    reports = []
    cell, *presets = calculate_tap_map(config, stage, (1e-4, 1e-9), lambda *values: reports.append(values))
    assert reports == [(done, len(presets) + 1) for done in range(len(presets) + 1)]
    expected = {result.preset: result for result in compare(config, stage)}
    for measured in presets:
        result = expected[measured.preset]
        assert measured.phase == result.phase
        assert measured.dfe_taps == (None if stage != "DFE" else pytest.approx(result.dfe_taps, abs=1e-12))
        eye = preset_statistical_eye(result)
        for target in (1e-4, 1e-9):
            # The voltage steps differ a little, because the comparison calculates the whole eye.
            assert measured.openings[target].height == pytest.approx(smallest_opening(eye, target).height, abs=2e-3)
    same = next(measured for measured in presets if measured.preset in (4, "Q0"))
    assert replace(cell, preset=same.preset) == same


def test_key_ignores_what_has_no_influence():
    same = replace(NRZ, pre_db=2.0, de_db=-3.0, sampling_phase=5, dfe_taps=[0.1, 0.0, 0.0])
    assert tap_map_key(same, "DFE") == tap_map_key(NRZ, "DFE") != tap_map_key(NRZ, "CTLE")
    assert tap_map_key(replace(NRZ, noise_rms=0.03), "DFE") != tap_map_key(NRZ, "DFE")
    same = replace(PAM4, cm1=-0.1, cp1=-0.1, dfe_taps=[0.1, 0.0, 0.0])
    assert tap_map_key(same, "DFE") == tap_map_key(PAM4, "DFE") != tap_map_key(replace(PAM4, cm2=0.02), "DFE")
    assert tap_map_key(replace(PAM4, symbols=-PAM4.symbols), "DFE") != tap_map_key(PAM4, "DFE")


# ---------- Window ----------

BEST = (-0.1, -0.2)


@pytest.fixture
def calls(monkeypatch):
    """Replace the slow calculation. The height falls with the distance from BEST."""
    calls = []

    def calculate(config, stage, targets, report):
        calls.append((config, stage))
        report(0, 1)

        def measure(preset, cm1, cp1):
            height = max(0.0, 1.0 - 4.9 * float(np.hypot(cm1 - BEST[0], cp1 - BEST[1])))
            return MeasuredTaps(
                cm1, cp1, preset, 21, (0.1, 0.05, -0.02) if stage == "DFE" else None,
                {target: SmallestOpening(height if target > 1e-8 else height / 2, 0.0, 1e-9) for target in targets},
            )

        cells = [measure(None, *taps) for taps in map_taps(isinstance(config, NrzSimulationConfig))]
        return cells + [measure(preset, *taps) for preset, taps in map_presets(config).items()]

    monkeypatch.setattr(tap_map_window, "calculate_tap_map", calculate)
    return calls


@pytest.fixture
def win():
    window = PCIeTxEqSimulator()
    window.show()
    window.preset_combo.setCurrentText("Preset 4")
    assert window.cp1_current == 0.0
    yield window
    window.close()
    for item in (window.nrz_tap_map, window.pam4_tap_map):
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
    win.action_tap_map.trigger()
    window = _wait(win.pam4_tap_map if tab else win.nrz_tap_map)
    QApplication.processEvents()
    return window


def _position(window, cm1, cp1):
    return window.plot.mapFromScene(window.plot.getPlotItem().vb.mapViewToScene(QPointF(cm1, cp1)))


def _click(window, cm1, cp1, button=Qt.LeftButton):
    QTest.mouseClick(window.plot.viewport(), button, Qt.NoModifier, _position(window, cm1, cp1))
    QApplication.processEvents()


def _current(window):
    return window.current_mark.getData()[0][0], window.current_mark.getData()[1][0]


def test_map_and_summary(win, calls):
    window = _open(win)
    assert calls[-1][1] == "Channel" and window.image.isVisible()
    assert window.summary.text().split("\n") == [
        "Measured after: Channel, at an error rate of 1e-12",
        "Largest height: 0.5000 at C-1 -0.100, C+1 -0.200. 5 of 202 cells reach at least 90% of it.",
        "178 of 202 cells reach the limit of 0.0375 at 16 GT/s. The width is not checked here.",
        "Best preset: P8, 0.3183", "Current taps: C-1 0.000, C+1 0.000, 0.0000 in the nearest cell",
    ]
    assert (window.best_mark.getData()[0][0], window.best_mark.getData()[1][0]) == BEST
    # The column and row of a cell, a closed eye, and a cell that the limits do not allow.
    assert window.image.image[5, 10] == 0.5 and window.closed_image.image[0, 0] == 0.5
    assert np.isnan(window.image.image[0, 0]) and np.isnan(window.image.image[12, 15])
    assert np.isnan(window.closed_image.image[12, 15]) and np.isnan(window.closed_image.image[5, 10])
    corner = window.image.mapToView(QPointF(5.5, 10.5))
    assert (corner.x(), corner.y()) == pytest.approx(BEST)
    assert [label.toPlainText() for label in window._labels] == [f"P{preset}" for preset in range(11)]

    window.target_combo.setCurrentText("1e-6")
    assert "Largest height: 1.0000" in window.summary.text() and len(calls) == 1
    assert window.color_bar.levels() == (0.0, 1.0) and len(window._labels) == 11


def test_real_calculation(win, monkeypatch):
    monkeypatch.setattr(tap_map, "map_taps", lambda is_nrz: [(0.0, 0.0), (0.0, -0.02), (-0.02, 0.0)])
    for tab in (0, 1):
        window = _open(win, tab)
        assert window.status.text() == "" and "Largest height" in window.summary.text()


def test_hover_reads_cells_and_presets(win, calls):
    window = _open(win)
    scene = window.plot.scene()
    for (cm1, cp1), text in (
        ((-0.104, -0.194), "C-1 -0.100, C+1 -0.200, height 0.5000"),
        ((-0.1658, -0.2494), "P7: C-1 -0.166, C+1 -0.249, height 0.2983"),
        ((-0.24, -0.3), "Move the mouse over the map to read a value."),
    ):
        scene.sigMouseMoved.emit(window.plot.mapToScene(_position(window, cm1, cp1)))
        assert window.pointed.text() == text


def test_click_uses_nrz_taps_without_a_new_calculation(win, calls):
    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    window = _open(win)
    _click(window, -0.1, -0.2, Qt.RightButton)
    assert win.cp1_current == 0.0
    _click(window, -0.1, -0.2)
    assert (win.cm1_current, win.cp1_current) == BEST == _current(window) and len(calls) == 1
    assert win.current_preset == "Custom" and win.control_mode == "tap" and win.sampling_phase_current == 21
    assert win.pre_db_current == pytest.approx(-20 * np.log10(0.8))
    assert win.de_db_current == pytest.approx(20 * np.log10(0.6))
    assert (win.dfe_tap1_current, win.dfe_tap2_current, win.dfe_tap3_current) == (0.1, 0.05, -0.02)
    assert win.slider_cp1["slider"].value() == -200 and not window.is_busy()
    assert "0.5000 in the nearest cell" in window.summary.text()
    assert not win.dfe_hint.is_marked() and win.dfe_hint.tuned == (0.1, 0.05, -0.02)

    _click(window, -0.1658, -0.2494)
    assert win.current_preset == "Preset 7" and win.control_mode == "preset"
    # Two quick clicks are two steps.
    win.undo_history.undo()
    assert win.current_preset == "Custom" and (win.cm1_current, win.cp1_current) == BEST == _current(window)


def test_click_uses_pam4_taps(win, calls):
    win.pam4_slider_cm2["slider"].setValue(42)
    window = _open(win, 1)
    assert "C-2 stays at 0.042" in window.summary.text()
    assert [label.toPlainText() for label in window._labels] == ["Q5", "Q6"]
    _click(window, -0.04, -0.06)
    assert (win.pam4_cm2_current, win.pam4_cm1_current, win.pam4_cp1_current) == (0.042, -0.04, -0.06)
    assert win.gen6_preset_current == "Custom" and list(win.pam4_dfe_taps_current) == [0.0, 0.0, 0.0]
    win.pam4_rx_view_combo.setCurrentText("DFE (Sample Margin)")
    _wait(window)
    _click(window, -0.125, -0.125)
    assert win.gen6_preset_current == "Q6" and win.pam4_dfe_taps_current == [0.1, 0.05, -0.02]
    assert _current(window) == (-0.125, -0.125) and len(calls) == 2


def test_an_old_map_cannot_be_used(win, calls):
    window = _open(win)
    win.slider_noise["slider"].setValue(10)
    assert window.is_busy()
    _click(window, -0.1, -0.2)
    assert win.cp1_current == 0.0
    _wait(window)
    assert len(calls) == 2
    _click(window, -0.1, -0.2)
    assert win.cp1_current == -0.2


def test_slider_moves_the_mark(win, calls):
    for tab, name in ((0, "slider_cp1"), (1, "pam4_slider_cp1")):
        window = _open(win, tab)
        slider = getattr(win, name)["slider"]
        slider.setSliderDown(True)
        slider.setValue(-70)
        assert _current(window) == (0.0, -0.07) and not window.is_busy()
        slider.setSliderDown(False)
    assert len(calls) == 2


def test_closed_everywhere_and_error(win, monkeypatch):
    def calculate(config, stage, targets, report):
        if config.noise_rms > 0.0:
            raise ValueError("broken")
        closed = {target: SmallestOpening(0.0, 0.0, 0.1) for target in targets}
        return [MeasuredTaps(*taps, None, 16, None, closed) for taps in map_taps(True)]

    monkeypatch.setattr(tap_map_window, "calculate_tap_map", calculate)
    window = _open(win)
    assert "closed everywhere" in window.summary.text() and not window.best_mark.isVisible()
    win.slider_noise["slider"].setValue(10)
    _wait(window)
    assert window.status.text() == "ValueError: broken" and window.summary.text() == ""
    assert not window.image.isVisible() and window._labels == []
    _click(window, -0.1, -0.2)
    assert win.cp1_current == 0.0
