"""
Eye opening at a low error rate, calculated from probabilities instead of a long simulation.

For every sampling time, the voltage is a sum of independent parts: what each random symbol adds
through the channel, the noise, crosstalk, and the movement of each transmitted edge by jitter. The
distribution of the sum follows from the distributions of the parts. docs/STATISTICAL_EYE.md
describes the method, its checks, and what it leaves out.
"""

from dataclasses import dataclass
from itertools import product
from math import erf, sqrt

import numpy as np

from pcie_eq.channel_response import HALF_SPAN, measure_config_channel
from pcie_eq.crosstalk import worst_crosstalk
from pcie_eq.cursors import pam4_tx_taps
from pcie_eq.impairments import edge_sides
from pcie_eq.metrics import has_jitter
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.pam4_rx import PAM4_LEVELS
from pcie_eq.pipeline import run_simulation
from pcie_eq.rx_eq import apply_ctle
from pcie_eq.tx_eq import tx_eq_levels

__all__ = ["DEFAULT_TARGET", "FLOOR", "STAGES", "Opening", "StatisticalEye", "calculate_statistical_eye"]

STAGES = ("Channel", "CTLE", "DFE")
# Error rates that PCIe uses for NRZ (up to 32 GT/s) and for PAM4 (64 GT/s).
DEFAULT_TARGET = {"NRZ": 1e-12, "PAM4": 1e-6}

_GRID = {"NRZ": 4096, "PAM4": 2048}
# No eye is wider than 1 UI, so both of its ends are seen from every sampling phase.
_REACH_UI = 1.0
# How often the time steps of 1/32 UI are halved at the ends of a width that is asked for more exactly.
_HALVINGS = 4
# Rounding in the Fourier transform makes smaller rates meaningless.
FLOOR = 1e-14
# Jitter kernels are calculated for this many sizes of an edge, up to the largest one.
_EDGE_SIZES = 64
# Edges with less than this part of the largest effect of jitter are not linked to the symbols. At 0.3, the PAM4
# error rate was up to thousands of times too high, and eyes at 1e-9 were closed that are open.
_LINKED_PART = 0.03
_BLOCK = 64
_ALL = slice(None)


@dataclass(frozen=True)
class Opening:
    """
    One eye at a target error rate. The width is measured at the threshold. 0 means closed.

    voltages and offsets_ui are the ends of the height and of the width.
    """
    threshold: float
    height: float
    width_ui: float
    error_rate: float
    voltages: tuple[float, float] = (0.0, 0.0)
    offsets_ui: tuple[float, float] = (0.0, 0.0)


@dataclass(frozen=True)
class StatisticalEye:
    """
    offset_ui is the time from the sampling point, and density[time, voltage] adds up to 1 for each time.

    errors[eye, time, voltage] is the rate at which a slicer with this threshold decides wrongly
    between the levels above and below the eye, from the lowest eye to the highest.
    """
    offset_ui: np.ndarray
    voltage: np.ndarray
    density: np.ndarray
    errors: np.ndarray

    @property
    def _center(self):
        return int(np.argmin(np.abs(self.offset_ui)))

    def threshold_index(self, eye):
        """Middle of the thresholds with the lowest error rate at the sampling point."""
        rates = self.errors[eye, self._center]
        best = np.flatnonzero(rates <= rates.min())
        return int(best[best.size // 2])

    def bathtub(self, eye):
        """Error rate against the time, with the threshold of the sampling point."""
        return self.errors[eye, :, self.threshold_index(eye)]

    def contour(self, eye, target):
        """Return a closed line (offsets, voltages) around the thresholds and times that reach the target."""
        columns, low, high = [], [], []
        for column, rates in enumerate(self.errors[eye]):
            best = np.flatnonzero(rates <= target)
            if best.size:
                columns.append(self.offset_ui[column])
                low.append(self.voltage[best[0]])
                high.append(self.voltage[best[-1]])
        if not columns:
            return np.array([]), np.array([])
        # Columns that are not neighbors belong to separate openings.
        line_x, line_y = [], []
        gaps = np.flatnonzero(np.diff(columns) > 1.5 * (self.offset_ui[1] - self.offset_ui[0])) + 1
        for part in np.split(np.arange(len(columns)), gaps):
            x, bottom, top = (np.array(values)[part] for values in (columns, low, high))
            line_x += [*x, *x[::-1], x[0], np.nan]
            line_y += [*bottom, *top[::-1], bottom[0], np.nan]
        return np.array(line_x[:-1]), np.array(line_y[:-1])

    def nearest_open_time(self, eye, target):
        """Return the time nearest to the sampling point at which some threshold reaches the target, or None."""
        times = self.offset_ui[self.errors[eye].min(axis=1) <= target]
        return float(times[np.argmin(np.abs(times))]) if times.size else None

    def opening(self, eye, target):
        """Measure one eye at a target error rate."""
        index, center = self.threshold_index(eye), self._center
        low, high = _open_range(self.voltage, self.errors[eye, center], index, target)
        first, last = _open_range(self.offset_ui, self.bathtub(eye), center, target)
        return Opening(
            float(self.voltage[index]), high - low, last - first, float(self.errors[eye, center, index]),
            (low, high), (first, last),
        )


def _open_range(axis, rates, start, target):
    """Return the ends of the unbroken range around start with rates up to target. They are equal if there is none."""
    if rates[start] > target:
        return float(axis[start]), float(axis[start])
    logs = np.log10(rates) - np.log10(target)
    ends = []
    for direction in (-1, 1):
        i = start
        while 0 <= i + direction < rates.size and rates[i + direction] <= target:
            i += direction
        j = i + direction
        if not 0 <= j < rates.size:
            ends.append(axis[i])
        else:
            # Between two points, the logarithm of the rate is taken as a straight line.
            part = logs[i] / (logs[i] - logs[j]) if logs[j] != logs[i] else 0.0
            ends.append(axis[i] + part * (axis[j] - axis[i]))
    return float(ends[0]), float(ends[1])


class _Grid:
    """Voltage grid, and the Fourier transforms of distributions on it."""

    def __init__(self, size, half_range, sigma, is_exact):
        self.size, self.step = size, 2 * half_range / size
        self.voltage = (np.arange(size) - size // 2) * self.step
        self.gauss = self._gaussian(sigma)
        # Noise removes the fast parts of the distribution, so they need not be calculated.
        self.used = int(np.flatnonzero(np.abs(self.gauss) > 1e-15)[-1]) + 1
        self.gauss = self.gauss[:self.used]
        self._turns = np.exp(-2j * np.pi * np.arange(size) / size)
        self._bins = np.arange(self.used)
        # With enough noise, voltages between the steps need no rounding. With less, the density would ring.
        self._is_exact = is_exact and self.used <= size // 2

    def _gaussian(self, sigma):
        if sigma <= 0.0:
            return np.ones(self.size // 2 + 1)
        edges = (np.arange(self.size + 1) - self.size // 2 - 0.5) * self.step / (sigma * sqrt(2))
        values = np.sign(edges)
        near = np.abs(edges) < 6.0  # Farther away, erf is exactly 1 or -1 in floating point.
        values[near] = [erf(edge) for edge in edges[near].tolist()]
        return np.fft.rfft(np.fft.ifftshift(np.diff(values) / 2)).real

    def shifts(self, values):
        """Transforms of fixed voltages."""
        steps = np.asarray(values) / self.step
        if self._is_exact:
            return np.exp(steps[..., None] * (-2j * np.pi / self.size * self._bins))
        steps = np.rint(steps).astype(np.int64)
        # The size is a power of 2, so this is the remainder of the division by it.
        return self._turns[steps[..., None] * self._bins & (self.size - 1)]

    def spreads(self, values, weights):
        """Transforms of distributions, one for each row of voltages."""
        rows = np.rint(values / self.step).astype(np.int64) % self.size
        flat = (rows + self.size * np.arange(len(rows))[:, None]).ravel()
        table = np.bincount(flat, np.tile(weights, len(rows)), len(rows) * self.size)
        return np.fft.rfft(table.reshape(len(rows), self.size))[:, :self.used]

    def density(self, transform):
        full = np.zeros((len(transform), self.size // 2 + 1), dtype=complex)
        full[:, :self.used] = transform * self.gauss
        return np.maximum(np.fft.fftshift(np.fft.irfft(full, self.size), axes=-1), 0.0)


class _Transmitter:
    """
    The level that is sent for a symbol depends on some neighbors.

    A window holds the symbols that decide the levels of a symbol and of the one before it.
    Windows are numbered with the oldest symbol as the leading digit.
    """

    def __init__(self, config, is_nrz):
        self.symbols = np.array((-1.0, 1.0) if is_nrz else PAM4_LEVELS)
        if is_nrz:
            self.taps, offsets = None, (-1, 0, 1)
        else:
            taps = pam4_tx_taps(config.cm2, config.cm1, config.cp1)
            self.taps = {offset: tap for offset, tap in taps.items() if tap != 0.0 or offset == 0}
            offsets = tuple(self.taps)
        # At least one neighbor, because _forward() needs states of two or more symbols.
        self.first, self.last = min(offsets), max(*offsets, 1 + min(offsets))
        self.count = self.last - self.first + 2
        parts = np.array(list(product(self.symbols, repeat=self.count - 1)))
        if is_nrz:
            levels = np.array([tx_eq_levels(part, config.pre_db, config.de_db)[1] for part in parts])
        else:
            levels = sum(tap * parts[:, offset - self.first] for offset, tap in self.taps.items())
        number = np.arange(self.symbols.size ** self.count)
        self.states = len(parts)
        self.edge = levels[number % self.states] - levels[number // self.symbols.size]
        self.state_symbols = parts
        self.level, self.now = levels, parts[:, -self.first]


def _far_transform(grid, symbols, weights):
    """Transform of what symbols add that share no window with the others."""
    total = np.ones(grid.used, dtype=complex)
    for weight in weights:
        total = total * grid.shifts(symbols * weight).mean(axis=0)
    return total


@dataclass(frozen=True)
class _Kernels:
    """One transform for each window. Many windows share the same one, so table holds the different ones."""
    table: np.ndarray
    rows: np.ndarray

    def for_forward(self, bins, size):
        """The windows that end in the first half of the states."""
        return self.table[:, bins][self.rows.reshape(size, 2, -1)[:, 0].ravel()]

    def for_backward(self, bins):
        """The windows that start with the first half of the states."""
        return self.table[:, bins][self.rows[:self.rows.size // 2]]


def _all_states(half):
    """
    Add the second half of the states.

    With all symbols inverted, every voltage is inverted, and its transform is the complex conjugate.
    The states are numbered so that the inverse of a state has the mirrored position.
    """
    return np.concatenate([half, half[::-1].conj()])


def _forward(half, newest, jitter, size):
    """
    Add the next symbol. A state holds the last symbols of a window, without the oldest.

    Only the first half of the states is given and returned. newest is the kernel for each of these new
    states, and jitter is one for each window that ends in them, with the oldest symbol as the first index.
    """
    count, bins = half.shape
    before = _all_states(half).reshape(size, -1, 1, bins)[:, :count // size]
    if jitter is None:
        total = np.repeat(before.sum(axis=0), size, axis=1)
    else:
        jitter = jitter.reshape(size, -1, size, bins)
        jitter *= before
        total = jitter.sum(axis=0)
    total = total.reshape(count, bins)
    total *= newest
    total /= size
    return total


def _backward(half, newest, jitter, size):
    """
    The same from the other end: add the first symbol that the state does not hold.

    newest is the kernel for each of the given states, and jitter is one for each window that starts with a new state.
    """
    count, bins = half.shape
    after = _all_states(half * newest).reshape(-1, size, bins)
    if jitter is None:
        total = after.sum(axis=1)
        total = np.concatenate([total] * (count // len(total)))
    else:
        jitter = jitter.reshape(-1, *after.shape)
        jitter *= after
        total = jitter.sum(axis=2).reshape(count, bins)
    total /= size
    return total


class _Calculation:
    def __init__(self, config, stage):
        is_nrz = isinstance(config, NrzSimulationConfig)
        self.spb = config.spb
        self.tx = _Transmitter(config, is_nrz)
        impulse, unit = measure_config_channel(config).impulse, np.zeros(2 * HALF_SPAN)
        unit[HALF_SPAN] = 1.0
        if stage != "Channel":
            impulse, unit = (
                apply_ctle(wave, config.ctle_gain, config.ctle_alpha, config.reference_ctle, self.spb)
                for wave in (impulse, unit)
            )
        self.step = np.concatenate([[0.0], np.cumsum(impulse)])
        self._step_times = np.arange(self.step.size) - HALF_SPAN
        self.taps = tuple(config.dfe_taps) if stage == "DFE" else ()
        self.noise = config.noise_rms * float(np.sqrt(np.sum(unit ** 2)))
        # What each symbol of the neighboring lane adds. The time between the lanes is always the worst one,
        # so this is equal at every time of the eye.
        self.crosstalk = np.array([])
        if config.crosstalk is not None:
            self.crosstalk = worst_crosstalk(config, with_ctle=stage != "Channel")[0]
        self.symbol_index = np.arange(-(HALF_SPAN // self.spb - 4), HALF_SPAN // self.spb - 4)
        self.grid_size = _GRID["NRZ" if is_nrz else "PAM4"]
        # Jitter in samples with its probabilities. Random jitter has cells of equal width.
        self.moves, self.move_weights = np.zeros(1), np.ones(1)
        if config.jitter_rms > 0.0:
            cells = np.linspace(-8.0, 8.0, 641)
            self.moves = (cells[1:] + cells[:-1]) / 2 * config.jitter_rms * self.spb
            self.move_weights = np.diff([erf(cell / sqrt(2)) for cell in cells]) / 2
        if config.jitter_dj > 0.0:
            side = config.jitter_dj / 2 * self.spb
            self.moves = np.concatenate([self.moves - side, self.moves + side])
            self.move_weights = np.tile(self.move_weights / 2, 2)
        self.distortion = config.jitter_dcd / 2 * self.spb
        self.has_jitter = has_jitter(config)

    def _response(self, samples):
        """Response to a step, this many samples after it. Values between samples are interpolated."""
        return np.interp(samples, self._step_times, self.step)

    def distributions(self, time):
        """Return the voltage grid and a density for each value of the symbol that is sampled."""
        tx, k = self.tx, self.symbol_index
        # What a level that is held during symbol k adds at this time.
        held = self._response(time - self.spb * k) - self._response(time - self.spb * (k + 1))
        if tx.taps is not None:
            # The transmitter is linear, so its taps can be moved into the pulse.
            held = sum(tap * np.roll(held, offset) for offset, tap in tx.taps.items())
        dfe = np.zeros(k.size)
        for back, tap in enumerate(self.taps, start=1):
            dfe[k == -back] = tap
        weight = held - dfe if tx.taps is not None else held

        largest = np.abs(tx.level).max() if tx.taps is None else 1.0
        # With duty cycle distortion, the sampled symbol begins either with a late or with an early edge.
        cases = [self._moved_edges(time, side) for side in ((1, -1) if self.distortion > 0.0 else (1,))]
        half_range = 1.05 * (
            largest * np.abs(held).sum() + np.abs(dfe).sum() + 8 * self.noise
            + np.abs(self.crosstalk).sum()
            + np.abs(tx.edge).max() * max(sum(np.abs(change).max() for change in moved.values()) for moved in cases)
        ) + 1e-6
        step = 2 * half_range / self.grid_size
        # Symbols that add less than half a grid step would be rounded to nothing.
        small = (largest * np.abs(held) < step / 2) & (dfe == 0.0)
        few = np.abs(self.crosstalk) < step / 2
        variance = self.noise ** 2 + np.sum((weight[small] * largest) ** 2) + np.sum(self.crosstalk[few] ** 2)
        # NRZ has more steps, and many more voltages to calculate.
        grid = _Grid(self.grid_size, half_range, sqrt(variance), is_exact=tx.taps is not None)
        # The same holds for edges whose jitter moves the voltage by less than half a step.
        reach = np.abs(tx.edge).max()
        kept = {int(index): (weight[i], held[i], dfe[i]) for i, index in enumerate(k) if not small[i]}
        solve = self._linear if tx.taps is not None else self._with_states
        far, densities = _far_transform(grid, tx.symbols, self.crosstalk[~few]), []
        for moved in cases:
            moved = {index: change for index, change in moved.items() if reach * np.abs(change).max() >= step / 2}
            linked, alone = self._split_edges(moved)
            transform = solve(grid, kept, linked) * far
            for change in alone:
                transform = transform * self._jitter_kernels(grid, change, average=True)
            densities.append(grid.density(transform))
        return grid.voltage, sum(densities) / len(densities)

    def _split_edges(self, moved):
        """
        Edges that matter most are linked to the symbols around them. The size of the others is
        taken as independent of the symbols, which is much faster for PAM4 and hardly changes the result.
        """
        spread = {index: np.sqrt(change ** 2 @ self.move_weights) for index, change in moved.items()}
        important = [index for index, value in spread.items() if value >= _LINKED_PART * max(spread.values())]
        if self.tx.taps is None:
            linked = moved  # NRZ has few windows.
        else:
            linked = {k: v for k, v in moved.items() if min(important) <= k <= max(important)} if important else {}
        return linked, [change for index, change in moved.items() if index not in linked]

    def _moved_edges(self, time, side=1):
        """
        Return {k: change of the response to the edge before symbol k, for every jitter value}.

        side is 1 if duty cycle distortion makes the edge before symbol 0 late, and -1 if it makes it early.
        """
        if not self.has_jitter:
            return {}
        indexes = np.arange(-24, 5)
        start = time - self.spb * indexes
        moves = self.moves + (side * edge_sides(indexes) * self.distortion)[:, None]
        changes = self._response(start[:, None] - moves) - self._response(start)[:, None]
        return {
            int(index): change for index, change in zip(indexes, changes) if np.abs(change).max() > 1e-6
        }

    def _jitter_kernels(self, grid, change, average=False):
        """Transforms of the jitter of one edge for every window, or their average."""
        size = np.abs(self.tx.edge).max()
        if size == 0.0:
            return np.ones(grid.used) if average else _Kernels(
                np.ones((1, grid.used)), np.zeros(len(self.tx.edge), dtype=int)
            )
        steps = np.rint(self.tx.edge / size * _EDGE_SIZES).astype(int)
        needed, position, count = np.unique(np.abs(steps), return_inverse=True, return_counts=True)
        table = grid.spreads(needed[:, None] / _EDGE_SIZES * size * change, self.move_weights)
        if average:  # Rising and falling edges are equally frequent.
            return count @ table.real / count.sum()
        # A falling edge moves the voltage the other way.
        return _Kernels(np.concatenate([table, table.conj()]), position + needed.size * (steps < 0))

    def _by_symbol(self, half):
        """Add up the states with the same value of the sampled symbol."""
        sampled = self.tx.now[:len(half)]
        sums = np.array([half[sampled == value].sum(axis=0) for value in self.tx.symbols])
        return (sums + sums[::-1].conj()) * self.tx.symbols.size

    def _with_states(self, grid, kept, moved):
        """NRZ: the level depends on both neighbors, so all symbols are linked."""
        tx, size = self.tx, self.tx.symbols.size
        used, half = [*kept, *moved, 0], tx.states // 2

        def newest(index):
            _, held, dfe = kept.get(index, (0.0, 0.0, 0.0))
            return grid.shifts(tx.level[:half] * held - tx.now[:half] * dfe)

        jitter = {index: self._jitter_kernels(grid, change) for index, change in moved.items()}
        past = np.full((half, grid.used), 1.0 / tx.states, dtype=complex)
        for index in range(min(used), 1):
            kernels = jitter[index].for_forward(_ALL, size) if index in jitter else None
            past = _forward(past, newest(index), kernels, size)
        future = np.ones((half, grid.used), dtype=complex)
        for index in range(max(used), 0, -1):
            kernels = jitter[index].for_backward(_ALL) if index in jitter else None
            future = _backward(future, newest(index), kernels, size)
        return self._by_symbol(past * future)

    def _linear(self, grid, kept, moved):
        """PAM4: symbols add independently, except where jitter links the symbols next to an edge."""
        tx, size = self.tx, self.tx.symbols.size
        weights = {index: values[0] for index, values in kept.items()}
        if not moved:
            sampled = grid.shifts(tx.symbols * weights.pop(0, 0.0))
            return sampled * _far_transform(grid, tx.symbols, weights.values())

        first, last = min(*moved, 0), max(*moved, 1)
        # One row for each value of a symbol, and for each state the row that belongs to it.
        half = tx.states // 2
        rows = np.searchsorted(tx.symbols, tx.state_symbols[:half])
        oldest = [
            grid.shifts(tx.symbols * weights.pop(first - 1 + tx.first + position, 0.0))
            for position in range(tx.count - 1)
        ]
        newest = {index: grid.shifts(tx.symbols * weights.pop(index + tx.last, 0.0)) for index in range(first, last + 1)}
        jitter = {index: self._jitter_kernels(grid, change) for index, change in moved.items()}

        # There are up to 1024 windows. A few frequencies at a time fit into the fast memory of the processor.
        result = np.empty((size, grid.used), dtype=complex)
        for begin in range(0, grid.used, _BLOCK):
            bins = slice(begin, min(begin + _BLOCK, grid.used))

            past = np.full((half, bins.stop - bins.start), 1.0 / tx.states, dtype=complex)
            for position, table in enumerate(oldest):
                past *= table[:, bins][rows[:, position]]
            for index in range(first, 1):
                kernels = jitter[index].for_forward(bins, size) if index in jitter else None
                past = _forward(past, newest[index][:, bins][rows[:, -1]], kernels, size)
            future = np.ones_like(past)
            for index in range(last, 0, -1):
                kernels = jitter[index].for_backward(bins) if index in jitter else None
                future = _backward(future, newest[index][:, bins][rows[:, -1]], kernels, size)
            result[:, bins] = self._by_symbol(past * future)
        return result * _far_transform(grid, tx.symbols, weights.values())


def _measure_column(axis, parts, voltage):
    """Return the density on the given voltages, and the error rate of every eye at each of them."""
    step = axis[1] - axis[0]
    # Rate of samples below each edge between two grid points, for each sent symbol.
    below = np.cumsum(parts, axis=1)
    above = np.cumsum(parts[:, ::-1], axis=1)[:, ::-1]
    edges = axis + step / 2
    below, above = (
        np.array([np.interp(voltage, points, row, left, right) for row in rows])
        for points, rows, left, right in ((edges, below, 0.0, 1.0), (edges - step, above, 1.0, 0.0))
    )
    errors = [(above[:eye].sum(axis=0) + below[eye:].sum(axis=0)) / len(parts) for eye in range(1, len(parts))]
    half = (voltage[1] - voltage[0]) / 2
    total = np.interp([voltage - half, voltage + half], edges, np.cumsum(parts.mean(axis=0)), 0.0, 1.0)
    return np.maximum(total[1] - total[0], 0.0), np.maximum(errors, FLOOR)


def calculate_statistical_eye(config, stage, phase=None, only_sampling_point=False, exact_targets=()):
    """
    Return the StatisticalEye of an NRZ or PAM4 config after a receiver stage.

    phase is the sampling phase in samples. By default it is the phase of the simulation. The symbols
    of the config are not used, except to find the PAM4 phase: the data is taken as random.

    only_sampling_point leaves out all other times. This is many times faster, and gives the height and the
    error rate of the eye, but every width is 0.

    exact_targets are error rates whose widths are needed more exactly than the steps of 1/32 UI. Where a bathtub curve
    crosses one of them, the eye gets more times. The steps of offset_ui are then not equal.
    """
    if stage not in STAGES:
        raise ValueError(f"Unknown stage: {stage}")
    if phase is None:
        phase = config.sampling_phase if isinstance(config, NrzSimulationConfig) else run_simulation(config).t_center_phase
    calculation = _Calculation(config, stage)
    reach = 0 if only_sampling_point else round(_REACH_UI * config.spb)
    offsets = np.arange(-reach, reach + 1)
    # Each sample is the value at the end of its sample period.
    columns = [calculation.distributions(phase + 1 + offset) for offset in offsets]

    # Middles of equal cells.
    voltage = np.linspace(-1.0, 1.0, 1201) * max(axis[-1] for axis, _ in columns)
    measured = {float(offset): _measure_column(*column, voltage) for offset, column in zip(offsets, columns)}

    def make_eye():
        times = sorted(measured)
        density, errors = (np.array([measured[time][part] for time in times]) for part in (0, 1))
        return StatisticalEye(np.array(times) / config.spb, voltage, density, np.moveaxis(errors, 0, 1))

    eye = make_eye()
    for _ in range(_HALVINGS if exact_targets else 0):
        times = eye.offset_ui * config.spb
        crossed = np.zeros(times.size - 1, dtype=bool)
        for index in range(len(eye.errors)):
            rates = eye.bathtub(index)
            for target in exact_targets:
                crossed |= np.diff(rates <= target)
        for time in ((times[:-1] + times[1:]) / 2)[crossed].tolist():
            measured[time] = _measure_column(*calculation.distributions(phase + 1 + time), voltage)
        eye = make_eye()
    return eye
