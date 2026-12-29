"""How much of the eye width each type of jitter takes, and the window that shows it."""

import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq import statistical_eye
from pcie_eq.auto_tune import auto_sampling_phase
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.impairments import MAX_DCD_UI, MAX_DJ_UI
from pcie_eq.jitter_breakdown import (
    ALL_TYPES, BREAKDOWN, DETERMINISTIC, DUTY_CYCLE, NO_JITTER, RANDOM, breakdown_key, calculate_jitter_breakdown,
    total_jitter,
)
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.pipeline import run_simulation
from pcie_eq.statistical_eye import calculate_statistical_eye

RNG = np.random.RandomState(1)
NRZ = NrzSimulationConfig(symbols=2.0 * RNG.randint(0, 2, 512) - 1, pre_db=0.0, de_db=0.0, noise_rms=0.01)
PAM4 = Pam4SimulationConfig(symbols=RNG.choice([-1, -1 / 3, 1 / 3, 1.0], 512), channel_alpha=0.25, noise_rms=0.002)
JITTER = dict(jitter_rms=0.01, jitter_dj=0.08, jitter_dcd=0.04)
LOSSLESS = replace(NRZ, channel=ChannelConfig(mode="none"), noise_rms=0.0, sampling_phase=15)


# ---------- Calculation ----------

def test_total_jitter_has_the_factors_of_the_dual_dirac_formula():
    config = replace(NRZ, **JITTER)
    total, factor = total_jitter(config, 1e-12)
    assert factor == pytest.approx(14.069, abs=0.001)
    assert total == pytest.approx(0.08 + 0.04 + 14.069 * 0.01, abs=1e-5)
    assert total_jitter(config, 1e-6)[1] == pytest.approx(9.507, abs=0.001)


@pytest.mark.parametrize("target", [1e-6, 1e-12])
def test_without_a_channel_the_eye_loses_the_total_jitter(target):
    config = replace(LOSSLESS, **JITTER)
    eyes = calculate_jitter_breakdown(config, "Channel", (target,))
    width = {kind: eye.opening(0, target).width_ui for kind, eye in eyes.items()}
    assert list(eyes) == list(BREAKDOWN) and width[NO_JITTER] == pytest.approx(1.0, abs=0.004)
    lost = {kind: width[NO_JITTER] - value for kind, value in width.items()}
    assert lost[DETERMINISTIC] == pytest.approx(0.08, abs=0.004)
    assert lost[DUTY_CYCLE] == pytest.approx(0.04, abs=0.004)
    # Only half of the bits have an edge, and each side has half of the DJ and DCD, so the eye loses a little less.
    assert total_jitter(config, target)[0] - 0.015 < lost[ALL_TYPES] <= total_jitter(config, target)[0]


@pytest.mark.parametrize("config, stage", [
    (replace(NRZ, **JITTER), "CTLE"), (replace(PAM4, jitter_rms=0.005, jitter_dj=0.03, jitter_dcd=0.02), "Channel"),
])
def test_each_eye_has_one_type_at_the_phase_of_all(config, stage):
    is_nrz = config.noise_rms == 0.01
    phase = config.sampling_phase if is_nrz else run_simulation(config).t_center_phase
    target = 1e-12 if is_nrz else 1e-6
    eyes = calculate_jitter_breakdown(config, stage, (target,))
    off = dict.fromkeys(JITTER, 0.0)
    for kind, field in ((NO_JITTER, None), (RANDOM, "jitter_rms"), (DETERMINISTIC, "jitter_dj"), (DUTY_CYCLE, "jitter_dcd")):
        kept = {**off, **({field: getattr(config, field)} if field else {})}
        plain = calculate_statistical_eye(replace(config, **kept), stage, phase)
        for index in range(len(plain.errors)):
            fine = eyes[kind].opening(index, target)
            assert fine.height == pytest.approx(plain.opening(index, target).height, abs=0.002) and fine.height > 0.0
            # The usual eye has steps of 1/32 UI, and is interpolated between them.
            assert fine.width_ui == pytest.approx(plain.opening(index, target).width_ui, abs=1 / 32)
    widths = {kind: eye.opening(0, target).width_ui for kind, eye in eyes.items()}
    assert widths[ALL_TYPES] < min(widths[RANDOM], widths[DETERMINISTIC], widths[DUTY_CYCLE]) < widths[NO_JITTER]


def test_types_that_are_off_need_no_calculation(monkeypatch):
    calls, steps = [], []

    def calculate(config, *args, **kwargs):
        calls.append((config.jitter_rms, config.jitter_dj, config.jitter_dcd))
        return object()

    monkeypatch.setattr("pcie_eq.jitter_breakdown.calculate_statistical_eye", calculate)
    eyes = calculate_jitter_breakdown(replace(NRZ, jitter_dj=0.05), "CTLE", (), lambda *step: steps.append(step))
    assert calls == [(0.0, 0.0, 0.0), (0.0, 0.05, 0.0)]
    assert eyes[RANDOM] is eyes[DUTY_CYCLE] is eyes[NO_JITTER] and eyes[ALL_TYPES] is eyes[DETERMINISTIC]
    assert steps == [(done, 5) for done in range(5)]


def test_key_depends_on_the_taps_only_after_the_dfe():
    other = replace(NRZ, dfe_taps=[0.1, 0.0, 0.0])
    assert breakdown_key(NRZ, "CTLE") == breakdown_key(other, "CTLE")
    assert breakdown_key(NRZ, "DFE") != breakdown_key(other, "DFE")
    assert breakdown_key(NRZ, "CTLE") != breakdown_key(replace(NRZ, jitter_dcd=0.01), "CTLE")


@pytest.mark.parametrize("phase", [3, 28])
def test_both_ends_of_the_eye_count_at_every_phase(phase):
    """Near one edge, the other one is almost 1 UI away."""
    config = replace(LOSSLESS, sampling_phase=phase, jitter_dj=0.08, jitter_dcd=0.04)
    eyes = calculate_jitter_breakdown(config, "Channel", (1e-12,))
    width = {kind: eye.opening(0, 1e-12).width_ui for kind, eye in eyes.items()}
    assert width[NO_JITTER] == pytest.approx(1.0, abs=0.004)
    assert width[ALL_TYPES] == pytest.approx(0.88, abs=0.008)


def test_exact_targets_only_add_times(monkeypatch):
    config = replace(NRZ, **JITTER)
    plain = calculate_statistical_eye(config, "CTLE")
    exact = calculate_statistical_eye(config, "CTLE", exact_targets=(1e-6, 1e-12))
    same = np.isin(exact.offset_ui, plain.offset_ui)
    assert same.sum() == plain.offset_ui.size < exact.offset_ui.size
    for target in (1e-6, 1e-12):
        assert exact.opening(0, target).height == pytest.approx(plain.opening(0, target).height, abs=0.002)
    # Twice as many steps change the width by less than the smallest step.
    monkeypatch.setattr(statistical_eye, "_HALVINGS", 7)
    finer = calculate_statistical_eye(config, "CTLE", exact_targets=(1e-6, 1e-12))
    for target in (1e-6, 1e-12):
        assert exact.opening(0, target).width_ui == pytest.approx(finer.opening(0, target).width_ui, abs=1 / 256)


@pytest.mark.parametrize("change", [{"jitter_dj": 0.15}, {"jitter_dcd": 0.15}])
def test_automatic_phase_keeps_its_distance_from_the_edges(change):
    """Without a channel every phase inside the bit is equal, so only the reach of the edges decides."""
    slow = replace(NRZ, channel_alpha=0.05)
    config = replace(slow, **change)
    for stage in ("CTLE", "DFE"):
        chosen, before = (
            calculate_statistical_eye(replace(config, sampling_phase=auto_sampling_phase(source, stage)), stage,
                                      only_sampling_point=True).opening(0, 1e-12).height
            for source in (config, slow)
        )
        assert chosen > 0.0 and chosen >= before - 0.01


# ---------- Window ----------

@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def win(qapp):
    window = PCIeTxEqSimulator()
    window.show()
    yield window
    window.close()
    for item in (window.nrz_jitter, window.pam4_jitter):
        _wait(item)


def _wait(window):
    end = time.monotonic() + 60
    while window.is_busy():
        assert time.monotonic() < end, "The calculation did not finish."
        QApplication.processEvents()
        time.sleep(0.002)


def _open(win, tab=0):
    win.tabs.setCurrentIndex(tab)
    win.action_jitter_breakdown.trigger()
    window = win.pam4_jitter if tab else win.nrz_jitter
    _wait(window)
    return window


def _row(window, row):
    return [window.table.item(row, column).text() for column in range(4)]


def _set_jitter(win, prefix, values):
    for name, value in zip(("jitter", "dj", "dcd"), values):
        getattr(win, f"{prefix}slider_{name}")["slider"].setValue(value)


@pytest.mark.parametrize("tab, prefix", [(0, ""), (1, "pam4_")])
def test_window_shows_the_calculated_widths_of_the_shown_tab(win, tab, prefix):
    getattr(win, f"{prefix}slider_alpha")["slider"].setValue(250)
    _set_jitter(win, prefix, (5, 40, 20))
    window = _open(win, tab)
    assert window.isVisible() and not (win.nrz_jitter if tab else win.pam4_jitter).isVisible()
    target = 1e-6 if tab else 1e-12
    config = win.pam4_config() if tab else win.nrz_config()
    eyes = calculate_jitter_breakdown(config, "Channel", (1e-4, 1e-6, 1e-9, 1e-12))
    widths = [min(eye.opening(index, target).width_ui for index in range(len(eye.errors))) for eye in eyes.values()]
    assert _row(window, 0) == ["No jitter", "", f"{widths[0]:.3f} UI", ""]
    for row, (name, setting) in enumerate((
        ("RJ only", "0.005 UI RMS"), ("DJ only", "0.040 UI p-p"), ("DCD only", "0.020 UI p-p"), ("All together", ""),
    ), start=1):
        assert _row(window, row) == [name, setting, f"{widths[row]:.3f} UI", f"{widths[0] - widths[row]:.3f} UI"]
    total = total_jitter(config, target)[0]
    assert f"RJ = {total:.3f} UI" in window.summary.text() and "The eye loses" in window.summary.text()
    assert not window.head.answer.has_nothing and window.plot.isVisible()


def test_window_follows_the_settings_the_target_and_the_unit(win):
    window = _open(win)
    assert window.head.answer.has_nothing and window.plot.isHidden() and window.table.isHidden()
    assert [_row(window, row)[3] for row in range(1, 5)] == ["0.000 UI"] * 4
    win.slider_dj["slider"].setValue(60)
    assert window.is_busy()
    _wait(window)
    assert not window.head.answer.has_nothing and window.plot.isVisible()
    assert _row(window, 2)[3] == _row(window, 4)[3] != "0.000 UI" and _row(window, 1)[3] == "0.000 UI"
    result = window.result
    win.slider_jitter["slider"].setValue(10)
    _wait(window)
    assert window.result is not result
    # RJ takes more at a lower error rate, and nothing is calculated again for that.
    strict, result = _row(window, 1)[3], window.result
    window.target_combo.setCurrentText("1e-4")
    assert not window.is_busy() and window.result is result and _row(window, 1)[3] < strict
    win.units.use_physical(True)
    win.units.redraw()
    assert _row(window, 1)[1] == "0.63 ps (0.010 UI) RMS"
    win.units.use_physical(False)


def test_closed_eyes_have_no_lost_width(win):
    win.slider_alpha["slider"].setValue(80)
    _set_jitter(win, "", (100, 0, 0))
    window = _open(win)
    assert _row(window, 1)[2:] == ["closed", ""] and _row(window, 0)[2] != "closed"
    assert window.summary.text().endswith("All types together close the eye.")
    win.slider_noise["slider"].setValue(200)
    _wait(window)
    assert _row(window, 0)[2] == "closed"
    assert window.summary.text().endswith("The eye is closed even without jitter.")


# ---------- Controls ----------

@pytest.mark.parametrize("prefix", ["", "pam4_"])
def test_controls_and_reset(win, prefix):
    edit_changed = win.on_pam4_edit_change if prefix else win.on_edit_change
    for name, limit in (("dj", MAX_DJ_UI), ("dcd", MAX_DCD_UI)):
        row = getattr(win, f"{prefix}slider_{name}")
        assert row["slider"].maximum() == limit * 1000
        for text, value in (("0.0255", 0.0255), ("9", limit), ("-1", 0.0), ("x", 0.0), ("0.05", 0.05)):
            row["edit"].setText(text)
            edit_changed(name)
            assert getattr(win, f"{prefix}jitter_{name}_current") == value
    config = win.pam4_config() if prefix else win.nrz_config()
    other = win.nrz_config() if prefix else win.pam4_config()
    assert (config.jitter_dj, config.jitter_dcd) == (0.05, 0.05) and (other.jitter_dj, other.jitter_dcd) == (0.0, 0.0)
    (win.btn_pam4_reset_channel.click if prefix else win.action_reset_channel.trigger)()
    assert (getattr(win, f"{prefix}slider_dj")["edit"].text(), getattr(win, f"{prefix}slider_dcd")["edit"].text()) == (
        "0.000", "0.000",
    )
    config = win.pam4_config() if prefix else win.nrz_config()
    assert (config.jitter_dj, config.jitter_dcd) == (0.0, 0.0)


def test_file_of_version_16_gives_the_same_eyes(win):
    """The file and the heights come from the last version without DJ and DCD."""
    _set_jitter(win, "", (0, 50, 50))
    _set_jitter(win, "pam4_", (0, 50, 50))
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v16.json"))
    assert (win.jitter_rms_current, win.jitter_dj_current, win.jitter_dcd_current) == (0.012, 0.0, 0.0)
    assert (win.pam4_jitter_rms_current, win.pam4_jitter_dj_current, win.pam4_jitter_dcd_current) == (0.006, 0.0, 0.0)
    assert win.eye_metrics["eye_height"] == pytest.approx(1.007229523816501, abs=1e-12)
    assert win.pam4_eye_metrics["minimum_eye"] == pytest.approx(0.46790579103612107, abs=1e-12)
