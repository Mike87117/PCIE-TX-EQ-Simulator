"""Calculate the statistical eye for many values of one setting."""

from dataclasses import dataclass, replace

import numpy as np

from pcie_eq.auto_tune import auto_receiver
from pcie_eq.crosstalk import MAX_STRENGTH
from pcie_eq.impairments import MAX_JITTER_RMS_UI
from pcie_eq.lossy_line import LOSS_LIMITS_DB, build_lossy_line
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.preset_compare import smallest_opening
from pcie_eq.reference_ctle import adc_steps
from pcie_eq.statistical_eye import calculate_statistical_eye

__all__ = [
    "ALPHA", "CROSSTALK", "CTLE", "JITTER", "LINE_LOSS", "NOISE", "SWEEPS", "Sweep", "calculate_sweep", "make_sweep",
    "sweep_key",
]

CTLE, ALPHA, LINE_LOSS, NOISE, JITTER, CROSSTALK = SWEEPS = (
    "ctle", "alpha", "line_loss", "noise", "jitter", "crosstalk",
)
_STEPS = 21
# The loss changes most at small values, so these are closer together.
_ALPHAS = tuple(np.round(np.geomspace(0.01, 0.3, _STEPS), 3).tolist())
# The lowest loss, and then every even number of dB.
_LOSSES = (LOSS_LIMITS_DB[0], *(float(loss) for loss in range(4, int(LOSS_LIMITS_DB[1]) + 1, 2)))
# At the usual targets, more noise closes almost every eye.
_MAX_NOISE = 0.1


def _even_steps(highest):
    return tuple(np.round(np.linspace(0.0, highest, _STEPS), 6).tolist())


@dataclass(frozen=True)
class Sweep:
    """One config for each value, in rising order. current is the value of the config that was given."""
    values: tuple[float, ...]
    current: float
    configs: tuple


def make_sweep(setting, config, channel_at, line_loss_db=None):
    """
    Return the Sweep of one of SWEEPS, or None if the config does not use this setting.

    channel_at(alpha) returns the channel of a config with this low-pass alpha. line_loss_db is the loss of the lossy
    line that is the channel of the config, or None for any other channel.
    """
    if setting == CTLE and config.reference_ctle is not None:
        values, current = tuple(sorted(adc_steps(config.reference_ctle.data_rate))), config.reference_ctle.adc_db
        changes = [{"reference_ctle": replace(config.reference_ctle, adc_db=value)} for value in values]
    elif setting == CTLE:
        values, current = _even_steps(1.0), config.ctle_gain
        changes = [{"ctle_gain": value} for value in values]
    elif setting == ALPHA:
        values, current = _ALPHAS, config.channel_alpha
        changes = [{"channel_alpha": value, "channel": channel_at(value)} for value in values]
        # None is the low-pass model. Any other channel uses alpha only if it changes with it.
        if changes[0]["channel"] is not None and changes[0]["channel"] == changes[-1]["channel"]:
            return None
    elif setting == LINE_LOSS:
        if line_loss_db is None:
            return None
        values, current = _LOSSES, line_loss_db
        changes = [{"channel": build_lossy_line(value, config.spb)} for value in values]
    elif setting == NOISE:
        values, current = _even_steps(_MAX_NOISE), config.noise_rms
        changes = [{"noise_rms": value} for value in values]
    elif setting == JITTER:
        values, current = _even_steps(MAX_JITTER_RMS_UI), config.jitter_rms
        changes = [{"jitter_rms": value} for value in values]
    elif setting == CROSSTALK:
        if config.crosstalk is None:
            return None
        values, current = _even_steps(MAX_STRENGTH), config.crosstalk.strength
        changes = [{"crosstalk": replace(config.crosstalk, strength=value)} for value in values]
    else:
        raise ValueError(f"Unknown setting: {setting}")
    return Sweep(values, current, tuple(replace(config, **change) for change in changes))


def sweep_key(sweep, stage, is_automatic):
    """Return a value that is equal for all sweeps with the same results. The current value does not count."""
    config = sweep.configs[0]
    unused = {}
    if is_automatic or stage != "DFE":
        # Auto sets the taps but keeps their number.
        unused["dfe_taps"] = (0.0,) * len(config.dfe_taps) if stage == "DFE" else ()
    if is_automatic and isinstance(config, NrzSimulationConfig):
        unused["sampling_phase"] = 0
    return replace(config, symbols=tuple(config.symbols), **unused), sweep.values, stage, is_automatic


def calculate_sweep(sweep, stage, is_automatic, targets, report=lambda done, total: None):
    """
    Return the smallest eye at each target error rate, as {target: [opening for each value]}.

    With is_automatic, every value gets its own automatic sampling phase, and its own DFE taps in the DFE stage.
    PAM4 always has its own sampling phase. report(done, total) is called between the values. An exception from
    it ends the calculation.
    """
    openings = {target: [] for target in targets}
    for done, config in enumerate(sweep.configs):
        report(done, len(sweep.configs))
        if is_automatic:
            config = auto_receiver(config, stage)
        eye = calculate_statistical_eye(config, stage)
        for target, found in openings.items():
            found.append(smallest_opening(eye, target))
    return openings
