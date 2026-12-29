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

__all__ = [
    "auto_dfe_taps",
    "auto_pam4_dfe_taps",
    "auto_receiver",
    "auto_sampling_phase",
    "training_symbols",
    "measure_config_channel",
]

# Fixed bits, so that the DFE taps and the sampling phase for the DFE do not depend on the displayed test pattern.
DFE_TRAINING_SEED = 99
DFE_TRAINING_BITS = 512
# The same for the sampling phase after the CTLE. These are the random bits with which the program starts.
PHASE_TRAINING_SEED = 7


def _without_noise(config):
    """
    Return the config without noise and crosstalk.

    Both are equally strong at every sampling phase, and the DFE taps do not change them. They would only
    make the automatic choices random.
    """
    return replace(config, noise_rms=0.0, crosstalk=None)


def training_symbols(stage):
    """Return the symbols for which the sampling phase of a stage is chosen."""
    seed = DFE_TRAINING_SEED if stage == "DFE" else PHASE_TRAINING_SEED
    return 2 * generate_random_nrz_bits(DFE_TRAINING_BITS, seed=seed) - 1


def auto_sampling_phase(config, stage="CTLE"):
    """
    Return the sampling phase with the largest eye after the CTLE, or for the DFE stage after a DFE that is
    tuned for this phase. The channel stage has the phase of the CTLE stage.

    The symbols of the config do not count. A pattern without isolated bits would hide what random data needs.
    """
    # The jitter is part of the choice, but a short simulation does not have its rare large values.
    clean = replace(_without_noise(config), jitter_rms=0.0, jitter_dj=0.0, jitter_dcd=0.0)
    reach = jitter_reach_samples(config, NRZ_JITTER_REACH)
    symbols = training_symbols(stage)
    wave = run_simulation(replace(clean, symbols=symbols)).ctle_wave
    if stage == "DFE":
        return resolve_dfe_sampling_phase(wave, symbols, reach, config.spb)
    return resolve_nrz_sampling_phase(wave, symbols, config.spb, reach)


def auto_dfe_taps(config, response=None):
    """Return DFE taps for the config's sampling phase. response saves measuring its channel again."""
    if response is None:
        response = measure_config_channel(config)
    cursors = measure_cursors(
        response, nrz_tx_taps(config.pre_db, config.de_db), config.sampling_phase,
        config.spb, config.ctle_gain, config.ctle_alpha, config.reference_ctle,
    )
    symbols = training_symbols("DFE")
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
