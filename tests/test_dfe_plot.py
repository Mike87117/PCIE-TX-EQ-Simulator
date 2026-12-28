"""The DFE view must show what the DFE does with each sample."""

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.gui.constants import SPB
from pcie_eq.dfe_view import SHOWN_SYMBOLS, axis_end, first_shown_symbol
from pcie_eq.pipeline import run_simulation

DFE = "DFE (Sample Margin)"
WARMUP = 20


@pytest.fixture
def win():
    window = PCIeTxEqSimulator()
    window.show()
    QApplication.processEvents()
    yield window
    window.close()


class _Tab:
    """The parts of a tab that have different names in NRZ and PAM4."""

    def __init__(self, win, name):
        self.win, nrz = win, name == "NRZ"
        self.plot = win.dfe_plot if nrz else win.pam4_dfe_plot
        self.view = win.rx_view_combo if nrz else win.pam4_rx_view_combo
        self.eye_plot = win.eye_plot if nrz else win.pam4_eye_plot
        self.alpha = (win.slider_alpha if nrz else win.pam4_slider_alpha)["slider"]
        self.noise = (win.slider_noise if nrz else win.pam4_slider_noise)["slider"]
        self.tap = (win.slider_dfe1 if nrz else win.pam4_slider_dfe[0])["slider"]
        self.auto_dfe = win.btn_auto_dfe if nrz else win.btn_pam4_auto_dfe
        self.config = win.nrz_config if nrz else win.pam4_config
        self.sent = win.symbols if nrz else win.pam4_symbols
        self.levels = [-1, 1] if nrz else [-1, -1 / 3, 1 / 3, 1]
        self.nrz = nrz

    def result(self):
        return run_simulation(self.config())

    def units(self):
        return self.win.units.for_tab(not self.nrz)

    def phase(self, result):
        return self.win.sampling_phase_current if self.nrz else result.t_center_phase


@pytest.fixture(params=["NRZ", "PAM4"])
def tab(win, request):
    result = _Tab(win, request.param)
    result.alpha.setValue(40 if request.param == "NRZ" else 60)
    result.view.setCurrentText(DFE)
    return result


def _data(curve):
    x, y = curve.getOriginalDataset()
    return (np.array([]), np.array([])) if x is None else (np.asarray(x), np.asarray(y))


def test_samples_lie_on_the_waveform_and_are_moved_to_the_corrected_value(tab):
    tab.auto_dfe.click()
    result = tab.result()
    time, before = _data(tab.plot.before)
    index = np.round(time - tab.phase(result) / SPB).astype(int)
    np.testing.assert_array_equal(index, np.arange(WARMUP, WARMUP + SHOWN_SYMBOLS))
    np.testing.assert_array_equal(before, result.dfe_input_samples[index])
    wave_time, wave = _data(tab.plot.wave)
    np.testing.assert_allclose(np.interp(time, wave_time, wave), before, atol=1e-9)

    after_time, after = _data(tab.plot.after)
    np.testing.assert_array_equal(after_time, time)
    np.testing.assert_array_equal(after, result.dfe_corrected_samples[index])
    move_time, moves = _data(tab.plot.moves)
    np.testing.assert_array_equal(move_time.reshape(-1, 2), np.column_stack([time, time]))
    np.testing.assert_array_equal(moves.reshape(-1, 2), np.column_stack([before, after]))
    assert np.abs(after - before).max() > 0.05


def test_columns_have_every_sample(tab):
    tab.auto_dfe.click()
    result = tab.result()
    (x_before, before), (x_after, after) = _data(tab.plot.all_before), _data(tab.plot.all_after)
    np.testing.assert_array_equal(before, result.dfe_input_samples[WARMUP:])
    np.testing.assert_array_equal(after, result.dfe_corrected_samples[WARMUP:])
    assert _data(tab.plot.wave)[0].max() < x_before.min() < x_before.max() < x_after.min()
    assert x_after.max() < tab.eye_plot.viewRange()[0][1]


def _spreads(tab):
    """The largest difference between samples of the same symbol, before and after the DFE."""
    result, found = tab.result(), []
    for samples in (result.dfe_input_samples, result.dfe_corrected_samples):
        sent = np.asarray(tab.sent)[WARMUP:len(samples)]
        found.append(max(np.ptp(samples[WARMUP:][np.isclose(sent, level)]) for level in tab.levels))
    return found


def test_note_tells_what_the_dfe_does_with_the_isi(tab):
    note = tab.plot.note
    assert note.isVisible() and note.text.startswith("Same ISI: spread ")
    tab.auto_dfe.click()
    before, after = _spreads(tab)
    assert after < 0.9 * before
    units = tab.units()
    assert note.text == f"Less ISI: spread {units.voltage_cell(before)} → {units.voltage(after)}"
    # Below all samples, and inside the plot.
    tab.win.tabs.setCurrentIndex(0 if tab.nrz else 1)
    QApplication.processEvents()
    box, samples = note.sceneBoundingRect(), tab.eye_plot.plotItem.vb.sceneBoundingRect()
    # The offscreen platform draws very wide text, which can make the content wider than the widget.
    whole = tab.eye_plot.plotItem.sceneBoundingRect()
    assert box.top() >= samples.bottom() and box.width() > 50
    assert whole.contains(box)
    tab.tap.setValue(-500)
    tab.win.redraw_all()
    before, after = _spreads(tab)
    assert after > before and note.text.startswith("More ISI: ")
    tab.view.setCurrentText("CTLE")
    assert not note.isVisible()


def test_without_taps_nothing_moves(tab):
    _, moves = _data(tab.plot.moves)
    np.testing.assert_array_equal(moves[::2], moves[1::2])


def test_a_tap_changes_the_points_at_once(tab):
    before, after = _data(tab.plot.before)[1], _data(tab.plot.after)[1]
    tab.win.realtime_eye_timer.invalidate()
    tab.tap.setValue(100)
    np.testing.assert_array_equal(_data(tab.plot.before)[1], before)
    assert np.abs(_data(tab.plot.after)[1] - after).max() > 0.02


def test_every_wrong_decision_is_marked(tab):
    tab.noise.setValue(tab.noise.maximum())
    result = tab.result()
    count = min(len(result.dfe_decisions), len(tab.sent))
    wrong = np.flatnonzero(~np.isclose(result.dfe_decisions[:count], tab.sent[:count]))
    wrong = wrong[wrong >= WARMUP]
    assert wrong.size
    x, y = _data(tab.plot.errors)
    in_column = x > tab.plot.separator.value()
    np.testing.assert_array_equal(y[in_column], result.dfe_corrected_samples[wrong])
    shown = wrong[wrong < WARMUP + SHOWN_SYMBOLS]
    np.testing.assert_array_equal(y[~in_column], result.dfe_corrected_samples[shown])


def test_numbers_are_the_decisions(tab):
    decided = tab.result().dfe_decisions[WARMUP:WARMUP + SHOWN_SYMBOLS]
    numbers = [int(item.toPlainText()) for item in tab.plot.decided]
    np.testing.assert_allclose(np.array(tab.levels)[numbers], decided)


def test_thresholds(tab):
    lines = tab.plot.thresholds
    expected = [0.0] if tab.nrz else tab.result().stages["DFE"].thresholds
    assert [line.value() for line in lines] == pytest.approx(expected)
    assert all(line.isVisible() for line in lines)


def test_leaving_the_view_restores_the_axis(tab):
    axis = tab.eye_plot.getAxis("bottom")
    assert tab.plot.is_visible() and "All after" in dict(axis._tickLevels[0]).values()
    assert axis.labelText == ("Bit / UI" if tab.nrz else "Symbol / UI")
    tab.view.setCurrentText("CTLE")
    assert not tab.plot.is_visible() and not tab.plot.wave.isVisible() and not tab.plot.decided[0].isVisible()
    assert axis._tickLevels is None and axis.labelText == "UI"
    assert tab.eye_plot.viewRange()[0][1] < 3


def test_a_late_phase_leaves_no_sample_for_the_last_bit(win):
    win.rx_view_combo.setCurrentText(DFE)
    slider = win.slider_phase["slider"]
    slider.setValue(slider.maximum())
    win.redraw_all()
    assert len(_data(win.dfe_plot.all_after)[0]) == len(win.symbols) - WARMUP - 1
    assert _data(win.dfe_plot.after)[0].max() < win.dfe_plot.separator.value()


@pytest.mark.parametrize("pattern", ["Single Bit Pulse", "Single Transition"])
def test_a_rare_change_is_shown(win, pattern):
    win.pattern_combo.setCurrentText(pattern)
    win.rx_view_combo.setCurrentText(DFE)
    assert {item.toPlainText() for item in win.dfe_plot.decided} == {"0", "1"}


def test_first_shown_symbol():
    sent = np.full(100, -1.0)
    assert first_shown_symbol(sent, 20) == 20
    sent[25:] = 1.0
    assert first_shown_symbol(sent, 20) == 20
    sent[:60] = -1.0
    assert first_shown_symbol(sent, 20) == 56
    sent[:98] = -1.0
    assert first_shown_symbol(sent, 20) == 78


def test_scale_follows_the_signal_in_a_few_sizes():
    assert axis_end(1.0) == pytest.approx(1.4)
    assert axis_end(0.1) == pytest.approx(0.14)
    assert axis_end(0.0) > 0
    for largest in np.geomspace(0.001, 5, 200):
        assert 1.24 * largest < axis_end(largest) < 2.1 * largest
    assert len({round(axis_end(value), 6) for value in np.linspace(0.5, 1.0, 50)}) <= 4


def test_a_result_that_ends_in_the_warm_up_can_be_drawn(tab):
    result = tab.result()
    count = len(result.dfe_corrected_samples)
    tab.plot.draw(result, tab.sent, SPB, tab.phase(result), count, None, tab.levels, tab.units())
    assert tab.plot.is_visible() and _data(tab.plot.all_after)[0].size == 0 and not tab.plot.note.isVisible()
