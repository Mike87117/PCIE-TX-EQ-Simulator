"""The CTLE menu of both tabs."""

import json

import numpy as np
import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QMessageBox

from main import PCIeTxEqSimulator
from pcie_eq.auto_tune import auto_receiver, measure_config_channel
from pcie_eq.cursors import measure_cursors, nrz_tx_taps, pam4_tx_taps
from pcie_eq.gui import nrz_controller, pam4_controller
from pcie_eq.gui.channel_menu import LOWPASS, TOUCHSTONE
from pcie_eq.reference_ctle import REFERENCE_CTLE_RATES, ReferenceCtle

CHANNEL, CTLE, DFE = "Channel (Before RX EQ)", "CTLE", "DFE (Sample Margin)"
SIMPLIFIED, REFERENCE = 0, 1


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def win(qapp):
    window = PCIeTxEqSimulator()
    window.show()
    qapp.processEvents()
    yield window
    window.close()


class Tab:
    def __init__(self, win, name):
        self.nrz = name == "NRZ"
        prefix = "" if self.nrz else "pam4_"
        win.tabs.setCurrentIndex(0 if self.nrz else 1)
        if self.nrz:
            win.signal_chain.select("ctle")
        self.win = win
        self.ctle = getattr(win, prefix + "ctle_menu")
        self.channel = getattr(win, prefix + "channel_menu")
        self.boost = getattr(win, prefix + "slider_ctle")
        self.view = getattr(win, prefix + "rx_view_combo")
        self.alpha = getattr(win, prefix + "slider_alpha")
        self.curve = getattr(win, prefix + "rx_curve")
        self.reset_rx = win.action_reset_rx.trigger if self.nrz else win.btn_pam4_reset_rx.click
        self.other_rate = "32 GT/s" if self.nrz else "64 GT/s"
        self.bad_rate = "5 GT/s" if self.nrz else "128 GT/s"

    def config(self):
        return self.win.nrz_config() if self.nrz else self.win.pam4_config()

    def taps(self):
        win = self.win
        return [win.dfe_tap1_current, win.dfe_tap2_current, win.dfe_tap3_current] if self.nrz else list(win.pam4_dfe_taps_current)

    def rx_wave(self):
        return np.array(self.curve.getOriginalDataset()[1], dtype=float)


@pytest.fixture(params=["NRZ", "PAM4"])
def tab(win, request):
    return Tab(win, request.param)


def test_simplified_is_the_default(tab):
    assert tab.ctle.combo.currentIndex() == SIMPLIFIED and tab.config().reference_ctle is None
    assert tab.boost["slider"].isVisible() and not tab.ctle.adc_row["slider"].isVisible()


def test_reference_replaces_the_boost_and_shows_its_effect(tab):
    tab.boost["slider"].setValue(300)
    simple = tab.rx_wave()
    tab.view.setCurrentText(CHANNEL)
    tab.ctle.combo.setCurrentIndex(REFERENCE)
    assert tab.ctle.adc_row["slider"].isVisible() and not tab.boost["slider"].isVisible()
    assert tab.view.currentText() == CTLE
    assert tab.config().reference_ctle == ReferenceCtle(tab.channel.rate, -6)
    assert not np.allclose(tab.rx_wave(), simple)

    before = tab.rx_wave()
    tab.view.setCurrentText(CHANNEL)
    tab.ctle.adc_row["slider"].setValue(-10)
    assert (tab.view.currentText(), tab.ctle.adc_row["edit"].text()) == (CTLE, "-10")
    assert tab.config().reference_ctle.adc_db == -10
    assert not np.allclose(tab.rx_wave(), before)
    # The boost was kept.
    tab.ctle.combo.setCurrentIndex(SIMPLIFIED)
    np.testing.assert_array_equal(tab.rx_wave(), simple)


@pytest.mark.parametrize("typed, used", [("-9", "-9"), ("9", "-9"), ("-40", None), ("0", "highest")])
def test_adc_can_be_typed(tab, qapp, typed, used):
    tab.ctle.combo.setCurrentIndex(REFERENCE)
    slider, edit = tab.ctle.adc_row["slider"], tab.ctle.adc_row["edit"]
    edit.setFocus()
    edit.selectAll()
    QTest.keyClicks(edit, typed)
    QTest.keyClick(edit, Qt.Key_Return)
    expected = {None: str(slider.minimum()), "highest": str(slider.maximum())}.get(used, used)
    assert (edit.text(), str(slider.value())) == (expected, expected)


def test_range_follows_the_data_rate(win):
    tab = Tab(win, "NRZ")
    tab.channel.rate_combo.setCurrentText("32 GT/s")
    tab.ctle.combo.setCurrentIndex(REFERENCE)
    slider = tab.ctle.adc_row["slider"]
    assert (slider.minimum(), slider.maximum()) == (-15, -5)
    slider.setValue(-15)
    wave = tab.rx_wave()
    for rate in ("16 GT/s", "8 GT/s"):
        tab.channel.rate_combo.setCurrentText(rate)
        assert (slider.minimum(), slider.maximum(), slider.value()) == (-12, -6, -12)
        assert tab.ctle.adc_row["edit"].text() == "-12"
        assert tab.config().reference_ctle == ReferenceCtle(rate, -12)
        assert not np.allclose(tab.rx_wave(), wave)
        wave = tab.rx_wave()


def test_rates_without_values_cannot_use_the_reference(tab):
    tab.ctle.combo.setCurrentIndex(REFERENCE)
    good_rate = tab.channel.rate
    item = tab.ctle.combo.model().item(REFERENCE)
    for rate in (tab.channel.rate_combo.itemText(i) for i in range(tab.channel.rate_combo.count())):
        tab.channel.rate_combo.setCurrentText(rate)
        available = rate in REFERENCE_CTLE_RATES
        assert item.isEnabled() is available
        assert (rate in item.text()) is not available
    tab.channel.rate_combo.setCurrentText(tab.bad_rate)
    assert tab.ctle.combo.currentIndex() == SIMPLIFIED and tab.config().reference_ctle is None
    assert tab.boost["slider"].isVisible()
    # Code can still select the disabled entry. That must not break anything.
    tab.ctle.combo.setCurrentIndex(REFERENCE)
    assert tab.ctle.combo.currentIndex() == SIMPLIFIED

    while tab.channel.rate != good_rate or tab.ctle.combo.currentIndex() != REFERENCE:
        assert tab.win.action_undo.isEnabled()
        tab.win.action_undo.trigger()


@pytest.mark.parametrize("view", [CHANNEL, CTLE, DFE])
def test_auto_adc_sets_what_belongs_to_it(tab, view):
    tab.channel.rate_combo.setCurrentText(tab.other_rate)
    tab.alpha["slider"].setValue(15)
    tab.ctle.combo.setCurrentIndex(REFERENCE)
    tab.ctle.adc_row["slider"].setValue(-15)  # Too strong for this loss.
    tab.win.undo_history._last_names.clear()
    if tab.nrz and view == DFE:
        tab.win.slider_dfe1["slider"].setValue(50)  # On this tab, the DFE counts when it has taps.
        tab.win.undo_history._last_names.clear()
    tab.view.setCurrentText(view)
    steps = len(tab.win.undo_history._undo)
    tab.ctle.auto_button.click()
    assert tab.ctle.adc_db > -15
    assert tab.view.currentText() == (DFE if view == DFE else CTLE)
    assert any(tab.taps()) is (view == DFE)
    assert len(tab.win.undo_history._undo) == steps + 1
    # The other Auto buttons agree with it at once.
    hints = tab.win.auto_hints[:2] if tab.nrz else tab.win.auto_hints[2:]
    for hint in hints:
        hint.check()
        assert not hint.is_marked()
        # They remember the result, so that a later change marks them.
        assert hint.tuned == (hint.current() if hint is not hints[-1] or view == DFE else None)
    chosen = tab.ctle.adc_db
    tab.ctle.auto_button.click()
    assert tab.ctle.adc_db == chosen


def test_auto_adc_uses_the_target_error_rate_of_the_tab(tab, monkeypatch):
    calls = []
    for module in (nrz_controller, pam4_controller):
        def choose(config, stage, target):
            calls.append((config.reference_ctle, stage, target))
            return auto_receiver(config, stage)

        monkeypatch.setattr(module, "auto_ctle", choose)
    tab.ctle.combo.setCurrentIndex(REFERENCE)
    for view, stage in ((CHANNEL, "CTLE"), (CTLE, "CTLE"), (DFE, "DFE")):
        if tab.nrz and view == DFE:
            tab.win.slider_dfe1["slider"].setValue(50)  # On this tab, the DFE counts when it has taps.
        tab.view.setCurrentText(view)
        tab.ctle.auto_button.click()
        assert calls.pop()[1:] == (stage, 1e-12 if tab.nrz else 1e-6) and not calls


def test_the_cursor_shows_that_auto_is_calculating(tab, monkeypatch):
    shapes = []

    def auto_ctle(config, stage, target):
        shapes.append(QApplication.overrideCursor().shape())
        if len(shapes) == 2:
            raise ValueError("broken")
        return config

    for module in (nrz_controller, pam4_controller):
        monkeypatch.setattr(module, "auto_ctle", auto_ctle)
    tab.ctle.combo.setCurrentIndex(1)
    start = tab.win.on_auto_ctle if tab.nrz else tab.win.on_pam4_auto_ctle
    start()
    assert shapes == [Qt.WaitCursor] and QApplication.overrideCursor() is None
    with pytest.raises(ValueError):
        start()
    assert len(shapes) == 2 and QApplication.overrideCursor() is None


def test_reset_returns_to_the_simplified_ctle(tab):
    tab.ctle.combo.setCurrentIndex(REFERENCE)
    tab.ctle.adc_row["slider"].setValue(-9)
    tab.reset_rx()
    assert tab.ctle.state() == ("simplified", -6) and tab.boost["slider"].isVisible()


def test_reset_all_returns_to_the_simplified_ctle(win):
    win.ctle_menu.combo.setCurrentIndex(REFERENCE)
    win.action_reset_all.trigger()
    assert win.nrz_config().reference_ctle is None


def test_status_names_the_reference(win):
    win.ctle_menu.combo.setCurrentIndex(REFERENCE)
    win.rx_view_combo.setCurrentText(DFE)
    assert win.signal_chain.summary("ctle") == "PCIe, Adc -6 dB"


def test_chart_shows_the_ctle(tab):
    tab.channel.chart_button.click()
    chart = tab.channel._chart
    assert not (chart.ctle_curve.isVisible() or chart.total_curve.isVisible() or chart.gain_legend.isVisible())
    assert "CTLE" not in chart.summary.text()

    tab.boost["slider"].setValue(500)
    assert chart.ctle_curve.isVisible() and chart.gain_legend.isVisible()
    simple = chart.ctle_curve.getOriginalDataset()[1]

    tab.ctle.combo.setCurrentIndex(REFERENCE)
    tab.ctle.adc_row["slider"].setValue(-11)
    frequency, ctle = chart.ctle_curve.getOriginalDataset()
    assert not np.allclose(ctle, simple)
    exact = 20 * np.log10(np.abs(ReferenceCtle(tab.channel.rate, -11).response(frequency)))
    np.testing.assert_allclose(ctle, exact, atol=0.03)
    # Gains in dB add up.
    total = chart.total_curve.getOriginalDataset()[1]
    np.testing.assert_allclose(total, chart.gain_curve.getOriginalDataset()[1] + ctle, atol=0.01)
    # The bars after CTLE belong to the samples that the simulation uses.
    config = tab.config()
    response = measure_config_channel(config)
    if tab.nrz:
        taps, phase = nrz_tx_taps(config.pre_db, config.de_db), config.sampling_phase
    else:
        taps, phase = pam4_tx_taps(config.cm2, config.cm1, config.cp1), tab.win.pam4_t_center_phase
    cursors = measure_cursors(response, taps, phase, reference_ctle=config.reference_ctle)
    np.testing.assert_allclose(chart.cursor_bars["CTLE"].opts["height"], [cursors[k] for k in range(-3, 11)])
    boost = float(chart.summary.text().split("DC to Nyquist: ")[1].split()[0])
    assert boost == pytest.approx(np.interp(0.5, frequency, exact) + 11, abs=0.03)

    tab.reset_rx()
    assert not (chart.ctle_curve.isVisible() or chart.total_curve.isVisible())
    assert "CTLE" not in chart.summary.text()


def test_an_unused_file_does_not_block_the_data_rate(win, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: shown.append(text))
    ghz = np.arange(1, 201) * 0.05  # Ends at 10 GHz, too low for 16 GT/s.
    path = tmp_path / "short.s2p"
    path.write_text("# GHz S DB R 50\n" + "\n".join(f"{f:.2f} 0 0 {-f / 2:.4f} {-36 * f % 360:.4f} 0 0 0 0" for f in ghz))
    menu = win.channel_menu
    menu.rate_combo.setCurrentText("8 GT/s")
    menu.combo.setCurrentText(TOUCHSTONE)
    menu.load_sparameters(str(path))

    menu.rate_combo.setCurrentText("16 GT/s")
    assert menu.rate == "8 GT/s" and menu._s21 is not None and len(shown) == 1

    menu.combo.setCurrentText(LOWPASS)
    win.undo_history._last_names.clear()
    menu.rate_combo.setCurrentText("16 GT/s")
    assert menu.rate == "16 GT/s" and menu._s21 is None
    assert "short.s2p" in shown[1] and "Undo" in shown[1]
    win.action_undo.trigger()
    assert menu.rate == "8 GT/s" and menu._s21 is not None and len(shown) == 2


def _settings(win, tmp_path):
    path = tmp_path / "settings.json"
    win.save_settings(str(path))
    return path, json.loads(path.read_text(encoding="utf-8"))


def test_settings_file_keeps_the_reference(tab, tmp_path):
    tab.channel.rate_combo.setCurrentText(tab.other_rate)
    tab.ctle.combo.setCurrentIndex(REFERENCE)
    tab.ctle.adc_row["slider"].setValue(-14)
    wave = tab.rx_wave()
    path, data = _settings(tab.win, tmp_path)
    section = data["nrz" if tab.nrz else "pam4"]
    assert (section["ctle_type"], section["ctle_adc_db"]) == ("pcie_reference", -14)
    tab.win.action_reset_all.trigger() if tab.nrz else tab.reset_rx()
    tab.channel.rate_combo.setCurrentText(tab.bad_rate)
    tab.win.load_settings(str(path))
    assert tab.config().reference_ctle == ReferenceCtle(tab.other_rate, -14)
    np.testing.assert_array_equal(tab.rx_wave(), wave)


@pytest.mark.parametrize("changes, message", [
    ({"ctle_type": "strong"}, "nrz.ctle_type"),
    ({"ctle_type": None}, "nrz.ctle_type"),
    ({"ctle_adc_db": -16}, "nrz.ctle_adc_db"),
    ({"ctle_adc_db": -7.5}, "nrz.ctle_adc_db"),
    ({"ctle_adc_db": True}, "nrz.ctle_adc_db"),
    ({"ctle_type": "pcie_reference", "ctle_adc_db": -15}, "Adc at 16 GT/s"),
    ({"ctle_type": "pcie_reference", "rate": "5 GT/s"}, "no reference CTLE for 5 GT/s"),
])
def test_bad_ctle_settings_are_rejected(win, tmp_path, changes, message):
    path, data = _settings(win, tmp_path)
    changes = dict(changes)
    data["nrz"]["channel"]["data_rate"] = changes.pop("rate", "16 GT/s")
    data["nrz"].update(changes)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        win.load_settings(str(path))
    assert win.ctle_menu.state() == ("simplified", -6)
