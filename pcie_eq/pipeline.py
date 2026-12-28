"""Unified simulation pipeline module."""

import numpy as np
from pcie_eq.models import (
    NrzSimulationConfig,
    Pam4SimulationConfig,
    NrzSimulationResult,
    Pam4SimulationResult,
    Pam4StageResult,
)
from pcie_eq.tx_eq import tx_eq_levels, gen6_pam4_fir
from pcie_eq.channel_config import ChannelConfig, apply_channel
from pcie_eq.crosstalk import crosstalk_wave
from pcie_eq.dfe_phase import resolve_pam4_dfe_sampling_phase
from pcie_eq.impairments import add_receiver_noise, jittered_wave
from pcie_eq.pam4_rx import (
    NOMINAL_THRESHOLDS,
    PAM4_LEVELS,
    apply_pam4_dfe,
    count_pam4_errors,
    pam4_level_index,
    remove_known_isi,
    slice_pam4,
)
from pcie_eq.rx_eq import apply_ctle, run_rx_pipeline
from pcie_eq.metrics import (
    PAM4_JITTER_REACH,
    has_jitter,
    jitter_reach_samples,
    estimate_pam4_common_t_center_phase,
    measure_pam4_openings,
    summarize_pam4_openings,
    calculate_nrz_eye_metrics,
    calculate_dfe_eye_metrics,
)
from pcie_eq.sampling import validate_sampling_phase

__all__ = [
    "run_nrz_simulation",
    "run_pam4_simulation",
    "run_simulation",
]


PAM4_WARMUP_SYMBOLS = 20


def _resolve_channel(config) -> ChannelConfig:
    """Return the requested channel, or the default low-pass model."""
    if config.channel is not None:
        return config.channel
    return ChannelConfig(mode="legacy_lowpass", alpha=config.channel_alpha)


def _transmitted_wave(tx_symbols, config):
    return jittered_wave(
        tx_symbols, config.spb, config.jitter_rms, config.impairment_seed, config.jitter_dj, config.jitter_dcd
    )


def run_nrz_simulation(config: NrzSimulationConfig) -> NrzSimulationResult:
    """Execute the full NRZ simulation pipeline."""
    validate_sampling_phase(config.spb, config.sampling_phase)

    tx_symbols = tx_eq_levels(
        config.symbols, config.pre_db, config.de_db
    )
    tx_wave = _transmitted_wave(tx_symbols, config)
    channel = _resolve_channel(config)
    ch_wave = apply_channel(tx_wave, channel).values
    if config.crosstalk is not None:
        ch_wave = ch_wave + crosstalk_wave(config, channel, (-1.0, 1.0), config.sampling_phase, ch_wave.size)
    ch_wave = add_receiver_noise(ch_wave, config.noise_rms, config.impairment_seed)

    rx_results = run_rx_pipeline(
        ch_wave,
        ctle_gain=config.ctle_gain,
        ctle_alpha=config.ctle_alpha,
        dfe_taps=config.dfe_taps,
        spb=config.spb,
        sampling_phase=config.sampling_phase,
        reference_ctle=config.reference_ctle,
    )

    ctle_wave = rx_results["ctle_wave"]
    dfe_input_samples = rx_results["dfe_input_samples"]
    dfe_corrected_samples = rx_results["dfe_corrected_samples"]
    dfe_decisions = rx_results["dfe_decisions"]

    channel_eye_metrics = calculate_nrz_eye_metrics(
        ch_wave,
        eye_ui=config.eye_ui,
        spb=config.spb,
        sampling_phase=config.sampling_phase,
        symbols=config.symbols,
    )
    ctle_eye_metrics = calculate_nrz_eye_metrics(
        ctle_wave,
        eye_ui=config.eye_ui,
        spb=config.spb,
        sampling_phase=config.sampling_phase,
        symbols=config.symbols,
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


def _measure_pam4_stage(clean_samples, samples, symbols, decided=None):
    """
    Measure one receiver stage from one sample per symbol, without the warm-up symbols.

    The thresholds come from the samples without noise and crosstalk, because a real receiver
    averages these away. Without given decisions, the samples are sliced at these thresholds.
    """
    clean = measure_pam4_openings(clean_samples, symbols)
    if not clean["valid"]:
        return Pam4StageResult(eye_metrics=summarize_pam4_openings(clean))
    if decided is None:
        decided = slice_pam4(samples, clean["thresholds"])
    symbol_errors, bit_errors = count_pam4_errors(decided, pam4_level_index(symbols))
    return Pam4StageResult(
        eye_metrics=summarize_pam4_openings(measure_pam4_openings(samples, symbols)),
        thresholds=clean["thresholds"],
        symbol_errors=symbol_errors,
        bit_errors=bit_errors,
    )


def run_pam4_simulation(config: Pam4SimulationConfig) -> Pam4SimulationResult:
    """Execute the full PAM4 simulation pipeline."""
    tx_symbols, _ = gen6_pam4_fir(
        config.symbols,
        config.cm2,
        config.cm1,
        config.cp1,
    )
    tx_wave = _transmitted_wave(tx_symbols, config)
    channel = _resolve_channel(config)
    ctle = config.ctle_gain, config.ctle_alpha, config.reference_ctle, config.spb
    clean_ch = apply_channel(tx_wave, channel).values
    clean_ctle = apply_ctle(clean_ch, *ctle)

    # One clock samples all three eyes. Noise and crosstalk are equally strong at every phase,
    # so they would only make the phase and the thresholds random.
    # The jitter counts, but its rare large values are not in this short waveform.
    still_ctle = clean_ctle
    if has_jitter(config):
        still_ctle = apply_ctle(apply_channel(np.repeat(tx_symbols, config.spb), channel).values, *ctle)
    reach = jitter_reach_samples(config, PAM4_JITTER_REACH)
    if config.phase_stage == "DFE":
        phase = resolve_pam4_dfe_sampling_phase(
            still_ctle, config.symbols, reach, config.spb, len(config.dfe_taps)
        )
    else:
        phase, _ = estimate_pam4_common_t_center_phase(
            still_ctle, config.symbols, old_phase=config.old_phase, spb=config.spb, reach=reach,
        )
    ch_wave = clean_ch
    if config.crosstalk is not None:
        ch_wave = ch_wave + crosstalk_wave(config, channel, PAM4_LEVELS, phase, ch_wave.size)
    ch_wave = add_receiver_noise(ch_wave, config.noise_rms, config.impairment_seed)
    ctle_wave = apply_ctle(ch_wave, *ctle)

    # A phase after the end of the symbol leaves no sample for the last one.
    symbols = np.asarray(config.symbols, dtype=float)[:len(clean_ctle[phase::config.spb])]
    ch_samples, clean_ch_samples, ctle_samples, clean_ctle_samples = (
        wave[phase::config.spb][:symbols.size] for wave in (ch_wave, clean_ch, ctle_wave, clean_ctle)
    )

    # The thresholds assume correct feedback. The decisions use the receiver's own feedback.
    clean_dfe_samples = remove_known_isi(clean_ctle_samples, config.dfe_taps, symbols)
    warmup = PAM4_WARMUP_SYMBOLS
    dfe_thresholds = measure_pam4_openings(clean_dfe_samples[warmup:], symbols[warmup:])["thresholds"]
    corrected, decided = apply_pam4_dfe(ctle_samples, config.dfe_taps, dfe_thresholds or NOMINAL_THRESHOLDS)

    stages = {
        "Channel": _measure_pam4_stage(clean_ch_samples[warmup:], ch_samples[warmup:], symbols[warmup:]),
        "CTLE": _measure_pam4_stage(clean_ctle_samples[warmup:], ctle_samples[warmup:], symbols[warmup:]),
        "DFE": _measure_pam4_stage(
            clean_dfe_samples[warmup:], corrected[warmup:], symbols[warmup:], decided[warmup:]
        ),
    }
    channel = stages["Channel"]
    return Pam4SimulationResult(
        tx_symbols=tx_symbols,
        tx_wave=tx_wave,
        ch_wave=ch_wave,
        t_center_phase=phase,
        t_center_score=channel.eye_metrics["minimum_eye"],
        pam4_eye_metrics=channel.eye_metrics,
        thresholds=channel.thresholds,
        symbol_errors=channel.symbol_errors,
        measured_symbols=max(0, symbols.size - warmup) if channel.thresholds is not None else 0,
        ctle_wave=ctle_wave,
        dfe_input_samples=ctle_samples,
        dfe_corrected_samples=corrected,
        dfe_decisions=np.array(PAM4_LEVELS)[decided],
        stages=stages,
    )


def run_simulation(config):
    """Dispatch simulation pipeline based on Config type."""
    if isinstance(config, NrzSimulationConfig):
        return run_nrz_simulation(config)
    elif isinstance(config, Pam4SimulationConfig):
        return run_pam4_simulation(config)
    else:
        raise TypeError(f"Unsupported simulation config type: {type(config)}")
