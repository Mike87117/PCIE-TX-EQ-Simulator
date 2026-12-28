"""The plot next to the controls of the NRZ tab, which shows what the selected stage does to one bit."""

from dataclasses import replace

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.channel_models import build_line_reflection_channel, build_reflection_channel
from pcie_eq.channel_response import measure_config_channel
from pcie_eq.channel_view import cursor_stages
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.stage_view import FIRST_UI, LAST_UI, take_stage_view

STAGES = ["tx", "channel", "noise", "ctle", "dfe"]
SPB = 32


def _config(**changes):
    return replace(NrzSimulationConfig(
        symbols=np.array([1.0, -1.0] * 20), pre_db=1.9, de_db=-3.5, ctle_gain=0.4, dfe_taps=[0.1, 0.05, -0.02],
        sampling_phase=13, channel=build_line_reflection_channel(15.0, 0.1, 96),
    ), **changes)


# ---------- What is shown ----------

@pytest.mark.parametrize("stage, cursors", [("tx", "Channel"), ("channel", "Channel"), ("ctle", "CTLE"), ("dfe", "DFE")])
def test_the_dots_are_the_pulse_cursors_of_view_channel(stage, cursors):
    config = _config()
    expected = cursor_stages(config, measure_config_channel(config), config.sampling_phase)[cursors]
    time, voltage = take_stage_view(stage, config).after_dots
    assert time.tolist() == list(range(FIRST_UI, LAST_UI + 1))
    assert voltage == pytest.approx([expected[k] for k in range(FIRST_UI, LAST_UI + 1)], abs=1e-9)


def test_each_stage_starts_with_what_the_one_before_it_gives():
    config = _config()
    views = {stage: take_stage_view(stage, config) for stage in STAGES}
    for stage, before in (("ctle", "channel"), ("noise", "channel"), ("dfe", "ctle")):
        assert np.array_equal(views[stage].before[2], views[before].after[2])


def test_without_its_setting_a_stage_changes_nothing():
    config = _config(pre_db=0.0, de_db=0.0, ctle_gain=0.0, dfe_taps=[0.0, 0.0, 0.0])
    for stage in ("tx", "ctle"):
        view = take_stage_view(stage, config)
        assert view.after[2] == pytest.approx(view.before[2], abs=1e-12)
    view = take_stage_view("dfe", config)
    assert np.array_equal(view.before_dots[1], view.after_dots[1])


def test_the_sent_bit_lasts_one_ui_around_its_sample():
    _name, time, voltage = take_stage_view("channel", _config(pre_db=0.0, de_db=0.0)).before
    high = time[voltage > 0.5]
    assert voltage.max() == pytest.approx(1.0) and high.size == SPB
    assert high[0] == -13 / SPB and np.count_nonzero(voltage) == SPB


def _copies(**impairments):
    view = take_stage_view("noise", _config(**impairments))
    return view.before[1], view.after[2].reshape(-1, view.before[1].size + 1)[:, :-1] - view.before[2]


def test_noise_spreads_the_copies_as_much_as_it_is_set():
    assert not _copies()[1].any()
    assert _copies(noise_rms=0.02)[1].std() == pytest.approx(0.02, rel=0.05)


def test_jitter_moves_only_the_edges_of_the_bit():
    time, change = _copies(channel=None, channel_alpha=0.3, pre_db=0.0, de_db=0.0, jitter_rms=0.02)
    spread = change.std(axis=0)
    start = -13 / SPB
    assert spread[time < start - 0.1].max() < 1e-12
    assert spread[np.abs(time - start) < 0.1].max() > 0.05 and spread[np.abs(time - start - 1) < 0.1].max() > 0.05
    assert spread[time > 4].max() < 1e-3


def test_duty_cycle_distortion_makes_the_bit_long_and_short_in_turn():
    change = _copies(jitter_dcd=0.1)[1]
    area = change.sum(axis=1)
    assert (np.sign(area[::2]) == np.sign(area[0])).all() and (np.sign(area[1::2]) == -np.sign(area[0])).all()


@pytest.mark.parametrize("delay_ui, end", [(None, 4), (3, 4), (6, 7)])
def test_the_plot_is_only_as_long_as_there_is_something_to_see(delay_ui, end):
    """Most of a plot that is always long enough for a late reflection would be empty."""
    config = _config(channel=ChannelConfig(mode="legacy_lowpass", alpha=0.08))
    if delay_ui:
        config = replace(config, channel=build_reflection_channel(0.08, 0.2, delay_ui * config.spb))
    assert {take_stage_view(stage, config).end for stage in STAGES} == {end}
    _name, time, voltage = take_stage_view("tx", config).after
    assert np.abs(voltage[time > end]).max() < 0.07 * np.abs(voltage).max()  # Nothing important is left out.


# ---------- On the tab ----------

@pytest.fixture
def win():
    window = PCIeTxEqSimulator()
    window.resize(1500, 1100)
    window.show()
    QApplication.processEvents()
    yield window
    window.close()


def test_the_plot_follows_the_selected_stage_and_the_settings(win):
    chart = win.stage_chart
    titles = []
    for stage in STAGES:
        win.signal_chain.select(stage)
        titles.append(chart.view.title)
    assert len(set(titles)) == len(STAGES) and chart.plot.isVisible()
    assert chart.move_curve.getOriginalDataset()[0].size == 2 * (LAST_UI - FIRST_UI + 1)
    before = chart.view.after_dots[1].copy()
    win.slider_dfe1["slider"].setValue(200)
    assert chart.view.after_dots[1][1 - FIRST_UI] == pytest.approx(before[1 - FIRST_UI] - 0.2)
    win.signal_chain.select("tx")
    assert chart.move_curve.getOriginalDataset()[0] is None or not chart.move_curve.getOriginalDataset()[0].size


def test_the_plot_uses_the_unit_of_the_tab(win):
    win.units.use_physical(True)
    win.units.redraw()
    axis = win.stage_chart.plot.getAxis("left")
    assert "mV" in axis.labelText and axis.scale == win.units.for_tab(is_pam4=False).voltage_scale


def test_the_plot_gives_way_to_the_controls(win):
    """Without enough height for both, the plot is hidden and not a part of the controls."""
    for stage in ("channel", "noise", "dfe"):
        win.signal_chain.panels[stage].pin_button.click()
    QApplication.processEvents()
    assert not win.stage_chart.plot.isVisible()
    win.slider_cp1["slider"].setValue(-50)
    for stage in ("channel", "noise", "dfe"):
        win.signal_chain.panels[stage].pin_button.click()
    QApplication.processEvents()
    assert win.stage_chart.plot.isVisible()
    # It shows the settings of now, not those from before it was hidden.
    assert np.array_equal(win.stage_chart.view.after[2], take_stage_view("tx", win.nrz_config()).after[2])
