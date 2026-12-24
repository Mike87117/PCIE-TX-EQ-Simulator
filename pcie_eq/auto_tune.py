"""Automatic receiver settings, shared by the Auto buttons and the preset comparison."""

from dataclasses import replace

from pcie_eq.channel_response import measure_config_channel
from pcie_eq.cursors import (
    ideal_dfe_taps, ideal_pam4_dfe_taps, measure_cursors, nrz_tx_taps, pam4_tx_taps, tune_dfe_taps,
)
from pcie_eq.dfe_phase import resolve_dfe_sampling_phase
from pcie_eq.metrics import NRZ_JITTER_REACH, jitter_reach_samples, resolve_nrz_sampling_phase
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.patterns import generate_random_nrz_bits
from pcie_eq.pipeline import run_simulation
from pcie_eq.reference_ctle import adc_steps

__all__ = [
    "auto_dfe_taps",
    "auto_pam4_dfe_taps",
    "auto_receiver",
    "auto_reference_ctle",
    "auto_sampling_phase",
    "measure_config_channel",
]

# Fixed bits, so that the DFE taps and the sampling phase for the DFE do not depend on the displayed test pattern.
DFE_TRAINING_SEED = 99
DFE_TRAINING_BITS = 512


def _without_noise(config):
    """
    Return the config without noise and crosstalk.

    Both are equally strong at every sampling phase, and the DFE taps do not change them. They would only
    make the automatic choices random.
    """
    return replace(config, noise_rms=0.0, crosstalk=None)


def _training_symbols():
    return 2 * generate_random_nrz_bits(DFE_TRAINING_BITS, seed=DFE_TRAINING_SEED) - 1


def auto_sampling_phase(config, stage="CTLE"):
    """
    Return the sampling phase with the largest eye after the CTLE, or for the DFE stage after a DFE that is
    tuned for this phase. The channel stage has the phase of the CTLE stage.
    """
    # The jitter is part of the choice, but a short simulation does not have its rare large values.
    clean = replace(_without_noise(config), jitter_rms=0.0)
    if stage == "DFE":
        symbols = _training_symbols()
        wave = run_simulation(replace(clean, symbols=symbols)).ctle_wave
        return resolve_dfe_sampling_phase(wave, symbols, config.jitter_rms, config.spb)
    reach = jitter_reach_samples(config.jitter_rms, config.spb, NRZ_JITTER_REACH)
    return resolve_nrz_sampling_phase(run_simulation(clean).ctle_wave, config.symbols, config.spb, reach)


def auto_dfe_taps(config, response=None):
    """Return DFE taps for the config's sampling phase. response saves measuring its channel again."""
    if response is None:
        response = measure_config_channel(config)
    cursors = measure_cursors(
        response, nrz_tx_taps(config.pre_db, config.de_db), config.sampling_phase,
        config.spb, config.ctle_gain, config.ctle_alpha, config.reference_ctle,
    )
    symbols = _training_symbols()
    training = run_simulation(replace(_without_noise(config), symbols=symbols))
    taps = tune_dfe_taps(training.dfe_input_samples, symbols, ideal_dfe_taps(cursors))
    # Match the three decimals that the sliders and boxes can show.
    return [round(tap, 3) for tap in taps]


def auto_pam4_dfe_taps(config, response=None):
    """
    Return the DFE taps that cancel the first post-cursors at the common sampling phase of the DFE stage.

    There are as many as the config has. The PAM4 transmitter is a linear filter, so the cursors are exact
    and need no fine-tuning.
    """
    if response is None:
        response = measure_config_channel(config)
    phase = run_simulation(replace(_without_noise(config), phase_stage="DFE")).t_center_phase
    cursors = measure_cursors(
        response, pam4_tx_taps(config.cm2, config.cm1, config.cp1), phase,
        config.spb, config.ctle_gain, config.ctle_alpha, config.reference_ctle,
    )
    return ideal_pam4_dfe_taps(cursors, len(config.dfe_taps))


def auto_receiver(config, stage, response=None):
    """Return the config with its automatic sampling phase for the stage, and with its automatic taps for the DFE stage."""
    is_nrz = isinstance(config, NrzSimulationConfig)
    if is_nrz:
        config = replace(config, sampling_phase=auto_sampling_phase(config, stage))
    else:
        config = replace(config, phase_stage=stage)
    if stage == "DFE":
        auto_taps = auto_dfe_taps if is_nrz else auto_pam4_dfe_taps
        config = replace(config, dfe_taps=auto_taps(config, response))
    return config


def auto_reference_ctle(config, stage):
    """
    Return the config with the Adc of the reference CTLE that gives the largest eye height.

    The stage is "CTLE" or "DFE". Every Adc gets its own automatic sampling phase, and for the
    DFE stage its own automatic taps, and these belong to the returned config. Unlike the phase
    and the taps, Adc is chosen with the noise and the crosstalk, because a stronger boost amplifies them more.
    """
    is_nrz = isinstance(config, NrzSimulationConfig)
    response = measure_config_channel(config) if stage == "DFE" else None

    def tune(adc_db):
        return auto_receiver(
            replace(config, reference_ctle=replace(config.reference_ctle, adc_db=adc_db)), stage, response
        )

    def eye(tuned):
        result = run_simulation(tuned)
        if not is_nrz:
            measured = result.stages[stage]
            # Eyes that cannot be measured are reported as 0, but are worse than any measured eye.
            return measured.eye_metrics["minimum_eye"] if measured.thresholds is not None else float("-inf")
        return (result.dfe_eye_metrics if stage == "DFE" else result.ctle_eye_metrics)["eye_height"]

    return max(map(tune, adc_steps(config.reference_ctle.data_rate)), key=eye)
