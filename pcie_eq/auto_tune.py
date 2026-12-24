"""Automatic receiver settings, shared by the Auto buttons and the preset comparison."""

from dataclasses import replace
from functools import lru_cache

from pcie_eq.channel_config import ChannelConfig
from pcie_eq.channel_response import measure_channel_response
from pcie_eq.cursors import ideal_dfe_taps, measure_cursors, nrz_tx_taps, pam4_tx_taps, tune_dfe_taps
from pcie_eq.metrics import JITTER_PHASE_TOLERANCE, resolve_nrz_sampling_phase
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.patterns import generate_random_nrz_bits
from pcie_eq.pipeline import run_simulation
from pcie_eq.reference_ctle import adc_steps

__all__ = [
    "auto_dfe_taps",
    "auto_pam4_dfe_taps",
    "auto_reference_ctle",
    "auto_sampling_phase",
    "measure_config_channel",
]

# Fixed bits, so that the DFE taps do not depend on the displayed test pattern.
DFE_TRAINING_SEED = 99
DFE_TRAINING_BITS = 512


def measure_config_channel(config):
    """Measure the response of the channel that a simulation config uses."""
    channel = config.channel or ChannelConfig(mode="legacy_lowpass", alpha=config.channel_alpha)
    return _measure_channel(channel, config.spb)


@lru_cache(maxsize=4)
def _measure_channel(channel, spb):
    """The search and the comparisons need the same response many times, so it must not be changed."""
    response = measure_channel_response(channel, spb)
    for values in (response.time_ui, response.impulse, response.frequency, response.gain_db):
        values.setflags(write=False)
    return response


def auto_sampling_phase(config):
    """Return the sampling phase with the largest eye after the CTLE."""
    # Noise is equally strong at every phase, so it would only make the choice random.
    result = run_simulation(replace(config, noise_rms=0.0))
    tolerance = JITTER_PHASE_TOLERANCE if config.jitter_rms > 0.0 else 0.0
    return resolve_nrz_sampling_phase(result.ctle_wave, config.symbols, config.spb, tolerance)


def auto_dfe_taps(config, response=None):
    """Return DFE taps for the config's sampling phase. response saves measuring its channel again."""
    if response is None:
        response = measure_config_channel(config)
    cursors = measure_cursors(
        response, nrz_tx_taps(config.pre_db, config.de_db), config.sampling_phase,
        config.spb, config.ctle_gain, config.ctle_alpha, config.reference_ctle,
    )
    symbols = 2 * generate_random_nrz_bits(DFE_TRAINING_BITS, seed=DFE_TRAINING_SEED) - 1
    # The taps do not change the noise, so it would only disturb the tuning.
    training = run_simulation(replace(config, symbols=symbols, noise_rms=0.0))
    taps = tune_dfe_taps(training.dfe_input_samples, symbols, ideal_dfe_taps(cursors))
    # Match the three decimals that the sliders and boxes can show.
    return [round(tap, 3) for tap in taps]


def auto_pam4_dfe_taps(config, response=None):
    """
    Return the DFE taps that cancel the first post-cursors at the common sampling phase.

    The PAM4 transmitter is a linear filter, so the cursors are exact and need no fine-tuning.
    """
    if response is None:
        response = measure_config_channel(config)
    phase = run_simulation(replace(config, noise_rms=0.0)).t_center_phase
    cursors = measure_cursors(
        response, pam4_tx_taps(config.cm2, config.cm1, config.cp1), phase,
        config.spb, config.ctle_gain, config.ctle_alpha, config.reference_ctle,
    )
    # Match the three decimals that the sliders and boxes can show.
    return [round(tap, 3) for tap in ideal_dfe_taps(cursors)]


def auto_reference_ctle(config, stage):
    """
    Return the config with the Adc of the reference CTLE that gives the largest eye height.

    The stage is "CTLE" or "DFE". Every Adc gets its own automatic sampling phase, and for the
    DFE stage its own automatic taps, and these belong to the returned config. Unlike the phase
    and the taps, Adc is chosen with the noise, because a stronger boost amplifies it more.
    """
    is_nrz = isinstance(config, NrzSimulationConfig)
    response = measure_config_channel(config) if stage == "DFE" else None

    def tune(adc_db):
        tuned = replace(config, reference_ctle=replace(config.reference_ctle, adc_db=adc_db))
        if is_nrz:
            tuned = replace(tuned, sampling_phase=auto_sampling_phase(tuned))
        if stage == "DFE":
            auto_taps = auto_dfe_taps if is_nrz else auto_pam4_dfe_taps
            tuned = replace(tuned, dfe_taps=auto_taps(tuned, response))
        return tuned

    def eye(tuned):
        result = run_simulation(tuned)
        if not is_nrz:
            measured = result.stages[stage]
            # Eyes that cannot be measured are reported as 0, but are worse than any measured eye.
            return measured.eye_metrics["minimum_eye"] if measured.thresholds is not None else float("-inf")
        return (result.dfe_eye_metrics if stage == "DFE" else result.ctle_eye_metrics)["eye_height"]

    return max(map(tune, adc_steps(config.reference_ctle.data_rate)), key=eye)
