"""Reading .s2p and .s4p files and turning their transmission into an impulse response."""

import ast
import inspect

import numpy as np
import pytest

import pcie_eq.touchstone as touchstone
from pcie_eq.channel_config import ChannelConfig, apply_channel
from pcie_eq.channel_response import measure_channel_response
from pcie_eq.touchstone import PORT_PAIRS, check_s21, load_touchstone, s21_to_impulse

RATE = 32e9
SPB = 32
FREQUENCY = np.arange(1, 5001) * 10e6
DATA = [(k + 1, 0.5 - 0.01 * k, 0.1 * (k % 3 - 1)) for k in range(12)]


def line_s21(frequency, loss_db=15.0, delay=3e-9, dc=0.98):
    """A causal lossy line with half conductor and half dielectric loss at 16 GHz."""
    f = np.maximum(np.asarray(frequency, dtype=float), 1.0) / 16e9
    half = loss_db / 8.686 / 2
    loss = half * (1 + 1j) * np.sqrt(f) + half * f * (1 - 2j / np.pi * np.log(f))
    return dc * np.exp(-loss - 2j * np.pi * np.asarray(frequency) * delay)


def _convert(s21, frequency=FREQUENCY, rate=RATE):
    return s21_to_impulse(check_s21(frequency, s21(frequency)), rate, SPB)


def _channel(source):
    return ChannelConfig(mode="impulse_response", impulse_source=source)


# ---------- Reading ----------

@pytest.fixture
def load(tmp_path):
    def _load(text, name="channel.s2p", encoding="utf-8"):
        path = tmp_path / name
        path.write_bytes(text.encode(encoding))
        return load_touchstone(path)
    return _load


def _rows(pair=lambda a, b: f"{a} {b}", order="21_12"):
    """S21 as given, with other values in S11, S12 and S22 that must not be used."""
    lines = []
    for f, a, b in DATA:
        cells = ["0.01 0.02", pair(a, b), "0.03 0.04", "0.05 0.06"]
        if order == "12_21":
            cells[1], cells[2] = cells[2], cells[1]
        lines.append(f"{f} {' '.join(cells)}")
    return "\n".join(lines) + "\n"


EXPECTED = np.array([a + 1j * b for _, a, b in DATA])


def _polar(a, b):
    return f"{abs(a + 1j * b):.12f} {np.degrees(np.angle(a + 1j * b)):.10f}"


def _decibels(a, b):
    return f"{20 * np.log10(abs(a + 1j * b)):.12f} {np.degrees(np.angle(a + 1j * b)):.10f}"


@pytest.mark.parametrize("option, pair, unit", [
    ("# GHz S RI R 50", None, 1e9),
    ("# mhz s ri r 85", None, 1e6),
    ("#ri KHZ", None, 1e3),
    ("# R 50 S MA HZ", _polar, 1.0),
    ("# GHZ S DB R 42.5 42.5", _decibels, 1e9),
    ("#", _polar, 1e9),
])
def test_option_line_units_formats_and_defaults(load, option, pair, unit):
    data = load(f"! comment\n\n{option} ! note\n" + (_rows(pair) if pair else _rows()))
    np.testing.assert_allclose(data.frequency_hz, np.arange(1, 13) * unit)
    np.testing.assert_allclose(data.s21, EXPECTED, atol=1e-8)


def test_comments_encodings_and_later_option_lines(load):
    text = "! 量測通道\n# GHz S RI R 50\n! freq\n" + _rows().replace("\n", " ! note\n", 3) + "# MHz S DB R 1\n"
    np.testing.assert_allclose(load(text, encoding="cp950").s21, EXPECTED, atol=1e-8)


def test_noise_parameters_are_ignored(load):
    data = load("# GHz S RI R 50\n" + _rows() + "! noise\n4 .7 .64 69 .38\n18 2.7 .46 -33 .40\n")
    assert data.frequency_hz.size == 12


def _version_2(order="21_12", extra="", body=None):
    return (
        "! new format\n[Version] 2.0\n# GHz S RI R 50\n[Number of Ports] 2\n"
        f"[Two-Port Data Order] {order}\n[Number of Frequencies] 12\n{extra}"
        f"[Network Data]\n{body or _rows(order=order)}[Noise Data]\n1 2 3 4 5\n[End]\n"
    )


@pytest.mark.parametrize("order", ["21_12", "12_21"])
def test_version_2_states_the_port_order(load, order):
    extra = "[Reference]\n85\n85\n[Matrix Format] Full\n[Begin Information]\nvendor text 1 2\n[Tool] x\n[End Information]\n"
    np.testing.assert_allclose(load(_version_2(order, extra)).s21, EXPECTED, atol=1e-8)


def test_version_2_data_may_be_wrapped(load):
    wrapped = "\n".join(_rows().split()) + "\n"
    np.testing.assert_allclose(load(_version_2(body=wrapped), "channel.ts").s21, EXPECTED, atol=1e-8)


GOOD = "# GHz S RI R 50\n" + _rows()


@pytest.mark.parametrize("text, message", [
    ("", "no option line"),
    ("# GHz S RI R 50\n", "no network data"),
    (_rows(), "before the option line"),
    (GOOD.replace(" S ", " Z "), "Z-parameters"),
    (GOOD.replace("RI", "XY"), "'XY', which is not known"),
    (GOOD.replace("R 50", "R 0"), "must be a positive number"),
    (GOOD.replace("R 50", "R"), "must be a positive number"),
    (GOOD.replace("R 50", "R 50 75"), "different reference"),
    (GOOD + "13 0.1 0.2\n", "Line 14 has 3 numbers"),
    (GOOD + "13 0 0 oops 0 0 0 0 0\n", "Line 14 is not numeric"),
    (GOOD + "13 0 0 nan 0 0 0 0 0\n", "not finite"),
    (GOOD + "12 0 0 0.1 0 0 0 0 0\n", "must increase"),
    (GOOD.replace("\n1 ", "\n-1 "), "0 or more"),
    ("\n".join(GOOD.splitlines()[:8]), "7 frequency points"),
    (GOOD + "13 0 0 1.2 0 0 0 0 0\n", "S21 is 1.2 at 13 GHz"),
    (GOOD.replace("RI", "DB"), "Check the format"),
    ("# GHz S RI R 50\n" + "".join(f"{k} 1 0 0 0 1 0 0 0\n" for k in range(1, 13)), "S21 is zero"),
    ("[Version 2.0\n" + GOOD, "not a valid keyword"),
    (_version_2().replace("Ports] 2", "Ports] 3"), "Only two-port and four-port"),
    (_version_2("natural"), "must be 21_12 or 12_21"),
    (_version_2(extra="[Matrix Format] Lower\n"), "Matrix Format"),
    (_version_2(extra="[Mixed-Mode Order] D2,1 C2,1\n"), "Mixed-mode"),
    (_version_2(extra="[Reference] 50 75\n"), "different reference"),
    (_version_2(body=_rows() + "13 0 0\n"), "middle of a frequency point"),
])
def test_bad_files_are_explained(load, text, message):
    with pytest.raises(ValueError) as error:
        load(text)
    assert message in str(error.value)


def test_wrong_file_kinds_are_rejected(load, monkeypatch):
    with pytest.raises(ValueError, match=r"\.s8p file"):
        load(GOOD, "channel.S8P")
    # A two-port file with the wrong extension.
    with pytest.raises(ValueError, match="Line 3 has 9 numbers. A four-port file"):
        load(GOOD, "channel.S4P")
    monkeypatch.setattr(touchstone, "MAX_FILE_BYTES", 10)
    with pytest.raises(ValueError, match="larger than"):
        load(GOOD)


# ---------- Four ports ----------

# The input ports and output ports of each pair choice, positive line first.
PORTS = {"1→2, 3→4": ((1, 3), (2, 4)), "1→3, 2→4": ((1, 2), (3, 4)), "1→4, 2→3": ((1, 2), (4, 3))}
SPARSE = np.arange(1, 801) * 50e6


def _pair(pairs, p, n, p_to_n=0.0, n_to_p=0.0, reflection=0.05):
    """S-parameters of two lines, given the transmission of each line and the crosstalk between them."""
    (in_p, in_n), (out_p, out_n) = PORTS[pairs]
    s = np.zeros((SPARSE.size, 4, 4), complex)
    s[:, range(4), range(4)] = reflection
    for output, source, value in ((out_p, in_p, p), (out_n, in_n, n), (out_n, in_p, p_to_n), (out_p, in_n, n_to_p)):
        s[:, output - 1, source - 1] = s[:, source - 1, output - 1] = value
    return s


def _four_port_text(s, frequency=SPARSE, lines=4):
    text = "! four ports\n# Hz S RI R 50\n"
    for f, matrix in zip(frequency, s):
        cells = [f"{value.real:.10f} {value.imag:.10f}" for value in matrix.ravel()]
        size = 16 // lines
        rows = (" ".join(cells[k:k + size]) for k in range(0, 16, size))
        text += f"{f:.0f} " + "\n   ".join(rows) + "\n"
    return text


def test_every_port_choice_is_tested():
    assert tuple(PORTS) == PORT_PAIRS


@pytest.mark.parametrize("pairs", PORT_PAIRS)
def test_differential_transmission_matches_the_mixed_mode_matrix(load, pairs):
    """SDD21 = out' S in, where in and out are the unit vectors of the differential signals."""
    random = np.random.RandomState(3)
    # Values up to 0.28, so no port gives out more power than it gets.
    s = random.uniform(-0.2, 0.2, (12, 4, 4)) + 1j * random.uniform(-0.2, 0.2, (12, 4, 4))
    data = load(_four_port_text(s, np.arange(1, 13) * 1e9), "random.s4p")
    data = check_s21(data.frequency_hz, *data.curves, port_pairs=pairs)
    vectors = np.zeros((2, 4))
    for vector, (positive, negative) in zip(vectors, PORTS[pairs]):
        vector[positive - 1], vector[negative - 1] = np.sqrt(0.5), -np.sqrt(0.5)
    np.testing.assert_allclose(data.s21, [vectors[1] @ matrix @ vectors[0] for matrix in s], atol=1e-8)


@pytest.mark.parametrize("pairs", PORT_PAIRS)
def test_port_pairs_are_found_in_a_strongly_coupled_pair(load, pairs):
    """The odd mode of a symmetric pair is its differential transmission."""
    # The modes arrive 12.5 ps apart, which is half a period at the last frequency, 40 GHz.
    odd, even = line_s21(SPARSE, 10), line_s21(SPARSE, 9, delay=3.0125e-9)
    through, crosstalk = (even + odd) / 2, (even - odd) / 2
    # At high frequencies more signal reaches the other line than the end of its own line.
    assert np.all(abs(crosstalk) > 2 * abs(through), where=SPARSE > 35e9)
    data = load(_four_port_text(_pair(pairs, through, through, crosstalk, crosstalk)), "pair.s4p")
    assert data.port_pairs == pairs
    np.testing.assert_allclose(data.s21, odd, atol=1e-8)
    assert data.loss_db(16e9) == pytest.approx(-20 * np.log10(abs(line_s21(16e9, 10))), abs=0.01)
    expected = s21_to_impulse(check_s21(SPARSE, odd), RATE, SPB)
    np.testing.assert_allclose(s21_to_impulse(data, RATE, SPB).values, expected.values, atol=1e-7)


def test_unequal_line_lengths_add_loss(load):
    """Half a period of skew at 16 GHz cancels the differential signal there."""
    first, second = line_s21(SPARSE, 5), line_s21(SPARSE, 5, delay=3e-9 + 1 / 32e9)
    data = load(_four_port_text(_pair("1→3, 2→4", first, second)), "skew.s4p")
    np.testing.assert_allclose(data.s21, (first + second) / 2, atol=1e-8)
    assert data.loss_db(16e9) > 60 and data.loss_db(1e9) < 3


def test_polarity_of_the_second_pair_choice(load):
    line = line_s21(SPARSE, 5)
    data = load(_four_port_text(_pair("1→4, 2→3", line, line)), "crossed.s4p")
    swapped = check_s21(data.frequency_hz, *data.curves, port_pairs="1→3, 2→4")
    np.testing.assert_allclose(swapped.s21, -line, atol=1e-8)


def test_wrong_port_pairs_without_a_signal_are_explained(load):
    line = line_s21(SPARSE, 5)
    data = load(_four_port_text(_pair("1→3, 2→4", line, line)), "pair.s4p")
    with pytest.raises(ValueError, match="No signal passes with the port pairs 1→2, 3→4"):
        check_s21(data.frequency_hz, *data.curves, port_pairs="1→2, 3→4")


@pytest.mark.parametrize("lines", [1, 2, 4, 8])
def test_four_port_lines_may_be_split_between_pairs(load, lines):
    line = line_s21(SPARSE, 5)
    data = load(_four_port_text(_pair("1→3, 2→4", line, line), lines=lines), "pair.s4p")
    np.testing.assert_allclose(data.s21, line, atol=1e-8)


def test_version_2_four_port_file(load):
    line = line_s21(SPARSE, 5)
    head = "[Version] 2.1\n# Hz S RI\n[Number of Ports] 4\n[Reference] 50 50\n50 50\n[Network Data]\n"
    body = _four_port_text(_pair("1→2, 3→4", line, line)).split("R 50\n")[1]
    data = load(head + "\n".join(body.split()) + "\n[End]\n", "pair.ts")
    assert data.port_pairs == "1→2, 3→4"
    np.testing.assert_allclose(data.s21, line, atol=1e-8)


@pytest.mark.parametrize("change, message", [
    (lambda rows: rows[:-1], "middle of a frequency point"),
    (lambda rows: rows[:4] + rows[5:], "Line 6 has 9 numbers"),
    (lambda rows: rows[:3] + [rows[3] + " 1"] + rows[4:], "Line 4 has 9 numbers"),
    (lambda rows: rows[:3] + rows[2:], "Line 4 has 9 numbers"),
    (lambda rows: [rows[0], rows[1].replace("RI", "DB")] + rows[2:], "more power comes out"),
    (lambda rows: rows[:2] + [rows[2].replace("0.0500000000", "0.9900000000", 1)] + rows[3:], "than port 1 sends in"),
])
def test_bad_four_port_files_are_explained(load, change, message):
    line = line_s21(SPARSE, 5)
    rows = _four_port_text(_pair("1→3, 2→4", line, line)).splitlines()
    with pytest.raises(ValueError) as error:
        load("\n".join(change(rows)) + "\n", "pair.s4p")
    assert message in str(error.value)


# ---------- Conversion ----------

@pytest.mark.parametrize("delay", [0.0, 1.3e-9, 4.0007e-9])
def test_pure_delay_is_a_lossless_channel(delay):
    source = _convert(lambda f: np.exp(-2j * np.pi * f * delay), np.arange(0, 11001) * 10e6)
    response = measure_channel_response(_channel(source))
    assert np.abs(response.gain_db[response.frequency <= 0.5]).max() < 0.02
    assert np.argmax(np.abs(response.impulse)) == np.argmin(np.abs(response.time_ui))
    wave = np.repeat(np.random.RandomState(0).choice([-1.0, 1.0], 100), SPB)
    shown = apply_channel(wave, _channel(source)).values.reshape(-1, SPB)[2:-2, SPB // 2]
    np.testing.assert_allclose(shown, wave[::SPB][2:-2], atol=0.02)


@pytest.mark.parametrize("loss_db", [5, 15, 30])
@pytest.mark.parametrize("frequency", [
    FREQUENCY,
    300e3 + np.arange(5000) * 9.9e6,
    np.geomspace(1e6, 50e9, 3000),
    np.concatenate([[0.0], FREQUENCY[4::5]]),
], ids=["regular", "offset", "logarithmic", "with DC"])
def test_gain_follows_the_file_up_to_nyquist(loss_db, frequency):
    def s21(f):
        return line_s21(f, loss_db)
    response = measure_channel_response(_channel(_convert(s21, frequency)))
    checked = (response.frequency > 0.02) & (response.frequency <= 0.5)
    expected = 20 * np.log10(np.abs(s21(response.frequency[checked] * RATE)))
    np.testing.assert_allclose(response.gain_db[checked], expected, atol=0.12)
    assert response.nyquist_loss_db == pytest.approx(loss_db - 20 * np.log10(0.98), abs=0.004 * loss_db)


@pytest.mark.parametrize("loss_db", [10, 20, 30])
def test_waveform_matches_a_direct_frequency_domain_calculation(loss_db):
    """Independent reference: a repeating pattern, multiplied by S21 at its own harmonics."""
    wave = np.repeat(np.random.RandomState(1).choice([-1.0, 1.0], 512), SPB)
    measured = apply_channel(wave, _channel(_convert(lambda f: line_s21(f, loss_db)))).values
    harmonics = np.fft.rfftfreq(wave.size, 1 / (RATE * SPB))
    fade = np.clip((harmonics - 25e9) / 25e9, 0, 1)
    gain = np.where(harmonics > 0, line_s21(harmonics, loss_db), 0.98) * (0.5 + 0.5 * np.cos(np.pi * fade))
    # A finer time grid allows an alignment to a small part of a sample.
    fine = np.fft.irfft(np.fft.rfft(wave) * gain, 8 * wave.size) * 8
    late = np.arange(300 * SPB, 500 * SPB)
    errors = []
    for shift in range(int(3e-9 * RATE * SPB * 8) - 32, int(3e-9 * RATE * SPB * 8) + 1200):
        difference = measured[late] - fine[(late * 8 + shift) % fine.size]
        errors.append(np.std(difference))
    assert min(errors) < 0.001


def test_data_rate_moves_the_nyquist_frequency():
    for rate, loss in ((32e9, 15.0), (16e9, None), (8e9, None)):
        source = _convert(line_s21, rate=rate)
        expected = -20 * np.log10(abs(line_s21(np.array([rate / 2]))[0]))
        assert loss is None or expected == pytest.approx(loss, abs=0.2)
        assert measure_channel_response(_channel(source)).nyquist_loss_db == pytest.approx(expected, abs=0.02)


def test_missing_dc_is_extrapolated():
    without = sum(_convert(line_s21).values)
    given = sum(_convert(line_s21, np.concatenate([[0.0], FREQUENCY])).values)
    assert without == pytest.approx(given, abs=0.01)


def test_inverted_channel_stays_inverted():
    normal, inverted = _convert(line_s21), _convert(lambda f: -line_s21(f))
    np.testing.assert_allclose(inverted.values, -np.array(normal.values), atol=1e-12)


@pytest.mark.parametrize("frequency, rate, message", [
    (FREQUENCY, 100e9, "ends at 50 GHz. This data rate needs 75 GHz"),
    (np.arange(100, 5001) * 10e6, 16e9, "starts at 1 GHz. This data rate needs 0.8 GHz"),
    (np.arange(1, 51) * 1.5e9, 32e9, "too large"),
    (100e6 + np.arange(100) * 499e6, 32e9, "too large"),
])
def test_unsuitable_data_is_refused(frequency, rate, message):
    with pytest.raises(ValueError) as error:
        _convert(line_s21, frequency, rate)
    assert message in str(error.value)


_LOG = np.concatenate([[0.0], np.geomspace(1e8, 40e9, 60)])


@pytest.mark.parametrize("frequency, point, message", [
    (_LOG, 0, "only at single frequencies"),
    (_LOG, 30, "only at single frequencies"),
    (150e6 + np.arange(400) * 100e6, 5, "only at single frequencies"),
    (np.arange(401) * 100e6, -1, "No signal passes"),
    (np.arange(401) * 100e6, 0, "too large"),
    (np.arange(12) * 1e15, 0, "too large"),
])
def test_a_signal_at_one_frequency_is_refused(frequency, point, message):
    s21 = np.zeros(frequency.size, dtype=complex)
    s21[point] = 0.5
    with pytest.raises(ValueError, match=message):
        s21_to_impulse(check_s21(frequency, s21), RATE, SPB)


def test_late_echo_beyond_the_period_is_refused():
    def s21(f):
        return line_s21(f, 5) * (0.75 + 0.2 * np.exp(-2j * np.pi * f * 6e-9))
    assert _convert(s21).values
    with pytest.raises(ValueError, match="lasts longer"):
        _convert(s21, FREQUENCY[14::15])


def test_core_does_not_import_the_gui():
    tree = ast.parse(inspect.getsource(touchstone))
    names = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert not any("gui" in name or "PyQt" in name for name in names)
