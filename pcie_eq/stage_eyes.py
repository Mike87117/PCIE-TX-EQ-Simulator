"""The eye after every stage of a link at the same time, for drawing. Without an interface."""

import numpy as np

from pcie_eq.dfe_view import first_shown_symbol
from pcie_eq.link_result import last_stage, measure_openings
from pcie_eq.sampling import NRZ_WARMUP_SYMBOLS, select_phase_centered_trace_starts

__all__ = [
    "RECEIVER_STAGES", "bit_trace", "eye_traces", "first_shown_bit", "is_in_use", "measure_stages", "pick_range", "receiver_waves",
]

RECEIVER_STAGES = ("Channel", "CTLE", "DFE")
_RANGES = (0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.55, 0.8, 1.0, 1.3, 1.8, 2.5, 4.0, 6.0, 10.0)
# A range is left for a smaller one only when the signal fills less than this part of it. One could otherwise not see
# that the signal becomes smaller.
_KEEP = 0.28
_RUN = 4


def is_in_use(config):
    """Return {stage: whether it changes the signal}."""
    return {
        "Channel": True, "CTLE": config.reference_ctle is not None or config.ctle_gain > 0.0, "DFE": any(config.dfe_taps),
    }


def receiver_waves(result, config, phase):
    """
    Return the waveform after every receiver stage. phase: The sample of each symbol at which the receiver decides.

    The DFE corrects samples. Its correction is held here from half a UI before a sample to half a UI after it,
    as in the usual pictures of an eye after a DFE. At the samples themselves the wave is exact.
    """
    decisions = np.asarray(result.dfe_decisions, dtype=float)
    feedback = np.zeros(decisions.size)
    for delay, tap in enumerate(config.dfe_taps, start=1):
        feedback[delay:] += tap * decisions[:-delay]
    first = phase - config.spb // 2
    bits = np.clip((np.arange(result.ctle_wave.size) - first) // config.spb, 0, decisions.size - 1)
    return {"Channel": result.ch_wave, "CTLE": result.ctle_wave, "DFE": result.ctle_wave - feedback[bits]}


def first_shown_bit(symbols):
    """
    Return the first bit of a part that shows best what a line does: several equal bits, and then a single other one.

    The signal goes far to one side during the equal bits, and has only one bit of time to come back. With more than
    two levels, the first one of the largest changes is shown.
    """
    symbols = np.asarray(symbols, dtype=float)
    changes = {}
    for bit in range(NRZ_WARMUP_SYMBOLS + _RUN, len(symbols) - 20):
        run, single, after = symbols[bit - _RUN:bit], symbols[bit], symbols[bit + 1]
        if (run == run[0]).all() and single != run[0] and after == run[0]:
            changes[bit - _RUN] = abs(single - run[0])
    return max(changes, key=changes.get) if changes else first_shown_symbol(symbols, NRZ_WARMUP_SYMBOLS)


def bit_trace(wave, phase, spb, bit, has_steps=False):
    """Return the trace of one bit in the eye, as in eye_traces()."""
    start = (bit - 1) * spb + phase
    steps = np.arange(max(0, -start), min(2 * spb + 1, len(wave) - start))
    times, trace = steps / spb, wave[start + steps].astype(float)
    if has_steps:
        breaks = np.searchsorted(steps, [spb // 2, spb + spb // 2])
        times, trace = np.insert(times, breaks, np.nan), np.insert(trace, breaks, np.nan)
    return times, trace


def eye_traces(wave, phase, spb, count, has_steps=False):
    """
    Return the traces of an eye as one line, which is interrupted between the traces. The samples are at 1 UI.

    has_steps: Leave out the lines at which the DFE changes its correction. They are no part of the signal.
    """
    starts = select_phase_centered_trace_starts(len(wave), spb, phase, count, NRZ_WARMUP_SYMBOLS)
    steps = np.arange(2 * spb + 1)
    times, starts = steps / spb, starts[starts + steps[-1] < len(wave)]
    traces = wave[starts[:, None] + steps].astype(float)
    if has_steps:
        breaks = [spb // 2, spb + spb // 2]
        times, traces = np.insert(times, breaks, np.nan), np.insert(traces, breaks, np.nan, axis=1)
    times = np.append(times, np.nan)
    traces = np.column_stack([traces, np.full(len(traces), np.nan)])
    return np.tile(times, len(traces)), traces.ravel()


def measure_stages(config, target, last, phase=None):
    """
    Return {stage: the openings of its eyes} for every stage in use.

    last: The openings after the last one, which are known already. phase: As for measure_openings().
    """
    end = last_stage(config)
    return {
        stage: last if stage == end else measure_openings(config, stage, target, phase)
        for stage, is_used in is_in_use(config).items() if is_used
    }


def pick_range(largest, present=None):
    """Return the end of a voltage axis for a signal of this size. The present one is kept until the signal is much smaller."""
    if present is not None and _KEEP * present < largest <= present:
        return present
    return next((end for end in _RANGES if end >= largest), largest)
