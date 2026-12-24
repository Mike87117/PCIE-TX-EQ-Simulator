"""Simulation configuration and result data models."""

from dataclasses import dataclass, field
import numpy as np

from pcie_eq.channel_config import ChannelConfig

__all__ = [
    "NrzSimulationConfig",
    "Pam4SimulationConfig",
    "NrzSimulationResult",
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
    max_traces: int = 200
    eye_ui: int = 2
    # None uses the low-pass model with channel_alpha; otherwise channel_alpha is ignored.
    channel: ChannelConfig | None = None
    # Standard deviations: noise at the receiver input, and transmitter edge timing in UI.
    noise_rms: float = 0.0
    jitter_rms: float = 0.0
    impairment_seed: int = 0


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
    impairment_seed: int = 0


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
class Pam4SimulationResult:
    """Outputs produced by PAM4 signal simulation pipeline."""
    tx_symbols: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    tx_wave: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    ch_wave: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    t_center_phase: int = 16
    t_center_score: float = 0.0
    pam4_eye_metrics: dict[str, float] = field(default_factory=dict)
    # Slicer thresholds from the lowest to the highest eye. None if the eyes cannot be measured.
    thresholds: tuple[float, float, float] | None = None
    symbol_errors: int = 0
    measured_symbols: int = 0
