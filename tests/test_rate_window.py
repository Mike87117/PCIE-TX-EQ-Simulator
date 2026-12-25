"""Window that compares one lossy line at several data rates."""

import threading
import time
from types import SimpleNamespace

import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq import eq_search
from pcie_eq.eq_search import search_equalization
from pcie_eq.gui import rate_window
from pcie_eq.gui.channel_menu import LINE_REFLECTION, LOSSY_LINE, LOWPASS, build_line_reflection_channel
from pcie_eq.gui.constants import SPB
from pcie_eq.lossy_line import build_lossy_line
from pcie_eq.preset_compare import SmallestOpening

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
        return [SimpleNamespace(result=SimpleNamespace(preset="Q1" if not is_open else 5, config=config), opening=opening)]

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
    results = {rate: found for rate, (_, found) in window._found.items()}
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
    assert _column(window, 4)[row] == f"{results['64 GT/s'].opening.height:.4f}"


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
    assert _column(window, 2) == ["Preset 5"] * 3 + ["Q1"]
    assert _column(window, 4) == ["0.2500"] * 3 + ["closed"]
    assert _column(window, 6) == ["Open at 1e-12"] * 3 + ["Closed at 1e-6"]
    assert window.table.item(3, 6).toolTip() == "Error rate at the sampling phase: 2.0e-03"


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
    assert _column(window, 1) == ["9.1", "15.0", "25.6", "25.6"] and _column(window, 4) == [""] * 4
    window.start_button.click()
    _wait(window)
    assert len(searched) == 4 and "" not in _column(window, 4)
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
    assert "" not in _column(window, 4)
    win.pam4_slider_noise["slider"].setValue(3)
    _wait(window)
    assert [text == "" for text in _column(window, 4)] == [False, False, False, True]
    assert "Press Calculate" in window.summary.text()
    assert "PAM4 tab: noise 0.003, jitter 0.000 UI, no crosstalk, 3 DFE taps" in window.settings_label.text()
    window.start_button.click()
    _wait(window)
    assert [config.noise_rms for config, _ in searched] == [0.003]
    # Nothing is missing when it opens again.
    window.close()
    assert _open(win) is window and not window.is_busy() and len(searched) == 1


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
