"""Saving the window's settings to a file and loading them again."""

import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication, QFileDialog, QMessageBox

from main import PCIeTxEqSimulator
from pcie_eq.gui.channel_menu import LINE_REFLECTION, LOSSLESS, LOSSY_LINE, NRZ_RATES, REFLECTION, TOUCHSTONE
from pcie_eq.nrz_patterns import NRZ_PATTERNS, RANDOM_PATTERN
from pcie_eq.gui.settings_file import collect_settings
from pcie_eq.impulse_csv import MAX_SAMPLES
from pcie_eq.tx_eq import NRZ_LOWEST_CM1


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


@pytest.fixture
def make_window(qapp):
    windows = []

    def make():
        window = PCIeTxEqSimulator()
        window.show()
        windows.append(window)
        return window

    yield make
    for window in windows:
        window.close()


@pytest.fixture
def win(make_window):
    return make_window()


def _shown(win):
    """Everything the user can see: control values, status texts and plotted data."""
    rows = [win.slider_cm1, win.slider_cp1, win.slider_alpha, win.slider_noise, win.slider_jitter, win.slider_dj, win.slider_dcd, win.slider_phase, win.slider_ctle,
            win.slider_dfe1, win.slider_dfe2, win.slider_dfe3,
            win.pam4_slider_cm2, win.pam4_slider_cm1, win.pam4_slider_cp1, win.pam4_slider_alpha,
            win.pam4_slider_noise, win.pam4_slider_jitter, win.pam4_slider_dj, win.pam4_slider_dcd, win.pam4_slider_ctle, *win.pam4_slider_dfe,
            win.ctle_menu.adc_row, win.pam4_ctle_menu.adc_row]
    combos = [win.preset_combo, win.pattern_combo, win.rx_view_combo, win.gen6_preset_combo, win.pam4_eye_mode_combo,
              win.pam4_rx_view_combo, win.ctle_menu.combo, win.pam4_ctle_menu.combo]
    controls = [win.tabs.currentIndex(), win.btn_new_wave.isEnabled()]
    for menu in (win.channel_menu, win.pam4_channel_menu):
        rows += [menu.strength_row, menu.delay_row, menu.loss_row]
        combos += [menu.combo, menu.rate_combo]
        controls += [menu.file_label.text(), menu.reflection_rows.isHidden(), menu.line_row.isHidden(), menu.line_rate,
                     menu.keep_box.isChecked(), menu.keep_label.text(), menu.custom_row.isHidden(),
                     menu.s21_label.text(), menu.s21_row.isHidden(), menu.pairs_row.isHidden(),
                     menu.pairs_row.isHidden() or menu.pairs_combo.currentText()]
    controls += [(row["slider"].value(), row["edit"].text(), row["edit"].isEnabled()) for row in rows]
    controls += [combo.currentText() for combo in combos]
    controls += [(label.text(), value.text()) for items in (win.status_items, win.pam4_status_items) for label, value in items.values()]
    curves = [win.tx_curve, win.ch_curve, win.rx_curve, win.eye_curve,
              win.pam4_tx_curve, win.pam4_ch_curve, win.pam4_rx_curve, win.pam4_eye_curve]
    return controls, [np.array(axis, dtype=float) for curve in curves for axis in curve.getOriginalDataset()]


def _assert_same(first, second):
    assert first[0] == second[0]
    for a, b in zip(first[1], second[1]):
        # dB values are recalculated from the taps, which can change the last digit.
        np.testing.assert_allclose(a, b, rtol=0, atol=1e-12)


def _write_s2p(path):
    """A lossy delay line, with step 50 MHz up to 40 GHz."""
    ghz = np.arange(1, 801) * 0.05
    rows = (f"{f:.2f} 0 0 {-3 * np.sqrt(f):.6f} {(-360 * f * 1.2 - 20 * np.sqrt(f)) % 360:.6f} 0 0 0 0" for f in ghz)
    path.write_text("# GHz S DB R 50\n" + "\n".join(rows), encoding="utf-8")
    return str(path)


def _write_s4p(path):
    """Two of these lines, 1→2 and 3→4, the second one with a little less loss. Some signal goes from 1 to 4."""
    rows = []
    for f in np.arange(1, 801) * 0.05:
        p, n = (f"{-k * np.sqrt(f):.6f} {(-360 * f * 1.2 - 20 * np.sqrt(f)) % 360:.6f}" for k in (3, 2.8))
        rows += [f"{f:.2f} -90 0 {p} -90 0 -30 0", f"{p} -90 0 -90 0 -90 0", f"-90 0 -90 0 -90 0 {n}", f"-30 0 -90 0 {n} -90 0"]
    path.write_text("# GHz S DB R 50\n" + "\n".join(rows), encoding="utf-8")
    return str(path)


def _change_everything(win, tmp_path):
    csv = tmp_path / "通道 A.csv"
    csv.write_text("0.1\n0.6\n0.2\n-0.05\n", encoding="utf-8")
    win.on_generate_new_waveform()
    s2p = _write_s2p(tmp_path / "通道 B.s2p")
    win.channel_menu.load_sparameters(s2p)
    win.channel_menu.rate_combo.setCurrentText("8 GT/s")
    win.slider_cm1["edit"].setText("-0.0512")
    win.on_edit_change("cm1")
    win.slider_alpha["slider"].setValue(61)
    win.channel_menu.load_csv(str(csv))
    win.channel_menu.combo.setCurrentText(REFLECTION)
    win.channel_menu.strength_row["slider"].setValue(-150)
    win.channel_menu.delay_row["slider"].setValue(21)
    win.channel_menu.loss_row["slider"].setValue(43)
    win.channel_menu.keep_box.setChecked(True)
    win.slider_noise["slider"].setValue(29)
    win.slider_jitter["slider"].setValue(17)
    win.slider_dj["slider"].setValue(41)
    win.slider_dcd["slider"].setValue(23)
    win.crosstalk_menu.combo.setCurrentIndex(1)
    win.crosstalk_menu.strength_row["slider"].setValue(33)
    win.slider_phase["slider"].setValue(47)
    win.slider_ctle["slider"].setValue(350)
    win.ctle_menu.combo.setCurrentIndex(1)
    win.ctle_menu.adc_row["slider"].setValue(-10)
    win.slider_dfe1["edit"].setText("0.1234")
    win.on_rx_edit_change("dfe1")
    win.slider_dfe2["slider"].setValue(-37)
    win.slider_dfe3["slider"].setValue(11)
    win.rx_view_combo.setCurrentText("CTLE")

    win.on_pam4_generate_new_waveform()
    win.gen6_preset_combo.setCurrentText("Q6")
    win.pam4_slider_alpha["slider"].setValue(133)
    win.pam4_slider_noise["slider"].setValue(31)
    win.pam4_slider_jitter["slider"].setValue(19)
    win.pam4_slider_dj["slider"].setValue(37)
    win.pam4_slider_dcd["slider"].setValue(13)
    win.pam4_crosstalk_menu.combo.setCurrentIndex(2)
    win.pam4_crosstalk_menu.strength_row["slider"].setValue(7)
    win.pam4_slider_ctle["slider"].setValue(270)
    win.pam4_ctle_menu.combo.setCurrentIndex(1)
    win.pam4_ctle_menu.adc_row["slider"].setValue(-13)
    win.on_pam4_auto_dfe()
    win.pam4_slider_dfe[1]["edit"].setText("-0.0456")
    win.on_pam4_rx_edit_change(2)
    win.pam4_rx_view_combo.setCurrentText("CTLE")
    win.pam4_channel_menu.load_csv(str(csv))
    win.pam4_channel_menu.load_sparameters(_write_s4p(tmp_path / "通道 C.s4p"))
    win.pam4_channel_menu.combo.setCurrentText(TOUCHSTONE)
    win.pam4_eye_mode_combo.setCurrentText("Common t_center Eye")
    win.tabs.setCurrentIndex(1)


def test_round_trip_restores_everything(make_window, tmp_path):
    source, target = make_window(), make_window()
    path = str(tmp_path / "設定.json")
    _change_everything(source, tmp_path)
    source.save_settings(path)
    target.load_settings(path)
    _assert_same(_shown(source), _shown(target))
    assert collect_settings(source) == collect_settings(target)
    # Hidden values too: the CSV kept behind the reflection model, and the random bits.
    assert target.channel_menu._custom_channel == source.channel_menu._custom_channel
    assert target.channel_menu._s21_channel == source.channel_menu._s21_channel is not None
    np.testing.assert_array_equal(source.random_bits, target.random_bits)
    np.testing.assert_array_equal(source.pam4_symbols, target.pam4_symbols)
    assert target.random_bits.dtype == source.random_bits.dtype


def test_loading_defaults_undoes_every_change(make_window, tmp_path):
    fresh, win = make_window(), make_window()
    path = str(tmp_path / "default.json")
    fresh.save_settings(path)
    _change_everything(win, tmp_path)
    win.load_settings(path)
    _assert_same(_shown(fresh), _shown(win))
    assert win.channel_menu._custom_channel is None and win.channel_menu._s21_channel is None


def test_a_lossy_line_can_be_saved_and_loaded(make_window, tmp_path):
    source, target = make_window(), make_window()
    for menu, model, steps in (
        (source.channel_menu, LOSSY_LINE, 21), (source.pam4_channel_menu, LINE_REFLECTION, 57),
    ):
        menu.combo.setCurrentText(model)
        menu.loss_row["slider"].setValue(steps)
        menu.delay_row["slider"].setValue(steps)
        menu.keep_box.setChecked(True)
        menu.rate_combo.setCurrentIndex(0 if menu.rate_combo.currentIndex() else 1)
    source.save_settings(str(tmp_path / "line.json"))
    target.load_settings(str(tmp_path / "line.json"))
    _assert_same(_shown(source), _shown(target))
    assert (target.channel_menu.loss_db, target.pam4_channel_menu.loss_db) == (10.5, 28.5)
    assert (target.channel_menu.model, target.pam4_channel_menu.model) == (LOSSY_LINE, LINE_REFLECTION)


@pytest.mark.parametrize("combo, control", [
    ("preset_combo", "NRZ"), ("gen6_preset_combo", "PAM4"), ("pattern_combo", "pattern"), ("rx_view_combo", "view"),
    ("pam4_rx_view_combo", "PAM4 view"),
])
def test_every_menu_entry_can_be_saved_and_loaded(make_window, tmp_path, combo, control):
    source, target = make_window(), make_window()
    path = str(tmp_path / "entry.json")
    menu = getattr(source, combo)
    for index in range(menu.count()):
        menu.setCurrentIndex(index)
        source.save_settings(path)
        target.load_settings(path)
        _assert_same(_shown(source), _shown(target))
    if "preset" in combo:
        # Custom keeps the taps of the last preset.
        menu.setCurrentText("Custom")
        source.save_settings(path)
        target.load_settings(path)
        _assert_same(_shown(source), _shown(target))


def test_extreme_values_can_be_saved_and_loaded(win, tmp_path):
    path = str(tmp_path / "extreme.json")
    for value in ("minimum", "maximum"):
        for row in (win.slider_cm1, win.slider_cp1, win.slider_alpha, win.slider_noise, win.slider_jitter, win.slider_dj, win.slider_dcd, win.slider_phase, win.slider_ctle, win.slider_dfe1,
                    win.pam4_slider_cm2, win.pam4_slider_cm1, win.pam4_slider_cp1, win.pam4_slider_alpha,
                    win.pam4_slider_noise, win.pam4_slider_jitter, win.pam4_slider_dj, win.pam4_slider_dcd, win.pam4_slider_ctle, *win.pam4_slider_dfe,
                    win.channel_menu.strength_row, win.channel_menu.delay_row, win.channel_menu.loss_row):
            row["slider"].setValue(getattr(row["slider"], value)())
        saved = collect_settings(win)
        win.save_settings(path)
        win.load_settings(path)
        assert collect_settings(win) == saved


def test_version_4_file_keeps_the_pam4_receiver(win, tmp_path):
    _change_everything(win, tmp_path)
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v4.json"))
    assert (win.pam4_ctle_boost_current, win.pam4_dfe_taps_current) == (0.15, [-0.02, -0.013, -0.001])
    assert [menu.rate for menu in (win.channel_menu, win.pam4_channel_menu)] == ["16 GT/s", "64 GT/s"]
    assert win.channel_menu._s21 is None and win.pam4_channel_menu._s21 is None


def test_version_5_file_keeps_its_s_parameters(win, tmp_path):
    """The values were shown by the release that wrote the file."""
    _change_everything(win, tmp_path)
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v5.json"))
    assert win.channel_menu.s21_label.text() == "short.s2p (4.0 dB at 4 GHz)"
    for menu, rate in ((win.channel_menu, "8 GT/s"), (win.pam4_channel_menu, "64 GT/s")):
        assert (menu.model, menu.rate, menu.pairs_row.isHidden()) == (TOUCHSTONE, rate, True)
    assert win.eye_metrics["eye_height"] == pytest.approx(0.853316933120186, abs=1e-9)
    assert win.pam4_eye_metrics["minimum_eye"] == pytest.approx(0.14419953026398993, abs=1e-9)


def test_version_6_file_uses_the_simplified_ctle(win, tmp_path):
    """The values were shown by the release that wrote the file."""
    _change_everything(win, tmp_path)
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v6.json"))
    assert win.channel_menu.s21_label.text() == "pair.s4p (8.1 dB at 8 GHz)"
    assert win.ctle_menu.state() == win.pam4_ctle_menu.state() == ("simplified", -6)
    assert (win.ctle_boost_current, win.pam4_ctle_boost_current) == (0.42, 0.26)
    assert win.eye_metrics["eye_height"] == pytest.approx(0.9183081973729931, abs=1e-9)
    assert win.pam4_eye_metrics["minimum_eye"] == pytest.approx(0.5992790444015408, abs=1e-9)


def test_version_7_file_has_no_crosstalk(win, tmp_path):
    """The values were shown by the release that wrote the file."""
    _change_everything(win, tmp_path)
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v7.json"))
    assert win.crosstalk_menu.state() == win.pam4_crosstalk_menu.state() == ("none", 0.02)
    assert (win.ctle_menu.state(), win.sampling_phase_current) == (("pcie_reference", -6), 22)
    assert win.eye_metrics["eye_height"] == pytest.approx(0.5624503124539972, abs=1e-9)
    assert win.pam4_eye_metrics["minimum_eye"] == pytest.approx(0.31792616095667164, abs=1e-9)


def test_version_8_file_has_three_pam4_taps(win, tmp_path):
    """The values were shown by the release that wrote the file."""
    _change_everything(win, tmp_path)
    win.pam4_tap_count_combo.setCurrentIndex(1)
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v8.json"))
    assert win.pam4_dfe_taps_current == [-0.09, 0.04, -0.001] and win.pam4_tap_count_combo.currentIndex() == 0
    assert win.pam4_crosstalk_menu.state() == ("far_end", 0.02) and win.pam4_t_center_phase == 29
    assert win.pam4_eye_metrics["minimum_eye"] == pytest.approx(0.3767187207974314, abs=1e-9)


def test_version_9_file_has_no_line_loss(win, tmp_path):
    """The values were shown by the release that wrote the file."""
    _change_everything(win, tmp_path)
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v9.json"))
    assert (win.channel_menu.model, win.channel_menu.strength, win.channel_menu.loss_db) == (REFLECTION, -0.12, 15.0)
    assert len(win.pam4_dfe_taps_current) == 16
    assert win.eye_metrics["eye_height"] == pytest.approx(0.6809549168290007, abs=1e-9)
    assert win.pam4_eye_metrics["minimum_eye"] == pytest.approx(0.4946507387702559, abs=1e-9)


def test_version_10_file_has_the_same_settings(win, tmp_path):
    """The values were shown by the release that wrote the file."""
    _change_everything(win, tmp_path)
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v10.json"))
    assert (win.channel_menu.model, win.channel_menu.loss_db) == (LOSSY_LINE, 12.5)
    assert (win.pam4_channel_menu.model, win.pam4_channel_menu.loss_db) == (REFLECTION, 20.5)
    assert win.eye_metrics["eye_height"] == pytest.approx(0.049252282170183084, abs=1e-9)
    assert win.pam4_eye_metrics["minimum_eye"] == pytest.approx(0.48819241378655, abs=1e-9)


def test_version_11_file_does_not_keep_the_line(win, tmp_path):
    """The values were shown by the release that wrote the file."""
    _change_everything(win, tmp_path)
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v11.json"))
    menu = win.channel_menu
    assert (menu.model, menu.loss_db, menu.rate, menu.keep_box.isChecked()) == (LINE_REFLECTION, 8.5, "32 GT/s", False)
    assert win.eye_metrics["eye_height"] == pytest.approx(0.5386409528280502, abs=1e-9)
    assert win.pam4_eye_metrics["minimum_eye"] == pytest.approx(0.3724007010279257, abs=1e-9)


def test_version_12_file_keeps_the_line(win, tmp_path):
    """The values were shown by the release that wrote the file."""
    _change_everything(win, tmp_path)
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v12.json"))
    menu = win.channel_menu
    assert (menu.model, menu.loss_db, menu.rate, menu.line_rate) == (LINE_REFLECTION, 8.5, "32 GT/s", "16 GT/s")
    assert win.eye_metrics["eye_height"] == pytest.approx(0.16700939146812124, abs=1e-9)
    assert win.pam4_eye_metrics["minimum_eye"] == pytest.approx(0.3724007010279257, abs=1e-9)


def test_version_13_file_gets_the_usual_swing_and_limits(win, tmp_path):
    """The values were shown by the release that wrote the file."""
    _change_everything(win, tmp_path)
    win.units.swing_mv = 1000.0
    win.units.limits["8 GT/s"] = (20.0, 0.5)
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v13.json"))
    menu = win.channel_menu
    assert (menu.model, menu.loss_db, menu.rate, menu.line_rate) == (LOSSY_LINE, 8.5, "32 GT/s", "16 GT/s")
    assert win.eye_metrics["eye_height"] == pytest.approx(0.3012584401598878, abs=1e-9)
    assert win.pam4_eye_metrics["minimum_eye"] == pytest.approx(0.3724007010279257, abs=1e-9)
    assert win.units.swing_mv == 800.0
    assert win.units.limits == {
        "2.5 GT/s": (0.0, 0.0), "5 GT/s": (0.0, 0.0), "8 GT/s": (0.0, 0.0), "16 GT/s": (15.0, 0.3),
        "32 GT/s": (15.0, 0.3), "64 GT/s": (6.0, 0.1), "128 GT/s": (0.0, 0.0),
    }


def test_version_14_file_has_no_reflections(win, tmp_path):
    """The values were shown by the release that wrote the file."""
    _change_everything(win, tmp_path)
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v14.json"))
    assert win.channel_menu.s21_label.text() == "short.s2p (3.5 dB at 8 GHz)"
    for menu in (win.channel_menu, win.pam4_channel_menu):
        assert menu.model == TOUCHSTONE and menu._s21.reflection is None
    assert win.units.swing_mv == 1000.0
    assert win.eye_metrics["eye_height"] == pytest.approx(1.1296686420267559, abs=1e-9)
    assert win.pam4_eye_metrics["minimum_eye"] == pytest.approx(0.1878887182898542, abs=1e-9)


def test_a_line_of_the_other_tab_can_be_saved(make_window, tmp_path):
    """Compare Data Rates can use the NRZ line in the PAM4 tab, and the other way round."""
    source, target = make_window(), make_window()
    path = str(tmp_path / "line.json")
    nrz, pam4 = source.channel_menu, source.pam4_channel_menu
    nrz.combo.setCurrentText(LINE_REFLECTION)
    nrz.loss_row["slider"].setValue(20)
    pam4.use_line(nrz, "128 GT/s")
    assert (pam4.model, pam4.line_rate) == (LINE_REFLECTION, "16 GT/s") and not nrz.keep_box.isChecked()
    # At four times the symbol rate, the loss is sqrt(4) / 2 + 4 / 2 = 3 times as large.
    assert pam4.keep_label.text() == "Set at 16 GT/s. At 128 GT/s: 30.0 dB, 12.00 UI"
    nrz.use_line(pam4, "16 GT/s")
    assert nrz.line_rate == "16 GT/s" and nrz.keep_box.isChecked()
    # The same symbol rate needs no Keep Line.
    pam4.reset()
    pam4.combo.setCurrentText(LOSSY_LINE)
    pam4.rate_combo.setCurrentText("64 GT/s")
    nrz.use_line(pam4, "32 GT/s")
    assert not nrz.keep_box.isChecked() and nrz.channel_config(0.1) == pam4.channel_config(0.1)
    pam4.use_line(nrz, "128 GT/s")
    assert pam4.line_rate == "32 GT/s"
    source.full_refresh()
    source.pam4_full_refresh()
    source.save_settings(path)
    target.load_settings(path)
    _assert_same(_shown(source), _shown(target))


def test_port_pairs_can_change_after_loading(make_window, tmp_path):
    source, target = make_window(), make_window()
    path = str(tmp_path / "pairs.json")
    source.channel_menu.combo.setCurrentText(TOUCHSTONE)
    source.channel_menu.load_sparameters(_write_s4p(tmp_path / "pair.s4p"))
    source.channel_menu.pairs_combo.setCurrentText("1→4, 2→3")
    source.save_settings(path)
    target.load_settings(path)
    _assert_same(_shown(source), _shown(target))
    for window in (source, target):
        window.channel_menu.pairs_combo.setCurrentText("1→2, 3→4")
    _assert_same(_shown(source), _shown(target))


def test_data_rate_of_loaded_s_parameters_can_change_after_loading(make_window, tmp_path):
    source, target = make_window(), make_window()
    path = str(tmp_path / "rate.json")
    source.channel_menu.combo.setCurrentText(TOUCHSTONE)
    source.channel_menu.load_sparameters(_write_s2p(tmp_path / "line.s2p"))
    source.save_settings(path)
    target.load_settings(path)
    for rate in NRZ_RATES:
        for window in (source, target):
            window.channel_menu.rate_combo.setCurrentText(rate)
        _assert_same(_shown(source), _shown(target))


@pytest.mark.parametrize("version, nrz, pam4", [
    (1, (0.0, 0.0), (0.0, 0.0)), (2, (0.03, 0.02), (0.0, 0.0)), (3, (0.03, 0.02), (0.04, 0.015)),
])
def test_older_files_load_with_missing_settings_off(win, tmp_path, version, nrz, pam4):
    """Each file was written by the release that used this version."""
    _change_everything(win, tmp_path)
    win.load_settings(str(Path(__file__).parent / "data" / f"settings_v{version}.json"))
    assert (win.noise_rms_current, win.jitter_rms_current) == nrz
    assert (win.pam4_noise_rms_current, win.pam4_jitter_rms_current) == pam4
    assert (win.pam4_ctle_boost_current, win.pam4_dfe_taps_current) == (0.0, [0.0, 0.0, 0.0])
    assert win.pam4_rx_view_combo.currentText() == "Channel (Before RX EQ)"
    assert (win.current_preset, win.ctle_boost_current, win.gen6_preset_current) == ("Preset 7", 0.25, "Q6")


@pytest.mark.parametrize("taps, tx", [
    ((-0.3, -0.18), (6.0, 20 * np.log10(0.64))), ((-0.267, -0.2229), (6.0, 20 * np.log10(0.5542))),
])
def test_an_old_c_minus_1_below_the_limit_gives_the_same_waveform(win, tmp_path, taps, tx):
    """The slider once reached -0.3, but the preshoot never went above 6 dB."""
    path, data = tmp_path / "old.json", collect_settings(win)
    data["nrz"].update(preset="Custom", mode="tap", c_minus1=taps[0], c_plus1=taps[1])
    path.write_text(json.dumps(data), encoding="utf-8")
    win.load_settings(str(path))
    assert (win.cm1_current, win.cp1_current) == (NRZ_LOWEST_CM1, taps[1])
    assert (win.pre_db_current, win.de_db_current) == pytest.approx(tx, abs=1e-12)
    assert win.slider_cm1["edit"].text() == "-0.2494"


def test_random_bits_survive_behind_another_pattern(make_window, tmp_path):
    source, target = make_window(), make_window()
    path = str(tmp_path / "prbs.json")
    source.on_generate_new_waveform()
    source.pattern_combo.setCurrentText("PRBS7")
    source.save_settings(path)
    target.load_settings(path)
    np.testing.assert_array_equal(source.bits, target.bits)
    target.pattern_combo.setCurrentText(RANDOM_PATTERN)
    np.testing.assert_array_equal(target.bits, source.random_bits)


def test_largest_impulse_fits_in_a_file(make_window, tmp_path):
    source, target = make_window(), make_window()
    csv, path = tmp_path / "long.csv", str(tmp_path / "long.json")
    values = np.random.RandomState(1).uniform(-1, 1, MAX_SAMPLES) / 100
    csv.write_text("\n".join(map(repr, values.tolist())))
    for menu in (source.channel_menu, source.pam4_channel_menu):
        menu.load_csv(str(csv))
    source.save_settings(path)
    target.load_settings(path)
    assert target.channel_menu._custom_channel == source.channel_menu._custom_channel


def test_loading_updates_an_open_chart(win, tmp_path):
    path = str(tmp_path / "chart.json")
    win.save_settings(path)
    win.channel_menu.chart_button.click()
    text = win.channel_menu._chart.cursor_summary.text()
    win.channel_menu.combo.setCurrentText(LOSSLESS)
    assert win.channel_menu._chart.cursor_summary.text() != text
    win.load_settings(path)
    assert win.channel_menu._chart.cursor_summary.text() == text


def test_a_focused_box_does_not_overwrite_loaded_settings(qapp, win, tmp_path):
    path = str(tmp_path / "focus.json")
    win.save_settings(path)
    win.activateWindow()
    win.signal_chain.panels["dfe"].pin_button.click()
    win.signal_chain.select("ctle")
    win.slider_ctle["edit"].setFocus()
    qapp.processEvents()
    assert win.slider_ctle["edit"].hasFocus()
    win.slider_ctle["edit"].setText("0.700")
    win.load_settings(path)
    win.slider_dfe1["edit"].setFocus()
    qapp.processEvents()
    assert win.ctle_boost_current == 0.0
    assert win.slider_ctle["edit"].text() == "0.000"


def test_save_includes_text_still_being_typed(qapp, win, tmp_path):
    win.activateWindow()
    win.signal_chain.select("ctle")
    win.slider_ctle["edit"].setFocus()
    qapp.processEvents()
    win.slider_ctle["edit"].setText("0.700")
    win.save_settings(str(tmp_path / "typed.json"))
    assert json.loads((tmp_path / "typed.json").read_text(encoding="utf-8"))["nrz"]["ctle_boost"] == 0.7


def _set(*keys, value):
    def change(data):
        for key in keys[:-1]:
            data = data[key]
        data[keys[-1]] = value
    return change


IMPULSE = {"file_name": "a.csv", "zero_index": 0, "values": [0.5, 0.5]}

BAD_CHANGES = {
    "other format": (_set("format", value="x"), "not a settings file"),
    "newer version": (_set("version", value=18), "newer version"),
    "bad version": (_set("version", value=True), "version"),
    "missing": (lambda data: data["nrz"].pop("ctle_boost"), "nrz.ctle_boost is missing"),
    "unknown": (_set("nrz", "ctle", value=1), "nrz.ctle is not a known"),
    "section": (_set("pam4", value=[]), "pam4 must be"),
    "text number": (_set("nrz", "ctle_boost", value="0.1"), "nrz.ctle_boost"),
    "bool number": (_set("nrz", "ctle_boost", value=True), "nrz.ctle_boost"),
    "too large": (_set("nrz", "ctle_boost", value=1.01), "from 0 to 1"),
    "huge integer": (_set("nrz", "ctle_boost", value=10 ** 400), "nrz.ctle_boost"),
    "NaN": (_set("nrz", "channel", "lowpass_alpha", value=float("nan")), "nrz.channel.lowpass_alpha"),
    "infinity": (_set("pam4", "c_minus1", value=float("-inf")), "pam4.c_minus1"),
    "noise": (_set("nrz", "noise_rms", value=0.21), "nrz.noise_rms"),
    "jitter": (_set("nrz", "jitter_rms_ui", value=-0.01), "nrz.jitter_rms_ui"),
    "DJ": (_set("nrz", "jitter_dj_ui", value=0.21), "nrz.jitter_dj_ui"),
    "PAM4 DCD": (_set("pam4", "jitter_dcd_ui", value=-0.01), "pam4.jitter_dcd_ui"),
    "PAM4 noise": (_set("pam4", "noise_rms", value=0.21), "pam4.noise_rms"),
    "preset": (_set("nrz", "preset", value="Preset 11"), "nrz.preset"),
    "list choice": (_set("nrz", "preset", value=[]), "nrz.preset"),
    "wrong taps": (_set("nrz", "preset", value="Preset 5"), 'Set nrz.preset to "Custom"'),
    "wrong PAM4 taps": (_set("pam4", "preset", value="Q3"), 'Set pam4.preset to "Custom"'),
    "tap sum": (lambda data: data["nrz"].update(c_minus1=-0.3, c_plus1=-0.3), "0.49"),
    "short bits": (_set("nrz", "random_bits", value="01"), "512 digits"),
    "wrong symbol": (_set("pam4", "symbols", value="4" * 512), "one of 0123"),
    "DFE count": (_set("nrz", "dfe_taps", value=[0.1]), "a list of 3 numbers"),
    "DFE range": (_set("nrz", "dfe_taps", value=[0, 0, 0.6]), r"dfe_taps\[2\]"),
    "PAM4 view": (_set("pam4", "rx_view", value="FFE"), "pam4.rx_view"),
    "PAM4 CTLE": (_set("pam4", "ctle_boost", value=-0.1), "pam4.ctle_boost"),
    "PAM4 DFE": (_set("pam4", "dfe_taps", value=[0, -0.6, 0]), r"pam4.dfe_taps\[1\]"),
    "line rate": (_set("nrz", "channel", "line_rate", value="3 GT/s"), "nrz.channel.line_rate"),
    "line loss": (_set("pam4", "channel", "line_loss_db", value=41), "pam4.channel.line_loss_db"),
    "crosstalk": (_set("nrz", "crosstalk", value="FEXT"), "nrz.crosstalk must be one of"),
    "crosstalk strength": (_set("pam4", "crosstalk_strength", value=0.11), "pam4.crosstalk_strength"),
    "PAM4 missing": (lambda data: data["pam4"].pop("dfe_taps"), "pam4.dfe_taps is missing"),
    "impulse type": (_set("nrz", "channel", "custom_impulse", value=5), "custom_impulse"),
    "impulse name": (_set("nrz", "channel", "custom_impulse", value={**IMPULSE, "file_name": 1}), "file_name"),
    "impulse empty": (_set("nrz", "channel", "custom_impulse", value={**IMPULSE, "values": []}), "values"),
    "impulse zero": (_set("nrz", "channel", "custom_impulse", value={**IMPULSE, "values": [0, 0]}), "more than 0"),
    "impulse sum": (_set("nrz", "channel", "custom_impulse", value={**IMPULSE, "values": [60, 60]}), "at most 100"),
    "impulse long": (_set("nrz", "channel", "custom_impulse", value={**IMPULSE, "values": [0.001] * 8193}), "8192"),
    "impulse index": (_set("nrz", "channel", "custom_impulse", value={**IMPULSE, "zero_index": 2}), "zero_index"),
    "impulse half": (_set("nrz", "channel", "custom_impulse", value={**IMPULSE, "zero_index": 0.5}), "zero_index"),
    "data rate": (_set("nrz", "channel", "data_rate", value="64 GT/s"), "nrz.channel.data_rate"),
    "S21 type": (_set("nrz", "channel", "s_parameters", value=[]), "s_parameters must be"),
    "S21 lengths": (lambda data: data["pam4"]["channel"]["s_parameters"]["curves"][1]["imag"].pop(), "equal lengths"),
    "S21 gain": (lambda data: data["nrz"]["channel"]["s_parameters"]["curves"][0]["real"].__setitem__(5, 1.5), "cannot amplify"),
    "S21 curves": (lambda data: data["pam4"]["channel"]["s_parameters"]["curves"].pop(), r"curves must be a list of 2"),
    "S21 pairs": (_set("pam4", "channel", "s_parameters", "port_pairs", value="1→1, 2→2"), "s_parameters.port_pairs"),
    "S21 no pairs": (_set("pam4", "channel", "s_parameters", "port_pairs", value=None), r"curves must be a list of 1"),
    "S21 old name": (_set("nrz", "channel", "s_parameters", "s21_real", value=[]), "s21_real is not a known"),
    "S21 order": (lambda data: data["nrz"]["channel"]["s_parameters"]["frequency_hz"].reverse(), "must increase"),
    "S21 rate": (_set("pam4", "channel", "data_rate", value="128 GT/s"), "This data rate needs 48 GHz"),
    # Everything before it is valid, so this shows that checks finish before changes start.
    "last section": (lambda data: (data["nrz"].update(ctle_boost=0.9), data["pam4"].update(symbols="")), "pam4.symbols"),
}


@pytest.mark.parametrize("name", BAD_CHANGES)
def test_bad_settings_are_rejected_and_change_nothing(win, tmp_path, name):
    change, message = BAD_CHANGES[name]
    _change_everything(win, tmp_path)
    before = _shown(win)
    data = copy.deepcopy(collect_settings(win))
    change(data)
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        win.load_settings(str(path))
    _assert_same(before, _shown(win))


@pytest.mark.parametrize("content", [
    b"", b"{", b"[]", b"null", b"\xff\xfe\x00", b"[" * 100_000, b"9" * 5000, b" " * 2_000_001,
], ids=["empty", "cut off", "list", "null", "binary", "deep", "long number", "large"])
def test_files_that_are_not_settings_are_rejected(win, tmp_path, content):
    path = tmp_path / "bad.json"
    path.write_bytes(content)
    with pytest.raises(ValueError):
        win.load_settings(str(path))


def test_a_file_name_cannot_add_formatting(win, tmp_path):
    data = collect_settings(win)
    data["nrz"]["channel"]["custom_impulse"] = {**IMPULSE, "file_name": "<h1>x\n"}
    path = tmp_path / "name.json"
    path.write_text(json.dumps(data))
    win.load_settings(str(path))
    assert win.channel_menu.file_label.text().startswith("_h1>x_ (")


def test_file_menu(win, tmp_path, monkeypatch):
    path = str(tmp_path / "menu.json")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (path, ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (path, ""))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warnings.append(text))

    win.slider_ctle["slider"].setValue(400)
    win.action_save_settings.trigger()
    win.on_reset_all()
    win.action_open_settings.trigger()
    assert win.ctle_boost_current == 0.4
    assert not warnings

    (tmp_path / "menu.json").write_text("{")
    win.action_open_settings.trigger()
    assert "Nothing was changed" in warnings.pop()
    path = str(tmp_path / "missing" / "menu.json")
    win.action_open_settings.trigger()
    win.action_save_settings.trigger()
    assert len(warnings) == 2

    path = ""
    win.action_open_settings.trigger()
    win.action_save_settings.trigger()
    assert len(warnings) == 2


def test_prbs_names_in_files_stay_valid():
    """Renaming a pattern would break saved files. Keep the old name readable if this ever changes."""
    assert list(NRZ_PATTERNS) == [
        "PRBS7", "PRBS9", "PRBS15", "PRBS23", "PRBS31",
        "Alternating (0101)", "Long Run (8 bits)", "Single Bit Pulse", "Single Transition",
    ]
