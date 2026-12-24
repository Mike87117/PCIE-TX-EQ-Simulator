"""Unified simulation pipeline module."""

import numpy as np
from pcie_eq.models import (
    NrzSimulationConfig,
    Pam4SimulationConfig,
    NrzSimulationResult,
    Pam4SimulationResult,
)
from pcie_eq.tx_eq import tx_eq_levels, gen6_pam4_fir
from pcie_eq.channel_config import ChannelConfig, apply_channel
from pcie_eq.impairments import add_receiver_noise, jittered_wave
from pcie_eq.rx_eq import run_rx_pipeline
from pcie_eq.metrics import (
    JITTER_PHASE_TOLERANCE,
    calc_pam4_eye_openings_at_phase,
    count_pam4_symbol_errors,
    summarize_pam4_openings,
    calculate_nrz_eye_metrics,
    calculate_dfe_eye_metrics,
    calculate_pam4_eye_metrics,
)
from pcie_eq.sampling import validate_sampling_phase

__all__ = [
    "run_nrz_simulation",
    "run_pam4_simulation",
    "run_simulation",
]


def _resolve_channel(config) -> ChannelConfig:
    """Return the requested channel, or the default low-pass model."""
    if config.channel is not None:
        return config.channel
    return ChannelConfig(mode="legacy_lowpass", alpha=config.channel_alpha)


def run_nrz_simulation(config: NrzSimulationConfig) -> NrzSimulationResult:
    """Execute the full NRZ simulation pipeline."""
    validate_sampling_phase(config.spb, config.sampling_phase)

    tx_symbols = tx_eq_levels(
        config.symbols, config.pre_db, config.de_db
    )
    tx_wave = jittered_wave(tx_symbols, config.spb, config.jitter_rms, config.impairment_seed)
    ch_wave = apply_channel(tx_wave, _resolve_channel(config)).values
    ch_wave = add_receiver_noise(ch_wave, config.noise_rms, config.impairment_seed)

    rx_results = run_rx_pipeline(
        ch_wave,
        ctle_gain=config.ctle_gain,
        ctle_alpha=config.ctle_alpha,
        dfe_taps=config.dfe_taps,
        spb=config.spb,
        sampling_phase=config.sampling_phase,
    )

    ctle_wave = rx_results["ctle_wave"]
    dfe_input_samples = rx_results["dfe_input_samples"]
    dfe_corrected_samples = rx_results["dfe_corrected_samples"]
    dfe_decisions = rx_results["dfe_decisions"]

    channel_eye_metrics = calculate_nrz_eye_metrics(
        ch_wave,
        eye_ui=config.eye_ui,
        spb=config.spb,
        max_traces=config.max_traces,
        sampling_phase=config.sampling_phase,
    )
    ctle_eye_metrics = calculate_nrz_eye_metrics(
        ctle_wave,
        eye_ui=config.eye_ui,
        spb=config.spb,
        max_traces=config.max_traces,
        sampling_phase=config.sampling_phase,
    )
    dfe_eye_metrics = calculate_dfe_eye_metrics(
        dfe_corrected_samples, dfe_decisions, config.symbols, warmup_symbols=20
    )

    return NrzSimulationResult(
        tx_symbols=tx_symbols,
        tx_wave=tx_wave,
        ch_wave=ch_wave,
        ctle_wave=ctle_wave,
        dfe_input_samples=dfe_input_samples,
        dfe_corrected_samples=dfe_corrected_samples,
        dfe_decisions=dfe_decisions,
        channel_eye_metrics=channel_eye_metrics,
        ctle_eye_metrics=ctle_eye_metrics,
        dfe_eye_metrics=dfe_eye_metrics,
    )


def run_pam4_simulation(config: Pam4SimulationConfig) -> Pam4SimulationResult:
    """Execute the full PAM4 simulation pipeline."""
    tx_symbols, _ = gen6_pam4_fir(
        config.symbols,
        config.cm2,
        config.cm1,
        config.cp1,
    )
    tx_wave = jittered_wave(tx_symbols, config.spb, config.jitter_rms, config.impairment_seed)
    clean_wave = apply_channel(tx_wave, _resolve_channel(config)).values
    ch_wave = add_receiver_noise(clean_wave, config.noise_rms, config.impairment_seed)

    # Noise is equally strong at every phase, so it would only make the phase and thresholds random.
    t_center_phase, t_center_score, pam4_eye_metrics = calculate_pam4_eye_metrics(
        clean_wave, config.symbols, old_phase=config.old_phase, spb=config.spb,
        tolerance=JITTER_PHASE_TOLERANCE if config.jitter_rms > 0.0 else 0.0,
    )
    thresholds = calc_pam4_eye_openings_at_phase(
        clean_wave, config.symbols, t_center_phase, spb=config.spb
    )["thresholds"]
    if config.noise_rms > 0.0:
        openings = calc_pam4_eye_openings_at_phase(ch_wave, config.symbols, t_center_phase, spb=config.spb)
        pam4_eye_metrics = summarize_pam4_openings(openings)
        t_center_score = pam4_eye_metrics["minimum_eye"]
    symbol_errors, measured_symbols = count_pam4_symbol_errors(
        ch_wave, config.symbols, t_center_phase, thresholds, spb=config.spb
    )

    return Pam4SimulationResult(
        tx_symbols=tx_symbols,
        tx_wave=tx_wave,
        ch_wave=ch_wave,
        t_center_phase=t_center_phase,
        t_center_score=t_center_score,
        pam4_eye_metrics=pam4_eye_metrics,
        thresholds=thresholds,
        symbol_errors=symbol_errors,
        measured_symbols=measured_symbols,
    )


def run_simulation(config):
    """Dispatch simulation pipeline based on Config type."""
    if isinstance(config, NrzSimulationConfig):
        return run_nrz_simulation(config)
    elif isinstance(config, Pam4SimulationConfig):
        return run_pam4_simulation(config)
    else:
        raise TypeError(f"Unsupported simulation config type: {type(config)}")
