"""Simulation configuration and result data models."""

from dataclasses import dataclass, field
import numpy as np

from pcie_eq.channel_config import ChannelConfig
from pcie_eq.crosstalk import Crosstalk
from pcie_eq.reference_ctle import ReferenceCtle

__all__ = [
    "NrzSimulationConfig",
    "Pam4SimulationConfig",
    "NrzSimulationResult",
    "Pam4StageResult",
    "Pam4SimulationResult",
]


@dataclass
class NrzSimulationConfig:
    """Core parameters for NRZ signal simulation pipeline."""
    symbols: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    spb: int = 32
    pre_db: float = 1.5
    de_db: float = -3.5
    channel_alpha: float = 0.08
    ctle_gain: float = 0.0
    ctle_alpha: float = 0.08
    dfe_taps: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    sampling_phase: int = 16
    eye_ui: int = 2
    # None uses the low-pass model with channel_alpha; otherwise channel_alpha is ignored.
    channel: ChannelConfig | None = None
    # Standard deviations: noise at the receiver input, and transmitter edge timing in UI.
    noise_rms: float = 0.0
    jitter_rms: float = 0.0
    # Deterministic jitter and duty cycle distortion of the transmitter, peak to peak in UI. See impairments.py.
    jitter_dj: float = 0.0
    jitter_dcd: float = 0.0
    impairment_seed: int = 0
    # From a neighboring lane, before the receiver EQ. None means no crosstalk.
    crosstalk: Crosstalk | None = None
    # None uses the simplified CTLE with ctle_gain and ctle_alpha; otherwise these two are ignored.
    reference_ctle: ReferenceCtle | None = None


@dataclass
class Pam4SimulationConfig:
    """Core parameters for PAM4 signal simulation pipeline."""
    symbols: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    spb: int = 32
    cm2: float = 0.0
    cm1: float = 0.0
    cp1: float = 0.0
    channel_alpha: float = 0.08
    old_phase: int = 16
    eye_ui: int = 2
    # None uses the low-pass model with channel_alpha; otherwise channel_alpha is ignored.
    channel: ChannelConfig | None = None
    # Standard deviations: noise at the receiver input, and transmitter edge timing in UI.
    noise_rms: float = 0.0
    jitter_rms: float = 0.0
    # Deterministic jitter and duty cycle distortion of the transmitter, peak to peak in UI. See impairments.py.
    jitter_dj: float = 0.0
    jitter_dcd: float = 0.0
    impairment_seed: int = 0
    # From a neighboring lane, before the receiver EQ. None means no crosstalk.
    crosstalk: Crosstalk | None = None
    ctle_gain: float = 0.0
    ctle_alpha: float = 0.08
    # Each tap is the part of an earlier symbol's level (-1 to 1) that is subtracted. The Auto functions keep their
    # number. With 16, they also keep the limits of the PCIe 6.0 reference receiver.
    dfe_taps: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    # None uses the simplified CTLE with ctle_gain and ctle_alpha; otherwise these two are ignored.
    reference_ctle: ReferenceCtle | None = None
    # Receiver stage that the common sampling phase is for. "DFE" uses the largest eye after a DFE with the best
    # taps for each phase, not with dfe_taps. "Channel" and "CTLE" use the largest eye after the CTLE.
    phase_stage: str = "CTLE"


@dataclass
class NrzSimulationResult:
    """Outputs produced by NRZ signal simulation pipeline."""
    tx_symbols: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    tx_wave: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    ch_wave: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    ctle_wave: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    dfe_input_samples: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    dfe_corrected_samples: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    dfe_decisions: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    channel_eye_metrics: dict[str, float | int] = field(default_factory=dict)
    ctle_eye_metrics: dict[str, float | int] = field(default_factory=dict)
    dfe_eye_metrics: dict[str, float | int] = field(default_factory=dict)


@dataclass
class Pam4StageResult:
    """Eyes and errors after one receiver stage."""
    eye_metrics: dict[str, float] = field(default_factory=dict)
    # Slicer thresholds from the lowest to the highest eye. None if the eyes cannot be measured.
    thresholds: tuple[float, float, float] | None = None
    symbol_errors: int = 0
    # Two Gray-coded bits per symbol.
    bit_errors: int = 0


@dataclass
class Pam4SimulationResult:
    """Outputs produced by PAM4 signal simulation pipeline."""
    tx_symbols: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    tx_wave: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    ch_wave: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    t_center_phase: int = 16
    t_center_score: float = 0.0
    # The next three describe the channel stage, like stages["Channel"].
    pam4_eye_metrics: dict[str, float] = field(default_factory=dict)
    # Slicer thresholds from the lowest to the highest eye. None if the eyes cannot be measured.
    thresholds: tuple[float, float, float] | None = None
    symbol_errors: int = 0
    measured_symbols: int = 0
    ctle_wave: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    dfe_input_samples: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    dfe_corrected_samples: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    # Decided levels: -1, -1/3, 1/3 or 1.
    dfe_decisions: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    # Keys: "Channel", "CTLE" and "DFE".
    stages: dict[str, Pam4StageResult] = field(default_factory=dict)
