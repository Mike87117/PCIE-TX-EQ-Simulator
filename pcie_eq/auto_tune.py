"""Automatic NRZ receiver settings, shared by the Auto buttons and the preset comparison."""

from dataclasses import replace

from pcie_eq.channel_config import ChannelConfig
from pcie_eq.channel_response import measure_channel_response
from pcie_eq.cursors import ideal_dfe_taps, measure_cursors, nrz_tx_taps, tune_dfe_taps
from pcie_eq.metrics import JITTER_PHASE_TOLERANCE, resolve_nrz_sampling_phase
from pcie_eq.patterns import generate_random_nrz_bits
from pcie_eq.pipeline import run_simulation

__all__ = ["auto_dfe_taps", "auto_sampling_phase"]

# Fixed bits, so that the DFE taps do not depend on the displayed test pattern.
DFE_TRAINING_SEED = 99
DFE_TRAINING_BITS = 512


def auto_sampling_phase(config):
    """Return the sampling phase with the largest eye after the CTLE."""
    # Noise is equally strong at every phase, so it would only make the choice random.
    result = run_simulation(replace(config, noise_rms=0.0))
    tolerance = JITTER_PHASE_TOLERANCE if config.jitter_rms > 0.0 else 0.0
    return resolve_nrz_sampling_phase(result.ctle_wave, config.symbols, config.spb, tolerance)


def auto_dfe_taps(config, response=None):
    """Return DFE taps for the config's sampling phase. response saves measuring its channel again."""
    if response is None:
        channel = config.channel or ChannelConfig(mode="legacy_lowpass", alpha=config.channel_alpha)
        response = measure_channel_response(channel, config.spb)
    cursors = measure_cursors(
        response, nrz_tx_taps(config.pre_db, config.de_db), config.sampling_phase,
        config.spb, config.ctle_gain, config.ctle_alpha,
    )
    symbols = 2 * generate_random_nrz_bits(DFE_TRAINING_BITS, seed=DFE_TRAINING_SEED) - 1
    # The taps do not change the noise, so it would only disturb the tuning.
    training = run_simulation(replace(config, symbols=symbols, noise_rms=0.0))
    taps = tune_dfe_taps(training.dfe_input_samples, symbols, ideal_dfe_taps(cursors))
    # Match the three decimals that the sliders and boxes can show.
    return [round(tap, 3) for tap in taps]
