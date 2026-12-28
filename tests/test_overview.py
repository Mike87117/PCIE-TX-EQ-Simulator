"""The NRZ tab of the overview: all stages at once, the lessons, and Auto results that follow the settings."""

import time
from dataclasses import replace

import numpy as np
import pytest
from PyQt5.QtCore import QEvent, QPoint, Qt
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QComboBox, QLabel, QPushButton, QSlider, QStyle, QStyleOptionSlider

from pcie_eq.eq_search import search_equalization
from pcie_eq.gui.constants import MAX_EYE_TRACES, SPB
from pcie_eq.gui.help_language import CHINESE, english_tip, preferences, set_language, translate
from pcie_eq.gui.overview import OverviewSimulator
from pcie_eq.help_zh import CHINESE_TEXTS
from pcie_eq.lessons import EXAMPLES, LESSONS
from pcie_eq.link_result import last_stage
from pcie_eq.nrz_patterns import RANDOM_PATTERN
from pcie_eq.overview_texts import (
    BITS_TIP, BITS_TITLE, CAUSE_TIP, CAUSE_TITLE, KNOB_TIPS, LESSON_TIPS, OFF_TITLE, NARROW_RESULT_TITLES, PLOT_NAMES, RESET_TIPS, RESULT_TITLES, SENTENCES, TOOLBAR_TIPS, VERDICT_TIP,
)
from pcie_eq.pipeline import run_simulation
from pcie_eq.sampling import NRZ_WARMUP_SYMBOLS
from pcie_eq.stage_eyes import eye_traces, measure_stages, pick_range, receiver_waves
from pcie_eq.statistical_eye import calculate_statistical_eye

TARGET = 1e-12


@pytest.fixture
def win():
    window = OverviewSimulator()
    window.show()
    QApplication.processEvents()
    yield window
    window.close()


def _height(win):
    return win.nrz_page.link_history.result.opening.height


def _results(win):
    return [win.nrz_page.tiles[key].result_label.text() for key in ("channel", "ctle", "dfe")]


def _set_loss(win, loss_db):
    win.nrz_page.loss_knob.slider.setValue(round(2 * loss_db))


# ---------- Start ----------

def test_the_start_shows_a_closed_eye_and_the_first_lesson(win):
    assert (win.channel_menu.model, win.channel_menu.loss_db, win.current_preset) == ("Lossy Line", 20.0, "Preset 4")
    assert _results(win) == ["Closed", "Off", "Off"]
    assert win.nrz_page.verdict.word_label.text() == "Closed"
    assert (win.nrz_page.lesson_strip.index, win.nrz_page.lesson_strip.is_done) == (0, False)
    assert not win.undo_history.can_undo and not win.undo_history.has_unsaved_changes()
    assert not win.nrz_page.settings_panel.isVisible()


def test_the_height_fits_on_a_small_screen(win):
    # The width depends on the font, which these tests do not have.
    assert win.minimumSizeHint().height() <= 680


# ---------- Lessons and examples ----------

def _do_task(win, index):
    if index == 0:
        _set_loss(win, 10)
    elif index == 1:
        win.nrz_page.preset_knob.setCurrentIndex(win.preset_combo.findText("Preset 10"))
    elif index == 2:
        win.nrz_page.ctle_auto.click()
    elif index == 3:
        win.nrz_page.dfe_auto.click()
    elif index == 4:
        win.nrz_page.noise_knob.slider.setValue(win.nrz_page.noise_knob.slider.maximum())
    else:
        win.nrz_page.preset_knob.setCurrentIndex(win.preset_combo.findText("Preset 6"))


@pytest.mark.parametrize("index", range(len(LESSONS)))
def test_every_lesson_begins_unfinished_and_can_be_finished(win, index):
    win.nrz_page.lesson_strip.go(index)
    assert not win.nrz_page.lesson_strip.is_done
    _do_task(win, index)
    assert win.nrz_page.lesson_strip.is_done


def test_the_lessons_show_what_they_say(win):
    strip = win.nrz_page.lesson_strip
    strip.go(1)
    _do_task(win, 1)
    assert win.nrz_page.verdict.word_label.text() == "Too small"
    strip.go(3)
    _do_task(win, 3)
    before, after = win.nrz_page.bit_plot.all_before.getData()[1], win.nrz_page.bit_plot.all_after.getData()[1]
    assert np.abs(before).min() < np.abs(after).min()
    strip.go(4)
    _do_task(win, 4)
    assert win.nrz_page.verdict.word_label.text() != "Open"


def test_the_first_picture_shows_a_single_bit_that_does_not_get_across(win):
    plot = win.nrz_page.bit_plot
    sent = win.symbols[plot.bits[:6]]
    assert list(sent) == [sent[0]] * 4 + [-sent[0], sent[0]]
    assert plot.marked_bit == plot.bits[4]
    assert plot.after.getData()[1][4] * -sent[0] < 0


def test_undo_returns_from_a_lesson(win):
    _set_loss(win, 7)
    win.nrz_page.lesson_strip.next_button.click()
    assert win.channel_menu.loss_db == 20.0
    win.undo_history.undo()
    assert win.channel_menu.loss_db == 7.0


def test_the_choice_to_hide_the_lesson_is_kept(win):
    win.nrz_page.lesson_strip.close_button.click()
    assert not win.nrz_page.lesson_strip.isVisible() and not win.nrz_page.lesson_button.isChecked()
    assert preferences().value("nrz_lesson") == "hidden"
    other = OverviewSimulator()
    other.show()
    assert not other.nrz_page.lesson_strip.isVisible()
    other.close()


@pytest.mark.parametrize("setup", [setup for _, setup in EXAMPLES])
def test_examples(win, setup):
    win.nrz_page.use_setup(setup)
    assert (win.channel_menu.model, win.channel_menu.loss_db) == (setup.model, setup.loss_db)


def test_a_new_lesson_shows_no_difference_but_a_change_does(win):
    win.nrz_page.lesson_strip.go(4)
    assert win.nrz_page.verdict.change_label.text() == ""
    win.nrz_page.dfe_off.click()
    assert win.nrz_page.verdict.change_label.text().startswith("-")


def test_a_lesson_uses_random_bits(win):
    win.pattern_combo.setCurrentIndex(1)
    assert win.pattern_combo.currentText() != RANDOM_PATTERN
    win.nrz_page.lesson_strip.next_button.click()
    assert win.pattern_combo.currentText() == RANDOM_PATTERN


def test_the_lessons_can_start_again_after_the_last_one(win):
    strip = win.nrz_page.lesson_strip
    strip.go(len(LESSONS) - 1)
    assert strip.next_button.text() == "Finish"
    strip.next_button.click()
    assert not strip.isVisible()
    win.nrz_page.lesson_button.click()
    assert strip.isVisible() and strip.index == 0 and not strip.back_button.isEnabled()
    assert strip.next_button.text() == "Next" and strip.label.text().startswith("1 /")


def test_resets_are_one_step_and_return_to_the_start(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    height = _height(win)
    for reset in (win.on_reset_all, win.on_reset_channel, win.on_reset_rx):
        win.nrz_page.use_setup(LESSONS[4].setup)
        win.nrz_page.noise_knob.slider.setValue(5)
        before = _height(win)
        win.undo_history.begin_step()
        reset()
        assert (win.channel_menu.model, win.channel_menu.loss_db) == ("Lossy Line", 20.0)
        win.undo_history.undo()
        assert _height(win) == before != height


def test_a_closed_eye_shows_its_error_rate(win):
    _set_loss(win, 16)
    text = win.nrz_page.verdict.change_label.text()
    assert text.startswith("Error rate ") and "was" in text


# ---------- Following ----------

def test_the_phase_and_the_taps_follow_until_they_are_set_by_hand(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    phase, taps = win.sampling_phase_current, win.nrz_config().dfe_taps
    _set_loss(win, 26)
    assert win.sampling_phase_current != phase and win.nrz_config().dfe_taps != taps
    assert win.nrz_page.dfe_auto.isChecked()
    win.nrz_page.tap_knob.slider.setValue(30)
    assert not win.nrz_page.dfe_auto.isChecked()
    _set_loss(win, 20)
    assert win.dfe_tap1_current == 0.03
    assert win.phase_hint.is_auto_result()


def test_auto_goes_on_after_undo(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    before = _height(win)
    _set_loss(win, 26)
    win.undo_history.undo()
    assert _height(win) == before and win.nrz_page.dfe_auto.isChecked()


def test_auto_goes_on_after_opening_a_file(win, tmp_path):
    win.nrz_page.use_setup(LESSONS[4].setup)
    height, path = _height(win), tmp_path / "settings.json"
    win.save_settings(path)
    win.on_reset_all()
    assert _height(win) == 0.0
    win.load_settings(path)
    assert _height(win) == height and win.nrz_page.dfe_auto.isChecked() and win.phase_hint.is_auto_result()
    assert not win.undo_history.has_unsaved_changes()


def test_switching_stages_off(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    win.nrz_page.dfe_off.click()
    assert _results(win)[2] == "Off" and _results(win)[1] not in ("Off", "Closed")
    win.nrz_page.ctle_off.click()
    assert _results(win) == ["Closed", "Off", "Off"]


@pytest.mark.parametrize("preset", range(11))
def test_the_transmitted_wave_is_never_cut_off(win, preset):
    win.nrz_page.preset_knob.setCurrentIndex(win.preset_combo.findText(f"Preset {preset}"))
    tile = win.nrz_page.tiles["tx"]
    assert np.abs(tile.curve.getData()[1]).max() < tile.plot.viewRange()[1][1] == pytest.approx(1.6)


# ---------- Controls ----------

def test_a_drag_is_one_step(win):
    slider = win.nrz_page.loss_knob.slider
    slider.setSliderDown(True)
    for value in (30, 28, 26):
        slider.setValue(value)
    slider.setSliderDown(False)
    assert win.channel_menu.loss_db == 13.0
    win.undo_history.undo()
    assert win.channel_menu.loss_db == 20.0


def test_the_adc_knob_switches_the_ctle_on(win):
    win.nrz_page.adc_knob.slider.setValue(9)
    assert win.ctle_menu.is_reference and win.ctle_menu.adc_db == -9


def test_the_left_end_of_the_adc_knob_is_off(win):
    slider = win.nrz_page.adc_knob.slider
    slider.setValue(slider.minimum() + 1)
    assert win.ctle_menu.is_reference and _results(win)[1] != "Off"
    slider.setValue(slider.minimum())
    assert not win.ctle_menu.is_reference and _results(win)[1] == "Off"


def test_the_search_uses_the_reference_ctle_while_the_ctle_is_off(win):
    assert win.nrz_config().reference_ctle is None
    assert win.nrz_search_config().reference_ctle is not None
    found = search_equalization(win.nrz_search_config(), 1e-12)[0]
    result, height = found.result, found.opening.height
    win.apply_found_eq(result)
    # The found CTLE is switched on, so that the link has the eye that the search has promised.
    assert win.is_found_eq_in_use(result) and _results(win)[1] != "Off"
    assert float(win.nrz_page.verdict.value_label.text()) == pytest.approx(height, abs=1e-4)
    win.nrz_page.on_ctle_off()
    win.slider_ctle["slider"].setValue(300)
    assert win.nrz_search_config().reference_ctle is None


def test_taps_set_by_hand_do_not_mark_the_automatic_phase(win):
    win.nrz_page.use_setup(LESSONS[3].setup)
    win.nrz_page.tap_knob.slider.setValue(100)
    assert win.phase_hint.is_auto_result()
    win.phase_hint.check()
    assert not win.phase_hint.is_marked()


def test_the_feature_guide_describes_this_screen(win):
    sections = dict(win.help_window.sections)
    assert "NRZ Screen" in sections and "Signal Chain" not in sections and "NRZ: Whole Link" not in sections
    set_language(CHINESE)
    for name, text in sections["NRZ Screen"]:
        assert translate(text) != text, name


# ---------- The shown stage ----------

def _selected(win):
    return [key for key, tile in win.nrz_page.tiles.items() if tile.property("selected")]


@pytest.mark.parametrize("key, stage", [("tx", "TX EQ"), ("channel", "Channel"), ("ctle", "CTLE"), ("dfe", "DFE")])
def test_a_click_on_a_tile_shows_its_stage(win, key, stage):
    win.nrz_page.use_setup(LESSONS[4].setup)
    result, steps = win.nrz_page.link_history.result, win.undo_history.nrz_steps
    for target in (win.nrz_page.tiles[key].plot.viewport(), win.nrz_page.tiles[key].title_label):
        win.nrz_page.show_stage("Channel" if stage != "Channel" else "DFE")
        QTest.mouseClick(target, Qt.LeftButton)
        assert win.nrz_page.shown_stage == stage and _selected(win) == [key]
        assert stage in win.nrz_page.bit_plot.plotItem.titleLabel.text
    # Neither the result nor the settings belong to what is shown.
    assert win.nrz_page.link_history.result is result and win.undo_history.nrz_steps == steps
    assert win.nrz_rx_stage() == "DFE" and "DFE" in win.nrz_page.verdict.name_label.text()


def test_the_eye_has_the_opening_of_the_shown_stage(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    for stage in ("CTLE", "DFE"):
        win.nrz_page.show_stage(stage)
        height = np.ptp(win.nrz_page.opening_marks.left.getData()[1])
        assert win.units.for_tab(False).voltage(height) == win.nrz_page.tiles[stage.lower()].result_label.text()
    win.nrz_page.show_stage("TX EQ")
    assert win.nrz_page.opening_marks.left.getData()[1] is None or not len(win.nrz_page.opening_marks.left.getData()[1])
    assert not win.nrz_page.contour_finder.is_busy() or win.nrz_page.contour_finder._wanted is None


def test_the_shown_stage_follows_only_changes_that_would_not_be_visible(win):
    win.nrz_page.ctle_auto.click()
    assert win.nrz_page.shown_stage == "CTLE"
    win.nrz_page.dfe_auto.click()
    assert win.nrz_page.shown_stage == "DFE"
    _set_loss(win, 22)
    assert win.nrz_page.shown_stage == "DFE"
    win.nrz_page.show_stage("Channel")
    _set_loss(win, 24)  # The automatic taps change too, but nobody has touched the DFE.
    assert win.nrz_page.shown_stage == "Channel"
    win.nrz_page.adc_knob.slider.setValue(8)
    assert win.nrz_page.shown_stage == "CTLE"
    win.nrz_page.dfe_off.click()
    assert win.nrz_page.shown_stage == "CTLE"
    win.nrz_page.ctle_off.click()
    assert win.nrz_page.shown_stage == "Channel"


def test_undo_does_not_leave_a_stage_that_is_off(win):
    win.nrz_page.dfe_auto.click()
    assert win.nrz_page.shown_stage == "DFE"
    win.undo_history.undo()
    assert win.nrz_page.shown_stage == "Channel"


def test_a_change_from_the_other_tab_reaches_both_plots(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    before = win.nrz_page.bit_plot.after.getData()[1]
    win.undo_history.begin_step()
    win.nrz_page.adc_knob.slider.setValue(6)
    win.tabs.setCurrentWidget(win.pam4_tab)
    win.undo_history.undo()
    assert win.tabs.currentWidget() is win.nrz_tab
    assert np.allclose(win.nrz_page.bit_plot.after.getData()[1], before)


def test_a_change_of_the_line_shows_the_channel_instead_of_the_transmitter(win):
    win.nrz_page.show_stage("TX EQ")
    win.nrz_page.preset_knob.setCurrentIndex(3)
    assert win.nrz_page.shown_stage == "TX EQ"
    _set_loss(win, 10)
    assert win.nrz_page.shown_stage == "Channel"


def _mouse(slider, kind, x):
    buttons = Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton
    button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
    QApplication.sendEvent(slider, QMouseEvent(kind, QPoint(x, slider.height() // 2), button, buttons, Qt.NoModifier))


def test_everything_is_up_to_date_after_a_quick_drag(win):
    slider, option = win.nrz_page.loss_knob.slider, QStyleOptionSlider()
    slider.initStyleOption(option)
    start = slider.style().subControlRect(QStyle.CC_Slider, option, QStyle.SC_SliderHandle, slider).center().x()
    _mouse(slider, QEvent.MouseButtonPress, start)
    for step in range(1, 11):
        _mouse(slider, QEvent.MouseMove, start - 4 * step)
    _mouse(slider, QEvent.MouseButtonRelease, start - 40)
    assert win.channel_menu.loss_db < 20.0
    assert win.nrz_page.loss_knob.value_label.text() == f"{win.channel_menu.loss_db:.1f} dB"
    assert win.nrz_page._drawn[0].config == win.nrz_config() and win.nrz_page._drawn[3] == MAX_EYE_TRACES
    win.undo_history.undo()
    assert win.channel_menu.loss_db == 20.0


def test_the_names_of_the_colors_fit_to_the_plots(win):
    def names(owner):
        return [label.text for _, label in owner.items]

    win.nrz_page.use_setup(LESSONS[4].setup)
    assert names(win.nrz_page.bit_plot.names)[:3] == ["Before", "Moved by the DFE", "After"]
    after_sample = win.nrz_page.bit_plot.names.items[2][0].item.scatter
    assert after_sample.opts["brush"].color().getRgb()[:3] == win.nrz_page.bit_plot.after.scatter.points()[0].brush().color().getRgb()[:3]
    marks = win.nrz_page.opening_marks._names
    assert "The marked bit" in names(marks)
    win.nrz_page.left_plot_actions["One Bit"].trigger()
    assert "The marked bit" not in names(marks) and names(marks)
    win.nrz_page.left_plot_actions["Bit by Bit"].trigger()
    win.nrz_page.use_setup(LESSONS[0].setup)
    _set_loss(win, 15)
    has_wrong = win.eye_metrics["error_count"] > 0
    assert ("Wrong side" in names(win.nrz_page.bit_plot.names)) == has_wrong


def test_the_waveform_for_a_report_is_up_to_date(win):
    before = win.ch_curve.getData()[1]
    _set_loss(win, 8)
    assert not np.array_equal(win.ch_curve.getData()[1], before)
    # The picture is made while the plot is hidden, and must not disturb the visible ones.
    sizes = win.nrz_page.bit_plot.size(), win.eye_plot.size()
    assert win.wave_plot.grab().width() >= 900
    QApplication.processEvents()
    assert (win.nrz_page.bit_plot.size(), win.eye_plot.size()) == sizes


def test_the_title_of_the_eye_fits_beside_the_settings(win):
    win.nrz_page.show_stage("Channel")
    win.nrz_page.more_buttons["channel"].click()
    assert win.eye_plot.plotItem.titleLabel.text == "Eye after the Channel"
    win.nrz_page.show_settings_of(None)
    assert win.eye_plot.plotItem.titleLabel.text.startswith("All bits")


def test_the_density_does_not_join_the_steps_of_the_dfe(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    win.action_density_eye.setChecked(True)
    assert not win.eye_density.isVisible() and win.eye_curve.isVisible()
    win.nrz_page.show_stage("CTLE")
    assert win.eye_density.isVisible() and not win.eye_curve.isVisible()


def test_a_stage_that_is_off_can_be_shown(win):
    win.nrz_page.show_stage("CTLE")
    assert "off" in win.nrz_page.bit_plot.plotItem.titleLabel.text


def test_the_dfe_shows_each_sample_before_and_after(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    plot, result = win.nrz_page.bit_plot, run_simulation(win.nrz_config())
    assert np.allclose(plot.before.getData()[1], result.dfe_input_samples[plot.bits])
    assert np.allclose(plot.after.getData()[1], result.dfe_corrected_samples[plot.bits])
    assert np.allclose(plot.all_after.getData()[1], result.dfe_corrected_samples[NRZ_WARMUP_SYMBOLS:])


def test_both_large_plots_have_the_same_voltages(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    for stage in ("TX EQ", "Channel", "CTLE", "DFE"):
        win.nrz_page.show_stage(stage)
        assert np.allclose(win.nrz_page.bit_plot.viewRange()[1], win.eye_plot.viewRange()[1])


def test_the_mouse_marks_a_bit_in_both_plots(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    plot, wave = win.nrz_page.bit_plot, win.nrz_page._drawn[1]["DFE"]
    worst = plot.marked_bit
    for position in range(plot.bits.size):
        plot._hover(position)
        times, trace = win.nrz_page.opening_marks.marked.getData()
        at_sample = trace[np.isclose(times, 1.0)]
        assert at_sample == wave[plot.bits[position] * SPB + win.sampling_phase_current]
    plot._hover(plot.bits.size + 1)
    assert plot.marked_bit == worst


def test_a_narrow_plot_shows_fewer_bits(win):
    win.resize(1280, 800)
    QApplication.processEvents()
    many = win.nrz_page.bit_plot.bits.size
    win.nrz_page.bit_plot.setFixedWidth(300)
    QApplication.processEvents()
    assert win.nrz_page.bit_plot.bits.size < many
    assert not win.nrz_page.bit_plot.separator.isVisible()


def test_the_scale_stays_when_the_signal_becomes_smaller(win):
    end = win.eye_plot.viewRange()[1][1]
    win.nrz_page.preset_knob.setCurrentIndex(win.preset_combo.findText("Preset 10"))
    assert win.eye_plot.viewRange()[1][1] == end
    win.nrz_page.show_stage("Channel")
    assert win.eye_plot.viewRange()[1][1] < end


@pytest.mark.parametrize("index", range(6))
def test_every_test_pattern_can_be_shown(win, index):
    win.pattern_combo.setCurrentIndex(index % win.pattern_combo.count())
    for stage in ("TX EQ", "Channel", "CTLE", "DFE"):
        win.nrz_page.show_stage(stage)
        assert win.nrz_page.bit_plot.bits.size > 0


def test_other_channel_models_have_their_own_knob(win):
    assert win.nrz_page.loss_knob.isVisible() and not win.nrz_page.alpha_knob.isVisible()
    win.channel_menu.combo.setCurrentText("Low-pass")
    assert win.nrz_page.alpha_knob.isVisible() and not win.nrz_page.loss_knob.isVisible()
    win.channel_menu.combo.setCurrentText("Lossless")
    assert win.nrz_page.channel_text.isVisible() and not win.nrz_page.alpha_knob.isVisible()


def test_more_shows_the_settings_of_one_stage(win):
    for key, button in win.nrz_page.more_buttons.items():
        button.click()
        assert win.nrz_page.settings_panel.isVisible() and win.signal_chain.panels[key].isVisible()
        assert [name for name, other in win.nrz_page.more_buttons.items() if other.isChecked()] == [key]
    button.click()
    assert not win.nrz_page.settings_panel.isVisible()


def test_each_tab_has_its_own_toolbar(win):
    for page, other in (win.pages, win.pages[::-1]):
        win.tabs.setCurrentIndex(win.pages.index(page))
        assert page.lesson_button.isVisible() and page.find_button.isVisible()
        assert not other.lesson_button.isVisible()


@pytest.mark.parametrize("index", [0, 1])
def test_the_eye_fits_beside_the_settings(win, index):
    """A long title once kept the plot wide, so that its right half was cut off."""
    win.resize(1280, 850)
    win.tabs.setCurrentIndex(index)
    page = win.pages[index]
    for stage in ("dfe", None, "ctle"):
        page.show_settings_of(stage)
        QApplication.processEvents()
        for plot in (page.bit_plot, page.controls.eye_plot):
            assert plot.plotItem.width() <= plot.width() + 1


def test_a_long_title_stays_inside_of_the_plot(win):
    win.pam4_page.show_settings_of("channel")
    plot = win.pam4_page.bit_plot
    label, room = plot.plotItem.titleLabel, plot.width()

    def place(title):
        plot.setTitle(title)
        QApplication.processEvents()
        assert plot.plotItem.width() <= room + 1
        text = label.item.mapRectToScene(label.item.boundingRect())
        return text.left(), text.right()

    short = place("i")
    letters = 1
    while place("i" * letters)[1] - place("i" * letters)[0] < 0.95 * room:
        letters += 1
    left, right = place("i" * letters)  # Longer than the space between the axes, but not than the plot.
    assert left >= -1 and right <= room + 1
    assert place("i" * 3 * letters)[0] == pytest.approx(0.0, abs=2.0)  # At least its beginning can be read.
    assert place("i") == pytest.approx(short)


@pytest.mark.parametrize("index", [0, 1])
def test_the_time_axis_of_the_eye_has_the_sample_at_zero(win, index):
    axis = win.pages[index].controls.eye_plot.getAxis("bottom")
    assert (1.0, "0") in axis._tickLevels[0]


def test_the_wheel_does_not_change_a_knob(win):
    for knob in (win.nrz_page.loss_knob, win.nrz_page.adc_knob):
        assert win.wheel_guard.eventFilter(knob.slider, QEvent(QEvent.Wheel))


def test_density_eye_and_waveform(win):
    win.action_density_eye.setChecked(True)
    assert win.eye_density.isVisible() and not win.eye_curve.isVisible()
    for name, plot in (("Waveform", win.wave_plot), ("One Bit", win.nrz_page.cause_chart), ("Bit by Bit", win.nrz_page.bit_plot)):
        win.nrz_page.left_plot_actions[name].trigger()
        assert [other for other in (win.wave_plot, win.nrz_page.cause_chart, win.nrz_page.bit_plot) if other.isVisible()] == [plot]
    assert win.eye_density.isVisible()
    win.nrz_page.show_stage("DFE")
    assert not win.eye_density.isVisible()  # The DFE is off.


def test_the_border_of_the_eye_appears_after_a_pause(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    end = time.monotonic() + 20
    while win.nrz_page.contour_finder.is_busy() and time.monotonic() < end:
        QApplication.processEvents()
    times, voltages = win.nrz_page.opening_marks.contour.getData()
    at_sample = voltages[np.isclose(times, 1.0)]
    assert np.ptp(at_sample) == pytest.approx(_height(win), rel=0.1)


# ---------- Calculation ----------

def test_the_tiles_have_the_heights_of_the_statistical_eye(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    config = win.nrz_config()
    found = measure_stages(config, TARGET, win.nrz_page.link_history.result.openings)
    for stage, (opening,) in found.items():
        exact = calculate_statistical_eye(config, stage, only_sampling_point=True).opening(0, TARGET)
        assert opening.height == exact.height
    assert last_stage(config) == "DFE" and list(found) == ["Channel", "CTLE", "DFE"]


def test_the_wave_after_the_dfe_is_exact_at_the_samples(win):
    win.nrz_page.use_setup(LESSONS[4].setup)
    config = replace(win.nrz_config(), noise_rms=0.0)
    result = run_simulation(config)
    wave = receiver_waves(result, config, config.sampling_phase)["DFE"]
    samples = wave[config.sampling_phase::SPB]
    size = min(samples.size, len(result.dfe_corrected_samples))
    assert np.allclose(samples[NRZ_WARMUP_SYMBOLS:size], result.dfe_corrected_samples[NRZ_WARMUP_SYMBOLS:size])


def test_traces_have_the_sample_in_the_middle():
    wave = np.zeros(100 * SPB)
    wave[5::SPB] = 1.0
    x, y = eye_traces(wave, 5, SPB, 10)
    assert set(x[y == 1.0]) == {0.0, 1.0, 2.0}


def test_a_range_does_not_flicker():
    end = pick_range(0.31)
    assert end == 0.4
    assert pick_range(0.2, end) == 0.4 and pick_range(0.1, end) == 0.1 and pick_range(0.5, end) == 0.55


# ---------- Texts ----------

def test_every_text_has_a_translation(win):
    texts = [*RESULT_TITLES, *NARROW_RESULT_TITLES, BITS_TIP, BITS_TITLE, OFF_TITLE, CAUSE_TIP, CAUSE_TITLE, VERDICT_TIP]
    for table in (KNOB_TIPS, LESSON_TIPS, PLOT_NAMES, RESET_TIPS, SENTENCES, TOOLBAR_TIPS):
        texts += table.values()
    texts += [text for lesson in LESSONS for text in (lesson.title, lesson.task, lesson.result)]
    assert [text for text in texts if text not in CHINESE_TEXTS] == []


def test_every_control_has_an_explanation(win):
    controls = [widget for kind in (QPushButton, QSlider, QComboBox) for widget in win.nrz_tab.findChildren(kind)]
    controls = [widget for widget in controls + win.toolbars.widget(0).findChildren(QPushButton) if widget.window() is win]
    assert [widget.text() if isinstance(widget, QPushButton) else widget for widget in controls
            if not english_tip(widget) and widget.isEnabled() and widget.text() != "Reset Zoom"] == []


def test_the_language_can_change_at_any_time(win):
    set_language(CHINESE)
    assert "眼圖" in win.nrz_page.lesson_strip.label.text()
    assert any("bit" in label.text() and "變化處" in label.text() for label in win.nrz_page.tiles["tx"].findChildren(QLabel))
    set_language("en")
    assert "closed" in win.nrz_page.lesson_strip.label.text()
