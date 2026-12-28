"""Window that compares one lossy line at several data rates."""

import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QMessageBox

from main import PCIeTxEqSimulator
from pcie_eq import eq_search
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.eq_search import search_equalization
from pcie_eq.gui import rate_window
from pcie_eq.gui.channel_menu import LINE_REFLECTION, LOSSY_LINE, LOWPASS, build_line_reflection_channel
from pcie_eq.gui.constants import SPB

from pcie_eq.rate_view import MAX_NOISE_RMS
from pcie_eq.gui.undo import _VIEW
from pcie_eq.impairments import MAX_JITTER_RMS_UI, add_receiver_noise
from pcie_eq.lossy_line import build_lossy_line
from pcie_eq.preset_compare import SmallestOpening, smallest_opening, statistical_config
from pcie_eq.reference_ctle import ReferenceCtle
from pcie_eq.statistical_eye import calculate_statistical_eye
from pcie_eq.touchstone import check_s21
from pcie_eq.undo_steps import differences

RATES = ["8 GT/s", "16 GT/s", "32 GT/s", "64 GT/s"]


@pytest.fixture
def win():
    window = PCIeTxEqSimulator()
    window.show()
    yield window
    window.close()


@pytest.fixture
def searched(monkeypatch):
    """Replace the search by a quick one. Returns the configs and targets it was called with."""
    calls = []

    def search(config, target, report):
        report(0, 2)
        calls.append((config, target))
        is_open = config.reference_ctle.data_rate != "64 GT/s"
        opening = SmallestOpening(0.25, 0.5, 1e-15) if is_open else SmallestOpening(0.0, 0.0, 2e-3)
        used = statistical_config(config, "DFE", 16)
        result = SimpleNamespace(preset=5 if is_open else "Q1", config=used, stage="DFE", phase=16, dfe_taps=None)
        return [SimpleNamespace(result=result, opening=opening)]

    monkeypatch.setattr(rate_window, "search_equalization", search)
    return calls


def _wait(window):
    end = time.monotonic() + 100
    while window.is_busy() or window._follow.isActive():
        assert time.monotonic() < end, "The search did not finish."
        QApplication.processEvents()
        time.sleep(0.002)


def _open(win, tab=0):
    win.tabs.setCurrentIndex(tab)
    win.action_compare_rates.trigger()
    return win.pam4_rates if tab else win.nrz_rates


def _column(window, column):
    return [window.table.item(row, column).text() for row in range(window.table.rowCount())]


@pytest.mark.parametrize("tab", [0, 1])
def test_rows_equal_a_search_at_each_rate(win, monkeypatch, tab):
    """The same settings, made by hand in the tabs, give the same results."""
    monkeypatch.setattr(eq_search, "adc_steps", lambda rate: (-9, -6))
    monkeypatch.setattr(eq_search, "KEPT", 2)
    win.slider_noise["slider"].setValue(4)
    menus = win.channel_menu, win.pam4_channel_menu
    menu = menus[tab]
    menu.combo.setCurrentText(LOSSY_LINE)
    window = _open(win, tab)
    _wait(window)
    results = {rate: found for (rate, *_), (_, found) in window._found.items()}
    losses = ["9.1", "15.0", "25.6", "25.6"] if tab == 0 else ["5.6", "9.1", "15.0", "15.0"]
    assert _column(window, 0) == RATES == list(results) and _column(window, 1) == losses

    if tab == 0:
        menu.keep_box.click()
        win.ctle_menu.combo.setCurrentIndex(1)
        for rate in RATES[:3:2]:
            menu.rate_combo.setCurrentText(rate)
            assert results[rate] == search_equalization(win.nrz_config(), 1e-12)[0]
    else:
        win.pam4_ctle_menu.combo.setCurrentIndex(1)
        assert results["64 GT/s"] == search_equalization(win.pam4_config(), 1e-6)[0]
    row = RATES.index("64 GT/s")
    assert _column(window, 6)[row] == f"{results['64 GT/s'].opening.height:.4f}"


def test_the_line_is_the_same_at_every_rate(win, searched):
    menu = win.channel_menu
    menu.combo.setCurrentText(LINE_REFLECTION)
    menu.rate_combo.setCurrentText("8 GT/s")
    menu.keep_box.click()
    menu.rate_combo.setCurrentText("2.5 GT/s")
    window = _open(win)
    _wait(window)
    assert [config.reference_ctle.data_rate for config, _ in searched] == RATES
    assert [target for _, target in searched] == [1e-12, 1e-12, 1e-12, 1e-6]
    assert [config.channel for config, _ in searched] == [
        build_line_reflection_channel(15.0, 0.2, ratio * 3 * SPB, ratio) for ratio in (1, 2, 4, 4)
    ]
    assert [len(config.symbols) for config, _ in searched] == [win.symbols.size] * 3 + [win.pam4_symbols.size]
    assert window.summary.text() == (
        "Line of the NRZ tab: 15.0 dB at 8 GT/s, reflection +0.200 after 3.00 UI\n"
        "The eye is open at 8 GT/s, 16 GT/s, 32 GT/s, and closed at 64 GT/s."
    )
    assert _column(window, 3) == ["none"] * 4
    assert _column(window, 4) == ["Preset 5"] * 3 + ["Q1"]
    assert _column(window, 6) == ["0.2500"] * 3 + ["closed"]
    assert _column(window, 8) == ["Open at 1e-12", "Passes at 1e-12", "Passes at 1e-12", "Closed at 1e-6"]
    assert window.table.item(3, 8).toolTip() == (
        "Error rate at the sampling phase: 2.0e-03\n"
        "Limits at 64 GT/s: height 0.0150, width 0.100 UI. Not passed, because the eye is closed.\nClick to use it in the PAM4 tab."
    )


def test_each_tab_has_its_own_line(win, searched):
    win.pam4_channel_menu.combo.setCurrentText(LOSSY_LINE)
    window = _open(win, 1)
    _wait(window)
    assert window.windowTitle() == "Compare Data Rates of the PAM4 Line"
    assert [config.channel for config, _ in searched] == [build_lossy_line(15.0, SPB, r) for r in (0.25, 0.5, 1.0, 1.0)]
    assert "not a lossy line" in _summary_of(win, 0)


def _summary_of(win, tab):
    window = _open(win, tab)
    _wait(window)
    return window.summary.text()


def test_another_channel_shows_what_to_select(win, searched):
    window = _open(win)
    assert "The channel of the NRZ tab is not a lossy line." in window.summary.text()
    assert not window.is_busy() and not window.start_button.isEnabled() and window.table.rowCount() == 0
    assert window.settings_label.text() == ""
    win.channel_menu.combo.setCurrentText(LOSSY_LINE)
    _wait(window)
    assert searched == [] and window.start_button.isEnabled()
    assert window.summary.text().endswith("The settings have changed. Press Calculate.")
    assert _column(window, 1) == ["9.1", "15.0", "25.6", "25.6"] and _column(window, 6) == [""] * 4
    window.start_button.click()
    _wait(window)
    assert len(searched) == 4 and "" not in _column(window, 6)
    win.channel_menu.combo.setCurrentText(LOWPASS)
    _wait(window)
    assert window.table.rowCount() == 0 and "not a lossy line" in window.summary.text()


def test_only_changed_rows_are_calculated_again(win, searched):
    win.channel_menu.combo.setCurrentText(LOSSY_LINE)
    window = _open(win)
    _wait(window)
    searched.clear()
    # The search replaces the preset and the receiver settings of the tab.
    win.preset_combo.setCurrentIndex(win.preset_combo.count() - 2)
    win.on_auto_dfe()
    _wait(window)
    assert "" not in _column(window, 6)
    win.pam4_slider_noise["slider"].setValue(3)
    _wait(window)
    assert [text == "" for text in _column(window, 6)] == [False, False, False, True]
    assert "Press Calculate" in window.summary.text()
    assert "PAM4 tab at 64 GT/s: noise 0.003 (1.7 nV/sqrt(Hz)), jitter 0.000 UI (0.000 ps), no crosstalk, 3 DFE taps" in window.settings_label.text()
    window.start_button.click()
    _wait(window)
    assert [config.noise_rms for config, _ in searched] == [0.003]
    # Nothing is missing when it opens again.
    window.close()
    assert _open(win) is window and not window.is_busy() and len(searched) == 1


def test_jitter_can_keep_its_time(win, searched):
    """The setting of each tab belongs to the data rate that is selected in this tab."""
    win.channel_menu.combo.setCurrentText(LOSSY_LINE)
    win.slider_jitter["slider"].setValue(12)
    win.pam4_slider_jitter["slider"].setValue(8)
    win.pam4_channel_menu.rate_combo.setCurrentText("128 GT/s")
    window = _open(win)
    _wait(window)
    assert [config.jitter_rms for config, _ in searched] == [0.012, 0.012, 0.012, 0.008]
    assert _column(window, 3) == [
        "0.0120 UI = 1.500 ps", "0.0120 UI = 0.750 ps", "0.0120 UI = 0.375 ps", "0.0080 UI = 0.250 ps",
    ]
    assert window.table.columnWidth(3) >= window.table.sizeHintForColumn(3) > window.table.columnWidth(4)
    assert "NRZ tab at 16 GT/s: noise 0.000 (0.0 nV/sqrt(Hz)), jitter 0.012 UI (0.750 ps), no" in window.settings_label.text()
    assert "PAM4 tab at 128 GT/s: noise 0.000 (0.0 nV/sqrt(Hz)), jitter 0.008 UI (0.125 ps), no" in window.settings_label.text()

    searched.clear()
    window.jitter_box.click()
    _wait(window)
    # At the rate of the tab, the jitter is the same as before.
    assert [(config.reference_ctle.data_rate, config.jitter_rms) for config, _ in searched] == [
        ("8 GT/s", 0.006), ("32 GT/s", 0.024), ("64 GT/s", 0.004),
    ]
    assert _column(window, 3) == [
        "0.0060 UI = 0.750 ps", "0.0120 UI = 0.750 ps", "0.0240 UI = 0.750 ps", "0.0040 UI = 0.125 ps",
    ]
    assert "" not in _column(window, 6)

    # Both sets of results stay, so the two can be compared without waiting.
    searched.clear()
    for _ in range(2):
        window.jitter_box.click()
        assert not window.is_busy() and searched == [] and "" not in _column(window, 6)

    # The same setting is another time at another data rate of the tab. The line stays the same here.
    # 32 GT/s then has the jitter that it had without the option, so its result is known already.
    win.channel_menu.keep_box.click()
    win.channel_menu.rate_combo.setCurrentText("32 GT/s")
    _wait(window)
    assert [text == "" for text in _column(window, 6)] == [True, True, False, False]
    assert _column(window, 3)[0] == "0.0030 UI = 0.375 ps"


def test_noise_can_keep_its_density(win, searched):
    """The setting of each tab belongs to the data rate that is selected in this tab."""
    win.channel_menu.combo.setCurrentText(LOSSY_LINE)
    win.slider_noise["slider"].setValue(10)
    win.pam4_slider_noise["slider"].setValue(4)
    win.pam4_channel_menu.rate_combo.setCurrentText("128 GT/s")
    window = _open(win)
    _wait(window)
    assert _column(window, 2) == ["0.0100", "0.0100", "0.0100", "0.0040"]

    searched.clear()
    window.noise_box.click()
    _wait(window)
    assert [config.reference_ctle.data_rate for config, _ in searched] == ["8 GT/s", "32 GT/s", "64 GT/s"]
    noise = [config.noise_rms for config, _ in searched]
    assert noise == pytest.approx([0.01 * 0.5 ** 0.5, 0.01 * 2 ** 0.5, 0.004 * 0.5 ** 0.5])
    assert _column(window, 2) == ["0.0071", "0.0100", "0.0141", "0.0028"]
    assert "NRZ tab at 16 GT/s: noise 0.010 (7.9 nV/sqrt(Hz)), " in window.settings_label.text()

    # The two options are separate, and the results of each choice stay.
    win.slider_jitter["slider"].setValue(10)
    for box in (window.jitter_box, window.noise_box, window.jitter_box, window.noise_box):
        box.click()
        _wait(window)
    searched.clear()
    for box in (window.jitter_box, window.noise_box, window.jitter_box, window.noise_box):
        box.click()
        assert not window.is_busy() and searched == [] and "" not in _column(window, 6)


def test_noise_density_is_that_of_the_simulated_noise():
    """In every band of the spectrum, the noise with a kept density is equally strong at two symbol rates."""
    def density(symbol_rate, noise_rms, low, high):
        noise = add_receiver_noise(np.zeros(2 ** 18), noise_rms)
        sample_rate = symbol_rate * SPB
        frequency = np.fft.rfftfreq(noise.size, 1 / sample_rate)
        power = 2 * np.abs(np.fft.rfft(noise)) ** 2 / (sample_rate * noise.size)
        return np.sqrt(power[(frequency > low) & (frequency < high)].mean())

    for low, high in ((0, 16e9), (16e9, 64e9), (64e9, 250e9)):
        slow, fast = density(16e9, 0.01, low, high), density(32e9, 0.01 * 2 ** 0.5, low, high)
        assert slow == pytest.approx(fast, rel=0.03)
        assert slow == pytest.approx(19.76e-9, rel=0.03)


def test_too_much_jitter_is_closed_without_a_search(win, searched):
    win.channel_menu.combo.setCurrentText(LOSSY_LINE)
    win.slider_jitter["slider"].setValue(60)
    window = _open(win)
    _wait(window)
    searched.clear()
    window.jitter_box.click()
    _wait(window)
    assert [config.reference_ctle.data_rate for config, _ in searched] == ["8 GT/s"]
    assert [window.table.item(2, column).text() for column in range(3, 9)] == [
        "0.1200 UI = 3.750 ps", "-", "-", "closed", "closed", "Closed at 1e-12",
    ]
    assert "0.1 UI" in window.table.item(2, 8).toolTip()
    assert window.summary.text().endswith("The eye is open at 8 GT/s, 16 GT/s, and closed at 32 GT/s, 64 GT/s.")
    # The limit itself can still be calculated.
    searched.clear()
    win.slider_jitter["slider"].setValue(50)
    _wait(window)
    assert "Press Calculate" in window.summary.text()
    window.start_button.click()
    _wait(window)
    assert [config.jitter_rms for config, _ in searched] == [0.025, 0.05, 0.1]


def test_deterministic_jitter_keeps_its_time_too(win, searched):
    win.channel_menu.combo.setCurrentText(LOSSY_LINE)
    win.slider_dj["slider"].setValue(60)
    win.slider_dcd["slider"].setValue(20)
    window = _open(win)
    _wait(window)
    assert [(config.jitter_dj, config.jitter_dcd) for config, _ in searched] == [(0.06, 0.02)] * 3 + [(0.0, 0.0)]
    text = window.settings_label.text()
    assert "jitter 0.000 UI (0.000 ps), DJ 0.060 UI (3.750 ps), DCD 0.020 UI (1.250 ps), no crosstalk" in text
    assert text.count("DJ") == 1  # None in the PAM4 tab.
    searched.clear()
    window.jitter_box.click()
    _wait(window)
    assert [(config.jitter_dj, config.jitter_dcd) for config, _ in searched] == [(0.03, 0.01), (0.12, 0.04)]
    assert "DJ 0.120 UI (3.750 ps), DCD 0.040 UI (1.250 ps)" in window.table.item(2, 3).toolTip()


def test_more_deterministic_jitter_than_the_model_has_is_not_called_closed(win, searched):
    win.channel_menu.combo.setCurrentText(LOSSY_LINE)
    win.slider_dj["slider"].setValue(150)
    window = _open(win)
    window.jitter_box.setChecked(True)
    _wait(window)
    assert "32 GT/s" not in [config.reference_ctle.data_rate for config, _ in searched if config.jitter_dj > 0.2]
    assert [window.table.item(2, column).text() for column in range(4, 9)] == ["-", "-", "-", "-", "Not calculated"]
    assert "at most 0.2 UI" in window.table.item(2, 8).toolTip()
    assert window.summary.text().endswith("and not calculated at 32 GT/s.")


@pytest.mark.parametrize("tab, rate, target", [(0, "8 GT/s", 1e-12), (1, "64 GT/s", 1e-6)])
def test_the_eye_is_closed_at_the_jitter_limit(win, monkeypatch, tab, rate, target):
    """Even without a line, noise and crosstalk. More jitter can only be worse, so the window needs no search for it."""
    monkeypatch.setattr(eq_search, "KEPT", 1)
    config = win.pam4_config() if tab else win.nrz_config()
    config = replace(
        config, channel=ChannelConfig(mode="none"), jitter_rms=MAX_JITTER_RMS_UI, reference_ctle=ReferenceCtle(rate, -6),
    )
    assert search_equalization(config, target)[0].opening.height == 0.0


def _click(window, row):
    item = window.table.item(row, 0)
    QTest.mouseClick(window.table.viewport(), Qt.LeftButton, pos=window.table.visualItemRect(item).center())
    _wait(window)


def _bold(window):
    return [window.table.item(row, 0).font().bold() for row in range(window.table.rowCount())]


@pytest.mark.parametrize("tab, is_kept", [(0, False), (0, True), (1, False)])
def test_a_click_uses_the_row_in_its_tab(win, monkeypatch, tab, is_kept):
    """The eye in the tab is the one of the table, and all other rows stay valid."""
    monkeypatch.setattr(eq_search, "adc_steps", lambda rate: (-9, -6))
    monkeypatch.setattr(eq_search, "KEPT", 1)
    for noise, jitter in ((win.slider_noise, win.slider_jitter), (win.pam4_slider_noise, win.pam4_slider_jitter)):
        noise["slider"].setValue(3)
        jitter["slider"].setValue(5)
    win.crosstalk_menu.combo.setCurrentIndex(1)
    menus = win.channel_menu, win.pam4_channel_menu
    if tab == 0:
        win.pam4_channel_menu.rate_combo.setCurrentText("128 GT/s")  # Then its noise and jitter are converted too.
    menus[tab].combo.setCurrentText(LINE_REFLECTION)
    menus[tab].loss_row["slider"].setValue(20)
    menus[tab].keep_box.setChecked(is_kept)
    window = _open(win, tab)
    window._stop()
    window.jitter_box.setChecked(True)
    window.noise_box.setChecked(True)
    _wait(window)
    texts, line, before = [_column(window, column) for column in range(9)], window.summary.text(), win.undo_history.current_state()
    assert _bold(window) == [False] * 4

    for row in (2, 0, 3, 1):
        steps = len(win.undo_history._undo)
        _click(window, row)
        is_pam4 = row == 3
        assert win.tabs.currentIndex() == is_pam4 and menus[is_pam4].rate == RATES[row]
        assert len(win.undo_history._undo) == steps + 1
        # Nothing has to be calculated again.
        assert [_column(window, column) for column in range(9)] == texts and window.summary.text() == line
        assert _bold(window)[row] and sum(_bold(window)[:3]) <= 1
        assert "In use in the" in window.table.item(row, 0).toolTip()
        config = win.pam4_config() if is_pam4 else win.nrz_config()
        opening = smallest_opening(calculate_statistical_eye(config, "DFE"), 1e-6 if is_pam4 else 1e-12)
        assert win.units.at(RATES[row]).opening_cells(opening) == (texts[6][row], texts[7][row])
    assert _bold(window) == [False, True, False, True]
    assert win.rx_view_mode == win.pam4_rx_view_mode == "DFE (Sample Margin)"

    for _ in range(4):
        win.action_undo.trigger()
    assert not differences(before, win.undo_history.current_state()) - set(_VIEW)
    _wait(window)
    assert _bold(window) == [False] * 4 and [_column(window, column) for column in range(9)] == texts


@pytest.mark.parametrize("tab", [0, 1])
def test_values_between_two_slider_steps_are_kept(win, tab):
    """A converted noise or jitter stays exact until its own slider or box changes."""
    prefix = "pam4_" if tab else ""
    noise, jitter = (getattr(win, f"{prefix}slider_{name}") for name in ("noise", "jitter"))

    def values():
        return getattr(win, f"{prefix}noise_rms_current"), getattr(win, f"{prefix}jitter_rms_current")

    win.tabs.setCurrentIndex(tab)
    exact = 0.01 * 2 ** 0.5
    setattr(win, f"{prefix}noise_rms_current", exact)
    (win.pam4_full_refresh if tab else win.full_refresh)()
    assert (noise["edit"].text(), noise["slider"].value()) == ("0.0141", 14)
    noise["edit"].setFocus()
    noise["edit"].editingFinished.emit()
    assert noise["edit"].hasAcceptableInput()
    jitter["slider"].setValue(7)
    assert values() == (exact, 0.007)
    jitter["edit"].setText("0.0125")
    jitter["edit"].committed.emit()
    noise["slider"].setValue(15)
    assert values() == (0.015, 0.0125)
    assert (noise["edit"].text(), jitter["edit"].text()) == ("0.015", "0.0125")


def test_rows_without_a_usable_result_cannot_be_clicked(win, searched):
    win.channel_menu.combo.setCurrentText(LOSSY_LINE)
    win.slider_noise["slider"].setValue(200)
    win.slider_jitter["slider"].setValue(60)
    window = _open(win)
    window._stop()
    window.jitter_box.setChecked(True)
    state = win.undo_history.current_state()
    _click(window, 2)  # Too much jitter.
    window.jitter_box.setChecked(False)
    window.noise_box.setChecked(True)
    _wait(window)
    _click(window, 2)  # Too much noise.
    assert "at most 0.2" in window.table.item(2, 0).toolTip()
    win.channel_menu.loss_row["slider"].setValue(21)
    state = win.undo_history.current_state()
    _click(window, 0)  # The result belongs to the old loss.
    assert win.undo_history.current_state() is state and win.channel_menu.rate == "16 GT/s"
    assert MAX_NOISE_RMS == win.slider_noise["slider"].maximum() / 1000 == win.pam4_slider_noise["slider"].maximum() / 1000


def test_a_change_or_closing_stops_the_search(win, monkeypatch):
    go_on = threading.Event()

    def search(config, target, report):
        while not go_on.wait(0.005):
            report(1, 2)
        raise AssertionError("The search was not stopped.")

    monkeypatch.setattr(rate_window, "search_equalization", search)
    win.channel_menu.combo.setCurrentText(LOSSY_LINE)
    try:
        window = _open(win)
        first = window._search
        assert window.is_busy() and not window.start_button.isEnabled() and window.progress.isVisible()
        assert window.summary.text().endswith("Searching at 8 GT/s (1 of 4)...")
        win.channel_menu.loss_row["slider"].setValue(20)
        _wait(window)
        assert first.is_stopped and window.start_button.isEnabled() and not window.progress.isVisible()
        window.start_button.click()
        second = window._search
        win.close()
        QApplication.processEvents()
        assert second.is_stopped and not window.is_busy()
    finally:
        go_on.set()


def test_failed_search_is_shown(win, monkeypatch):
    def fail(*_args, **_kwargs):
        raise ValueError("no luck")

    monkeypatch.setattr(rate_window, "search_equalization", fail)
    win.channel_menu.combo.setCurrentText(LOSSY_LINE)
    window = _open(win)
    _wait(window)
    assert window.summary.text() == "8 GT/s: ValueError: no luck"
    assert window.start_button.isEnabled() and not window.progress.isVisible()


@pytest.mark.parametrize("tab, row, rate, frequency", [
    (0, 2, "16 GT/s", np.arange(1, 1501) * 10e6),  # Ends too early for 32 GT/s.
    (1, 3, "128 GT/s", np.arange(300, 10001) * 10e6),  # Starts too late for 64 GT/s.
])
def test_an_unused_file_that_does_not_fit_is_reported_at_the_end(win, searched, monkeypatch, tab, row, rate, frequency):
    """A message in the middle would show settings of which only some are in place."""
    menu = (win.channel_menu, win.pam4_channel_menu)[tab]
    config = win.pam4_config if tab else win.nrz_config
    seen = []

    def warning(parent, title, text):
        seen.append((text, win.syncing_ui, statistical_config(config(), "DFE", 16)))

    monkeypatch.setattr(QMessageBox, "warning", warning)
    menu.rate_combo.setCurrentText(rate)
    menu._set_s21(check_s21(frequency, np.exp(-2j * np.pi * frequency * 1e-9)), "line.s2p", "line.s2p")
    menu.combo.setCurrentText(LOSSY_LINE)
    window = _open(win, tab)
    _wait(window)
    win.undo_history.begin_step()
    steps, data = len(win.undo_history._undo), menu._s21
    _click(window, row)
    [(text, is_halfway, shown)] = seen
    assert text.startswith(f"line.s2p cannot be used at {RATES[row]}.") and "Undo" in text
    assert not is_halfway and shown == statistical_config(config(), "DFE", 16) and menu.rate == RATES[row]
    assert menu._s21 is None and len(win.undo_history._undo) == steps + 1
    win.action_undo.trigger()
    assert menu._s21 is data and menu.rate == rate and len(seen) == 1


def test_a_reflection_that_is_cut_is_explained(win, searched):
    menu = win.channel_menu
    menu.combo.setCurrentText(LINE_REFLECTION)
    menu.rate_combo.setCurrentText("2.5 GT/s")
    menu.delay_row["slider"].setValue(64)
    window = _open(win)
    _wait(window)
    tips = [window.table.item(row, 0).toolTip() for row in range(4)]
    text = "The reflection comes 204.80 UI late. The simulation has only 256 UI, so its end is cut off."
    assert [text in tip for tip in tips] == [False, False, True, True]
