"""What one stage of the signal chain does to a single bit, without an interface."""

from dataclasses import dataclass, replace

import numpy as np

from pcie_eq.channel_config import ChannelConfig, apply_channel
from pcie_eq.channel_response import HALF_SPAN, measure_config_channel
from pcie_eq.crosstalk import crosstalk_wave
from pcie_eq.cursors import nrz_tx_taps, pam4_tx_taps
from pcie_eq.impairments import add_receiver_noise, jittered_wave
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.rx_eq import apply_ctle

__all__ = ["FIRST_UI", "LAST_UI", "StageView", "take_stage_view"]

# The calculated time, with the sample of the bit itself at 0.
FIRST_UI, LAST_UI = -2, 8
# The plot ends here, or later if there is still more than this part of the peak: a reflection or a long tail.
_USUAL_END, _VISIBLE = 4, 0.07
# So many times the bit is sent with noise, and after so many UI again. An odd number lets duty cycle distortion make it
# long and short in turn.
_REPEATS, _PERIOD = 40, 13
_NO_EQ = {0: 1.0}


@dataclass(frozen=True)
class StageView:
    """
    The signal before and after a stage, each as (name, x, y). x is a time in UI and y a voltage.

    before_dots, after_dots: x and y of the samples, as far as they matter.
    end: The UI up to which there is something to see. It is the same for every stage.
    """

    title: str
    before: tuple
    after: tuple
    after_dots: tuple | None = None
    before_dots: tuple | None = None
    end: int = _USUAL_END


def _pulse(impulse, tx_taps, config, phase):
    """Return the time in UI and the voltage of one single bit that went through an impulse response."""
    spb = config.spb
    step = np.concatenate([[0.0], np.cumsum(impulse)])
    # Sample s of the wave is step[s + 1] - step[s + 1 - spb], as in measure_cursors().
    samples = HALF_SPAN + phase + np.arange(FIRST_UI * spb, LAST_UI * spb + 1)
    voltage = np.zeros(samples.size)
    for offset, tap in tx_taps.items():
        ends = samples + 1 + offset * spb
        voltage += tap * (step[ends] - step[ends - spb])
    return np.arange(FIRST_UI * spb, LAST_UI * spb + 1) / spb, voltage


def _end(pulse):
    time, size = pulse[0], np.abs(pulse[1])
    return max(_USUAL_END, int(np.ceil(time[size > _VISIBLE * size.max()][-1])))


def _dots(pulse, spb):
    return pulse[0][::spb], pulse[1][::spb]


def _impairments(pulse, tx_taps, config):
    """Send the bit many times, far enough from each other, with noise, jitter and crosstalk."""
    spb, (time, voltage) = config.spb, pulse
    channel = config.channel or ChannelConfig(mode="legacy_lowpass", alpha=config.channel_alpha)
    levels = np.zeros(_REPEATS * _PERIOD)
    for offset, tap in tx_taps.items():
        levels[-FIRST_UI - offset::_PERIOD] = tap
    sent = jittered_wave(
        levels, spb, config.jitter_rms, config.impairment_seed, config.jitter_dj, config.jitter_dcd
    )
    # Only the difference goes through the channel. The end of one bit is then not added to the next one.
    change = apply_channel(sent - np.repeat(levels, spb), channel).values
    if config.crosstalk is not None:
        change = change + crosstalk_wave(config, channel, (-1.0, 1.0), config.sampling_phase, change.size)
    change = add_receiver_noise(change, config.noise_rms, config.impairment_seed)
    copies = np.full((_REPEATS, voltage.size + 1), np.nan)  # The end of each row separates the curves.
    for copy, start in zip(copies, range(config.sampling_phase, change.size, _PERIOD * spb)):
        copy[:-1] = voltage + change[start:start + voltage.size]
    return StageView(
        "One Bit, Received Many Times", ("Without noise", time, voltage),
        ("With noise", np.tile(np.append(time, np.nan), _REPEATS), copies.ravel()),
    )


def take_stage_view(stage, config, phase=None):
    """
    stage is a key of the signal chain, and config the settings of a simulation.

    For PAM4, phase is the sample at which the receiver decides, and "noise" is no possible stage.
    """
    is_nrz = isinstance(config, NrzSimulationConfig)
    taps = nrz_tx_taps(config.pre_db, config.de_db) if is_nrz else pam4_tx_taps(config.cm2, config.cm1, config.cp1)
    phase = config.sampling_phase if phase is None else phase
    impulse = measure_config_channel(config).impulse
    received = _pulse(impulse, taps, config, phase)
    return replace(_take(stage, config, impulse, taps, received, phase), end=_end(received))


def _take(stage, config, impulse, taps, received, phase):
    if stage == "noise":
        return _impairments(received, taps, config)
    if stage == "tx":
        return StageView(
            "One Bit after the Channel", ("No TX EQ", *_pulse(impulse, _NO_EQ, config, phase)), ("With TX EQ", *received),
            _dots(received, config.spb),
        )
    if stage == "channel":
        unit = np.zeros(impulse.size)
        unit[HALF_SPAN] = 1.0
        return StageView(
            "One Bit through the Channel", ("Sent", *_pulse(unit, taps, config, phase)), ("After channel", *received),
            _dots(received, config.spb),
        )
    equalized = _pulse(
        apply_ctle(impulse, config.ctle_gain, config.ctle_alpha, config.reference_ctle, config.spb), taps, config, phase,
    )
    if stage == "ctle":
        return StageView(
            "One Bit through the CTLE", ("Before CTLE", *received), ("After CTLE", *equalized), _dots(equalized, config.spb)
        )
    time, before = _dots(equalized, config.spb)
    removed = np.zeros(time.size)
    after = removed[1 - FIRST_UI:]  # With 16 taps, the last ones are later than the calculated time.
    shown = config.dfe_taps[:after.size]
    after[:len(shown)] = shown
    return StageView(
        "One Bit through the DFE", ("Before DFE", *equalized), ("After DFE", time, before - removed),
        (time, before - removed), (time, before),
    )
