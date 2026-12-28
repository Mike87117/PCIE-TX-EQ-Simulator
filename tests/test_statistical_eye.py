"""The statistical eye must agree with formulas, worst-case patterns, and long simulations."""

from dataclasses import replace
from itertools import product
from math import erfc, sqrt

import numpy as np
import pytest

from pcie_eq import statistical_eye
from pcie_eq.auto_tune import auto_pam4_dfe_taps, measure_config_channel
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.channel_response import HALF_SPAN
from pcie_eq.crosstalk import FAR_END, NEAR_END, Crosstalk, worst_crosstalk
from pcie_eq.gui.channel_menu import build_reflection_channel
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.pipeline import run_simulation
from pcie_eq.reference_ctle import ReferenceCtle
from pcie_eq.rx_eq import apply_ctle
from pcie_eq.statistical_eye import FLOOR, StatisticalEye, calculate_statistical_eye
from pcie_eq.tx_eq import gen6_pam4_fir, tx_eq_levels

SPB = 32
RNG = np.random.RandomState(1)
NRZ = NrzSimulationConfig(symbols=2.0 * RNG.randint(0, 2, 512) - 1)
PAM4 = Pam4SimulationConfig(symbols=RNG.choice([-1, -1 / 3, 1 / 3, 1.0], 512), cm2=0.04, cm1=-0.15, cp1=-0.05)
LOSSLESS = ChannelConfig(mode="none")
TAPS = [0.05, -0.02, 0.01]


def _tail(distance):
    return erfc(distance / sqrt(2)) / 2


def _column(eye, offset):
    return int(np.argmin(np.abs(eye.offset_ui - offset / SPB)))


def test_nrz_noise_follows_the_gaussian_formula():
    config = replace(NRZ, pre_db=0.0, de_db=0.0, channel=LOSSLESS, noise_rms=0.15)
    eye = calculate_statistical_eye(config, "Channel", 16)
    for wanted in (-0.5, 0.0, 0.2, 0.6):
        index = int(np.argmin(np.abs(eye.voltage - wanted)))
        v = eye.voltage[index]
        expected = (_tail((1 + v) / 0.15) + _tail((1 - v) / 0.15)) / 2
        assert eye.errors[0, _column(eye, 0), index] == pytest.approx(expected, rel=0.05)


def test_pam4_noise_follows_the_gaussian_formula():
    config = replace(PAM4, cm2=0.0, cm1=0.0, cp1=0.0, channel=LOSSLESS, noise_rms=0.06)
    eye = calculate_statistical_eye(config, "Channel", 16)
    for index, threshold in enumerate((-2 / 3, 0.0, 2 / 3)):
        found = eye.opening(index, 1e-6)
        # Of four levels, only the two next to the threshold matter.
        assert found.error_rate == pytest.approx(2 * _tail(1 / 3 / 0.06) / 4, rel=0.05)
        assert found.threshold == pytest.approx(threshold, abs=0.005)
        # Half of 1e-6 * 4 on each side, where one side dominates at the edge of the eye.
        assert found.height == pytest.approx(2 * (1 / 3 - 0.06 * 4.465), abs=0.004)


def test_ctle_noise_is_amplified_like_in_the_simulation():
    config = replace(NRZ, noise_rms=0.03, ctle_gain=0.8)
    noise = np.random.RandomState(0).normal(0, 0.03, 400_000)
    amplified = apply_ctle(noise, config.ctle_gain, config.ctle_alpha)[1000:].std()
    calculation = statistical_eye._Calculation(config, "CTLE")
    assert calculation.noise == pytest.approx(amplified, rel=0.02)
    assert calculation.noise > 1.2 * 0.03


@pytest.mark.parametrize("jitter", [0.05, 0.07])
def test_jitter_follows_the_dual_edge_formula(jitter):
    """Without a channel, a bit is wrong if one of its two edges moves past the sampling time."""
    config = replace(NRZ, pre_db=0.0, de_db=0.0, channel=LOSSLESS, jitter_rms=jitter)
    eye = calculate_statistical_eye(config, "Channel", 15)
    bathtub = eye.bathtub(0)
    for offset in (-12, -8, -4, 0, 4, 8, 12):
        # A sample is the average of its period, so its middle counts. An edge exists for half of the bits.
        before, after = (15.5 + offset) / SPB, (16.5 - offset) / SPB
        expected = (_tail(before / jitter) + _tail(after / jitter)) / 2
        if expected > 1e-12:
            assert bathtub[_column(eye, offset)] == pytest.approx(expected, rel=0.1)


@pytest.mark.parametrize("dj, dcd", [(0.15, 0.0), (0.0, 0.12), (0.1, 0.08)])
def test_deterministic_jitter_and_duty_cycle_distortion_follow_the_formula(dj, dcd):
    """As above. DJ moves each edge by half of it to either side, and DCD moves the two edges of a bit apart or together."""
    jitter = 0.03
    config = replace(
        NRZ, pre_db=0.0, de_db=0.0, channel=LOSSLESS, jitter_rms=jitter, jitter_dj=dj, jitter_dcd=dcd
    )
    eye = calculate_statistical_eye(config, "Channel", 15)
    bathtub, compared = eye.bathtub(0), 0
    for offset in range(-12, 13):
        before, after = (15.5 + offset) / SPB, (16.5 - offset) / SPB
        expected = np.mean([
            (_tail((before - moved) / jitter) + _tail((after - moved) / jitter)) / 2
            for moved in (dj / 2 + dcd / 2, dj / 2 - dcd / 2, -dj / 2 + dcd / 2, -dj / 2 - dcd / 2)
        ])
        if expected > 1e-12:
            compared += 1
            assert bathtub[_column(eye, offset)] == pytest.approx(expected, rel=0.1)
    assert compared >= 8


def test_duty_cycle_distortion_alone_takes_its_half_from_each_side_of_the_eye():
    config = replace(NRZ, pre_db=0.0, de_db=0.0, channel=LOSSLESS)
    for change in ({"jitter_dcd": 0.125}, {"jitter_dj": 0.125}, {"jitter_dcd": 0.0625, "jitter_dj": 0.0625}):
        # The samples have steps of 1/32 UI. The edges themselves lie half a step after the last open sample.
        width = calculate_statistical_eye(replace(config, **change), "Channel", 15).opening(0, 1e-12).width_ui
        assert width == pytest.approx(1 - 0.125 - 1 / SPB, abs=1 / SPB)


@pytest.mark.parametrize("phase", [2, 8, 15, 22, 28])
def test_width_is_the_same_from_every_phase(phase):
    """Near one end of the eye, the other end is almost 1 UI away. The eye used to be cut off at 0.75 UI."""
    config = replace(NRZ, pre_db=0.0, de_db=0.0, channel=LOSSLESS, noise_rms=0.01)
    opening = calculate_statistical_eye(config, "Channel", phase).opening(0, 1e-12)
    assert opening.width_ui == pytest.approx(1.0, abs=1 / SPB + 0.001)
    assert opening.offsets_ui[0] == pytest.approx(-phase / SPB, abs=1 / SPB)


def test_the_far_end_of_a_wide_eye_is_not_cut_off():
    config = replace(NRZ, channel_alpha=0.3, noise_rms=0.01)
    openings = [calculate_statistical_eye(config, "CTLE", phase).opening(0, 1e-12) for phase in (5, 15)]
    assert openings[0].offsets_ui[1] > 0.8
    assert openings[0].width_ui == pytest.approx(openings[1].width_ui, abs=0.02)


@pytest.mark.parametrize("alpha", [0.08, 0.04])
def test_height_without_noise_is_the_worst_pattern(alpha):
    bits = np.array(list(product((-1.0, 1.0), repeat=13)))
    levels = np.array([tx_eq_levels(row, NRZ.pre_db, NRZ.de_db)[1:-1] for row in bits])
    wave, end = np.repeat(levels, SPB, axis=1), SPB * 9 + 20 + 1
    samples = wave[:, :end] @ (alpha * (1 - alpha) ** np.arange(end)[::-1])
    lowest_one = samples[bits[:, 10] > 0].min()
    eye = calculate_statistical_eye(replace(NRZ, channel_alpha=alpha), "Channel", 20)
    assert eye.opening(0, 1e-12).height / 2 == pytest.approx(lowest_one, abs=0.002)


@pytest.mark.parametrize("config, stage", [
    (replace(NRZ, dfe_taps=TAPS), "Channel"),
    (replace(NRZ, dfe_taps=TAPS, sampling_phase=9, reference_ctle=ReferenceCtle("32 GT/s", -9)), "DFE"),
    (replace(PAM4, dfe_taps=TAPS), "Channel"),
    (replace(PAM4, dfe_taps=TAPS), "DFE"),
])
def test_every_simulated_sample_is_a_possible_voltage(config, stage):
    """This fails if the time, the sampling phase or the feedback were shifted."""
    result = run_simulation(config)
    phase = getattr(result, "t_center_phase", None)
    phase = config.sampling_phase if phase is None else phase
    wave = result.ch_wave if stage == "Channel" else result.ctle_wave
    eye = calculate_statistical_eye(config, stage)
    for offset in (-6, 0, 3, 9):
        index = SPB * np.arange(30, 480) + phase + offset
        samples = wave[index].copy()
        if stage == "DFE":
            for back, tap in enumerate(TAPS, start=1):
                samples -= tap * np.asarray(config.symbols)[np.arange(30, 480) - back]
        possible = eye.voltage[eye.density[_column(eye, offset)] > 1e-9]
        distance = np.abs(samples[:, None] - possible).min(axis=1)
        assert distance.max() < 1.5 * (eye.voltage[1] - eye.voltage[0])


def _worst_neighbor(config, stage, levels, count, phase):
    """
    Try every delay of the neighboring lane, and return its crosstalk with the most power at the phase.

    The delay is chosen after the CTLE. At the other times of the eye, the crosstalk is weaker than calculated.
    """
    sent = np.repeat(np.random.RandomState(3).choice(levels, count), SPB)
    wave = config.crosstalk.strength * (sent - np.roll(sent, SPB // 4))
    if config.crosstalk.kind == FAR_END:
        kernel = np.zeros(wave.size)
        kernel[np.arange(-HALF_SPAN, HALF_SPAN) % wave.size] = measure_config_channel(config).impulse
        wave = np.fft.irfft(np.fft.rfft(wave) * np.fft.rfft(kernel), wave.size)
    seen = apply_ctle(wave, config.ctle_gain, config.ctle_alpha, config.reference_ctle, SPB)
    power = [np.mean(seen[start::SPB] ** 2) for start in range(SPB)]
    return np.roll(wave, phase - int(np.argmax(power)))


def _long_simulation(config, stage, count, phase, offsets):
    """Build a periodic waveform sample by sample. Unlike in the program, jitter is not limited."""
    rng = np.random.RandomState(2)
    if isinstance(config, NrzSimulationConfig):
        symbols = rng.choice([-1.0, 1.0], count)
        levels = tx_eq_levels(symbols, config.pre_db, config.de_db)
    else:
        symbols = rng.choice([-1, -1 / 3, 1 / 3, 1.0], count)
        levels = gen6_pam4_fir(symbols, config.cm2, config.cm1, config.cp1)[0]
    wave = np.repeat(levels, SPB)
    late = rng.normal(0, config.jitter_rms * SPB, count) if config.jitter_rms else np.zeros(count)
    if config.jitter_dj or config.jitter_dcd:
        late += rng.choice([-0.5, 0.5], count) * config.jitter_dj * SPB
        late[::2] += config.jitter_dcd / 2 * SPB
        late[1::2] -= config.jitter_dcd / 2 * SPB
    change, edges = np.diff(levels, prepend=levels[-1]), SPB * np.arange(count)
    for offset in range(-SPB + 1, SPB - 1):
        wave[(edges + offset) % wave.size] += change * (np.clip(offset + 1 - late, 0, 1) - (offset >= 0))
    kernel = np.zeros(wave.size)
    kernel[np.arange(-HALF_SPAN, HALF_SPAN) % wave.size] = measure_config_channel(config).impulse
    wave = np.fft.irfft(np.fft.rfft(wave) * np.fft.rfft(kernel), wave.size)
    wave = wave + rng.normal(0, 1, wave.size) * config.noise_rms
    if config.crosstalk is not None:
        wave = wave + _worst_neighbor(config, stage, np.unique(symbols), count, phase)
    if stage != "Channel":
        wave = apply_ctle(wave, config.ctle_gain, config.ctle_alpha, config.reference_ctle, SPB)
    used = np.arange(400, count - 400)
    feedback = sum(tap * symbols[used - back] for back, tap in enumerate(TAPS, 1)) if stage == "DFE" else 0.0
    return symbols[used], {offset: wave[SPB * used + phase + offset] - feedback for offset in offsets}


@pytest.mark.parametrize("config, stage", [
    (replace(NRZ, jitter_rms=0.03), "Channel"),
    (replace(NRZ, dfe_taps=TAPS, jitter_rms=0.02, noise_rms=0.02, reference_ctle=ReferenceCtle("32 GT/s", -7)), "DFE"),
    (replace(NRZ, dfe_taps=TAPS, jitter_rms=0.015, jitter_dj=0.1, jitter_dcd=0.1, noise_rms=0.01, ctle_gain=0.4), "DFE"),
    (replace(PAM4, jitter_dj=0.06, jitter_dcd=0.08, noise_rms=0.005), "CTLE"),
    (replace(PAM4, noise_rms=0.01), "CTLE"),
    (replace(PAM4, dfe_taps=TAPS, jitter_rms=0.02, noise_rms=0.005), "DFE"),
    (replace(NRZ, crosstalk=Crosstalk(NEAR_END, 0.08), ctle_gain=0.5, noise_rms=0.01), "Channel"),
    (replace(NRZ, crosstalk=Crosstalk(NEAR_END, 0.08), noise_rms=0.01, reference_ctle=ReferenceCtle("32 GT/s", -7)), "CTLE"),
    (replace(PAM4, crosstalk=Crosstalk(FAR_END, 0.08), dfe_taps=TAPS, ctle_gain=0.3, noise_rms=0.005), "DFE"),
])
def test_long_simulation_gives_the_same_error_rates(config, stage):
    # The next edge is at 12. With crosstalk, only the sampling point has the same delay.
    offsets, count = (-10, -4, 0, 6, 11) if config.crosstalk is None else (0,), 100_000
    symbols, samples = _long_simulation(config, stage, count, 20, offsets)
    eye = calculate_statistical_eye(config, stage, 20)
    levels = np.unique(symbols)
    step, compared = eye.voltage[1] - eye.voltage[0], 0
    for offset, values in samples.items():
        for index in range(len(eye.errors)):
            is_above = symbols > levels[index: index + 2].mean()
            below, above = np.sort(values[~is_above]), np.sort(values[is_above])
            counted = below.size - np.searchsorted(below, eye.voltage) + np.searchsorted(above, eye.voltage)
            simulated, calculated = counted / symbols.size, eye.errors[index, _column(eye, offset)]
            middle = int(np.argmin(np.maximum(simulated, calculated)))
            for rate in (1e-1, 1e-2, 1e-3):
                if max(simulated[middle], calculated[middle]) > rate / 2:
                    continue
                for part in (slice(middle, None, -1), slice(middle, None)):
                    edges = [np.argmax(rates[part] > rate) for rates in (simulated, calculated)]
                    if min(edges) > 0:
                        compared += 1
                        # Mostly chance: at 1e-3 only 100 symbols are wrong. 10 times more symbols halve it.
                        assert abs(edges[0] - edges[1]) * step < 0.015
    assert compared >= (12 if config.crosstalk is None else 4)


@pytest.mark.parametrize("config, stage", [
    (replace(NRZ, jitter_rms=0.02, noise_rms=0.01, dfe_taps=TAPS), "DFE"),
    (replace(PAM4, cm2=0.0, channel=LOSSLESS, jitter_rms=0.02, noise_rms=0.01), "Channel"),
])
def test_finer_steps_and_more_linked_edges_change_little(config, stage, monkeypatch):
    normal = calculate_statistical_eye(config, stage, 20)
    monkeypatch.setattr(statistical_eye, "_GRID", {"NRZ": 16384, "PAM4": 8192})
    monkeypatch.setattr(statistical_eye, "_LINKED_PART", 0.05)
    monkeypatch.setattr(statistical_eye, "_EDGE_SIZES", 256)
    fine = calculate_statistical_eye(config, stage, 20)
    for index in range(len(normal.errors)):
        for target in (1e-4, 1e-6, 1e-12):
            a, b = normal.opening(index, target), fine.opening(index, target)
            assert a.height == pytest.approx(b.height, abs=0.01)
            # The width is least exact for an eye that is almost closed, as PAM4 is here at 1e-12.
            assert a.width_ui == pytest.approx(b.width_ui, abs=0.015)
    assert normal.opening(0, 1e-6).height > 0.05


def test_edges_that_are_not_linked_still_add_their_jitter(monkeypatch):
    """With a slow channel, many earlier edges matter a little."""
    config = replace(PAM4, channel_alpha=0.03, jitter_rms=0.1)
    calculation = statistical_eye._Calculation(config, "Channel")
    linked, alone = calculation._split_edges(calculation._moved_edges(21))
    assert linked and len(alone) >= 3

    def spread():
        voltage, parts = calculation.distributions(21)
        return np.array([part @ voltage ** 2 - (part @ voltage) ** 2 for part in parts])

    normal = spread()
    monkeypatch.setattr(calculation, "_split_edges", lambda moved: (linked, []))
    weights = calculation.move_weights
    expected = sum(change ** 2 @ weights - (change @ weights) ** 2 for change in alone)
    expected *= np.mean(calculation.tx.edge ** 2)
    np.testing.assert_allclose(normal - spread(), expected, rtol=0.1)


@pytest.mark.parametrize("config", [NRZ, PAM4])
def test_test_pattern_does_not_matter(config):
    other = replace(config, symbols=np.resize(np.unique(config.symbols), 512))
    a, b = (calculate_statistical_eye(item, "CTLE", 20) for item in (config, other))
    np.testing.assert_array_equal(a.errors, b.errors)
    np.testing.assert_allclose(a.density.sum(axis=1), 1.0, atol=1e-6)


def test_lower_targets_and_more_noise_close_the_eye():
    heights = [calculate_statistical_eye(replace(NRZ, noise_rms=noise, jitter_rms=0.01), "CTLE").opening(0, target)
               for noise, target in ((0.01, 1e-4), (0.01, 1e-12), (0.05, 1e-12), (0.2, 1e-12))]
    assert heights[0].height > heights[1].height > heights[2].height > heights[3].height == 0.0
    assert heights[0].width_ui > heights[1].width_ui > heights[2].width_ui > heights[3].width_ui == 0.0


@pytest.mark.parametrize("config", [NRZ, PAM4])
def test_crosstalk_is_equal_at_every_time(config):
    """The time between the lanes is always the worst one, so another sampling phase gives the calculated rates."""
    config = replace(config, crosstalk=Crosstalk(FAR_END, 0.08), noise_rms=0.01, ctle_gain=0.3)
    first, second = (calculate_statistical_eye(config, "CTLE", phase) for phase in (20, 24))
    rates = [np.interp(first.voltage, eye.voltage, eye.errors[0, _column(eye, offset)])
             for eye, offset in ((first, 4), (second, 0))]
    np.testing.assert_allclose(*rates, atol=2e-3)


def test_near_end_crosstalk_has_the_distribution_of_a_transition():
    """Without a channel, a neighbor's transition moves the voltage by 0 or by twice the strength."""
    config = replace(NRZ, pre_db=0.0, de_db=0.0, channel=LOSSLESS, noise_rms=0.05, crosstalk=Crosstalk(NEAR_END, 0.1))
    eye = calculate_statistical_eye(config, "Channel", 16)
    for wanted in (0.0, 0.3, 0.6):
        index = int(np.argmin(np.abs(eye.voltage - wanted)))
        v = eye.voltage[index]
        expected = sum(
            share * (_tail((1 + v - move) / 0.05) + _tail((1 - v + move) / 0.05)) / 2
            for share, move in ((0.25, -0.2), (0.5, 0.0), (0.25, 0.2))
        )
        assert eye.errors[0, _column(eye, 0), index] == pytest.approx(expected, rel=0.05)


def test_unknown_stage_is_rejected():
    with pytest.raises(ValueError, match="Unknown stage"):
        calculate_statistical_eye(NRZ, "TX")


def _made_up_eye(rates):
    """Error rates for 5 times and 5 thresholds."""
    errors = np.maximum(np.array(rates, dtype=float), FLOOR)[None]
    return StatisticalEye(np.arange(-2, 3) / 10, np.arange(-2.0, 3.0), np.full((5, 5), 0.2), errors)


def test_opening_is_interpolated_on_the_logarithm():
    eye = _made_up_eye([[.5] * 5, [.5, .5, 1e-4, .5, .5], [.5, 1e-4, 1e-8, 1e-4, .5], [.5, .5, 1e-8, .5, .5], [.5] * 5])
    found = eye.opening(0, 1e-6)
    assert (found.threshold, found.error_rate) == (0.0, 1e-8)
    assert found.height == pytest.approx(1.0)
    right = 0.1 + 0.1 * 2 / (8 + np.log10(0.5))
    assert found.width_ui == pytest.approx(0.05 + right)


def test_eye_that_is_open_at_another_time_is_closed_at_the_sampling_point():
    shut, wide = [.5] * 5, [.5, 1e-9, 1e-9, 1e-9, .5]
    eye = _made_up_eye([wide, shut, shut, shut, wide])
    assert (eye.opening(0, 1e-6).height, eye.opening(0, 1e-6).width_ui) == (0.0, 0.0)
    assert abs(eye.nearest_open_time(0, 1e-6)) == pytest.approx(0.2)
    assert eye.nearest_open_time(0, 1e-12) is None
    times, voltages = eye.contour(0, 1e-6)
    # Two separate openings with a gap between the lines.
    assert np.isnan(times).sum() == np.isnan(voltages).sum() == 1
    assert np.nanmax(voltages) == 1.0 and np.nanmin(voltages) == -1.0
    assert eye.contour(0, 1e-12)[0].size == 0


ECHO = dict(
    channel=build_reflection_channel(0.08, 0.2, 40), ctle_gain=0.4, dfe_taps=[0.05, -0.02, 0.01], noise_rms=0.01
)


@pytest.mark.parametrize("config, target, expected", [
    (replace(NRZ, pre_db=2.0, de_db=-3.5, **{**ECHO, "noise_rms": 0.02}, jitter_rms=0.02), 1e-12, [
        (0.0, 0.38604, 0.64875),
    ]),
], ids=["NRZ"])
def test_values_from_before_the_faster_calculation(config, target, expected):
    """Calculated by the first version, which followed every state and every small movement of an edge."""
    eye = calculate_statistical_eye(config, "DFE", 30)
    for index, values in enumerate(expected):
        found = eye.opening(index, target)
        assert (found.threshold, found.height, found.width_ui) == pytest.approx(values, abs=1e-5)


def _ring(weights, size):
    """Turn {delay in symbols: weight} into factors for the Fourier transform of a ring of symbols."""
    table = np.zeros(size)
    for delay, weight in weights.items():
        table[delay % size] += weight
    return np.fft.rfft(table)


def _simulate_nrz_samples(config, stage, phase, size, random):
    """Return the sent bits and the samples of a ring of bits. error_bursts.py does the same for PAM4."""
    def equalize(wave):
        return wave if stage == "Channel" else apply_ctle(wave, config.ctle_gain, config.ctle_alpha, None, SPB)

    step = np.concatenate([[0.0], np.cumsum(equalize(measure_config_channel(config).impulse))])
    times, time = np.arange(step.size) - HALF_SPAN, phase + 1
    reach = HALF_SPAN // SPB - 4
    held = {k: step[HALF_SPAN + time + SPB * k] - step[HALF_SPAN + time + SPB * (k - 1)] for k in range(-reach, reach)}
    bits = 2.0 * random.randint(2, size=size) - 1
    levels = tx_eq_levels(np.concatenate([bits[-1:], bits, bits[:1]]), config.pre_db, config.de_db)[1:-1]
    total = np.fft.rfft(levels) * _ring(held, size)
    if stage == "DFE":
        total -= np.fft.rfft(bits) * _ring(dict(enumerate(config.dfe_taps, start=1)), size)
    if config.crosstalk is not None:
        weights = worst_crosstalk(config, stage != "Channel")[0]
        total += np.fft.rfft(2.0 * random.randint(2, size=size) - 1) * _ring(dict(enumerate(weights)), size)
    samples = np.fft.irfft(total, size)
    unit = np.zeros(2 * HALF_SPAN)
    unit[HALF_SPAN] = 1.0
    # One sample cannot show that the noise of neighboring samples is related.
    samples += config.noise_rms * np.sqrt(np.sum(equalize(unit) ** 2)) * random.standard_normal(size)
    moves = config.jitter_rms * SPB * random.standard_normal(size)
    if config.jitter_dj or config.jitter_dcd:
        moves += (random.randint(2, size=size) - 0.5) * config.jitter_dj * SPB
        moves += (0.5 - np.arange(size) % 2) * config.jitter_dcd * SPB
    edges = levels - np.roll(levels, 1)
    for age in range(-4, 25):
        still = time + SPB * age
        samples += np.roll(edges * (np.interp(still - moves, times, step) - np.interp(still, times, step)), age)
    return bits, samples


@pytest.mark.parametrize("settings, stage, phase", [
    (dict(pre_db=3.5, de_db=-6.0, channel_alpha=0.05, noise_rms=0.06), "CTLE", 24),
    (dict(pre_db=0.0, de_db=-3.5, channel_alpha=0.08, noise_rms=0.03, jitter_rms=0.05), "Channel", 20),
    (dict(pre_db=1.9, de_db=0.0, channel_alpha=0.06, noise_rms=0.05, jitter_rms=0.03, ctle_gain=0.5,
          dfe_taps=[0.15, 0.05, 0.0]), "DFE", 24),
    (dict(pre_db=2.5, de_db=-3.5, channel_alpha=0.05, noise_rms=0.03, jitter_rms=0.02, ctle_gain=0.5,
          crosstalk=Crosstalk(NEAR_END, 0.08)), "CTLE", 24),
    (dict(pre_db=1.9, de_db=-3.5, channel_alpha=0.05, noise_rms=0.03, jitter_rms=0.02, jitter_dj=0.12, jitter_dcd=0.1,
          ctle_gain=0.5), "CTLE", 24),
], ids=["noise", "jitter", "DFE", "crosstalk", "DJ and DCD"])
def test_nrz_agrees_with_millions_of_bits(settings, stage, phase):
    config, size, random = replace(NRZ, **settings), 2 ** 17, np.random.RandomState(6)
    eye = calculate_statistical_eye(config, stage, phase, only_sampling_point=True)
    rates = eye.errors[0, 0]
    # Moving the threshold up from the middle of the eye makes errors frequent enough to count.
    start = eye.threshold_index(0)
    columns = [start + int(np.searchsorted(rates[start:], rate)) for rate in (1e-4, 1e-3, 1e-2)]
    wrong, blocks = np.zeros(len(columns)), 16
    for _ in range(blocks):
        bits, samples = _simulate_nrz_samples(config, stage, phase, size, random)
        wrong += [np.count_nonzero((samples > eye.voltage[column]) != (bits > 0)) for column in columns]
    for column, count, tolerance in zip(columns, wrong, (0.25, 0.1, 0.05)):
        assert count / (blocks * size) == pytest.approx(rates[column], rel=tolerance)


@pytest.mark.parametrize("settings, stage, phase", [
    (dict(pre_db=3.5, de_db=0.0, channel_alpha=0.058, jitter_rms=0.03, ctle_gain=0.5), "CTLE", 24),
    (dict(pre_db=0.0, de_db=-9.5, channel_alpha=0.086, jitter_rms=0.03, crosstalk=Crosstalk(FAR_END, 0.04)), "CTLE", 20),
    (dict(pre_db=3.5, de_db=-6.0, channel_alpha=0.06, noise_rms=0.01, dfe_taps=TAPS), "DFE", 24),
    (dict(pre_db=3.5, de_db=0.0, channel_alpha=0.07, jitter_rms=0.01, jitter_dj=0.08, jitter_dcd=0.08, ctle_gain=0.5), "CTLE", 24),
], ids=["jitter", "crosstalk", "noise", "DJ and DCD"])
def test_nrz_agrees_with_a_very_fine_calculation(settings, stage, phase, monkeypatch):
    def heights():
        eye = calculate_statistical_eye(replace(NRZ, **settings), stage, phase, only_sampling_point=True)
        return [eye.opening(0, target).height for target in (1e-4, 1e-9, 1e-12)]

    normal = heights()
    monkeypatch.setitem(statistical_eye._GRID, "NRZ", 65536)
    monkeypatch.setattr(statistical_eye, "_EDGE_SIZES", 4096)
    assert normal[-1] > 0.05 and normal == pytest.approx(heights(), abs=0.008)


@pytest.mark.parametrize("settings", [
    # With all three TX taps, the unlinked edges once made the rate 4000 times too high.
    dict(cm2=0.04, cm1=-0.1, cp1=-0.05, channel_alpha=0.06, jitter_rms=0.03, noise_rms=0.01),
    dict(cm2=0.0, cm1=0.0, cp1=0.0, channel_alpha=0.05, jitter_rms=0.03, noise_rms=0.01, ctle_gain=0.4),
    dict(cm2=0.0, cm1=-0.1, cp1=-0.05, channel_alpha=0.05, noise_rms=0.05),
    dict(cm2=0.0, cm1=-0.1, cp1=-0.05, channel_alpha=0.05, jitter_rms=0.05),
    dict(cm2=0.04, cm1=-0.1, cp1=-0.05, channel_alpha=0.06, jitter_dj=0.08, jitter_dcd=0.05, noise_rms=0.01),
], ids=["three TX taps", "no TX taps", "noise only", "jitter only", "DJ and DCD"])
def test_pam4_agrees_with_a_very_fine_calculation(settings, monkeypatch):
    config = replace(PAM4, phase_stage="DFE", **settings)
    config = replace(config, dfe_taps=auto_pam4_dfe_taps(config))
    phase = run_simulation(config).t_center_phase

    def measure():
        eye = calculate_statistical_eye(config, "DFE", phase, only_sampling_point=True)
        rate = sum(eye.opening(index, 1.0).error_rate for index in range(3))
        return rate, [eye.opening(index, target).height for index in range(3) for target in (1e-4, 1e-6, 1e-9)]

    rate, heights = measure()
    monkeypatch.setitem(statistical_eye._GRID, "PAM4", 32768)
    monkeypatch.setattr(statistical_eye, "_LINKED_PART", 1e-9)
    fine_rate, fine_heights = measure()
    assert max(heights) > 0.02 and heights == pytest.approx(fine_heights, abs=0.004)
    assert rate == pytest.approx(fine_rate, rel=0.35)
    if "jitter_rms" not in settings:
        assert rate == pytest.approx(fine_rate, rel=0.01)  # No voltage is rounded.


def test_only_the_sampling_point_gives_the_same_middle_column():
    config = replace(PAM4, **ECHO, jitter_rms=0.02)
    whole = calculate_statistical_eye(config, "DFE", 30)
    fast = calculate_statistical_eye(config, "DFE", 30, only_sampling_point=True)
    for index in range(3):
        assert fast.opening(index, 1e-3).height == pytest.approx(whole.opening(index, 1e-3).height, abs=0.001)


def test_measured_channel_is_shared_but_cannot_be_changed():
    first = measure_config_channel(NRZ)
    assert measure_config_channel(replace(NRZ, noise_rms=0.1)) is first
    assert measure_config_channel(replace(NRZ, channel_alpha=0.2)) is not first
    with pytest.raises(ValueError):
        first.impulse[0] = 1.0
