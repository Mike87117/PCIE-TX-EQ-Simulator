"""Problems that a review of the whole program has found."""

import json
import time
from dataclasses import replace

import numpy as np
import pytest
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from pcie_eq import auto_advice, auto_tune
from pcie_eq.cascade import Cascade, Part, calculate_cascade, describe_loss, loss_frequency
from pcie_eq.crosstalk import NEAR_END, Crosstalk
from pcie_eq.gui import window as gui_window
from pcie_eq.gui.help_language import CHINESE, preferences, set_language
from pcie_eq.gui.overview import OverviewSimulator
from pcie_eq.impulse_csv import load_impulse_csv
from pcie_eq.lessons import LESSONS, PAM4_LESSONS, Setup, START
from pcie_eq.stage_eyes import is_in_use
from pcie_eq.tdr import calculate_tdr
from pcie_eq.touchstone import check_s21, load_touchstone
from pcie_eq.window_answers import PLAIN

OPEN = Setup(preset=5, adc_db=-9)


@pytest.fixture
def win():
    window = OverviewSimulator()
    window.show()
    yield window
    window.close()


def _wait(window):
    end = time.monotonic() + 90
    while window.is_busy():
        assert time.monotonic() < end
        QTest.qWait(5)


# ---------- Results ----------

def test_the_test_pattern_does_not_change_the_result(win):
    page, results = win.nrz_page, set()
    page.use_setup(OPEN)
    for index in range(win.pattern_combo.count()):
        win.pattern_combo.setCurrentIndex(index)
        results.add((win.sampling_phase_current, page.link_history.result.opening.height))
    win.btn_new_wave.click()
    results.add((win.sampling_phase_current, page.link_history.result.opening.height))
    assert len(results) == 1 and results.pop()[1] > 0.0


def test_the_usual_result_has_the_phase_of_the_first_random_bits(win):
    assert auto_tune.PHASE_TRAINING_SEED == gui_window.INITIAL_PATTERN_SEED
    assert np.array_equal(auto_tune.training_symbols("CTLE"), win.symbols)


def test_the_advice_for_the_phase_has_no_crosstalk(win, monkeypatch):
    win.nrz_page.use_setup(OPEN)
    config = replace(win.nrz_config(), crosstalk=Crosstalk(NEAR_END, 0.05), noise_rms=0.01, sampling_phase=3)
    seen, simulate = [], auto_advice.run_simulation
    monkeypatch.setattr(auto_advice, "run_simulation", lambda used: seen.append(used) or simulate(used))
    auto_advice.phase_advice(config, False, 20)
    assert seen and all(used.crosstalk is None and used.noise_rms == 0.0 for used in seen)


def test_the_advice_for_the_phase_does_not_depend_on_the_test_pattern(win):
    win.nrz_page.use_setup(replace(START, preset=4, loss_db=15.0))
    advice = set()
    for index in range(win.pattern_combo.count()):
        win.pattern_combo.setCurrentIndex(index)
        config = replace(win.nrz_config(), sampling_phase=0)
        advice.add(auto_advice.phase_advice(config, False, auto_tune.auto_sampling_phase(config)))
    assert len(advice) == 1 and None not in advice


# ---------- The cards ----------

@pytest.mark.parametrize("tab", [0, 1])
def test_the_channel_shows_the_loss_at_the_present_data_rate(win, tab):
    win.tabs.setCurrentIndex(tab)
    page = win.pages[tab]
    page.use_setup(page.start)
    menu = page.controls.channel_menu
    menu.combo.setCurrentText("Lossy Line")
    assert not page.loss_text.isVisible()
    menu.keep_box.click()
    assert not page.loss_text.isVisible()
    menu.rate_combo.setCurrentIndex(0 if menu.rate_combo.currentIndex() else 1)
    loss = menu.line_now()[0]
    assert abs(loss - menu.loss_db) > 1.0
    assert page.loss_text.isVisible()
    assert page.loss_text.text() == f"At {menu.rate}: {loss:.1f} dB"
    menu.keep_box.click()
    assert not page.loss_text.isVisible()


def test_the_loss_at_the_present_data_rate_is_translated(win):
    menu = win.channel_menu
    win.nrz_page.use_setup(START)
    menu.keep_box.click()
    menu.rate_combo.setCurrentText("32 GT/s")
    set_language(CHINESE)
    assert win.nrz_page.loss_text.text() == "在 32 GT/s 是 34.1 dB"
    set_language("en")
    assert win.nrz_page.loss_text.text() == "At 32 GT/s: 34.1 dB"


def test_a_reflection_and_the_present_loss_have_a_row_each(win):
    page, menu = win.nrz_page, win.channel_menu
    page.examples_button.menu().actions()[2].trigger()
    menu.keep_box.click()
    menu.rate_combo.setCurrentText("32 GT/s")
    assert page.loss_text.isVisible() and page.channel_text.isVisible()
    assert page.channel_text.text().startswith("Reflection") and "\n" not in page.channel_text.text()


@pytest.mark.parametrize("tab", [0, 1])
def test_the_left_end_of_adc_is_off_even_after_a_boost(win, tab):
    page = win.pages[tab]
    page.use_setup(page.start)
    page.set_setting("boost", 0.5)
    page.redraw()
    page.on_adc_knob(8)
    assert is_in_use(page.config())["CTLE"]
    page.on_adc_knob(-99)
    assert not is_in_use(page.config())["CTLE"] and page.adc_knob.isVisible() == (win.tabs.currentIndex() == tab)


# ---------- Parameter Sweep ----------

def test_the_sweep_tries_the_ctle_of_the_card_while_it_is_off(win):
    win.nrz_page.use_setup(START)
    window = win.nrz_sweep
    window.show_window()
    window.setting_combo.setCurrentIndex(window.setting_combo.findData("ctle"))
    _wait(window)
    assert window.inputs.sweep.configs[0].reference_ctle is not None
    assert max(point.opening.height for point in window.result[1e-12]) > 0.05
    assert window.head.answer.state == PLAIN and "Now it is off." in [note.text(str) for note in window.head.answer.notes]
    assert not any(marker.isVisible() for marker in window.markers) and "Current value: off" in window.summary.text()
    win.nrz_page.ctle_auto.click()
    _wait(window)
    assert all(marker.isVisible() and marker.value() == win.ctle_menu.adc_db for marker in window.markers)
    # Without a CTLE, another setting is still swept without one.
    win.nrz_page.ctle_off.click()
    window.setting_combo.setCurrentIndex(window.setting_combo.findData("noise"))
    _wait(window)
    assert not is_in_use(window.inputs.sweep.configs[0])["CTLE"]
    window.auto_ctle_box.setChecked(True)
    _wait(window)
    assert window.inputs.sweep.configs[0].reference_ctle is not None
    window.close()


def test_a_sweep_without_a_result_does_not_explain_the_picture(win):
    window = win.nrz_sweep
    window.show_window()
    _wait(window)
    shown = window.head.reading_label.text()
    window.setting_combo.setCurrentIndex(window.setting_combo.findData("crosstalk"))
    _wait(window)
    assert window.result is None and len(window.head.reading_label.text()) < len(shown)
    window.close()


# ---------- Lessons ----------

def test_undo_goes_back_to_the_lesson_of_the_settings(win):
    page = win.nrz_page
    strip = page.lesson_strip
    strip.go(4)
    strip.next_button.click()
    assert strip.index == 5 and not strip.is_done
    win.undo_history.undo()
    assert strip.index == 4 and not strip.is_done and page.preset() == LESSON_PRESET[4]
    win.undo_history.redo()
    assert strip.index == 5 and not strip.is_done and page.preset() == LESSON_PRESET[5]


LESSON_PRESET = {index: f"Preset {lesson.setup.preset}" for index, lesson in enumerate(LESSONS)}


def test_a_lesson_begins_again_after_changes_without_it(win):
    page, menu = win.nrz_page, win.channel_menu
    page.lesson_strip.close_button.click()
    menu.combo.setCurrentText("Lossless")
    assert not page.lesson_strip.is_done  # Nobody has done its task.
    page.lesson_button.click()
    assert menu.model == LESSONS[0].setup.model and page.loss_knob.isVisible() and not page.lesson_strip.is_done
    # Without a change it goes on, and the other tab does not count.
    page.loss_knob.slider.setValue(34)
    page.lesson_button.click()
    win.pam4_page.use_setup(PAM4_LESSONS[5].setup)
    page.lesson_button.click()
    assert menu.loss_db == 17.0


def test_a_settings_file_hides_the_lesson_and_shows_no_difference(win, tmp_path):
    page, path = win.nrz_page, tmp_path / "settings.json"
    page.use_setup(LESSONS[5].setup)
    win.save_settings(path)
    page.lesson_strip.go(0)
    win.load_settings(path)
    assert not page.lesson_strip.isVisible() and not page.lesson_strip.is_done
    assert page.link_history.before is None
    page.lesson_button.click()
    assert page.lesson_strip.isVisible() and page.preset() == LESSON_PRESET[0]


def test_a_wrong_settings_file_leaves_the_lesson_alone(win, tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError):
        win.load_settings(path)
    page = win.nrz_page
    assert page.lesson_strip.isVisible() and not page.lesson_strip.is_paused
    page.loss_knob.slider.setValue(20)
    assert page.lesson_strip.is_done


def test_undo_to_an_example_hides_the_lesson_again(win):
    page = win.nrz_page
    page.examples_button.menu().actions()[2].trigger()
    page.lesson_button.click()
    assert page.lesson_strip.isVisible()
    win.undo_history.undo()
    assert not page.lesson_strip.isVisible() and not page.lesson_strip.is_done


@pytest.mark.parametrize("tab", [0, 1])
def test_undo_shows_the_lesson_that_an_example_has_hidden(win, tmp_path, tab):
    win.tabs.setCurrentIndex(tab)
    page, history, path = win.pages[tab], win.undo_history, tmp_path / "settings.json"
    strip, example = page.lesson_strip, page.examples_button.menu().actions()[1]
    page.use_setup(page.lessons[4].setup)
    win.save_settings(path)
    strip.go(1)
    for begin in (example.trigger, lambda: win.load_settings(path)):
        begin()
        assert not strip.isVisible() and not page.lesson_button.isChecked()
        history.undo()
        assert strip.isVisible() and page.lesson_button.isChecked() and (strip.index, strip.is_done) == (1, False)
        history.redo()
        assert not strip.isVisible() and not page.lesson_button.isChecked()
        history.undo()
    example.trigger()
    page.lesson_button.click()
    history.undo()
    assert not strip.isVisible()
    history.redo()
    assert strip.isVisible() and strip.index == 1
    # What the user has hidden stays hidden.
    strip.close_button.click()
    example.trigger()
    history.undo()
    assert not strip.isVisible() and preferences().value(page.lesson_preference) == "hidden"


def test_undo_does_not_show_a_lesson_that_the_user_has_hidden(win):
    page = win.nrz_page
    page.loss_knob.slider.setValue(30)
    page.lesson_strip.close_button.click()
    win.undo_history.undo()
    page.examples_button.menu().actions()[1].trigger()
    win.undo_history.undo()
    assert not page.lesson_strip.isVisible() and not page.lesson_button.isChecked()


def test_a_lesson_stays_done_after_free_mode_and_undo(win):
    page = win.nrz_page
    page.loss_knob.slider.setValue(16)
    assert page.lesson_strip.is_done
    page.lesson_strip.close_button.click()
    page.loss_knob.slider.setValue(24)
    win.undo_history.undo()
    page.lesson_button.click()
    assert win.channel_menu.loss_db == 8.0 and page.lesson_strip.isVisible() and page.lesson_strip.is_done
    page.examples_button.menu().actions()[2].trigger()
    win.undo_history.undo()
    assert page.lesson_strip.isVisible() and page.lesson_strip.is_done


def test_undo_after_the_last_lesson_goes_back_to_the_one_before(win):
    page = win.nrz_page
    for _ in LESSONS:
        page.lesson_strip.next_button.click()
    assert not page.lesson_strip.isVisible()
    win.undo_history.undo()
    page.lesson_button.click()
    assert page.lesson_strip.index == len(LESSONS) - 2 and page.preset() == LESSON_PRESET[len(LESSONS) - 2]


def test_a_text_that_changes_while_it_is_hidden_is_not_cut_off(win):
    win.resize(1000, 850)
    label = win.nrz_page.lesson_strip.label
    QTest.qWait(20)
    short = label.height()
    win.tabs.setCurrentIndex(1)
    label.setText("many words " * 60)
    win.tabs.setCurrentIndex(0)
    QTest.qWait(20)
    assert label.height() >= label.heightForWidth(label.width()) > short


@pytest.mark.parametrize("tab", [0, 1])
def test_a_long_result_of_a_lesson_is_not_cut_off(win, tab):
    win.tabs.setCurrentIndex(tab)
    win.resize(1000, 850)
    strip = win.pages[tab].lesson_strip
    for index in range(6):
        strip.index, strip.is_done = index, True
        strip.show_text()
        QTest.qWait(20)
        assert strip.label.height() >= strip.label.heightForWidth(strip.label.width())
    assert win.minimumSizeHint().height() <= 700


# ---------- Files ----------

@pytest.mark.parametrize("symbols", ["0" * 512, "01" * 256])
def test_a_file_whose_pam4_data_lacks_levels(win, tmp_path, symbols):
    path = tmp_path / "settings.json"
    win.pam4_page.use_setup(PAM4_LESSONS[5].setup)
    win.save_settings(path)
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings["pam4"]["symbols"] = symbols
    path.write_text(json.dumps(settings), encoding="utf-8")
    win.load_settings(path)
    assert win.pam4_page._drawn[0].measured == 0 and win.pam4_page.link_history.result.opening.height > 0.0


def test_a_csv_file_whose_values_cancel_each_other(tmp_path):
    path = tmp_path / "zero.csv"
    path.write_text("0.000,0.5\n0.005,-0.5\n")
    with pytest.raises(ValueError, match="cancel each other"):
        load_impulse_csv(path)
    path.write_text("0.000,0.5\n0.005,-0.4\n")
    assert sum(load_impulse_csv(path).values) == pytest.approx(0.1)


@pytest.mark.parametrize("header, ohm", [
    ("[Number of Frequencies]\n12\n", 50.0), ("[Reference]\n42.5 42.5\n", 42.5), ("[Reference] 42.5\n42.5\n", 42.5),
])
def test_a_header_value_on_its_own_line_is_not_the_resistance(tmp_path, header, ohm):
    path = tmp_path / "line.s2p"
    rows = "\n".join(f"{0.5 * step} 0 0 0.9 0 0.9 0 0 0" for step in range(1, 13))
    path.write_text(
        "[Version] 2.0\n# GHz S RI R 50\n[Number of Ports] 2\n[Two-Port Data Order] 21_12\n"
        f"{header}[Network Data]\n{rows}\n[End]\n"
    )
    assert load_touchstone(path).reference_ohm == pytest.approx(ohm)


@pytest.mark.parametrize("rise_s", [50e-12, 200e-12])
@pytest.mark.parametrize("delay_ps", [0.5, 1.0, 2.0, 3.0])
def test_the_impedance_of_a_very_short_channel(delay_ps, rise_s):
    result = calculate_tdr(calculate_cascade(Cascade((Part("Short", 0.1, 85.0, delay_ps),), 16.0)), rise_s)
    for ohm, position in result.extremes():
        assert 80.0 < ohm < 90.0 and -rise_s <= position <= delay_ps * 1e-12 + rise_s


@pytest.mark.parametrize("step_ghz", [1.0, 2.0])
@pytest.mark.parametrize("rise_s", [50e-12, 100e-12, 200e-12])
def test_the_impedance_does_not_depend_on_the_frequency_step(step_ghz, rise_s):
    """A line of 75 ohm and 100 ps between ends of 50 ohm."""
    def impedance(step_hz):
        frequency = np.arange(round(40e9 / step_hz) + 1) * step_hz
        angle = 2j * np.pi * frequency * 100e-12
        total = 7500 * np.cosh(angle) + 8125 * np.sinh(angle)
        ends = 3125 * np.sinh(angle) / total
        result = calculate_tdr(check_s21(frequency, 7500 / total, reflections=((ends, ends),), reference_ohm=50.0), rise_s)
        return np.interp(np.linspace(-rise_s, 100e-12 + rise_s, 50), result.position_s, result.near_ohm)

    np.testing.assert_allclose(impedance(step_ghz * 1e9), impedance(50e6), atol=0.15)


def test_the_loss_of_a_file_that_ends_before_nyquist():
    frequency = np.arange(121) * 100e6
    gain = np.exp(-frequency / 12e9) * np.exp(-2j * np.pi * frequency * 100e-12)
    data = check_s21(frequency, gain, reflections=((0 * gain, 0 * gain),), reference_ohm=85.0)
    cascade = Cascade((Part("File", 0.0, 85.0, 0.0, data=data, file_name="a.s2p"), Part("Board", 5.0, 85.0, 100.0)), 8.0)
    assert loss_frequency(cascade, 8e9) == 8e9 and "at Nyquist (8 GHz):" in describe_loss(cascade, 8e9)[1]
    losses, text = describe_loss(cascade, 16e9)
    assert loss_frequency(cascade, 16e9) == 12e9 and losses == describe_loss(cascade, 12e9)[0]
    assert "at 12 GHz, where a file ends before Nyquist (16 GHz):" in text
    without = replace(cascade, parts=cascade.parts[1:])
    assert loss_frequency(without, 16e9) == 16e9


# ---------- Windows ----------

def test_the_map_says_that_the_present_setting_is_between_its_cells(win):
    win.nrz_page.use_setup(OPEN)
    window = win.nrz_tap_map
    window.show_window()
    _wait(window)

    def note():
        return window.head.answer.notes[-1].text(str)

    assert "ext to" in note()
    win.cm1_current, win.cp1_current = -0.1, -0.1
    win.nrz_page.redraw()
    _wait(window)
    assert note().startswith("At your present setting") or note() == "You are there already."
    window.close()


@pytest.mark.parametrize("taps", [(-0.19, -0.30), (-0.23, -0.26)])
def test_the_map_does_not_call_an_open_eye_at_the_limit_closed(win, taps):
    win.nrz_page.use_setup(replace(START, loss_db=8.0))
    win.cm1_current, win.cp1_current = taps
    win.nrz_page.redraw()
    assert win.nrz_page.link_history.result.opening.height > 0.0
    window = win.nrz_tap_map
    window.show_window()
    _wait(window)
    assert window.head.answer.notes[-1].text(str).startswith("Next to your present setting, it is ")
    assert "in the nearest cell" in window.summary.text()
    assert window._view.nearest_cell(-0.5, 0.0) is None
    window.close()


def test_compare_presets_is_gray_until_it_follows(win):
    table = win.nrz_preset_table
    table.show_table()
    _wait(table)
    assert not table.head._is_waiting
    table.schedule_update()
    assert table.head._is_waiting
    table.close()
    assert not table._timer.isActive()
    table.show_table()
    _wait(table)
    assert not table.head._is_waiting
    table.close()


def test_a_closed_window_calculates_nothing_more(win):
    window = win.nrz_statistical
    window.show_window()
    _wait(window)
    window.schedule_update()
    window.close()
    assert not window.is_busy()
    window.show_window()
    _wait(window)
    assert window.status.text() == "" and window.result is not None
    window.close()


def test_the_pam4_alpha_is_hidden_where_it_does_nothing(win):
    win.tabs.setCurrentIndex(1)
    page = win.pam4_page
    page.show_settings_of("channel")
    QApplication.processEvents()
    assert not win.pam4_slider_alpha["slider"].isVisible()
    win.pam4_channel_menu.combo.setCurrentText("Low-pass")
    assert win.pam4_slider_alpha["slider"].isVisible()


def test_the_details_of_the_bursts_are_not_far_from_the_answer(win):
    win.tabs.setCurrentIndex(1)
    win.pam4_page.use_setup(win.pam4_page.start)
    window = win.pam4_error_bursts
    window.show_window()
    _wait(window)
    assert window.head.answer.has_nothing
    QTest.qWait(30)
    assert window.summary.geometry().top() - window.head.geometry().bottom() < 120
    window.close()
