"""What the window of View Channel shows, without an interface."""

from dataclasses import dataclass

import numpy as np

from pcie_eq.channel_response import HALF_SPAN, ChannelResponse, gain_db, measure_channel_response
from pcie_eq.cursors import apply_dfe_to_cursors, measure_cursors, nrz_tx_taps, pam4_tx_taps
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.rx_eq import apply_ctle

__all__ = [
    "CTLE_COLOR", "CURSORS", "CURSOR_TITLE", "GAIN_TITLE", "IMPULSE_LABEL", "IMPULSE_TITLE", "MAX_FREQUENCY",
    "STAGE_COLORS", "ChannelView", "cursor_name", "cursor_stages", "take_channel_view",
]

# In parts of the symbol rate.
MAX_FREQUENCY = 1.0
FIRST_CURSOR, LAST_CURSOR = -3, 10
CURSORS = tuple(range(FIRST_CURSOR, LAST_CURSOR + 1))
# Of the cursors after the channel, the CTLE and the DFE. The gains have the color of the same stage.
STAGE_COLORS = ((50, 150, 255), (255, 165, 0), (90, 200, 90))
CTLE_COLOR = (190, 190, 190)
IMPULSE_TITLE, IMPULSE_LABEL = "Impulse Response", "Weight per 1/32 UI"
GAIN_TITLE = "Channel Gain (insertion loss is the drop below 0 dB)"
CURSOR_TITLE = "Pulse Cursors (after TX EQ)"


def _fixed(value, digits):
    return f"{round(float(value), digits) + 0.0:.{digits}f}"  # Adding 0.0 turns -0.0 into 0.0.


def cursor_name(k):
    return "Main" if k == 0 else f"Pre{-k}" if k < 0 else f"Post{k}"


def cursor_stages(config, response, phase):
    """Return {stage: {k: cursor}} after the channel, the CTLE and the DFE of a simulation config."""
    is_nrz = isinstance(config, NrzSimulationConfig)
    taps = nrz_tx_taps(config.pre_db, config.de_db) if is_nrz else pam4_tx_taps(config.cm2, config.cm1, config.cp1)
    after_ctle = measure_cursors(
        response, taps, phase, config.spb, config.ctle_gain, config.ctle_alpha, config.reference_ctle
    )
    return {
        "Channel": measure_cursors(response, taps, phase, config.spb),
        "CTLE": after_ctle,
        "DFE": apply_dfe_to_cursors(after_ctle, config.dfe_taps),
    }


@dataclass(frozen=True)
class ChannelView:
    """The curves and texts of the window. The gains of the CTLE are None if it is off."""

    response: ChannelResponse
    stages: dict
    ctle_db: np.ndarray | None
    total_db: np.ndarray | None

    @property
    def impulse(self):
        """The time in UI and the weights without the flat ends, but with at least 1 UI on each side of the response."""
        size, spb = np.abs(self.response.impulse), round(1 / (self.response.time_ui[1] - self.response.time_ui[0]))
        visible = np.flatnonzero(size > 1e-3 * size.max())
        shown = slice(max(0, visible[0] - spb), min(size.size, visible[-1] + spb + 1))
        return self.response.time_ui[shown], self.response.impulse[shown]

    @property
    def gains(self):
        """The frequency, and the gains of the channel, the CTLE and both. The last two are left out without a CTLE."""
        shown = self.response.frequency <= MAX_FREQUENCY
        curves = [self.response.gain_db] + ([] if self.ctle_db is None else [self.ctle_db, self.total_db])
        return self.response.frequency[shown], [gain[shown] for gain in curves]

    @property
    def gain_range(self):
        gains = self.gains[1]
        lowest, highest = min(gain.min() for gain in gains), max(gain.max() for gain in gains)
        return max(-60.0, min(-10.0, lowest)), max(3.0, highest + 3.0)

    def bars(self):
        """Return (stage, x, heights, width) of the bars of each stage, which stand next to each other."""
        width, shown = 0.8 / len(self.stages), np.array(CURSORS)
        return [
            (name, shown + (index - (len(self.stages) - 1) / 2) * width, [cursors[k] for k in CURSORS], width)
            for index, (name, cursors) in enumerate(self.stages.items())
        ]

    def describe(self, description):
        """Return the line above the plots. description names the channel."""
        response = self.response
        text = (
            f"Channel: {description}    DC gain: {_fixed(response.gain_db[0], 2)} dB    "
            f"Loss at Nyquist: {_fixed(response.nyquist_loss_db, 2)} dB"
        )
        if self.ctle_db is not None:
            boost = np.interp(0.5, response.frequency, self.ctle_db) - self.ctle_db[0]
            text += f"    CTLE boost, DC to Nyquist: {_fixed(boost, 2)} dB"
        return text

    def describe_cursors(self):
        """Return a line for each stage."""
        lines = []
        for name, cursors in self.stages.items():
            isi = sum(abs(value) for k, value in cursors.items() if k != 0)
            values = "   ".join(f"{cursor_name(k)} {_fixed(cursors[k], 3)}" for k in range(-1, 4))
            lines.append(f"{name}:   {values}   ISI sum {isi:.3f}")
        return lines


def take_channel_view(channel, config, phase):
    """channel is the ChannelConfig in use, config the settings of the simulation, and phase the sampling phase in samples."""
    response = measure_channel_response(channel, config.spb)

    def equalize(wave):
        """Return the same array if the CTLE is off."""
        return apply_ctle(wave, config.ctle_gain, config.ctle_alpha, config.reference_ctle, config.spb)

    equalized, gains = equalize(response.impulse), (None, None)
    if equalized is not response.impulse:
        unit = np.zeros(response.impulse.size)
        unit[HALF_SPAN] = 1.0
        gains = gain_db(equalize(unit)), gain_db(equalized)
    return ChannelView(response, cursor_stages(config, response, phase), *gains)
