"""
Results must depend only on visible settings.

Covers the two hidden inputs listed in docs/TECHNICAL_AUDIT_2026-08-06.md
section 8: the process-global RNG and the previous PAM4 t_center phase.
"""

import subprocess
import sys

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.patterns import generate_random_nrz_bits, generate_random_pam4_symbols
from pcie_eq.tx_eq import PCIE_GEN6_PRESET_TAP_TABLE


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


def _state():
    name, keys, *rest = np.random.get_state()
    return name, keys.tolist(), rest


def test_importing_the_gui_keeps_global_rng():
    code = (
        "import numpy as np\n"
        "np.random.seed(123); expected = np.random.randint(0, 1000, 5).tolist()\n"
        "np.random.seed(123); import main\n"
        "assert np.random.randint(0, 1000, 5).tolist() == expected\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr


def test_window_never_uses_global_rng(qapp):
    before = _state()
    win = PCIeTxEqSimulator()
    try:
        win.on_generate_new_waveform()
        win.on_pam4_generate_new_waveform()
    finally:
        win.close()
    assert _state() == before


def test_windows_start_equal_and_generate_the_same_sequence(qapp):
    first, second = PCIeTxEqSimulator(), PCIeTxEqSimulator()
    try:
        initial_bits = first.bits.copy()
        initial_symbols = first.pam4_symbols.copy()
        for _ in range(2):
            assert np.array_equal(first.bits, second.bits)
            assert np.array_equal(first.pam4_symbols, second.pam4_symbols)
            for win in (first, second):
                win.on_generate_new_waveform()
                win.on_pam4_generate_new_waveform()
        assert not np.array_equal(first.bits, initial_bits)
        assert not np.array_equal(first.pam4_symbols, initial_symbols)
    finally:
        first.close()
        second.close()


def test_pam4_result_does_not_depend_on_previous_phase(qapp):
    win = PCIeTxEqSimulator()
    try:
        for taps in PCIE_GEN6_PRESET_TAP_TABLE.values():
            win.pam4_cm2_current, win.pam4_cm1_current, win.pam4_cp1_current = taps
            for alpha in (0.05, 0.12, 0.3):
                win.pam4_alpha_current = alpha
                results = []
                for previous_phase in (0, 16, 24, 28, 31):
                    win.pam4_t_center_phase = previous_phase
                    win.pam4_redraw_all()
                    results.append((win.pam4_t_center_phase, win.pam4_t_center_score, win.pam4_eye_metrics))
                assert all(result == results[0] for result in results), (taps, alpha)
    finally:
        win.close()


@pytest.mark.parametrize("generate", [generate_random_nrz_bits, generate_random_pam4_symbols])
def test_generators_accept_a_caller_owned_rng(generate):
    before = _state()
    rng = np.random.RandomState(42)
    first = generate(50, rng=rng)
    assert np.array_equal(first, generate(50, seed=42))
    assert not np.array_equal(first, generate(50, rng=rng))
    assert _state() == before
    with pytest.raises(ValueError, match="either seed or rng"):
        generate(50, seed=42, rng=rng)
