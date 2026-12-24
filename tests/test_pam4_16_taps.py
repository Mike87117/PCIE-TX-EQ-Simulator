"""The 16-tap DFE of the PAM4 tab: limits of the PCIe 6.0 reference receiver, results, and controls."""

import json
from dataclasses import replace

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.auto_tune import auto_pam4_dfe_taps, auto_receiver
from pcie_eq.cursors import ideal_pam4_dfe_taps
from pcie_eq.eq_search import search_key
from pcie_eq.gui.channel_menu import REFLECTION, build_reflection_channel
from pcie_eq.gui.preset_table import dfe_taps_text
from pcie_eq.models import Pam4SimulationConfig
from pcie_eq.pcie6_dfe import PCIE6_TAPS, limit_pcie6_taps, pcie6_tap_ratios
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import compare_pam4_presets, smallest_opening
from pcie_eq.statistical_eye import calculate_statistical_eye
from pcie_eq.sweep import NOISE, make_sweep, sweep_key
from pcie_eq.tap_map import tap_map_key

SYMBOLS = np.random.RandomState(4).choice([-1.0, -1 / 3, 1 / 3, 1.0], 512)
NONE = [0.0] * PCIE6_TAPS
# With a level of 1 at 0.4 V, and no tap above 0.5.
LARGEST = np.array([0.5, 0.5] + [0.3125] * 4 + [0.1] * 10)


def _config(strength=0.2, delay=4, alpha=0.08, taps=NONE, **settings):
    return Pam4SimulationConfig(
        symbols=SYMBOLS, channel=build_reflection_channel(alpha, strength, delay * 32), dfe_taps=list(taps), **settings
    )


def _height(config):
    tuned = auto_receiver(config, "DFE")
    phase = run_simulation(tuned).t_center_phase
    eye = calculate_statistical_eye(tuned, "DFE", phase, only_sampling_point=True)
    return smallest_opening(eye, 1e-6).height


# ---------- Limits ----------

def test_the_published_sum():
    """|d1| + |d2| + 0.85 |d3| + 0.60 |d4| + 0.25 |d5| + 0.10 |d6| + 0.05 (|d7| + ... + |d16|), over the main cursor."""
    taps = np.zeros(16)
    for index, weight in enumerate([1, 1, 0.85, 0.6, 0.25, 0.1] + [0.05] * 10):
        one = taps.copy()
        one[index] = -0.2
        assert pcie6_tap_ratios(one, -0.4) == pytest.approx((0.5 * (index == 0), 0.5 * weight))


def test_taps_within_the_limits_stay():
    taps = np.array([0.2, -0.1, 0.05, 0.1, 0.0, -0.02] + [0.03] * 10)
    assert limit_pcie6_taps(taps, 0.8, 0.5) == pytest.approx(taps, abs=1e-12)


def test_each_limit():
    alone = np.eye(16)
    assert limit_pcie6_taps(alone, np.full(16, 5.0), 0.5).diagonal() == pytest.approx(LARGEST)
    assert limit_pcie6_taps(-alone[0], 0.4, 0.5)[0] == pytest.approx(-0.55 * 0.4)
    # Every tap is reduced by the same amount times its weight: here by 0.1 for the first two, and 0.06 for the fourth.
    taps = np.zeros(16)
    taps[[0, 1, 3]] = 0.2, 0.3, 0.1
    limited = limit_pcie6_taps(taps, 0.324 / 0.85, 0.5)
    assert limited[[0, 1, 3]] == pytest.approx([0.1, 0.2, 0.04], abs=1e-6) and pcie6_tap_ratios(limited, 0.324 / 0.85)[1] <= 0.85


def test_no_allowed_taps_are_closer():
    rng = np.random.RandomState(7)
    wanted, mains = rng.normal(size=(40, 16)) * 0.3, rng.uniform(-1.0, 1.0, 40)
    limited = limit_pcie6_taps(wanted, mains, 0.5)
    for taps, main, found in zip(wanted, mains, limited):
        assert found == pytest.approx(limit_pcie6_taps(taps, main, 0.5))
        first, weighted = pcie6_tap_ratios(found, main)
        assert first <= 0.55 + 1e-9 and weighted <= 0.85 + 1e-9 and (np.abs(found) <= LARGEST + 1e-9).all()
        for _ in range(50):
            other = np.clip(found + rng.normal(size=16) * 0.02, -LARGEST, LARGEST)
            first, weighted = pcie6_tap_ratios(other, main)
            if first <= 0.55 and weighted <= 0.85:
                assert np.sum((other - taps) ** 2) >= np.sum((found - taps) ** 2) - 1e-9


# ---------- Results ----------

def test_sixteen_taps_remove_a_reflection_that_three_cannot():
    clean = _height(_config(strength=0.0, taps=NONE[:3]))
    assert _height(_config(taps=NONE[:3])) < 0.5 * clean
    assert _height(_config()) == pytest.approx(clean, abs=0.02)
    # Tap 8 may only have a part of this size, and tap 20 does not exist.
    assert 0.5 * clean < _height(_config(delay=8)) < 0.8 * clean
    assert _height(_config(delay=20)) == pytest.approx(_height(_config(delay=20, taps=NONE[:3])), abs=0.005)


def test_auto_keeps_the_number_of_taps_and_the_limits():
    config = _config(strength=0.3, delay=1, alpha=0.02)
    assert len(auto_pam4_dfe_taps(replace(config, dfe_taps=NONE[:3]))) == 3
    taps = auto_pam4_dfe_taps(config)
    assert len(taps) == PCIE6_TAPS and taps == [round(tap, 3) for tap in taps]
    assert (np.abs(taps) <= LARGEST).all()
    for result in compare_pam4_presets(config, "DFE"):
        assert len(result.dfe_taps) == PCIE6_TAPS


def test_rounding_never_exceeds_a_limit():
    reached = 0
    for main in np.linspace(0.2, 0.8, 40):
        cursors = {0: main, **{k: 0.7 * main * 0.77 ** k for k in range(1, 17)}}
        first, weighted = pcie6_tap_ratios(ideal_pam4_dfe_taps(cursors, 16), main)
        assert first <= 0.55 and weighted <= 0.85
        reached += weighted > 0.83
    assert reached > 30


def test_the_phase_is_for_the_number_of_taps():
    """Three taps leave the reflection, so they can need another phase than sixteen."""
    phases = [
        run_simulation(replace(_config(strength=0.3, delay=8, taps=NONE[:count]), phase_stage="DFE")).t_center_phase
        for count in (3, 16)
    ]
    assert phases[0] != phases[1]


def test_keys_see_the_number_of_taps():
    three, sixteen = _config(taps=NONE[:3]), _config()
    other = _config(taps=[0.1] * 16)
    for key in (
        lambda config: search_key(config, 1e-6),
        lambda config: tap_map_key(config, "DFE"),
        lambda config: sweep_key(make_sweep(NOISE, config, None), "DFE", True),
    ):
        assert key(three) != key(sixteen) == key(other)
    assert tap_map_key(three, "CTLE") == tap_map_key(sixteen, "CTLE")


def test_table_text():
    assert dfe_taps_text((0.1, -0.2, 0.0)) == "0.100 / -0.200 / 0.000"
    assert dfe_taps_text((0.1, -0.2, 0.0, 0.3)) == "0.100 / -0.200 / 0.000 / ..."


# ---------- Controls ----------

@pytest.fixture
def win():
    QApplication.instance() or QApplication([])
    window = PCIeTxEqSimulator()
    window.tabs.setCurrentWidget(window.pam4_tab)
    window.show()
    window.pam4_channel_menu.combo.setCurrentText(REFLECTION)
    window.pam4_channel_menu.strength_row["slider"].setValue(200)
    window.pam4_channel_menu.delay_row["edit"].setText("4")
    window.pam4_channel_menu.delay_row["edit"].committed.emit()
    window.undo_history.record()
    yield window
    window.close()


def test_choosing_sixteen_taps(win):
    win.pam4_slider_dfe[0]["slider"].setValue(50)
    closed = win.pam4_eye_metrics["minimum_eye"]
    assert win.pam4_more_taps_label.isHidden()
    win.pam4_rx_view_combo.setCurrentIndex(0)
    win.pam4_tap_count_combo.setCurrentIndex(1)
    # The tap that was set by hand stays, and the others are automatic.
    taps = win.pam4_dfe_taps_current
    assert taps[:3] == [0.05, 0.0, 0.0] and taps[3:] == auto_pam4_dfe_taps(win.pam4_config())[3:] and taps[3] > 0.1
    assert win.pam4_rx_stage() == "DFE" and win.pam4_eye_metrics["minimum_eye"] > closed + 0.1
    label = win.pam4_more_taps_label
    assert label.isVisible() and f"{taps[3]:.3f}" in label.text() and "at most 0.85" in label.text()
    assert "Over" not in label.text()

    # The sliders of the first three keep the others.
    win.pam4_slider_dfe[0]["slider"].setValue(500)
    win.pam4_slider_dfe[1]["edit"].setText("0.4")
    win.pam4_slider_dfe[1]["edit"].committed.emit()
    assert win.pam4_dfe_taps_current == [0.5, 0.4, 0.0, *taps[3:]] and "Over the limit" in label.text()
    win.pam4_rx_view_combo.setCurrentIndex(1)
    assert "limits" not in label.text()

    win.pam4_tap_count_combo.setCurrentIndex(0)
    assert win.pam4_dfe_taps_current == [0.5, 0.4, 0.0] and label.isHidden()
    win.pam4_tap_count_combo.setCurrentIndex(1)
    win.btn_pam4_reset_rx.click()
    assert win.pam4_dfe_taps_current == [0.0] * 3 and win.pam4_tap_count_combo.currentIndex() == 0


def test_automatic_taps_stay_automatic(win):
    win.btn_pam4_auto_dfe.click()
    for index, count in ((1, 16), (0, 3)):
        win.pam4_tap_count_combo.setCurrentIndex(index)
        assert win.pam4_dfe_taps_current == auto_pam4_dfe_taps(win.pam4_config())
        assert len(win.pam4_dfe_taps_current) == count and win.pam4_dfe_hint.is_auto_result()


def test_the_auto_button_marks_outdated_later_taps(win):
    win.pam4_tap_count_combo.setCurrentIndex(1)
    hint = win.pam4_dfe_hint
    win.pam4_slider_dfe[0]["slider"].setValue(120)
    hint.check()
    assert not hint.is_marked()
    win.pam4_channel_menu.strength_row["slider"].setValue(100)
    hint.check()
    assert hint.is_marked() and "4 to 16" in win.btn_pam4_auto_dfe.toolTip()
    win.btn_pam4_auto_dfe.click()
    hint.check()
    assert not hint.is_marked()
    win.pam4_tap_count_combo.setCurrentIndex(0)
    win.pam4_slider_dfe[0]["slider"].setValue(200)
    win.pam4_channel_menu.strength_row["slider"].setValue(200)
    hint.check()
    assert not hint.is_marked()


def test_undo_and_file(win, tmp_path):
    win.pam4_slider_dfe[0]["slider"].setValue(50)
    win.pam4_tap_count_combo.setCurrentIndex(1)
    taps, path = list(win.pam4_dfe_taps_current), tmp_path / "taps.json"
    win.save_settings(str(path))
    win.undo_history.undo()
    assert win.pam4_dfe_taps_current == [0.05, 0.0, 0.0] and win.pam4_tap_count_combo.currentIndex() == 0
    win.undo_history.redo()
    assert win.pam4_dfe_taps_current == taps and win.pam4_tap_count_combo.currentIndex() == 1
    win.pam4_tap_count_combo.setCurrentIndex(0)
    win.load_settings(str(path))
    assert win.pam4_dfe_taps_current == taps and win.pam4_tap_count_combo.currentIndex() == 1
    assert len(json.loads(path.read_text(encoding="utf-8"))["pam4"]["dfe_taps"]) == PCIE6_TAPS


def test_a_compared_preset_applies_all_taps(win):
    win.pam4_tap_count_combo.setCurrentIndex(1)
    _, results = win.compare_pam4_presets_now()
    win.apply_compared_pam4_preset(results[4])
    assert win.pam4_dfe_taps_current == list(results[4].dfe_taps) and win.gen6_preset_current == "Q4"
    assert win.pam4_eye_metrics["minimum_eye"] == results[4].eye
