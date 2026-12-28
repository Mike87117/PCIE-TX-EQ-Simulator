"""Error bursts of the PAM4 DFE: published results, agreement with the other calculations, and the window."""

import time
from dataclasses import replace
from statistics import NormalDist

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq import error_bursts
from pcie_eq.auto_tune import auto_pam4_dfe_taps
from pcie_eq.crosstalk import NEAR_END, Crosstalk
from pcie_eq.error_bursts import (
    BLOCK, Bursts, ErrorBursts, burst_key, calculate_error_bursts, decode_precoding, find_bursts, follow_wrong_decisions,
)
from pcie_eq.gui import error_burst_window
from pcie_eq.impairments import add_receiver_noise
from pcie_eq.models import Pam4SimulationConfig
from pcie_eq.pam4_rx import NOMINAL_THRESHOLDS, PAM4_LEVELS, apply_pam4_dfe
from pcie_eq.reference_ctle import ReferenceCtle
from pcie_eq.rx_eq import apply_ctle

LEVELS = np.array(PAM4_LEVELS)
SYMBOLS = np.random.RandomState(1).choice(PAM4_LEVELS, 512)


# ---------- Bursts and precoding ----------

def test_find_bursts():
    wrong = np.array([1, 0, 1, 0, 0, 0, 1, 1, 0, 0, 1, 0], dtype=bool)
    assert [part.tolist() for part in find_bursts(wrong, 3)] == [[2, 3], [3, 5]]
    assert [part.tolist() for part in find_bursts(wrong, 1)] == [[1, 1, 2, 1], [1, 1, 2, 1]]
    assert [part.tolist() for part in find_bursts(wrong, 4)] == [[5], [11]]
    assert [part.size for part in find_bursts(np.zeros(5, dtype=bool), 3)] == [0, 0]


def test_precoding():
    data = np.random.RandomState(2).randint(4, size=60)
    sent, before = [], 0
    for symbol in data:
        before = (symbol - before) % 4
        sent.append(before)
    assert decode_precoding(sent).tolist() == data.tolist()

    # IEEE 802.3ck, zhang_3ck_01a_0918, pages 6 and 7: errors that alternate cancel, except at both ends. Others do not.
    for errors, wrong in (([1, -1, 1, -1, 1, -1], [20, 26]), ([1, 1, 1], [20, 21, 22, 23]), ([1, 0, -1], [20, 21, 22, 23])):
        decided = np.array(sent)
        decided[20:20 + len(errors)] += errors
        assert np.flatnonzero(decode_precoding(decided) != data).tolist() == wrong


@pytest.mark.parametrize("taps", [[0.4, -0.2, 0.1], [0.0, 0.0, 0.0], [0.5, 0.3] + [0.1, -0.1] * 7])
def test_following_wrong_decisions_equals_deciding_every_symbol(taps):
    random = np.random.RandomState(3)
    sent = random.randint(4, size=20_000)
    clean = LEVELS[sent] + random.normal(0, 0.2, sent.size)
    received = clean.copy()
    for delay, tap in enumerate(taps, start=1):
        received[delay:] += tap * LEVELS[sent[:-delay]]
    _, expected = apply_pam4_dfe(received, taps, NOMINAL_THRESHOLDS)
    decided = follow_wrong_decisions(clean, sent, taps, NOMINAL_THRESHOLDS[::-1])
    assert np.count_nonzero(expected != sent) > 1000
    np.testing.assert_array_equal(decided, expected)


# ---------- Agreement with other results ----------

@pytest.mark.parametrize("taps, plain, precoded", [
    ([0.30], 1.0556, 2.0051), ([0.60], 2.4126, 2.0049), ([1.00], 4.0227, 2.0047),
    ([0.0, 1.00], 4.0942, 8.0124), ([0.0, 0.0, 1.00], 4.0351, 8.0235),
])
def test_published_error_rates(taps, plain, precoded, monkeypatch):
    """IEEE 802.3ck, zhang_3ck_01a_0918, cases 4a and 4c. All have a rate of 1.005e-4 with correct feedback."""
    monkeypatch.setattr(error_bursts, "ENOUGH_BURSTS", 10 ** 9)
    base = 1.005e-4
    sigma = (1 / 3) / NormalDist().inv_cdf(1 - base / 1.5)
    random = np.random.RandomState(4)

    def blocks():
        while True:
            sent = random.randint(4, size=2 ** 19)
            yield LEVELS[sent] + random.standard_normal(sent.size) * sigma, sent

    count, *found = error_bursts._count_errors(blocks(), taps, NOMINAL_THRESHOLDS, 2 ** 23, lambda done, total: None)
    ideal, real, coded = (bursts.symbol_errors for bursts in found)
    assert ideal / count == pytest.approx(base, rel=0.1)
    assert real / ideal == pytest.approx(plain / 1.005, rel=0.1)
    assert coded / ideal == pytest.approx(precoded / 1.005, rel=0.1)


@pytest.mark.parametrize("settings", [
    {"noise_rms": 0.1}, {"noise_rms": 0.08, "ctle_gain": 0.6},
    {"noise_rms": 0.06, "cm1": -0.1, "cp1": -0.05, "channel_alpha": 0.05},
    {"noise_rms": 0.03, "crosstalk": Crosstalk(NEAR_END, 0.1), "channel_alpha": 0.03, "ctle_gain": 0.8},
    {"noise_rms": 0.02, "jitter_rms": 0.08, "cm1": -0.2, "channel_alpha": 0.08},
    {"noise_rms": 0.03, "jitter_rms": 0.05, "cm2": 0.04, "cm1": -0.1, "cp1": -0.05, "channel_alpha": 0.045},
    {"noise_rms": 0.04, "jitter_rms": 0.02, "jitter_dj": 0.15, "jitter_dcd": 0.15, "cm1": -0.1, "channel_alpha": 0.06},
    {"noise_rms": 0.06, "jitter_dj": 0.1, "cm1": -0.1, "channel_alpha": 0.06},
], ids=["noise", "CTLE", "TX", "crosstalk", "jitter", "three TX taps", "DJ and DCD", "DJ only"])
def test_correct_feedback_has_the_rate_of_the_statistical_eye(settings):
    config = Pam4SimulationConfig(symbols=SYMBOLS, phase_stage="DFE", **settings)
    config = replace(config, dfe_taps=auto_pam4_dfe_taps(config))
    result = calculate_error_bursts(config, 6_000_000)
    assert result.ideal.symbol_errors > 2000
    assert result.ideal.symbol_errors / result.symbols == pytest.approx(result.calculated_rate, rel=0.07)


def test_noise_of_neighboring_samples_is_related_as_after_the_ctle():
    ctle = ReferenceCtle("64 GT/s", -10)
    config = Pam4SimulationConfig(symbols=SYMBOLS, noise_rms=0.1, reference_ctle=ctle)
    receiver = error_bursts._Receiver(config, 16, 2 ** 14)
    receiver.gain = receiver.gain * 0.0
    random = np.random.RandomState(5)
    samples = np.concatenate([receiver.block(random)[0] for _ in range(12)])
    wave = apply_ctle(add_receiver_noise(np.zeros(32 * 200_000), 0.1), 0.0, 0.08, ctle, 32)[640::32]

    def related(values):
        return [np.mean(values[:len(values) - lag] * values[lag:]) for lag in (0, 1, 2)]

    values = np.array(related(samples)) / related(samples)[0]
    assert related(samples)[0] == pytest.approx(related(wave)[0], rel=0.02)
    assert values == pytest.approx(np.array(related(wave)) / related(wave)[0], abs=0.01)
    assert abs(values[1]) > 0.05


def test_result_is_repeatable_and_ends_after_many_errors():
    config = Pam4SimulationConfig(symbols=SYMBOLS, noise_rms=0.12, dfe_taps=[0.1, 0.0, 0.0])
    steps = []
    first = calculate_error_bursts(config, 50 * BLOCK, lambda done, total: steps.append((done, total)))
    second = calculate_error_bursts(replace(config, phase_stage="DFE"), 50 * BLOCK)
    assert first.plain.sizes.tolist() == second.plain.sizes.tolist() and first.symbols == second.symbols < 50 * BLOCK
    assert first.plain.sizes.size >= error_bursts.ENOUGH_BURSTS
    assert first.plain.sizes.sum() == first.plain.symbol_errors <= first.plain.bit_errors
    assert steps[:3] == [(0, 50 * BLOCK), (0, 50 * BLOCK), (BLOCK, 50 * BLOCK)]
    assert calculate_error_bursts(replace(config, noise_rms=0.0), BLOCK + 1).symbols == 2 * BLOCK


def test_key():
    config = Pam4SimulationConfig(symbols=SYMBOLS)
    key = burst_key(config, 10)
    assert key == burst_key(replace(config, symbols=SYMBOLS.copy(), phase_stage="DFE"), 10)
    assert key != burst_key(config, 20) and key != burst_key(replace(config, dfe_taps=[0.0] * 16), 10)
    assert key != burst_key(replace(config, noise_rms=0.01), 10)


# ---------- Window ----------

def _wait(window):
    end = time.monotonic() + 20
    while window.is_busy():
        QApplication.processEvents()
        time.sleep(0.002)
        assert time.monotonic() < end
    return window


def _bursts(sizes, lengths):
    return Bursts(sum(sizes), sum(sizes), np.array(sizes, dtype=int), np.array(lengths, dtype=int))


@pytest.fixture
def calls(monkeypatch):
    calls = []

    def calculate(config, count, report):
        calls.append((config, count))
        if config.noise_rms == 0.0:
            return ErrorBursts(count, 3e-14, *[_bursts([], [])] * 3)
        return ErrorBursts(
            10 ** 6, 2e-6, _bursts([1, 1], [1, 1]), _bursts([1, 4], [1, 6]), _bursts([2, 2], [2, 7]),
        )

    monkeypatch.setattr(error_burst_window, "calculate_error_bursts", calculate)
    return calls


@pytest.fixture
def win():
    QApplication.instance() or QApplication([])
    window = PCIeTxEqSimulator()
    window.show()
    yield window
    window.close()
    _wait(window.pam4_error_bursts)


def _row(window, row):
    return [window.table.item(row, column).text() for column in range(window.table.columnCount())]


def _points(line):
    x, _ = line.getData()
    return 0 if x is None else len(x)


def test_window_without_errors(win, calls):
    win.action_error_bursts.trigger()  # Also from the NRZ tab.
    window = _wait(win.pam4_error_bursts)
    assert window.isVisible() and calls[-1][1] == 10 ** 7
    assert _row(window, 1) == ["Real feedback", "none", "none", "0", "", ""]
    assert window.summary.text().split("\n") == [
        "10,000,000 symbols simulated.",
        "No wrong decision was seen. Calculated symbol error rate with correct feedback, from the statistical eye: "
        "3.0e-14.",
    ]
    assert _points(window.lines[0][1]) == 0


def test_window_with_errors(win, calls):
    win.tabs.setCurrentWidget(win.pam4_tab)
    win.pam4_slider_noise["slider"].setValue(50)
    win.on_error_bursts()
    window = _wait(win.pam4_error_bursts)
    assert _row(window, 0) == ["Correct feedback", "2.00e-06", "1.00e-06", "2", "1.00", "1"]
    assert _row(window, 1) == ["Real feedback", "5.00e-06", "2.50e-06", "2", "2.50", "6"]
    assert _row(window, 2) == ["Real feedback, precoding", "4.00e-06", "2.00e-06", "2", "2.00", "7"]
    assert window.summary.text().split("\n") == [
        "1,000,000 symbols simulated. This is enough here, because there were many errors.",
        "With only 2 bursts, these values are rough. Calculated symbol error rate with correct feedback, "
        "from the statistical eye: 2.0e-06.",
        "Symbol errors compared with correct feedback: 2.50 times with real feedback, 2.00 times with precoding.",
    ]
    x, y = window.lines[0][1].getData()
    assert x.tolist() == [1, 2, 3, 4] and y == pytest.approx(np.log10([2e-6, 1e-6, 1e-6, 1e-6]))
    x, y = window.lines[1][2].getData()
    assert x.tolist() == list(range(1, 8)) and y == pytest.approx(np.log10([2e-6] * 2 + [1e-6] * 5))

    # Back to a clean eye: nothing of the old result may stay.
    win.pam4_slider_noise["slider"].setValue(0)
    _wait(window)
    assert _row(window, 1)[1] == "none" and _points(window.lines[1][2]) == 0


def test_window_follows_only_what_matters(win, calls):
    win.tabs.setCurrentWidget(win.pam4_tab)
    win.on_error_bursts()
    window = _wait(win.pam4_error_bursts)
    count = len(calls)
    for view in range(win.pam4_rx_view_combo.count()):
        win.pam4_rx_view_combo.setCurrentIndex(view)
    win.slider_noise["slider"].setValue(20)  # NRZ
    _wait(window)
    assert len(calls) == count
    win.pam4_slider_dfe[0]["slider"].setValue(100)
    assert window.is_busy()
    _wait(window)
    assert len(calls) == count + 1 and calls[-1][0].dfe_taps == [0.1, 0.0, 0.0]
    window.count_combo.setCurrentIndex(0)
    _wait(window)
    assert calls[-1][1] == 10 ** 6
    window.close()
    win.pam4_slider_dfe[0]["slider"].setValue(200)
    assert not window.is_busy() and len(calls) == count + 2


def test_window_shows_the_real_simulation(win):
    win.tabs.setCurrentWidget(win.pam4_tab)
    win.pam4_slider_noise["edit"].setText("0.09")
    win.pam4_slider_noise["edit"].committed.emit()
    win.on_error_bursts()
    window = _wait(win.pam4_error_bursts)
    result = calculate_error_bursts(win.pam4_config(), 10 ** 7)
    assert _row(window, 1)[1] == f"{result.plain.symbol_errors / result.symbols:.2e}" != "none"
