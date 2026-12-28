"""Calculate the statistical eye for many values of one setting."""

from dataclasses import dataclass, replace

import numpy as np

from pcie_eq.auto_tune import auto_receiver
from pcie_eq.channel_response import measure_config_channel
from pcie_eq.crosstalk import MAX_STRENGTH
from pcie_eq.eq_search import ctle_choices
from pcie_eq.impairments import MAX_DCD_UI, MAX_DJ_UI, MAX_JITTER_RMS_UI
from pcie_eq.lossy_line import LOSS_LIMITS_DB, build_lossy_line
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.preset_compare import SmallestOpening, smallest_opening
from pcie_eq.reference_ctle import adc_steps
from pcie_eq.statistical_eye import calculate_statistical_eye

__all__ = [
    "ALPHA", "CROSSTALK", "CTLE", "DCD", "DJ", "JITTER", "LINE_LOSS", "NOISE", "SWEEPS", "Sweep", "SweepPoint", "calculate_sweep",
    "make_sweep", "sweep_key",
]

CTLE, ALPHA, LINE_LOSS, NOISE, JITTER, DJ, DCD, CROSSTALK = SWEEPS = (
    "ctle", "alpha", "line_loss", "noise", "jitter", "dj", "dcd", "crosstalk",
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


@dataclass(frozen=True)
class SweepPoint:
    """The smallest eye at one value. ctle is the automatically chosen Adc or boost, or None if it was not chosen."""
    opening: SmallestOpening
    ctle: float | None = None


def make_sweep(setting, config, channel_at, line_loss_db=None, line_at=build_lossy_line):
    """
    Return the Sweep of one of SWEEPS, or None if the config does not use this setting.

    channel_at(alpha) returns the channel of a config with this low-pass alpha. line_loss_db is the loss of the lossy
    line that is the channel of the config, or None for any other channel. line_at(loss_db) returns this channel with
    another loss.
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
        changes = [{"channel": line_at(value)} for value in values]
    elif setting == NOISE:
        values, current = _even_steps(_MAX_NOISE), config.noise_rms
        changes = [{"noise_rms": value} for value in values]
    elif setting == JITTER:
        values, current = _even_steps(MAX_JITTER_RMS_UI), config.jitter_rms
        changes = [{"jitter_rms": value} for value in values]
    elif setting == DJ:
        values, current = _even_steps(MAX_DJ_UI), config.jitter_dj
        changes = [{"jitter_dj": value} for value in values]
    elif setting == DCD:
        values, current = _even_steps(MAX_DCD_UI), config.jitter_dcd
        changes = [{"jitter_dcd": value} for value in values]
    elif setting == CROSSTALK:
        if config.crosstalk is None:
            return None
        values, current = _even_steps(MAX_STRENGTH), config.crosstalk.strength
        changes = [{"crosstalk": replace(config.crosstalk, strength=value)} for value in values]
    else:
        raise ValueError(f"Unknown setting: {setting}")
    return Sweep(values, current, tuple(replace(config, **change) for change in changes))


def sweep_key(sweep, stage, is_automatic, is_auto_ctle=False):
    """Return a value that is equal for all sweeps with the same results. The current value does not count."""
    config = sweep.configs[0]
    unused = {}
    if is_automatic or stage != "DFE":
        # Auto sets the taps but keeps their number.
        unused["dfe_taps"] = (0.0,) * len(config.dfe_taps) if stage == "DFE" else ()
    if is_automatic and isinstance(config, NrzSimulationConfig):
        unused["sampling_phase"] = 0
    if is_auto_ctle:
        config = ctle_choices(config)[0]
    return replace(config, symbols=tuple(config.symbols), **unused), sweep.values, stage, is_automatic, is_auto_ctle


def _ctle_setting(config):
    return config.ctle_gain if config.reference_ctle is None else config.reference_ctle.adc_db


def calculate_sweep(sweep, stage, is_automatic, targets, report=lambda done, total: None, is_auto_ctle=False):
    """
    Return the smallest eye at each target error rate, as {target: [SweepPoint for each value]}.

    With is_automatic, every value gets its own automatic sampling phase, and its own DFE taps in the DFE stage.
    PAM4 always has its own sampling phase. With is_auto_ctle, every value and target also gets the CTLE setting
    with the largest statistical eye height after the CTLE or the DFE.

    report(done, total) is called between the steps. An exception from it ends the calculation.
    """
    points = {target: [] for target in targets}
    choices = [ctle_choices(config) if is_auto_ctle else [config] for config in sweep.configs]
    # With automatic CTLE settings, each target needs the complete eye of its best setting.
    done, total = 0, sum(len(tried) + (len(targets) if is_auto_ctle else 0) for tried in choices)
    for tried in choices:
        # The channel is the same for every CTLE setting.
        response = measure_config_channel(tried[0]) if is_automatic and stage == "DFE" else None
        found = []
        for config in tried:
            report(done, total)
            done += 1
            if is_automatic:
                config = auto_receiver(config, stage, response)
            # The height decides, and needs only the sampling point.
            found.append((config, calculate_statistical_eye(config, stage, only_sampling_point=is_auto_ctle)))
        eyes = {}
        for target, target_points in points.items():
            best, eye = min(found, key=lambda item: smallest_opening(item[1], target).rank)
            ctle = None
            if is_auto_ctle:
                report(done, total)
                done += 1
                ctle = _ctle_setting(best)
                if ctle not in eyes:
                    eyes[ctle] = calculate_statistical_eye(best, stage)
                eye = eyes[ctle]
            target_points.append(SweepPoint(smallest_opening(eye, target), ctle))
    return points
