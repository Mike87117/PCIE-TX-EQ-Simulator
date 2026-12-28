"""The result at the end of the link, whatever a plot shows, and how the last change moved it. Without an interface."""

from dataclasses import dataclass

from pcie_eq.preset_compare import statistical_config
from pcie_eq.result_texts import format_rate
from pcie_eq.statistical_eye import Opening, calculate_statistical_eye

__all__ = ["BETTER", "SAME", "WORSE", "LinkHistory", "LinkResult", "LinkText", "describe_link", "last_stage", "measure_link"]

BETTER, WORSE, SAME = "better", "worse", "same"


@dataclass(frozen=True)
class LinkResult:
    """The statistical eye after the last stage in use, at the sampling point. Its width is not measured."""
    stage: str
    target: float
    opening: Opening

    @property
    def is_closed(self):
        return self.opening.height <= 0.0


def last_stage(config):
    """Return the last receiver stage that does something. The ones after it do not change the signal."""
    if any(config.dfe_taps):
        return "DFE"
    return "CTLE" if config.reference_ctle is not None or config.ctle_gain > 0.0 else "Channel"


def measure_link(config, target):
    """Return the LinkResult of an NRZ config. This is fast enough to follow a slider."""
    stage = last_stage(config)
    eye = calculate_statistical_eye(config, stage, only_sampling_point=True)
    return LinkResult(stage, target, eye.opening(0, target))


class LinkHistory:
    """
    Keeps the present result, and the one before the last step of undo.

    So the shown difference is always what Undo would take back, and dragging a slider compares with its start.
    """

    def __init__(self):
        self.result = self.before = None
        self._settings, self._step = None, 0

    def update(self, config, target, step):
        """Measure the config if anything that matters has changed. step is the number of the last step."""
        settings = statistical_config(config, last_stage(config), config.sampling_phase), target
        if settings == self._settings and step == self._step:
            return
        if step != self._step:
            self.before, self._step = self.result, step
        if settings != self._settings:
            self.result, self._settings = measure_link(config, target), settings


@dataclass(frozen=True)
class LinkText:
    """What the panel of the link shows. trend is BETTER, WORSE or SAME, and belongs to change or, if that is "", to note."""
    value: str
    change: str
    note: str
    trend: str
    is_alert: bool


def describe_link(result, before, units):
    """Return the LinkText of a result, compared with the one before the last change. before is None without a change."""
    if not result.is_closed:
        limit = units.limit_level if units.is_checked(result.target) else 0.0
        note = f"Limit {units.voltage(limit)}" if limit > 0.0 else ""
        change, trend = _compare_heights(result, before, units)
        return LinkText(units.voltage(result.opening.height), change, note, trend, result.opening.height < limit)
    rate = format_rate(result.opening.error_rate)
    if before is None or not before.is_closed:
        change = "" if before is None else f"was {units.voltage(before.opening.height)}"
        return LinkText("closed", change, f"Error rate {rate}", WORSE if change else SAME, True)
    # The height is 0 both times. The error rate still tells which way it goes.
    old = format_rate(before.opening.error_rate)
    if rate == old:
        return LinkText("closed", "", f"Error rate {rate}", SAME, True)
    trend = BETTER if result.opening.error_rate < before.opening.error_rate else WORSE
    return LinkText("closed", "", f"Error rate {rate}, was {old}", trend, True)


def _compare_heights(result, before, units):
    if before is None:
        return "", SAME
    if before.is_closed:
        return "was closed", BETTER
    text = units.voltage(result.opening.height - before.opening.height)
    if float(text.split()[0]) == 0.0:
        return "no change", SAME
    return (text, WORSE) if text.startswith("-") else (f"+{text}", BETTER)
