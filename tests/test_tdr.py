"""The impedance along a channel, against channels whose impedance is known, and the window that shows it."""

import json
from pathlib import Path

import numpy as np
import pytest

from main import PCIeTxEqSimulator
from pcie_eq.gui.channel_menu import LOWPASS, TOUCHSTONE
from pcie_eq.tdr import calculate_tdr, fastest_rise_time
from pcie_eq.touchstone import PORT_PAIRS, check_s21, load_touchstone

FREQUENCY = np.arange(1, 5001) * 10e6
PS = 1e-12
# (ohm, delay) of the parts of a channel.
THREE_PARTS = ((100.0, 300 * PS), (70.0, 200 * PS), (110.0, 500 * PS))


def cascade(frequency, parts, reference=100.0, loss_db_per_ns=0.0):
    """S11, S21 and S22 of lines behind each other, from the product of their chain matrices."""
    chain = np.tile(np.eye(2, dtype=complex), (frequency.size, 1, 1))
    x = np.maximum(frequency, 1.0) / 16e9
    for ohm, delay in parts:
        half = loss_db_per_ns / 8.686 * delay * 1e9 / 2
        gamma = 2j * np.pi * frequency * delay + half * ((1 + 1j) * np.sqrt(x) + x * (1 - 2j / np.pi * np.log(x)))
        part = [[np.cosh(gamma), ohm * np.sinh(gamma)], [np.sinh(gamma) / ohm, np.cosh(gamma)]]
        chain = chain @ np.moveaxis(np.array(part), 2, 0)
    a, b, c, d = chain[:, 0, 0], chain[:, 0, 1] / reference, chain[:, 1, 0] * reference, chain[:, 1, 1]
    total = a + b + c + d
    return (a + b - c - d) / total, 2 / total, (-a + b - c + d) / total


def _data(parts, frequency=FREQUENCY, reference=100.0, **options):
    s11, s21, s22 = cascade(frequency, parts, reference, **options)
    return check_s21(frequency, s21, reflections=((s11, s22),), reference_ohm=reference)


def _at(result, curve, position_ps):
    return float(np.interp(position_ps * PS, result.position_s, curve))


def two_port_text(parts, frequency=FREQUENCY, option="# HZ S RI R 100"):
    s11, s21, s22 = cascade(frequency, parts)
    rows = np.column_stack([frequency, *(part for s in (s11, s21, s21, s22) for part in (s.real, s.imag))])
    return option + "\n" + "\n".join(" ".join(f"{value:.9g}" for value in row) for row in rows) + "\n"


def four_port_text(parts, lines, frequency=FREQUENCY):
    """Two equal lines without coupling. Each has half of the differential impedance. lines: ((in, out), (in, out))."""
    s11, s21, s22 = cascade(frequency, parts)
    s = np.zeros((frequency.size, 4, 4), dtype=complex)
    for start, end in lines:
        s[:, start - 1, start - 1], s[:, end - 1, end - 1] = s11, s22
        s[:, start - 1, end - 1] = s[:, end - 1, start - 1] = s21
    text = ["# HZ S RI R 50"]
    for f, matrix in zip(frequency, s):
        for index, row in enumerate(matrix):
            cells = " ".join(f"{value.real:.9g} {value.imag:.9g}" for value in row)
            text.append(f"{f:.9g} {cells}" if index == 0 else cells)
    return "\n".join(text) + "\n"


# ---------- Calculation ----------

@pytest.mark.parametrize("frequency", [
    FREQUENCY, np.arange(0, 5001) * 10e6, np.arange(1, 1001) * 50e6, 300e3 + np.arange(5000) * 10e6,
    np.geomspace(1e6, 50e9, 2001),
], ids=["regular", "from 0 Hz", "coarse", "offset", "logarithmic"])
def test_known_impedances_are_found(frequency):
    result = calculate_tdr(_data(THREE_PARTS, frequency))
    assert result.delay_s == pytest.approx(1000 * PS, rel=2e-3)
    # The first change is exact. Echoes between the parts disturb the later ones a little.
    for curve, middles in ((result.near_ohm, (150, 400, 750)), (result.far_ohm, (750, 400, 150))):
        first, second, third = (_at(result, curve, middle) for middle in middles)
        expected = (100, 70, 110) if curve is result.near_ohm else (110, 70, 100)
        assert first == pytest.approx(expected[0], abs=0.05)
        assert second == pytest.approx(expected[1], abs=0.5)
        assert third == pytest.approx(expected[2], abs=1.5)
    low, high = result.extremes()
    assert (low[0], high[0]) == pytest.approx((70, 110), abs=0.5)
    assert 300 * PS < low[1] < 500 * PS < high[1] < 1000 * PS


def test_a_uniform_line_has_one_impedance_and_the_reference_outside():
    result = calculate_tdr(_data([(85.0, 1000 * PS)]))
    inside = (result.position_s > 20 * PS) & (result.position_s < 980 * PS)
    for curve in (result.near_ohm, result.far_ohm):
        np.testing.assert_allclose(curve[inside], 85.0, atol=0.05)
    assert result.near_ohm[0] == pytest.approx(100.0, abs=0.05)
    assert result.far_ohm[-1] == pytest.approx(100.0, abs=0.05)
    low, high = result.extremes()
    assert (low[0], high[0]) == pytest.approx((85, 85), abs=0.05)


def test_reference_resistance_does_not_change_the_impedance():
    for reference in (85.0, 100.0):
        result = calculate_tdr(_data([(92.0, 800 * PS)], reference=reference))
        assert _at(result, result.near_ohm, 400) == pytest.approx(92.0, abs=0.05)


def test_with_loss_the_curve_from_the_closer_end_is_better():
    result = calculate_tdr(_data(THREE_PARTS, loss_db_per_ns=10.0))
    assert _at(result, result.near_ohm, 150) == pytest.approx(100.0, abs=1.0)
    assert _at(result, result.far_ohm, 750) == pytest.approx(110.0, abs=1.0)
    assert abs(_at(result, result.far_ohm, 150) - 100.0) > 2.0
    low, high = result.extremes()
    assert (low[0], high[0]) == pytest.approx((70, 110), abs=2.0)


def test_a_slow_edge_hides_a_short_part():
    data = _data([(100.0, 400 * PS), (60.0, 5 * PS), (100.0, 400 * PS)])
    dips = [calculate_tdr(data, rise).extremes()[0][0] for rise in (0.0, 35 * PS, 100 * PS)]
    assert 60 < dips[0] < dips[1] < dips[2] < 100
    assert dips[2] > 95


def test_rise_time_is_limited_by_the_file():
    data = _data(THREE_PARTS)
    fastest = fastest_rise_time(data)
    assert fastest == pytest.approx(15.0 * PS, rel=0.01)
    assert calculate_tdr(data, 1 * PS).rise_time_s == fastest
    result = calculate_tdr(_data([(85.0, 1000 * PS)]), 50 * PS)
    assert result.rise_time_s == 50 * PS
    # The edge at the input rises from 20% to 80% within the chosen time. The way there and back halves it.
    reflected = (result.near_ohm - 100) / (result.near_ohm + 100) / (-15 / 185)
    rising = result.position_s < 200 * PS
    start, end = np.interp((0.2, 0.8), reflected[rising], result.position_s[rising])
    assert 2 * (end - start) == pytest.approx(50 * PS, rel=0.02)


@pytest.mark.parametrize("frequency, parts, message", [
    (np.arange(1, 251) * 200e6, [(85.0, 3000 * PS)], "step of 200 MHz is too large"),
    (np.arange(6, 1001) * 50e6, [(85.0, 2000 * PS)], "starts at 300 MHz.*needs 37.5 MHz"),
])
def test_unsuitable_files_are_explained(frequency, parts, message):
    with pytest.raises(ValueError, match=message):
        calculate_tdr(_data(parts, frequency))


def test_a_channel_without_delay_is_explained():
    one = np.ones(FREQUENCY.size)
    with pytest.raises(ValueError, match="no delay"):
        calculate_tdr(check_s21(FREQUENCY, one, reflections=((0 * one, 0 * one),), reference_ohm=50.0))


# ---------- Files ----------

@pytest.mark.parametrize("pairs, lines", zip(PORT_PAIRS, (((1, 2), (3, 4)), ((1, 3), (2, 4)), ((1, 4), (2, 3)))))
def test_a_four_port_file_gives_the_differential_impedance(tmp_path, pairs, lines):
    path = tmp_path / "pair.s4p"
    path.write_text(four_port_text(THREE_PARTS, lines), encoding="utf-8")
    data = load_touchstone(path)
    assert (data.port_pairs, data.reference_ohm) == (pairs, 100.0)
    expected = cascade(FREQUENCY, THREE_PARTS)
    np.testing.assert_allclose(data.reflection, (expected[0], expected[2]), atol=1e-8)
    result = calculate_tdr(data)
    assert _at(result, result.near_ohm, 150) == pytest.approx(100.0, abs=0.05)
    assert _at(result, result.far_ohm, 750) == pytest.approx(110.0, abs=0.05)


def test_differential_reflection_includes_the_coupling(tmp_path):
    """SDD11 = (S11 - S13 - S31 + S33) / 2 for the ports 1 and 3 at the input."""
    path, rows = tmp_path / "pair.s4p", []
    for f in range(1, 13):
        matrix = [[0.1, 0.8, 0.04, 0], [0.8, 0.2, 0, 0.06], [0.04, 0, 0.12, 0.8], [0, 0.06, 0.8, 0.22]]
        lines = [" ".join(f"{value} 0" for value in row) for row in matrix]
        rows.append(f"{f} " + "\n".join(lines))
    path.write_text("# GHZ S RI R 42.5\n" + "\n".join(rows), encoding="utf-8")
    data = load_touchstone(path)
    assert (data.port_pairs, data.reference_ohm) == (PORT_PAIRS[0], 85.0)
    near, far = data.reflection
    np.testing.assert_allclose(near, 0.07)
    np.testing.assert_allclose(far, 0.15)


@pytest.mark.parametrize("option, reference", [
    ("# GHZ S RI R 85", 85.0), ("# GHZ S RI", 50.0), ("[Version] 2.0\n# GHZ S RI R 50\n[Number of Ports] 2\n"
     "[Two-Port Data Order] 21_12\n[Reference] 42.5 42.5\n[Network Data]", 42.5),
])
def test_reference_resistance_is_read(tmp_path, option, reference):
    path = tmp_path / "line.s2p"
    path.write_text(option + "\n" + "\n".join(f"{f} 0.1 0 0.8 0 0.8 0 0.2 0" for f in range(1, 13)), encoding="utf-8")
    data = load_touchstone(path)
    assert data.reference_ohm == reference
    np.testing.assert_allclose(data.reflection, [np.full(12, 0.1), np.full(12, 0.2)])


def test_a_reflection_above_one_is_refused():
    one = np.ones(FREQUENCY.size)
    with pytest.raises(ValueError, match="S22 is 1.2 .* cannot amplify"):
        check_s21(FREQUENCY, 0.5 * one, reflections=((0.1 * one, 1.2 * one),), reference_ohm=50.0)


# ---------- Window ----------

@pytest.fixture
def win():
    window = PCIeTxEqSimulator()
    window.show()
    yield window
    window.close()


@pytest.fixture
def two_port(tmp_path):
    path = tmp_path / "line.s2p"
    path.write_text(two_port_text(THREE_PARTS), encoding="utf-8")
    return str(path)


def _load(menu, path):
    menu.combo.setCurrentText(TOUCHSTONE)
    menu.load_sparameters(path)


def test_window_shows_the_impedance(win, two_port):
    _load(win.channel_menu, two_port)
    win.action_tdr.trigger()
    window = win.nrz_tdr
    assert window.isVisible() and window.message.isHidden()
    text = window.summary.text()
    assert "line.s2p: S11 and S22, reference 100 Ω" in text
    assert "Channel delay: 1001 ps one way   Rise time: 15.0 ps\n" in text
    assert "Lowest impedance: 70.0 Ω" in text and "Highest: 110.0 Ω" in text
    assert "Largest reflection up to Nyquist (8 GHz)" in text
    position, ohm = window.curves[window.impedance_plot][0].getData()
    assert np.interp(400, position, ohm) == pytest.approx(70.0, abs=0.5)
    assert window.reference_line.value() == 100.0
    assert window.output_line.value() == pytest.approx(1000, rel=2e-3)


def test_rise_time_choice_is_used_and_limited(win, two_port):
    _load(win.channel_menu, two_port)
    win.action_tdr.trigger()
    window = win.nrz_tdr
    window.rise_combo.setCurrentText("100")
    assert "Rise time: 100.0 ps\n" in window.summary.text()
    window.rise_combo.setCurrentText("10")
    assert "Rise time: 15.0 ps, the fastest for this file" in window.summary.text()


def test_window_follows_the_channel(win, two_port, tmp_path):
    win.tabs.setCurrentWidget(win.pam4_tab)
    win.action_tdr.trigger()
    window, menu = win.pam4_tdr, win.pam4_channel_menu
    assert window.head.answer.has_nothing and window.summary.text() == ""
    _load(menu, two_port)
    assert not window.head.answer.has_nothing and window.message.isHidden() and "Nyquist (16 GHz)" in window.summary.text()
    menu.combo.setCurrentText(LOWPASS)
    assert window.head.answer.has_nothing and window.result is None
    assert window.impedance_plot.isHidden() and window.reflection_plot.isHidden()
    pair = tmp_path / "pair.s4p"
    pair.write_text(four_port_text(THREE_PARTS, ((1, 2), (3, 4))), encoding="utf-8")
    _load(menu, str(pair))
    assert f"SDD11 and SDD22, ports {PORT_PAIRS[0]}, reference 100 Ω" in window.summary.text()
    assert not win.nrz_tdr.isVisible()


def test_unrelated_changes_do_not_calculate_again(win, two_port):
    _load(win.channel_menu, two_port)
    win.action_tdr.trigger()
    result = win.nrz_tdr.result
    win.slider_noise["slider"].setValue(7)
    assert win.nrz_tdr.result is result
    win.channel_menu.rate_combo.setCurrentText("8 GT/s")
    assert "Nyquist (4 GHz)" in win.nrz_tdr.summary.text()


def test_undo_brings_the_impedance_back(win, two_port):
    win.action_tdr.trigger()
    _load(win.channel_menu, two_port)
    win.action_undo.trigger()
    assert win.nrz_tdr.result is None
    win.action_redo.trigger()
    assert win.nrz_tdr.result is not None


def test_an_unsuitable_file_still_shows_its_reflections(win, tmp_path):
    path = tmp_path / "coarse.s2p"
    path.write_text(two_port_text([(85.0, 3000 * PS)], np.arange(1, 251) * 200e6), encoding="utf-8")
    data = load_touchstone(path)
    menu = win.channel_menu
    # The simulation refuses such a file too, so it cannot be loaded the usual way.
    menu.combo.setCurrentText(TOUCHSTONE)
    menu._s21, menu._s21_name = data, "coarse.s2p"
    win.action_tdr.trigger()
    window = win.nrz_tdr
    assert "step of 200 MHz is too large" in window.message.text()
    assert window.impedance_plot.isHidden() and window.reflection_plot.isVisible()
    assert "Largest reflection" in window.summary.text() and "Lowest" not in window.summary.text()


# ---------- Settings file ----------

def test_reflections_are_saved(win, two_port, tmp_path):
    _load(win.channel_menu, two_port)
    before = win.channel_menu._s21
    path = str(tmp_path / "settings.json")
    win.save_settings(path)
    win.channel_menu._set_s21(None, "", "")
    win.load_settings(path)
    after = win.channel_menu._s21
    assert after is not before and after.reference_ohm == 100.0
    np.testing.assert_array_equal(after.reflection, before.reflection)


def test_a_file_without_reflections_says_what_to_do(win):
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v14.json"))
    win.action_tdr.trigger()
    assert "Load the S-parameter file again" in win.nrz_tdr.message.text()
    assert win.channel_menu._s21.reflection is None


@pytest.mark.parametrize("change, message", [
    ({"reflections": None}, "belong together"),
    ({"reflections": []}, "reflections must be a list of 1"),
    ({"reflections": [[]]}, r"reflections\[0\] must be a list of 2"),
    ({"reference_ohm": 0}, "reference_ohm"),
])
def test_damaged_reflections_are_refused(win, two_port, tmp_path, change, message):
    _load(win.channel_menu, two_port)
    path = tmp_path / "settings.json"
    win.save_settings(str(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["nrz"]["channel"]["s_parameters"].update(change)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        win.load_settings(str(path))
