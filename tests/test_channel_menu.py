"""Behaviour of the channel menu on the NRZ and PAM4 tabs."""

import sys

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication, QFileDialog, QMessageBox

from main import PCIeTxEqSimulator
from pcie_eq.channel_config import apply_channel
from pcie_eq.gui.channel_menu import (
    CUSTOM, LINE_REFLECTION, LOSSLESS, LOSSY_LINE, LOWPASS, REFLECTION, TOUCHSTONE, build_line_reflection_channel,
    build_reflection_channel,
)
from pcie_eq.gui.constants import PLOT_BITS, SPB
from pcie_eq.lossy_line import build_lossy_line, loss_at_ratio
from pcie_eq.settings_format import channel_settings

VIEW = PLOT_BITS * SPB
WARMUP = 20 * SPB


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


@pytest.fixture
def win(qapp):
    window = PCIeTxEqSimulator()
    yield window
    window.close()


class Tab:
    def __init__(self, win, kind):
        nrz = kind == "nrz"
        self.menu = win.channel_menu if nrz else win.pam4_channel_menu
        self.other = win.pam4_channel_menu
        self.alpha = win.slider_alpha if nrz else win.pam4_slider_alpha
        self.tx = win.tx_curve if nrz else win.pam4_tx_curve
        self.ch = win.ch_curve if nrz else win.pam4_ch_curve
        self.reset = win.action_reset_channel.trigger if nrz else win.btn_pam4_reset_channel.click
        self._summary = lambda: (
            win.signal_chain.summary("channel").removeprefix("Low-pass ") if nrz else win.pam4_status_items[0, 2][1].text()
        )
        self.eye = lambda: win.eye_metrics["eye_height"] if nrz else win.pam4_eye_metrics["minimum_eye"]

    @property
    def summary(self):
        """The channel in use, as the tab describes it."""
        return self._summary()

    def wave(self, curve):
        return curve.getOriginalDataset()[1].copy()


@pytest.fixture(params=["nrz", "pam4"])
def tab(win, request):
    return Tab(win, request.param)


def test_defaults(tab):
    assert tab.menu.model == LOWPASS
    assert tab.menu.channel_config(0.08) is None
    assert tab.menu.reflection_rows.isHidden() and tab.menu.line_row.isHidden()
    assert tab.summary == "0.080"


def test_lossless_shows_the_tx_wave_and_disables_alpha(tab):
    tab.menu.combo.setCurrentText(LOSSLESS)
    np.testing.assert_array_equal(tab.wave(tab.ch), tab.wave(tab.tx))
    assert not tab.alpha["slider"].isEnabled() and not tab.alpha["edit"].isEnabled()
    assert tab.summary == LOSSLESS
    tab.menu.combo.setCurrentText(LOWPASS)
    assert tab.alpha["slider"].isEnabled() and tab.alpha["edit"].isEnabled()


def test_reflection_adds_a_delayed_copy_of_the_lowpass_wave(tab):
    lowpass, eye = tab.wave(tab.ch), tab.eye()
    tab.menu.combo.setCurrentText(REFLECTION)
    assert not tab.menu.reflection_rows.isHidden()
    delay = 3 * SPB
    expected = lowpass[WARMUP:] + 0.2 * lowpass[WARMUP - delay:VIEW - delay]
    np.testing.assert_allclose(tab.wave(tab.ch)[WARMUP:], expected, rtol=0, atol=1e-5)
    assert tab.eye() < eye
    assert tab.summary == "0.080, +0.200 @ 3.00 UI"


def test_zero_strength_reflection_equals_lowpass(tab):
    lowpass, eye = tab.wave(tab.ch), tab.eye()
    tab.menu.combo.setCurrentText(REFLECTION)
    tab.menu.strength_row["slider"].setValue(0)
    np.testing.assert_allclose(tab.wave(tab.ch)[WARMUP:], lowpass[WARMUP:], rtol=0, atol=1e-5)
    assert tab.eye() == pytest.approx(eye, abs=1e-5)


def test_alpha_still_applies_with_reflection(tab):
    tab.menu.combo.setCurrentText(REFLECTION)
    before = tab.wave(tab.ch)
    tab.alpha["slider"].setValue(200)
    assert not np.allclose(tab.wave(tab.ch), before)


def test_lossy_line_uses_its_loss_and_disables_alpha(tab):
    tab.menu.combo.setCurrentText(LOSSY_LINE)
    assert not tab.menu.line_row.isHidden() and tab.menu.reflection_rows.isHidden()
    assert not tab.alpha["slider"].isEnabled() and not tab.alpha["edit"].isEnabled()
    assert tab.summary == "Line, 15.0 dB"
    assert tab.menu.full_description(0.08) == "Lossy Line, 15.0 dB at the Nyquist frequency"
    assert tab.menu.channel_config(0.08) == build_lossy_line(15.0)
    eye = tab.eye()
    for text, shown in (("7.3", "7.5"), ("2", "3.0"), ("99", "40.0"), ("10", "10.0")):
        tab.menu.loss_row["edit"].setText(text)
        if not tab.menu.loss_row["edit"].hasAcceptableInput():
            tab.menu.loss_row["edit"].setText(tab.menu.loss_row["edit"].validator().fixup(text))
        tab.menu.loss_row["edit"].editingFinished.emit()
        assert tab.menu.loss_row["edit"].text() == shown and tab.menu.loss_db == float(shown)
    expected = apply_channel(tab.wave(tab.tx), build_lossy_line(10.0)).values
    # The shown end already contains the start of later symbols.
    shown = slice(0, VIEW - 2 * SPB)
    np.testing.assert_allclose(tab.wave(tab.ch)[shown], expected[shown], rtol=0, atol=1e-12)
    assert tab.eye() > eye
    tab.reset()
    assert (tab.menu.model, tab.menu.loss_db) == (LOWPASS, 15.0)


def test_line_with_reflection_adds_a_delayed_copy(tab):
    tab.menu.combo.setCurrentText(LOSSY_LINE)
    line, eye = tab.wave(tab.ch), tab.eye()
    tab.menu.combo.setCurrentText(LINE_REFLECTION)
    assert not tab.menu.line_row.isHidden() and not tab.menu.reflection_rows.isHidden()
    assert not tab.alpha["slider"].isEnabled()
    assert tab.summary == "15.0 dB, +0.200 @ 3.00 UI"
    assert tab.menu.full_description(0.08) == (
        "Lossy Line + Reflection, 15.0 dB at the Nyquist frequency, strength +0.200, delay 3.000 UI"
    )
    assert tab.eye() < eye
    tab.menu.strength_row["slider"].setValue(-300)
    tab.menu.delay_row["slider"].setValue(22)
    delay, shown = round(5.5 * SPB), slice(WARMUP, VIEW - 2 * SPB)
    direct = apply_channel(tab.wave(tab.tx), build_lossy_line(15.0)).values
    np.testing.assert_allclose(direct[shown], line[shown], rtol=0, atol=1e-12)
    echo = direct[WARMUP - delay:VIEW - 2 * SPB - delay]
    np.testing.assert_allclose(tab.wave(tab.ch)[shown], direct[shown] - 0.3 * echo, rtol=0, atol=1e-12)
    # Without a reflection, it is the line alone.
    tab.menu.strength_row["slider"].setValue(0)
    np.testing.assert_allclose(tab.wave(tab.ch), line, rtol=0, atol=1e-12)
    tab.reset()
    assert (tab.menu.model, tab.menu.strength, tab.menu.delay_ui) == (LOWPASS, 0.2, 3.0)


def test_kept_line_has_more_loss_at_a_higher_rate(tab):
    menu = tab.menu
    low, high = ("16 GT/s", "32 GT/s") if menu is not tab.other else ("64 GT/s", "128 GT/s")
    menu.combo.setCurrentText(LINE_REFLECTION)
    original = tab.wave(tab.ch)
    menu.rate_combo.setCurrentText(high)
    # Without Keep Line, the settings belong to every rate.
    np.testing.assert_array_equal(tab.wave(tab.ch), original)
    assert menu.keep_label.text() == "" and menu.line_rate == high
    menu.rate_combo.setCurrentText(low)
    menu.keep_box.click()
    np.testing.assert_array_equal(tab.wave(tab.ch), original)
    assert menu.keep_label.text() == f"Set at {low}. At {low}: 15.0 dB, 3.00 UI"
    eye = tab.eye()
    menu.rate_combo.setCurrentText(high)
    assert menu.keep_label.text() == f"Set at {low}. At {high}: 25.6 dB, 6.00 UI" and menu.line_rate == low
    assert tab.summary == "25.6 dB, +0.200 @ 6.00 UI" and tab.eye() < eye
    assert menu.full_description(0.08) == (
        f"Lossy Line + Reflection, 25.6 dB at the Nyquist frequency of {high} (set to 15.0 dB at {low}), "
        "strength +0.200, delay 6.000 UI"
    )
    assert menu.channel_config(0.08) == build_line_reflection_channel(15.0, 0.2, 6 * SPB, 2.0)
    # The slider still sets the loss at the first rate.
    menu.loss_row["slider"].setValue(20)
    assert menu.channel_config(0.08) == build_line_reflection_channel(10.0, 0.2, 6 * SPB, 2.0)
    menu.combo.setCurrentText(LOSSY_LINE)
    assert menu.channel_config(0.08) == build_lossy_line(10.0, SPB, 2.0)
    assert tab.summary == f"Line, {loss_at_ratio(10.0, 2.0):.1f} dB" and "UI" not in menu.keep_label.text()
    menu.keep_box.click()
    assert menu.channel_config(0.08) == build_lossy_line(10.0, SPB) and menu.keep_label.text() == ""
    menu.keep_box.click()
    assert menu.line_rate == high
    tab.reset()
    assert not menu.keep_box.isChecked() and menu.keep_label.text() == "" and menu.rate == high


def test_undo_restores_the_kept_line(tab, win):
    tab.menu.combo.setCurrentText(LOSSY_LINE)
    win.undo_history._last_names.clear()
    rates = [tab.menu.rate_combo.itemText(index) for index in range(tab.menu.rate_combo.count())]
    tab.menu.rate_combo.setCurrentText(rates[0])
    win.undo_history._last_names.clear()
    tab.menu.keep_box.click()
    win.undo_history._last_names.clear()
    tab.menu.rate_combo.setCurrentText(rates[-1])
    wave = tab.wave(tab.ch)
    win.action_undo.trigger()
    assert (tab.menu.rate, tab.menu.line_rate, tab.menu.keep_box.isChecked()) == (rates[0], rates[0], True)
    win.action_undo.trigger()
    assert not tab.menu.keep_box.isChecked()
    win.action_redo.trigger()
    win.action_redo.trigger()
    assert (tab.menu.rate, tab.menu.line_rate) == (rates[-1], rates[0])
    np.testing.assert_array_equal(tab.wave(tab.ch), wave)


def test_kept_line_works_between_all_rates(win):
    menu = win.channel_menu
    menu.combo.setCurrentText(LINE_REFLECTION)
    menu.delay_row["slider"].setValue(64)
    for first, last in (("2.5 GT/s", "32 GT/s"), ("32 GT/s", "2.5 GT/s")):
        for loss in (6, 80):
            menu.rate_combo.setCurrentText(first)
            menu.loss_row["slider"].setValue(loss)
            menu.keep_box.setChecked(True)
            menu.rate_combo.setCurrentText(last)
            source = menu.channel_config(0.08).impulse_source
            assert len(source.values) <= 8192 and np.all(np.isfinite(win.ch_curve.getOriginalDataset()[1]))
            menu.keep_box.setChecked(False)


def test_line_reflection_keeps_the_time_zero_and_fits_the_limits():
    line = build_lossy_line(40.0).impulse_source
    source = build_line_reflection_channel(40.0, 0.5, 16 * SPB).impulse_source
    assert source.impulse_zero_index == line.impulse_zero_index
    assert len(source.values) == len(line.values) + 16 * SPB <= 8192
    # The echo of the shortest delay can be larger than the direct signal, which still is time zero.
    near = build_line_reflection_channel(40.0, 0.5, SPB).impulse_source
    assert np.argmax(near.values) > near.impulse_zero_index == line.impulse_zero_index


def test_edit_boxes_update_the_sliders(tab):
    tab.menu.combo.setCurrentText(REFLECTION)
    for row, text, shown in ((tab.menu.strength_row, "-0.35", "-0.350"), (tab.menu.delay_row, "5.3", "5.25")):
        row["edit"].setText(text)
        row["edit"].editingFinished.emit()
        assert row["edit"].text() == shown
    assert (tab.menu.strength, tab.menu.delay_ui) == (-0.35, 5.25)
    tab.menu.strength_row["edit"].setText("")
    tab.menu.strength_row["edit"].editingFinished.emit()
    assert tab.menu.strength_row["edit"].text() == "-0.350"


def test_reset_channel_restores_the_original_wave(tab):
    original = tab.wave(tab.ch)
    tab.menu.combo.setCurrentText(REFLECTION)
    tab.menu.strength_row["slider"].setValue(-400)
    tab.menu.delay_row["slider"].setValue(40)
    tab.reset()
    assert (tab.menu.model, tab.menu.strength, tab.menu.delay_ui) == (LOWPASS, 0.2, 3.0)
    np.testing.assert_array_equal(tab.wave(tab.ch), original)


def test_nrz_reset_all_resets_the_channel_menu(win):
    win.channel_menu.combo.setCurrentText(LOSSLESS)
    win.action_reset_all.trigger()
    assert win.channel_menu.model == LOWPASS
    assert win.slider_alpha["slider"].isEnabled()


def test_tabs_have_separate_channels(win):
    before = win.pam4_ch_curve.getOriginalDataset()[1].copy()
    win.channel_menu.combo.setCurrentText(LOSSLESS)
    assert win.pam4_channel_menu.model == LOWPASS
    np.testing.assert_array_equal(win.pam4_ch_curve.getOriginalDataset()[1], before)


@pytest.mark.parametrize("model, row, value", [(REFLECTION, "strength_row", 450), (LOSSY_LINE, "loss_row", 50),
                                               (LINE_REFLECTION, "delay_row", 30)])
def test_dragging_updates_nrz_in_real_time(win, model, row, value):
    win.channel_menu.combo.setCurrentText(model)
    slider = getattr(win.channel_menu, row)["slider"]
    before = win.ch_curve.getOriginalDataset()[1].copy()
    slider.setSliderDown(True)
    assert win.is_any_slider_down()
    slider.setValue(value)
    assert not np.allclose(win.ch_curve.getOriginalDataset()[1], before)
    slider.setSliderDown(False)
    assert win.eye_curve.getOriginalDataset()[0].size > 60 * (2 * SPB + 1)


@pytest.mark.parametrize("alpha", [0.001, 0.08, 0.3])
@pytest.mark.parametrize("delay", [SPB, 16 * SPB])
def test_reflection_channel_matches_direct_calculation(alpha, delay):
    wave = np.zeros(200 * SPB)
    wave[0] = 1.0
    response = alpha * (1 - alpha) ** np.arange(wave.size)
    response[delay:] += -0.3 * response[:-delay].copy()
    result = apply_channel(wave, build_reflection_channel(alpha, -0.3, delay)).values
    # The low-pass tail is cut below 1e-6, or at 8192 points for very small alpha.
    np.testing.assert_allclose(result, response, rtol=0, atol=1e-6)


@pytest.mark.parametrize("alpha", [0.001, 0.0015, 0.08, 0.3])
def test_reflection_channel_stays_short_with_a_negligible_lost_tail(alpha):
    values = build_reflection_channel(alpha, 0.0, 16 * SPB).impulse_source.values
    assert len(values) <= 8192 + 16 * SPB
    assert sum(values) == pytest.approx(1.0, abs=3e-4)


@pytest.fixture
def impulse_file(tmp_path):
    path = tmp_path / "my_channel.csv"
    path.write_text("weight\n" + "0.0\n" * 70 + "0.5\n0.3\n0.1\n")
    return path


def _pick(monkeypatch, path):
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))


def test_custom_without_a_file_uses_lowpass(tab):
    lowpass = tab.wave(tab.ch)
    assert tab.menu.custom_row.isHidden()
    tab.menu.combo.setCurrentText(CUSTOM)
    assert not tab.menu.custom_row.isHidden()
    np.testing.assert_array_equal(tab.wave(tab.ch), lowpass)
    assert tab.alpha["slider"].isEnabled()
    assert "Using Low-pass" in tab.menu.file_label.text()


def test_loading_a_csv_applies_it(tab, impulse_file, monkeypatch):
    tab.menu.combo.setCurrentText(CUSTOM)
    _pick(monkeypatch, impulse_file)
    tab.menu.load_button.click()
    tx = tab.wave(tab.tx)
    expected = 0.5 * tx[2:] + 0.3 * tx[1:-1] + 0.1 * tx[:-2]
    np.testing.assert_allclose(tab.wave(tab.ch)[2:], expected, atol=1e-12)
    assert not tab.alpha["slider"].isEnabled()
    assert tab.summary == "Custom CSV"
    assert "my_channel.csv" in tab.menu.file_label.text() and "0.900" in tab.menu.file_label.text()


def test_failed_or_cancelled_load_keeps_the_current_channel(tab, impulse_file, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[-1]))
    tab.menu.combo.setCurrentText(CUSTOM)
    tab.menu.load_csv(str(impulse_file))
    wave, label = tab.wave(tab.ch), tab.menu.file_label.text()
    bad = impulse_file.with_name("bad.csv")
    bad.write_text("1\noops\n")
    for path in (bad, impulse_file.with_name("missing.csv"), ""):
        _pick(monkeypatch, path)
        tab.menu.load_button.click()
    assert len(warnings) == 2
    assert "bad.csv" in warnings[0] and "Line 2" in warnings[0]
    np.testing.assert_array_equal(tab.wave(tab.ch), wave)
    assert tab.menu.file_label.text() == label


def test_reset_keeps_the_loaded_file_for_later(tab, impulse_file):
    tab.menu.combo.setCurrentText(CUSTOM)
    tab.menu.load_csv(str(impulse_file))
    wave = tab.wave(tab.ch)
    tab.reset()
    assert tab.menu.model == LOWPASS and tab.alpha["slider"].isEnabled()
    tab.menu.combo.setCurrentText(CUSTOM)
    np.testing.assert_array_equal(tab.wave(tab.ch), wave)


# ---------- S-parameters ----------

@pytest.fixture
def s2p_file(tmp_path):
    """8 dB at 8 GHz, up to 30 GHz. Loss grows with the square root of frequency."""
    path = tmp_path / "my_line.s2p"
    ghz = np.arange(1, 3001) * 0.01
    loss = 8 * np.sqrt(ghz / 8)
    phase = np.degrees(-loss / 8.686) - 360 * ghz * 1.5
    rows = (f"{f:.2f} 0 0 {-a:.6f} {p % 360:.6f} 0 0 0 0" for f, a, p in zip(ghz, loss, phase))
    path.write_text("# GHz S DB R 50\n" + "\n".join(rows))
    return path


def test_s2p_without_a_file_uses_lowpass(tab):
    lowpass = tab.wave(tab.ch)
    tab.menu.combo.setCurrentText(TOUCHSTONE)
    assert not tab.menu.s21_row.isHidden() and tab.menu.custom_row.isHidden()
    np.testing.assert_array_equal(tab.wave(tab.ch), lowpass)
    assert tab.alpha["slider"].isEnabled()
    tab.menu.rate_combo.setCurrentIndex(0)
    np.testing.assert_array_equal(tab.wave(tab.ch), lowpass)


def test_loading_an_s2p_applies_it(tab, s2p_file, monkeypatch):
    tab.menu.combo.setCurrentText(TOUCHSTONE)
    _pick(monkeypatch, s2p_file)
    tab.menu.s21_button.click()
    assert not tab.alpha["slider"].isEnabled()
    assert tab.summary == f"S2P, {tab.menu.rate}"
    nyquist = tab.menu._rates[tab.menu.rate] / 2e9
    loss = 8 * np.sqrt(nyquist / 8)
    assert f"my_line.s2p ({loss:.1f} dB at {nyquist:g} GHz" in tab.menu.s21_label.text()
    tab.menu.chart_button.click()
    shown = float(tab.menu._chart.summary.text().split("Nyquist: ")[1].split()[0])
    assert shown == pytest.approx(loss, abs=0.05)
    expected = apply_channel(tab.wave(tab.tx), tab.menu.active_config(0.08)).values
    # The plot shows only the first symbols, so later input cannot change its start.
    np.testing.assert_allclose(tab.wave(tab.ch)[:40 * SPB], expected[:40 * SPB], atol=0.01)


def test_higher_data_rate_means_more_loss(win, s2p_file):
    menu = win.channel_menu
    menu.combo.setCurrentText(TOUCHSTONE)
    menu.load_sparameters(str(s2p_file))
    heights = []
    for rate in ("5 GT/s", "16 GT/s", "32 GT/s"):
        menu.rate_combo.setCurrentText(rate)
        assert win.signal_chain.summary("channel") == f"S2P, {rate}"
        win.on_auto_phase()
        heights.append(win.eye_metrics["eye_height"])
    assert heights[0] > heights[1] > heights[2]
    assert "limited data" in menu.s21_label.text() and "looks smaller" in menu.s21_label.toolTip()
    menu.rate_combo.setCurrentText("16 GT/s")
    assert "limited data" not in menu.s21_label.text()


def test_unsuitable_data_rate_is_explained_and_undone(win, s2p_file, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[-1]))
    menu = win.pam4_channel_menu
    menu.combo.setCurrentText(TOUCHSTONE)
    menu.load_sparameters(str(s2p_file))
    wave = win.pam4_ch_curve.getOriginalDataset()[1].copy()
    menu.rate_combo.setCurrentText("128 GT/s")
    assert menu.rate == "64 GT/s" and len(warnings) == 1
    assert "my_line.s2p cannot be used at 128 GT/s" in warnings[0] and "48 GHz" in warnings[0]
    np.testing.assert_array_equal(win.pam4_ch_curve.getOriginalDataset()[1], wave)
    assert win.pam4_status_items[(0, 2)][1].text() == "S2P, 64 GT/s"


@pytest.fixture
def s4p_file(tmp_path):
    """Two lines without crosstalk, 1→3 and 2→4, with 8 dB at 8 GHz."""
    path = tmp_path / "my_pair.s4p"
    ghz = np.arange(1, 601) * 0.05
    loss = 8 * np.sqrt(ghz / 8)
    line = 10 ** (-loss / 20) * np.exp(-1j * (loss / 8.686 + 2 * np.pi * ghz * 1.5))
    rows = []
    for f, value in zip(ghz, line):
        t, zero = f"{value.real:.8f} {value.imag:.8f}", "0 0"
        rows += [f"{f:.2f} {zero} {zero} {t} {zero}", f"{zero} {zero} {zero} {t}",
                 f"{t} {zero} {zero} {zero}", f"{zero} {t} {zero} {zero}"]
    path.write_text("# GHz S RI R 50\n" + "\n".join(rows))
    return path


def test_loading_an_s4p_shows_the_port_pairs(tab, s2p_file, s4p_file, monkeypatch):
    menu = tab.menu
    menu.combo.setCurrentText(TOUCHSTONE)
    assert menu.pairs_row.isHidden()
    _pick(monkeypatch, s4p_file)
    menu.s21_button.click()
    assert not menu.pairs_row.isHidden() and menu.pairs_combo.currentText() == "1→3, 2→4"
    assert tab.summary == f"S4P, {menu.rate}"
    nyquist = menu._rates[menu.rate] / 2e9
    assert f"my_pair.s4p ({8 * np.sqrt(nyquist / 8):.1f} dB at {nyquist:g} GHz" in menu.s21_label.text()
    assert "SDD21, 1→3, 2→4" in menu.s21_label.toolTip()
    # The same line as a two-port file gives the same waveform.
    wave = tab.wave(tab.ch)
    menu.load_sparameters(str(s2p_file))
    assert menu.pairs_row.isHidden() and tab.summary == f"S2P, {menu.rate}"
    np.testing.assert_allclose(tab.wave(tab.ch), wave, atol=0.002)


def test_changing_the_port_pairs(tab, s4p_file, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[-1]))
    menu = tab.menu
    menu.combo.setCurrentText(TOUCHSTONE)
    menu.load_sparameters(str(s4p_file))
    wave = tab.wave(tab.ch)
    # Swapped output ports invert the signal.
    menu.pairs_combo.setCurrentText("1→4, 2→3")
    np.testing.assert_allclose(tab.wave(tab.ch), -wave, atol=1e-9)
    menu.rate_combo.setCurrentIndex(0)
    assert menu.pairs_combo.currentText() == "1→4, 2→3"
    assert not warnings
    # No signal passes from port 1 to port 2 in this file.
    wave = tab.wave(tab.ch)
    menu.pairs_combo.setCurrentText("1→2, 3→4")
    assert len(warnings) == 1 and "with the port pairs 1→2, 3→4" in warnings[0] and "No signal" in warnings[0]
    assert menu.pairs_combo.currentText() == "1→4, 2→3"
    np.testing.assert_array_equal(tab.wave(tab.ch), wave)


def test_unsuitable_data_rate_keeps_the_port_pairs(win, s4p_file, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[-1]))
    menu = win.pam4_channel_menu
    menu.combo.setCurrentText(TOUCHSTONE)
    menu.load_sparameters(str(s4p_file))
    menu.pairs_combo.setCurrentText("1→4, 2→3")
    menu.rate_combo.setCurrentText("128 GT/s")
    assert len(warnings) == 1 and "48 GHz" in warnings[0]
    assert (menu.rate, menu.pairs_combo.currentText()) == ("64 GT/s", "1→4, 2→3")


def test_failed_s2p_keeps_the_current_one(tab, s2p_file, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[-1]))
    tab.menu.combo.setCurrentText(TOUCHSTONE)
    tab.menu.load_sparameters(str(s2p_file))
    wave, label = tab.wave(tab.ch), tab.menu.s21_label.text()
    bad = s2p_file.with_name("bad.s2p")
    bad.write_text("# GHz S DB R 50\n1 2 3\n")
    short = s2p_file.with_name("short.s2p")
    short.write_text("\n".join(s2p_file.read_text().splitlines()[:500]))
    for path in (bad, short, s2p_file.with_name("missing.s2p"), ""):
        _pick(monkeypatch, path)
        tab.menu.s21_button.click()
    assert len(warnings) == 3
    assert "Line 2" in warnings[0] and "ends at" in warnings[1]
    np.testing.assert_array_equal(tab.wave(tab.ch), wave)
    assert tab.menu.s21_label.text() == label


def test_reset_keeps_the_s2p_for_later(tab, s2p_file):
    tab.menu.combo.setCurrentText(TOUCHSTONE)
    tab.menu.load_sparameters(str(s2p_file))
    wave = tab.wave(tab.ch)
    tab.reset()
    assert tab.menu.model == LOWPASS and tab.alpha["slider"].isEnabled()
    tab.menu.combo.setCurrentText(TOUCHSTONE)
    np.testing.assert_array_equal(tab.wave(tab.ch), wave)


# ---------- Reflection that is later than the simulation is long ----------

@pytest.mark.parametrize("delay, last, limit", [
    (3, "128 GT/s", ""), (8, "128 GT/s", "cut"), (16, "64 GT/s", "cut"), (16, "128 GT/s", "left out"),
])
def test_a_missing_part_of_the_reflection_is_shown(win, delay, last, limit):
    nrz, menu = win.channel_menu, win.pam4_channel_menu
    nrz.combo.setCurrentText(LINE_REFLECTION)
    nrz.rate_combo.setCurrentText("2.5 GT/s")
    nrz.delay_row["slider"].setValue(4 * delay)
    assert "(" not in nrz.describe(0.08)
    menu.use_line(nrz, last)
    win.pam4_full_refresh()
    ratio = {"64 GT/s": 12.8, "128 GT/s": 25.6}[last]
    ending = f"{delay * ratio:.2f} UI" + (f" ({limit})" if limit else "")
    assert menu.keep_label.text().endswith(ending) and win.pam4_status_items[0, 2][1].text().endswith(ending)
    assert bool(limit) == ("The simulation has only 256 UI" in menu.keep_label.toolTip())
    assert bool(limit) == ("because the simulation has only 256 UI" in menu.full_description(0.08))
    # The words fit the channel that is simulated.
    with_echo = np.array(menu.channel_config(0.08).impulse_source.values)
    line = np.array(build_lossy_line(15.0, SPB, ratio).impulse_source.values)
    echo = with_echo.sum() - line[:8192].sum()
    assert (abs(echo) < 1e-9) == (limit == "left out") and (echo > 0.95 * 0.2 * line.sum()) == (limit == "")
    menu.strength_row["slider"].setValue(0)
    assert "(" not in menu.keep_label.text() and menu.keep_label.toolTip() == ""


# ---------- Several settings at once ----------

def test_settings_that_change_together_update_the_menu_once(win, monkeypatch):
    menu = win.channel_menu
    menu.combo.setCurrentText(LINE_REFLECTION)
    menu.loss_row["slider"].setValue(40)
    changed, synced, sync = [], [], menu._sync
    menu.changed.connect(lambda: changed.append(1))
    monkeypatch.setattr(menu, "_sync", lambda: (synced.append(1), sync()))
    state, settings = menu.state(), channel_settings(menu)
    for change in (
        menu.reset, lambda: menu.restore_state(state), menu.reset, lambda: menu.restore(settings),
        lambda: menu.use_line(win.pam4_channel_menu, "32 GT/s"),
    ):
        synced.clear()
        change()
        assert len(synced) == 1 and not changed
    menu.combo.setCurrentText(LOSSLESS)  # The signals work again.
    assert changed
