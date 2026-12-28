"""The result at the end of the link, which does not depend on the view, and what the last change made of it."""

from dataclasses import replace

import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.eye_units import EyeUnits
from pcie_eq.gui.theme import ALERT, GOOD, WORSENED
from pcie_eq.link_result import BETTER, SAME, WORSE, LinkResult, describe_link, last_stage, measure_link
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.reference_ctle import ReferenceCtle
from pcie_eq.statistical_eye import Opening, calculate_statistical_eye

VIEWS = "Channel (Before RX EQ)", "CTLE", "DFE (Sample Margin)"
UNITS = EyeUnits("16 GT/s", False, 800.0, 15.0, 0.3)  # The limit is 0.0375.


@pytest.fixture
def win():
    window = PCIeTxEqSimulator()
    window.show()
    QApplication.processEvents()
    yield window
    window.close()


def _use_line(win):
    """The line of the user guide, where every stage of the receiver helps."""
    win.preset_combo.setCurrentText("Preset 4")
    win.channel_menu.combo.setCurrentText("Lossy Line")
    win.channel_menu.loss_row["slider"].setValue(40)


def _shown(win):
    main = win.link_panel.main
    return (
        win.link_panel.stage_label.text(), main.value_label.text(), main.note_label.text(),
        *(card.value_label.text() for card in win.result_cards.cards.values()),
    )


def _change(win):
    return win.link_panel.main.change_label.text()


def _result(height, rate=1e-14):
    return LinkResult("DFE", 1e-12, (Opening(0.0, height, 0.0, rate),))


# ---------- The end of the link ----------

def test_the_last_stage_is_the_last_one_that_does_something():
    config = NrzSimulationConfig()
    assert last_stage(config) == "Channel"
    assert last_stage(replace(config, ctle_gain=0.1)) == "CTLE"
    assert last_stage(replace(config, reference_ctle=ReferenceCtle("16 GT/s", -6))) == "CTLE"
    assert last_stage(replace(config, ctle_gain=0.1, dfe_taps=[0.0, 0.0, 0.01])) == "DFE"
    assert last_stage(replace(config, dfe_taps=[0.0, -0.0, 0.0])) == "Channel"


def test_the_height_is_that_of_the_statistical_eye(win):
    _use_line(win)
    win.ctle_menu.combo.setCurrentText("PCIe Reference")
    win.btn_auto_dfe.click()
    config = win.nrz_config()
    height = calculate_statistical_eye(config, "DFE").opening(0, 1e-12).height
    assert height > 0.0 and measure_link(config, 1e-12).opening.height == pytest.approx(height, abs=1e-5)
    assert _shown(win)[:2] == ("Measured after DFE", f"{height:.4f}")


def test_the_view_changes_only_the_plot(win):
    _use_line(win)
    win.ctle_menu.combo.setCurrentText("PCIe Reference")
    win.btn_auto_dfe.click()
    shown, titles = set(), set()
    for view in VIEWS:
        win.rx_view_combo.setCurrentText(view)
        shown.add((*_shown(win), _change(win)))
        titles.add(win.eye_plot.plotItem.titleLabel.text)
    assert len(shown) == 1 and len(titles) == 3


def test_the_panel_follows_the_last_stage_in_use(win):
    stages = [_shown(win)[0]]
    win.slider_ctle["slider"].setValue(300)
    stages.append(_shown(win)[0])
    win.slider_dfe1["slider"].setValue(50)
    stages.append(_shown(win)[0])
    win.action_reset_rx.trigger()
    stages.append(_shown(win)[0])
    assert stages == [f"Measured after {stage}" for stage in ("Channel", "CTLE", "DFE", "Channel")]


@pytest.mark.parametrize("view", VIEWS)
def test_auto_does_not_depend_on_the_view(win, view):
    """The DFE view used to make the phase button set the taps too, although the DFE was off."""
    _use_line(win)
    win.rx_view_combo.setCurrentText(view)
    win.btn_auto_phase.click()
    assert (win.sampling_phase_current, win.nrz_config().dfe_taps) == (23, [0.0, 0.0, 0.0])
    win.ctle_menu.combo.setCurrentText("PCIe Reference")
    win.btn_auto_dfe.click()
    win.rx_view_combo.setCurrentText(view)
    win.ctle_menu.auto_button.click()
    assert win.ctle_menu.adc_row["edit"].text() == "-7" and any(win.nrz_config().dfe_taps)
    assert win.nrz_rx_stage() == {"Channel": "CTLE"}.get(view.split()[0], view.split()[0])
    for hint in (win.phase_hint, win.dfe_hint):
        hint.check()
        assert not hint.is_marked()


# ---------- What the last change made of it ----------

def test_the_difference_is_what_undo_takes_back(win):
    assert _change(win) == ""
    first = float(_shown(win)[1])
    win.slider_alpha["slider"].setValue(60)
    second = float(_shown(win)[1])
    assert float(_change(win)) == pytest.approx(second - first, abs=1.5e-4) and _change(win).startswith("-")
    assert WORSENED in win.link_panel.main.change_label.styleSheet()
    win.undo_history.undo()
    assert float(_shown(win)[1]) == first and _change(win).startswith("+")
    assert GOOD in win.link_panel.main.change_label.styleSheet()


def test_a_drag_is_compared_with_its_start(win, monkeypatch):
    monkeypatch.setattr(win, "should_update_realtime_eye", lambda: True)
    first, slider = float(_shown(win)[1]), win.slider_alpha["slider"]
    slider.setSliderDown(True)
    for value in (75, 70, 60):
        slider.setValue(value)
        assert float(_change(win)) == pytest.approx(float(_shown(win)[1]) - first, abs=1.5e-4), value
    slider.setSliderDown(False)
    win.on_slider_released()
    assert float(_change(win)) == pytest.approx(float(_shown(win)[1]) - first, abs=1.5e-4)


def test_other_tabs_and_views_keep_the_difference(win):
    win.slider_alpha["slider"].setValue(60)
    change = _change(win)
    win.pam4_slider_noise["slider"].setValue(20)
    win.rx_view_combo.setCurrentText("CTLE")
    win.units.redraw()
    assert _change(win) == change != "no change"


def test_new_bits_do_not_change_the_result(win):
    """It is calculated for endless random data. The simulated values change."""
    before = _shown(win)
    win.btn_new_wave.click()
    assert _change(win) == "no change" and _shown(win)[:3] == before[:3] and _shown(win)[3:] != before[3:]


def test_it_is_not_calculated_again_without_need(win, monkeypatch):
    calls = []
    monkeypatch.setattr("pcie_eq.link_result.measure_link", lambda *_: calls.append(1))
    win.rx_view_combo.setCurrentText("CTLE")
    win.on_density_eye_toggled(True)
    assert calls == []


# ---------- Texts ----------

def test_an_open_eye():
    text = describe_link(_result(0.25), None, UNITS)
    assert (text.value, text.change, text.note, text.trend, text.is_alert) == ("0.2500", "", "Limit 0.0375", SAME, False)
    assert describe_link(_result(0.25), _result(0.2), UNITS).change == "+0.0500"
    text = describe_link(_result(0.2), _result(0.25), UNITS)
    assert (text.change, text.trend) == ("-0.0500", WORSE)
    assert describe_link(_result(0.2), _result(0.20001), UNITS).change == "no change"
    text = describe_link(_result(0.2), _result(0.0), UNITS)
    assert (text.change, text.trend) == ("was closed", BETTER)


def test_an_eye_below_the_limit_is_an_alert():
    assert describe_link(_result(0.0374), None, UNITS).is_alert
    assert not describe_link(_result(0.0376), None, UNITS).is_alert
    text = describe_link(_result(0.0374), None, replace(UNITS, limit_mv=0.0, limit_ui=0.0))
    assert not text.is_alert and text.note == ""


def test_a_closed_eye_is_compared_by_its_error_rate():
    """Its height stays 0, but the user should still see which way to go."""
    text = describe_link(_result(0.0, 1e-3), _result(0.0, 1e-2), UNITS)
    assert (text.value, text.change, text.note) == ("closed", "", "Error rate 1.0e-03, was 1.0e-02")
    assert text.trend == BETTER and text.is_alert
    assert describe_link(_result(0.0, 1e-2), _result(0.0, 1e-3), UNITS).trend == WORSE
    assert describe_link(_result(0.0, 1e-2), _result(0.0, 1e-2), UNITS).note == "Error rate 1.0e-02"
    text = describe_link(_result(0.0, 1e-2), _result(0.1), UNITS)
    assert (text.change, text.note, text.trend) == ("was 0.1000", "Error rate 1.0e-02", WORSE)


def test_in_millivolts():
    units = replace(UNITS, is_physical=True)
    text = describe_link(_result(0.25), _result(0.2), units)
    assert (text.value, text.change, text.note) == ("100.0 mV", "+20.0 mV", "Limit 15.0 mV")


def test_a_closed_eye_in_the_window(win):
    _use_line(win)
    main = win.link_panel.main
    assert main.value_label.text() == "closed" and ALERT in main.value_label.styleSheet()
    assert main.note_label.text().startswith("Error rate ")
    win.preset_combo.setCurrentText("Preset 10")
    assert main.change_label.text() == "was closed"
    win.btn_auto_phase.click()
    assert main.value_label.text() == "0.0175" and ALERT in main.value_label.styleSheet()  # Below the limit.
