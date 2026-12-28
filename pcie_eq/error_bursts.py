"""
Error bursts of the PAM4 receiver: a simulation of millions of random symbols at the sampling point.

A wrong decision feeds back a wrong level, which can make the next decisions wrong too. The simulation in the
main window is too short to show how often this happens, and the statistical eye takes all earlier decisions as
correct. docs/ERROR_BURSTS.md names the sources, the checks, and what is left out.
"""

from dataclasses import dataclass, replace

import numpy as np

from pcie_eq.channel_response import HALF_SPAN, measure_config_channel
from pcie_eq.crosstalk import worst_crosstalk
from pcie_eq.cursors import apply_dfe_to_cursors, measure_cursors, pam4_tx_taps
from pcie_eq.impairments import edge_sides
from pcie_eq.metrics import has_jitter
from pcie_eq.pam4_rx import PAM4_LEVELS, count_pam4_errors, slice_pam4
from pcie_eq.pipeline import run_simulation
from pcie_eq.rx_eq import apply_ctle
from pcie_eq.statistical_eye import calculate_statistical_eye

__all__ = [
    "BLOCK", "ENOUGH_BURSTS", "Bursts", "ErrorBursts", "burst_key", "calculate_error_bursts", "decode_precoding",
    "find_bursts", "follow_wrong_decisions",
]

# Symbols that are simulated at once. A power of 2 is fast in the Fourier transform.
BLOCK = 2 ** 17
# More would hardly change the rates, but take long where many decisions are wrong.
ENOUGH_BURSTS = 10_000
_ENOUGH_ERRORS = 100_000
_STREAM = 3  # impairments.py and crosstalk.py use 0 to 2.
_LEVELS = np.array(PAM4_LEVELS)
# Jitter is rounded to this part of its RMS value, and cut off where it practically never gets.
_JITTER_STEP, _JITTER_LIMIT = 0.025, 8.0
# Edges that are this many symbols older than the sample can still move it.
_EDGE_AGES = np.arange(-4, 25)


@dataclass(frozen=True)
class Bursts:
    """
    Errors of one receiver. A burst starts and ends with a wrong symbol, and has no gap of correct symbols
    that is as long as the DFE. sizes counts its wrong symbols, and lengths also those between them.
    """
    symbol_errors: int
    bit_errors: int
    sizes: np.ndarray
    lengths: np.ndarray


@dataclass(frozen=True)
class ErrorBursts:
    """
    symbols is the number that was simulated. calculated_rate is the symbol error rate of the statistical eye.

    ideal has the errors with correct feedback, plain those with the feedback of the receiver's own decisions,
    and precoded those with the same feedback and precoding.
    """
    symbols: int
    calculated_rate: float
    ideal: Bursts
    plain: Bursts
    precoded: Bursts


def find_bursts(is_wrong, gap):
    """Return (sizes, lengths) of the bursts. gap correct symbols in a row end a burst."""
    wrong = np.flatnonzero(is_wrong)
    if wrong.size == 0:
        return np.zeros(0, dtype=int), np.zeros(0, dtype=int)
    breaks = np.flatnonzero(np.diff(wrong) > gap)
    first, last = np.concatenate([[0], breaks + 1]), np.concatenate([breaks, [wrong.size - 1]])
    return last - first + 1, wrong[last] - wrong[first] + 1


def decode_precoding(decided):
    """
    Undo the precoding of the transmitter.

    It sends p[n] = (d[n] - p[n - 1]) mod 4 for the data d, all as level indices from 0 to 3. So the receiver gets
    the data as (p[n] + p[n - 1]) mod 4. The symbol before the first one counts as 0.
    """
    decided = np.asarray(decided)
    before = np.concatenate([[0], decided[:-1]])
    return (decided + before) % 4


def follow_wrong_decisions(samples, sent, taps, thresholds):
    """
    Return the decided level indices of a DFE that feeds back its own decisions.

    samples have the feedback of the sent symbols already subtracted. The decisions are then correct without
    any further work, except where the noise alone causes an error, and in the symbols that follow one.
    """
    samples, thresholds = np.array(samples, dtype=float), np.sort(thresholds)
    decided = slice_pam4(samples, thresholds)
    taps = np.asarray(taps, dtype=float)
    reach, done = taps.size, -1
    for start in np.flatnonzero(decided != sent).tolist():
        if start <= done:
            continue
        current = start
        while True:
            done = min(current + reach, samples.size - 1)
            after = slice(current + 1, done + 1)
            error = _LEVELS[sent[current]] - _LEVELS[decided[current]]
            samples[after] += error * taps[:done - current]
            decided[after] = np.searchsorted(thresholds, samples[after], side="right")
            wrong = np.flatnonzero(decided[after] != sent[after])
            if wrong.size == 0:
                break
            current += 1 + int(wrong[0])
    return decided


def _circular_gain(weights, size):
    """Turn {delay in symbols: weight} into factors for the Fourier transform of a block."""
    table = np.zeros(size)
    for delay, weight in weights.items():
        table[delay % size] += weight
    return np.fft.rfft(table)


class _Receiver:
    """
    Samples at the sampling point, after the CTLE and a DFE with correct feedback.

    A block of symbols is taken as a ring, so that every sample has all of its neighbors.
    """

    def __init__(self, config, phase, size):
        ctle = config.ctle_gain, config.ctle_alpha, config.reference_ctle
        response, spb = measure_config_channel(config), config.spb
        self.size, tx_taps = size, pam4_tx_taps(config.cm2, config.cm1, config.cp1)
        cursors = measure_cursors(response, tx_taps, phase, spb, *ctle)
        self.gain = _circular_gain(apply_dfe_to_cursors(cursors, config.dfe_taps), size)

        self.noise_gain = None
        if config.noise_rms > 0.0:
            # The CTLE spreads the noise, so that neighboring samples are slightly related.
            unit = np.zeros(2 * HALF_SPAN)
            unit[HALF_SPAN] = config.noise_rms  # Not at the start, where the CTLE begins in its steady state.
            spread = apply_ctle(unit, *ctle, spb)[HALF_SPAN:]
            related = {}
            for delay in range(len(spread) // spb):
                related[delay] = related[-delay] = float(spread[:len(spread) - delay * spb] @ spread[delay * spb:])
            self.noise_gain = np.sqrt(np.maximum(_circular_gain(related, size).real, 0.0))

        self.crosstalk_gain = None
        if config.crosstalk is not None:
            self.crosstalk_gain = _circular_gain(dict(enumerate(worst_crosstalk(config)[0].tolist())), size)

        self.edges = []
        if has_jitter(config):
            # How much each edge changes the sample, for every size of its movement.
            step = np.concatenate([[0.0], np.cumsum(apply_ctle(response.impulse, *ctle, spb))])
            times = np.arange(step.size) - HALF_SPAN
            count = round(_JITTER_LIMIT / _JITTER_STEP)
            moves = np.arange(-count, count + 1) * _JITTER_STEP * config.jitter_rms * spb
            # One row for each side of the DJ, and in it one for each side of the DCD.
            self.has_dj, sides = config.jitter_dj > 0.0, np.array([-0.5, 0.5]) * spb
            moves = moves + (sides * config.jitter_dcd)[:, None] + (sides * config.jitter_dj)[:, None, None]
            # Duty cycle distortion makes every second edge late.
            self.late = (edge_sides(np.arange(size)) + 1) // 2
            for age in _EDGE_AGES.tolist():
                still = phase + 1 + spb * age
                change = np.interp(still - moves, times, step) - np.interp(still, times, step)
                if np.abs(change).max() > 1e-6:
                    self.edges.append((age, change))
            # The offset of a tap counts towards later symbols.
            self.tx_gain = _circular_gain({-offset: tap for offset, tap in tx_taps.items()}, size)

    def block(self, random):
        """Return the samples of one block, and the level indices that were sent."""
        sent = random.randint(4, size=self.size)
        symbols = np.fft.rfft(_LEVELS[sent])
        total = symbols * self.gain
        if self.noise_gain is not None:
            total += np.fft.rfft(random.standard_normal(self.size)) * self.noise_gain
        if self.crosstalk_gain is not None:
            total += np.fft.rfft(_LEVELS[random.randint(4, size=self.size)]) * self.crosstalk_gain
        samples = np.fft.irfft(total, self.size)
        if self.edges:
            levels = np.fft.irfft(symbols * self.tx_gain, self.size)
            edge = levels - np.roll(levels, 1)
            count = round(_JITTER_LIMIT / _JITTER_STEP)
            moves = np.rint(random.standard_normal(self.size) / _JITTER_STEP).astype(np.int64) + count
            moves = np.clip(moves, 0, 2 * count)
            dj_side = random.randint(2, size=self.size) if self.has_dj else 0
            for age, change in self.edges:
                samples += np.roll(edge * change[dj_side, self.late, moves], age)
        return samples, sent


class _Counter:
    def __init__(self, gap):
        self._gap = gap
        self.symbol_errors = self.bit_errors = self.bursts = 0
        self._sizes, self._lengths = [], []

    def add(self, decided, sent):
        symbol_errors, bit_errors = count_pam4_errors(decided, sent)
        sizes, lengths = find_bursts(decided != sent, self._gap)
        self.symbol_errors += symbol_errors
        self.bit_errors += bit_errors
        self.bursts += sizes.size
        self._sizes.append(sizes)
        self._lengths.append(lengths)

    def result(self):
        return Bursts(self.symbol_errors, self.bit_errors, np.concatenate(self._sizes), np.concatenate(self._lengths))


def _count_errors(blocks, taps, thresholds, count, report):
    """Return (number of symbols, ideal, plain, precoded) for blocks of samples with correct feedback."""
    # A DFE without taps still needs a gap, so that neighboring errors count as one burst.
    ideal, plain, precoded = (_Counter(max(1, len(taps))) for _ in range(3))
    done = 0
    while done < count:
        report(done, count)
        samples, sent = next(blocks)
        done += sent.size
        decided = follow_wrong_decisions(samples, sent, taps, thresholds)
        ideal.add(slice_pam4(samples, thresholds), sent)
        plain.add(decided, sent)
        # Random data stays random with precoding, so the same symbols can serve as the precoded ones.
        precoded.add(decode_precoding(decided), decode_precoding(sent))
        if plain.bursts >= ENOUGH_BURSTS or plain.symbol_errors >= _ENOUGH_ERRORS:
            break
    return done, ideal.result(), plain.result(), precoded.result()


def _with_dfe_phase(config):
    return replace(config, phase_stage="DFE")


def burst_key(config, count):
    """Return a value that is equal for all configs with the same result."""
    return replace(_with_dfe_phase(config), symbols=tuple(config.symbols)), count


def calculate_error_bursts(config, count, report=lambda done, total: None):
    """
    Return the ErrorBursts of a PAM4 config after the DFE, for at least count random symbols.

    It ends sooner after many errors. The sampling phase is the one of the DFE view. The thresholds are those with
    the lowest error rate in the statistical eye. report(done, total) is called between the blocks. An exception
    from it ends the calculation.
    """
    config = _with_dfe_phase(config)
    report(0, count)
    phase = run_simulation(config).t_center_phase
    eye = calculate_statistical_eye(config, "DFE", phase, only_sampling_point=True)
    openings = [eye.opening(index, 1.0) for index in range(len(PAM4_LEVELS) - 1)]
    receiver = _Receiver(config, phase, BLOCK)
    # RandomState output is frozen across NumPy versions.
    random = np.random.RandomState([config.impairment_seed, _STREAM])
    blocks = iter(lambda: receiver.block(random), None)
    thresholds = [opening.threshold for opening in openings]
    results = _count_errors(blocks, config.dfe_taps, thresholds, count, report)
    return ErrorBursts(results[0], sum(opening.error_rate for opening in openings), *results[1:])
