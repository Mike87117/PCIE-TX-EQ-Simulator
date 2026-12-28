"""The PAM4 tab of the overview: four levels, three eyes, and a DFE with up to 16 taps."""

from dataclasses import replace

import numpy as np
import pytest
from PyQt5.QtCore import QEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QComboBox, QPushButton, QSlider

from pcie_eq.auto_tune import auto_pam4_dfe_taps
from pcie_eq.channel_models import LOSSY_LINE
from pcie_eq.eq_search import search_equalization
from pcie_eq.gui.constants import MAX_EYE_TRACES, SPB
from pcie_eq.gui.help_language import CHINESE, english_tip, preferences, set_language
from pcie_eq.gui.overview import OverviewSimulator
from pcie_eq.gui.window import PCIeTxEqSimulator
from pcie_eq.help_zh import CHINESE_TEXTS
from pcie_eq.lessons import PAM4_EXAMPLES, PAM4_LESSONS, Setup
from pcie_eq.link_result import last_stage
from pcie_eq.overview_texts import PAM4_TEXTS
from pcie_eq.pipeline import PAM4_WARMUP_SYMBOLS, run_simulation
from pcie_eq.stage_eyes import first_shown_bit, receiver_waves
from pcie_eq.stage_view import take_stage_view
from pcie_eq.statistical_eye import calculate_statistical_eye

TARGET = 1e-6


@pytest.fixture
def win():
    window = OverviewSimulator()
    window.tabs.setCurrentWidget(window.pam4_tab)
    window.show()
    QApplication.processEvents()
    yield window
    window.close()


@pytest.fixture
def page(win):
    return win.pam4_page


def _height(page):
    return page.link_history.result.opening.height


def _results(page):
    return [page.tiles[key].result_label.text() for key in ("channel", "ctle", "dfe")]


def _wait_for_the_border(page):
    for _ in range(300):
        if not page.contour_finder.is_busy():
            return
        QTest.qWait(10)
    raise AssertionError("The border was not found.")


# ---------- Start, lessons and examples ----------

def test_the_start_shows_three_open_eyes(win, page):
    assert (page.controls.channel_menu.model, page.controls.channel_menu.loss_db, page.preset()) == ("Lossy Line", 3.0, "Q0")
    assert page.verdict.word_label.text() == "Open" and _results(page)[1:] == ["Off", "Off"]
    assert page.opening_marks.left.getData()[0].size == 6  # Two ends of each eye.
    assert (page.lesson_strip.index, page.lesson_strip.is_done) == (0, False)
    assert not win.undo_history.can_undo and not win.undo_history.has_unsaved_changes()


def _do_task(page, index):
    if index == 0:
        page.loss_knob.slider.setValue(14)
    elif index == 1:
        page.preset_knob.setCurrentIndex(page.controls.preset_combo.findText("Q4"))
    elif index == 2:
        page.ctle_auto.click()
    elif index == 3:
        page.dfe_auto.click()
    elif index == 4:
        page.noise_knob.slider.setValue(page.noise_knob.slider.maximum())
    else:
        page.preset_knob.setCurrentIndex(page.controls.preset_combo.findText("Q1"))


@pytest.mark.parametrize("index", range(len(PAM4_LESSONS)))
def test_every_lesson_begins_unfinished_and_can_be_finished(page, index):
    page.lesson_strip.go(index)
    assert not page.lesson_strip.is_done
    _do_task(page, index)
    assert page.lesson_strip.is_done


def test_the_lessons_show_what_they_say(win, page):
    nrz, words = win.nrz_page, []
    for index in range(4):
        page.lesson_strip.go(index)
        words.append(page.verdict.word_label.text())
        _do_task(page, index)
        words.append(page.verdict.word_label.text())
    assert words == ["Open", "Closed", "Closed", "Open", "Closed", "Closed", "Closed", "Open"]
    nrz.loss_knob.slider.setValue(20)
    assert nrz.verdict.word_label.text() == "Open"  # NRZ still works with 10 dB, and with 20 dB and the CTLE.
    nrz.lesson_strip.go(2)
    nrz.ctle_auto.click()
    assert nrz.verdict.word_label.text() == "Open"


def test_the_last_lesson_finds_a_preset_with_larger_eyes(win, page):
    page.lesson_strip.go(5)
    before = _height(page)
    found = search_equalization(win.pam4_search_config(), TARGET)[0].result
    win.apply_found_pam4_eq(found)
    assert page.lesson_strip.is_done and _height(page) > before
    # Without a CTLE and a DFE, no preset is better than Q4 with the loss of the second lesson.
    page.lesson_strip.go(1)
    heights = {}
    for index in range(1, page.controls.preset_combo.count()):
        page.preset_knob.setCurrentIndex(index)
        heights[page.preset()] = _height(page)
    assert max(heights, key=heights.get) == "Q4"


@pytest.mark.parametrize("setup", [setup for _, setup in PAM4_EXAMPLES])
def test_examples(page, setup):
    page.use_setup(setup)
    menu = page.controls.channel_menu
    assert (menu.model, menu.loss_db, menu.rate) == (setup.model, setup.loss_db, "64 GT/s")


def test_the_reflection_needs_more_than_three_taps(win, page):
    page.use_setup(PAM4_EXAMPLES[2][1])
    page.ctle_auto.click()
    page.dfe_auto.click()
    few = _height(page)
    win.pam4_tap_count_combo.setCurrentIndex(1)
    assert _height(page) > 1.5 * few


def test_each_tab_remembers_its_own_lesson(win, page):
    page.lesson_strip.close_button.click()
    assert not page.lesson_strip.isVisible() and win.nrz_page.lesson_button.isChecked()
    assert preferences().value("pam4_lesson") == "hidden"


# ---------- The result ----------

@pytest.mark.parametrize("index", [0, 3, 4])
def test_the_smallest_eye_after_the_last_stage_decides(win, page, index):
    page.use_setup(PAM4_LESSONS[index].setup)
    config, picture = win.pam4_config(), page._drawn[0]
    stage = last_stage(config)
    eye = calculate_statistical_eye(config, stage, run_simulation(config).t_center_phase, only_sampling_point=True)
    heights = [eye.opening(number, TARGET).height for number in range(3)]
    assert _height(page) == min(heights)
    assert [opening.height for opening in page.link_history.result.openings] == heights
    assert (picture.measured, picture.wrong) == (492, run_simulation(config).stages[stage].symbol_errors)


def test_every_stage_is_measured_when_the_receiver_decides(win, page):
    page.use_setup(PAM4_LESSONS[4].setup)
    picture, _waves, openings, _count = page._drawn
    for stage in ("Channel", "CTLE", "DFE"):
        eye = calculate_statistical_eye(win.pam4_config(), stage, picture.phase, only_sampling_point=True)
        assert [opening.height for opening in openings[stage]] == [eye.opening(number, TARGET).height for number in range(3)]


def test_looking_at_a_stage_changes_no_result(win, page):
    page.use_setup(PAM4_LESSONS[4].setup)
    before = _height(page), win.pam4_config()
    for stage in ("TX EQ", "Channel", "CTLE", "DFE"):
        page.show_stage(stage)
        assert (_height(page), win.pam4_config()) == before


def test_the_difference_is_the_one_that_undo_takes_back(win, page):
    page.lesson_strip.go(1)
    page.preset_knob.setCurrentIndex(5)
    assert page.verdict.change_label.text() == "was closed"
    win.nrz_page.loss_knob.slider.setValue(10)  # The other tab is no step of this one.
    win.pam4_full_refresh()
    assert page.verdict.change_label.text() == "was closed"
    win.undo_history.undo()
    win.undo_history.undo()
    assert (page.preset(), page.verdict.word_label.text()) == ("Q0", "Closed")


# ---------- Plots ----------

@pytest.mark.parametrize("stage", ["TX EQ", "Channel", "CTLE", "DFE"])
@pytest.mark.parametrize("index", [2, 4])
def test_a_dot_is_in_its_band_when_the_receiver_reads_it_correctly(win, page, index, stage):
    page.use_setup(PAM4_LESSONS[index].setup)
    page.show_stage(stage)
    plot, config = page.bit_plot, win.pam4_config()
    y = plot.after.getData()[1]
    bottom, height = plot.targets.opts["y0"], plot.targets.opts["height"]
    is_inside = (y > bottom) & (y < bottom + height)
    wrong = [brush.color().red() == 255 for brush in plot.after.opts["symbolBrush"]]
    assert list(~is_inside) == wrong
    everything = sum(brush.color().red() == 255 for brush in plot.all_after.opts["symbolBrush"])
    assert everything == (0 if stage == "TX EQ" else run_simulation(config).stages[stage].symbol_errors)


def test_each_symbol_shows_its_two_bits(win, page):
    names = [text for _position, text in page.bit_plot.getAxis("bottom")._tickLevels[0]]
    sent = win.pam4_symbols[page.bit_plot.bits]
    assert names[:-1] == [{-1.0: "00", -1 / 3: "01", 1 / 3: "11", 1.0: "10"}[value] for value in sent]
    assert names[-1] == "All symbols"


def test_the_first_symbols_show_the_largest_change():
    symbols = np.array([0.0] * 24 + [1, 1, 1, 1, -1 / 3, 1] + [-1, -1, -1, -1, 1, -1] + [0.0] * 30)
    assert first_shown_bit(symbols) == 30


def test_the_wave_after_the_dfe_is_exact_at_the_samples(win, page):
    page.use_setup(PAM4_LESSONS[4].setup)
    result = run_simulation(win.pam4_config())
    samples = receiver_waves(result, win.pam4_config(), result.t_center_phase)["DFE"][result.t_center_phase::SPB]
    size = min(samples.size, len(result.dfe_corrected_samples))
    assert np.allclose(samples[PAM4_WARMUP_SYMBOLS:size], result.dfe_corrected_samples[PAM4_WARMUP_SYMBOLS:size])


def test_the_borders_of_all_eyes_contain_their_heights(page):
    page.use_setup(PAM4_LESSONS[4].setup)
    _wait_for_the_border(page)
    times, voltages = page.opening_marks.contour.getData()
    openings = page.link_history.result.openings
    parts = np.split(voltages, np.flatnonzero(np.isnan(voltages)))
    parts = [part[~np.isnan(part)] for part in parts if (~np.isnan(part)).any()]
    assert len(parts) == 3 and times[~np.isnan(times)].min() < 1.0 < times[~np.isnan(times)].max()
    for part, opening in zip(parts, openings):
        low, high = opening.voltages
        assert part.min() == pytest.approx(low, abs=0.02) and part.max() == pytest.approx(high, abs=0.02)


def test_closed_eyes_still_show_the_needed_height(page):
    page.use_setup(PAM4_LESSONS[2].setup)
    left, needed = page.opening_marks.left.getData()[1], page.opening_marks.needed.getData()[1]
    assert left is None or left.size == 0
    assert needed.size == 12 and np.ptp(needed[:4]) == pytest.approx(0.015)
    middles = needed.reshape(3, 4).mean(axis=1)
    assert middles[0] < middles[1] < middles[2]


def test_one_symbol_shows_what_the_dfe_removes(win, page):
    page.use_setup(PAM4_LESSONS[4].setup)
    page.left_plot_actions["One Symbol"].trigger()
    assert page.cause_chart.isVisible() and not page.bit_plot.isVisible()
    config = win.pam4_config()
    without = take_stage_view("dfe", replace(config, dfe_taps=[0.0] * 3), page._drawn[0].phase).after_dots[1]
    assert np.abs(page.cause_chart.other).sum() < np.abs(without).sum() - without.max()


def test_one_symbol_with_16_taps(win, page):
    page.use_setup(PAM4_EXAMPLES[2][1])
    page.dfe_auto.click()
    page.left_plot_actions["One Symbol"].trigger()
    few = np.abs(page.cause_chart.other).max()
    win.pam4_tap_count_combo.setCurrentIndex(1)
    assert np.abs(page.cause_chart.other).max() < few  # The reflection after 6 symbols is also removed.


@pytest.mark.parametrize("tab", [0, 1])
def test_an_example_hides_the_lesson(win, tab):
    """Its settings must not fulfill the task of the lesson."""
    win.tabs.setCurrentIndex(tab)
    page = win.pages[tab]
    strip = page.lesson_strip
    strip.go(5)
    page.examples_button.menu().actions()[2].trigger()
    assert not strip.isVisible() and not page.lesson_button.isChecked()
    page.ctle_auto.click()
    page.dfe_auto.click()
    assert not strip.is_done
    other = type(win)()
    assert other.pages[tab].lesson_button.isChecked()  # It is hidden only for now.
    other.close()
    page.lesson_button.click()
    assert strip.isVisible() and strip.index == 5 and not strip.is_done
    assert page.controls.channel_menu.model == LOSSY_LINE and page.preset() == ("Preset 10", "Q4")[tab]
    page.lesson_button.click()
    page.lesson_button.click()
    assert strip.index == 5 and not strip.is_paused


@pytest.mark.parametrize("tab", [0, 1])
def test_the_channel_shows_its_reflection(win, tab):
    win.tabs.setCurrentIndex(tab)
    page = win.pages[tab]
    assert not page.channel_text.isVisible()
    page.examples_button.menu().actions()[2].trigger()
    assert page.channel_text.isVisible() and page.loss_knob.isVisible() and page.noise_knob.isVisible()
    assert page.channel_text.text() == ("Reflection 0.25 after 3 UI", "Reflection 0.15 after 6 UI")[tab]


@pytest.mark.parametrize("tab, loss", [(0, 8.0), (1, 3.0)])
def test_a_closed_eye_always_shows_its_error_rate(win, tab, loss):
    win.tabs.setCurrentIndex(tab)
    page = win.pages[tab]
    page.use_setup(Setup(preset=0 if tab else 4, loss_db=loss))
    before = page.verdict.value_label.text()
    win.undo_history.begin_step()  # As pressing the slider does.
    page.loss_knob.slider.setValue(page.loss_knob.slider.maximum())
    first, second = page.verdict.change_label.text().split("\n")
    assert first == f"was {before}" and second.startswith("Error rate ")


def test_the_bits_of_each_level_stand_at_its_band(win, page):
    ticks = page.bit_plot.getAxis("right")._tickLevels[0]
    limits = [line.value() for line in page.bit_plot.limits]
    assert [name for _, name in ticks] == ["00", "01", "11", "10"]
    assert [int(np.searchsorted(limits, voltage)) for voltage, _ in ticks] == [0, 1, 2, 3]
    assert not win.nrz_page.bit_plot.getAxis("right").isVisible()


def test_waveform_and_density(win, page):
    page.left_plot_actions["Waveform"].trigger()
    assert win.pam4_wave_plot.isVisible()
    win.action_density_eye.setChecked(True)
    assert win.pam4_eye_density.isVisible() and not win.pam4_eye_curve.isVisible()
    page.show_stage("TX EQ")
    assert win.pam4_eye_density.isVisible()


# ---------- Settings ----------

def test_auto_taps_follow_until_one_is_moved(win, page):
    page.use_setup(PAM4_LESSONS[4].setup)
    page.loss_knob.slider.setValue(30)
    assert win.pam4_dfe_taps_current == auto_pam4_dfe_taps(win.pam4_config()) and page.dfe_auto.isChecked()
    page.tap_knob.slider.setValue(200)
    page.loss_knob.slider.setValue(40)
    assert win.pam4_dfe_taps_current[0] == 0.2 and not page.dfe_auto.isChecked()


def test_the_later_taps_always_follow(win, page):
    page.use_setup(PAM4_LESSONS[4].setup)
    win.pam4_tap_count_combo.setCurrentIndex(1)
    assert page.dfe_auto.isChecked() and page.dfe_text.text().endswith("13 more")
    page.tap_knob.slider.setValue(50)
    page.loss_knob.slider.setValue(50)
    taps = win.pam4_dfe_taps_current
    assert taps[0] == 0.05 and taps[3:] == auto_pam4_dfe_taps(win.pam4_config())[3:]
    page.dfe_off.click()
    assert win.pam4_dfe_taps_current == [0.0, 0.0, 0.0] and _results(page)[2] == "Off"


def test_the_ctle_knob_and_its_buttons(win, page):
    page.use_setup(PAM4_LESSONS[2].setup)
    page.adc_knob.slider.setValue(9)
    assert win.pam4_config().reference_ctle.adc_db == -9 and page.shown_stage == "CTLE"
    page.ctle_off.click()
    assert win.pam4_config().reference_ctle is None and page.shown_stage == "Channel"
    page.adc_knob.slider.setValue(9)
    page.adc_knob.slider.setValue(page.adc_knob.slider.minimum())
    assert _results(page)[1] == "Off"


def test_the_search_uses_the_reference_ctle_while_the_ctle_is_off(win, page):
    page.use_setup(PAM4_LESSONS[2].setup)
    result = search_equalization(win.pam4_search_config(), TARGET)[0].result
    win.apply_found_pam4_eq(result)
    assert win.is_found_pam4_eq_in_use(result) and _results(page)[1] != "Off"


@pytest.mark.parametrize("name", ["transmitter", "channel", "receiver", "all"])
def test_resets_change_only_what_they_say(win, page, name):
    page.use_setup(PAM4_LESSONS[5].setup)
    page.reset_actions[name].trigger()
    config = win.pam4_config()
    assert (page.preset() == "Q0") == (name in ("transmitter", "all"))
    assert (page.controls.channel_menu.loss_db == 3.0 and config.noise_rms == 0.0) == (name in ("channel", "all"))
    assert (last_stage(config) == "Channel") == (name in ("receiver", "all"))


def test_a_drag_ends_with_the_full_picture_as_one_step(win, page):
    slider = page.loss_knob.slider
    slider.setSliderDown(True)
    for value in range(7, 20):
        slider.setValue(value)
    slider.setSliderDown(False)
    assert page._drawn[0].config == win.pam4_config() and page._drawn[3] == MAX_EYE_TRACES
    assert page.loss_knob.value_label.text() == "9.5 dB"
    win.undo_history.undo()
    assert page.controls.channel_menu.loss_db == 3.0


def test_a_saved_file_keeps_the_automatic_taps(win, page, tmp_path):
    page.use_setup(PAM4_LESSONS[4].setup)
    path, height = str(tmp_path / "link.json"), _height(page)
    win.save_settings(path)
    page.use_setup(PAM4_EXAMPLES[0][1])
    win.load_settings(path)
    assert _height(page) == height and page.dfe_auto.isChecked() and page.shown_stage == "DFE"
    assert not win.undo_history.has_unsaved_changes()


@pytest.mark.parametrize("stage", ["tx", "channel", "noise", "ctle", "dfe"])
def test_all_settings_of_a_stage_are_shown(page, stage):
    page.more_buttons[stage].click()
    QApplication.processEvents()
    assert [key for key, panel in page.controls.panels.items() if panel.isVisible()] == [stage]
    assert page.controls.panels[stage].findChildren(QSlider)[0].isVisible()
    page.more_buttons[stage].click()
    assert not page.settings_panel.isVisible()


def test_the_wheel_does_not_change_a_knob(win, page):
    for knob in (page.loss_knob, page.adc_knob):
        assert win.wheel_guard.eventFilter(knob.slider, QEvent(QEvent.Wheel))


# ---------- Texts ----------

def _texts(value):
    if isinstance(value, dict):
        value = tuple(value.values())
    return [value] if isinstance(value, str) else [text for part in value for text in _texts(part)]


def test_every_text_has_a_translation():
    # The symbol is a label of an axis, which stays English.
    texts = [text for name, value in vars(PAM4_TEXTS).items() if name != "symbol" for text in _texts(value)]
    texts += [text for lesson in PAM4_LESSONS for text in (lesson.title, lesson.task, lesson.result)]
    assert [text for text in texts if text not in CHINESE_TEXTS] == []


def test_the_language_can_change_at_any_time(page):
    set_language(CHINESE)
    assert "三個眼" in page.lesson_strip.label.text()
    assert "symbol" in page.bit_plot.plotItem.titleLabel.text and "看" in page.bit_plot.plotItem.titleLabel.text
    set_language("en")
    assert "three eyes" in page.lesson_strip.label.text()


def test_every_control_has_an_explanation(win):
    controls = [widget for kind in (QPushButton, QSlider, QComboBox) for widget in win.pam4_tab.findChildren(kind)]
    controls += win.toolbars.widget(1).findChildren(QPushButton)
    assert [widget.text() if isinstance(widget, QPushButton) else widget for widget in controls
            if not english_tip(widget) and widget.isEnabled() and widget.text() != "Reset Zoom"] == []


def test_the_guide_has_only_what_can_be_reached(win):
    sections = dict(win.help_window.sections)
    assert {"NRZ Screen", "PAM4 Screen", "PAM4: Reset"} <= set(sections) and "PAM4: Status Panel" not in sections
    names = [name for name, _text in sections["PAM4: Differences from NRZ"]]
    assert "PAM4 Eye Mode" not in names and "RX Eye/Wave View" not in names and "DFE Taps" in names


def test_the_usual_arrangement_still_has_all_settings():
    window = PCIeTxEqSimulator()
    window.tabs.setCurrentWidget(window.pam4_tab)
    window.show()
    for widget in (
        window.gen6_preset_combo, window.pam4_eye_mode_combo, window.pam4_rx_view_combo, window.pam4_tap_count_combo,
        window.pam4_channel_menu, window.pam4_crosstalk_menu, window.pam4_status_panel,
    ):
        assert widget.isVisible()
    assert window.pam4_rx_stage() == "Channel" and "PAM4: Status Panel" in dict(window.help_window.sections)
    window.close()
