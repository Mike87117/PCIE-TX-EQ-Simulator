"""The question and the answer at the top of each analysis window."""

import ast
import pathlib
import re
import time
from types import SimpleNamespace

import numpy as np
import pytest
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QAction, QDialog

from pcie_eq import window_answers
from pcie_eq.eye_units import EyeUnits
from pcie_eq.gui.answer_head import BAR_ROLE, AnswerHead
from pcie_eq.gui.help_language import CHINESE, set_language, translate
from pcie_eq.gui.overview import OverviewSimulator
from pcie_eq.gui.units import Units
from pcie_eq.help_zh import CHINESE_TEXTS
from pcie_eq.jitter_breakdown import BREAKDOWN
from pcie_eq.lessons import LESSONS, START, Setup
from pcie_eq.overview_texts import OVERVIEW_DETAILS, OVERVIEW_SETUP
from pcie_eq.preset_compare import SmallestOpening
from pcie_eq.statistical_eye import FLOOR, Opening
from pcie_eq.window_answers import (
    BAD, GOOD, PLAIN, QUESTIONS, READING_CLOSED, READING_CROSS, READING_REFERENCE, READING_TOO_SMALL, READINGS, WARNING,
    burst_answer, compare_answer, jitter_answer, map_answer, rate_answer, statistical_answer, sweep_answer, tdr_answer,
)

UNITS = EyeUnits("16 GT/s", True, 800.0, 15.0, 0.3)
GOOD_LINK = LESSONS[5].setup


@pytest.fixture
def win():
    window = OverviewSimulator()
    window.show()
    yield window
    window.close()


def _wait(window):
    end = time.monotonic() + 120
    while window.is_busy():
        assert time.monotonic() < end
        QTest.qWait(5)


def _text(answer):
    return answer.main.text()


# ---------- Texts ----------

def test_every_text_of_the_answers_has_a_chinese_one():
    tree = ast.parse(pathlib.Path(window_answers.__file__).read_text(encoding="utf-8"))
    called = [
        node.args[0].value for node in ast.walk(tree)
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_say" and isinstance(node.args[0], ast.Constant)
    ]
    durations = ["{} seconds", "{} minutes", "{} hours", "{} days"]
    texts = [
        *called, *durations, *QUESTIONS.values(), *OVERVIEW_SETUP.values(), READING_CROSS, READING_REFERENCE,
        READING_CLOSED, READING_TOO_SMALL,
        *(line for text in READINGS.values() for line in text.split("\n")),
        *(text for lines in OVERVIEW_DETAILS.values() for text in lines.values()),
    ]
    assert len(called) > 50 and [text for text in texts if text not in CHINESE_TEXTS] == []


def test_the_windows_do_not_name_a_menu_that_these_screens_do_not_have(win):
    for name in QUESTIONS:
        assert "RX Eye/Wave View" not in win.window_setup(name) + win.window_details(name), name


def test_the_order_of_the_parts_can_differ_in_chinese():
    set_language(CHINESE)
    phrase = window_answers.Phrase("About one wrong {} in {}", ("bit", window_answers.Phrase("{} hours", ("1.7",))))
    assert phrase.text(translate) == "大約每 1.7 小時讀錯 1 個 bit"
    assert phrase.text() == "About one wrong bit in 1.7 hours"


# ---------- Answers ----------

def _eye(rate, height=0.2, width=0.7, count=1):
    opening = Opening(0.0, height, width, rate)
    return SimpleNamespace(errors=[None] * count, opening=lambda _index, _target: opening)


@pytest.mark.parametrize("rate, height, state, text", [
    (FLOOR, 0.2, GOOD, "Almost never"),
    (1e-13, 0.2, GOOD, "About one wrong bit in 10 minutes"),
    (1e-13, 0.01, WARNING, "About one wrong bit in 10 minutes"),
    (1e-7, 0.0, BAD, "About 1,600 wrong bits in a second"),
    (0.11, 0.0, BAD, "About 1 of 9.1 bits is wrong"),
    (0.8, 0.0, BAD, "About 1 of 2 bits is wrong"),
])
def test_statistical_eye(rate, height, state, text):
    answer = statistical_answer(_eye(rate, height), False, 1e-12, "1e-12", UNITS)
    assert answer.state == state and _text(answer) == text


def test_a_warning_tells_what_is_missing():
    def notes(height, width):
        return [note.text() for note in statistical_answer(_eye(1e-13, height, width), False, 1e-12, "1e-12", UNITS).notes]

    assert notes(0.01, 0.7)[1:] == ["It is open, but not high enough: 15.0 mV are needed."]
    assert notes(0.2, 0.1)[1:] == ["It is open and high enough, but too narrow: 18.75 ps are needed."]
    assert notes(0.2, 0.7)[1:] == []


def test_the_end_of_what_can_be_calculated_is_not_shown_as_a_result():
    units = EyeUnits("64 GT/s", True, 800.0, 6.0, 0.1)

    def answer(*rates):
        openings = [Opening(0.0, 0.2, 0.7, rate) for rate in rates]
        return statistical_answer(SimpleNamespace(errors=rates, opening=lambda index, _: openings[index]), True, 1e-6, "1e-6", units)

    never = answer(FLOOR, FLOOR, FLOOR)
    assert _text(never) == "Almost never"
    assert never.notes[0].text() == "Less than one wrong symbol in 17 minutes. Anything rarer cannot be calculated."
    # An eye at the end of the calculation adds nothing to one that has a result.
    assert _text(answer(FLOOR, 2e-14, FLOOR)) == "About one wrong symbol in 26 minutes"


def test_the_errors_of_the_three_eyes_add_up():
    units = EyeUnits("64 GT/s", True, 800.0, 6.0, 0.1)
    answer = statistical_answer(_eye(1e-9, count=3), True, 1e-6, "1e-6", units)
    assert _text(answer) == "About 96 wrong symbols in a second" and answer.state == GOOD


@pytest.mark.parametrize("heights, current, state, text", [
    ([0.2, 0.2, 0.2, 0.2], 2, GOOD, "The eye is large enough at every value"),
    ([0.2, 0.2, 0.01, 0.0], 1, GOOD, "The eye is large enough up to 1 dB"),
    ([0.2, 0.2, 0.01, 0.0], 3, BAD, "The eye is large enough up to 1 dB"),
    ([0.2, 0.2, 0.01, 0.0], 2, WARNING, "The eye is large enough up to 1 dB"),
    ([0.0, 0.0, 0.2, 0.2], 3, GOOD, "The eye is large enough from 2 dB"),
    ([0.0, 0.2, 0.2, 0.0], 0, BAD, "The eye is large enough from 1 dB to 2 dB"),
    ([0.2, 0.0, 0.2, 0.0], 0, GOOD, "The eye is large enough at 2 of 4 values"),
    ([0.01, 0.01, 0.0, 0.0], 0, WARNING, "The eye is too small at every value"),
    ([0.0, 0.0, 0.0, 0.0], 0, BAD, "The eye is closed at every value"),
])
def test_sweep(heights, current, state, text):
    view = SimpleNamespace(values=np.arange(4), format=lambda value: f"{value} dB")
    points = [SimpleNamespace(opening=SmallestOpening(height, 0.7, 1e-14)) for height in heights]
    answer = sweep_answer(view, points, current, 1e-12, UNITS)
    assert (answer.state, _text(answer)) == (state, text)


@pytest.mark.parametrize("last_noise", [0.0, 0.01])
@pytest.mark.parametrize("heights, state, text", [
    ((0.2, 0.2, 0.0), GOOD, "Up to 16 GT/s. 32 GT/s is too fast for this line"),
    ((0.2, 0.2, 0.2), GOOD, "Every rate works, up to 32 GT/s"),
    ((0.0, 0.0, 0.0), BAD, "Not even 8 GT/s works on this line"),
    ((0.2, 0.01, 0.2), GOOD, "Only these work: 8 GT/s, 32 GT/s"),
])
def test_data_rates(heights, state, text, last_noise):
    cases = [
        SimpleNamespace(
            rate=rate, target=1e-12, config=SimpleNamespace(noise_rms=noise), is_beyond_model=False, is_too_much_jitter=False,
        )
        for rate, noise in (("8 GT/s", 0.01), ("16 GT/s", 0.02), ("32 GT/s", last_noise))
    ]
    results = {
        case.rate: SimpleNamespace(opening=SmallestOpening(height, 0.7, 1e-14)) for case, height in zip(cases, heights)
    }
    answer = rate_answer(cases, results, lambda _rate: UNITS)
    # A green answer would compare unlike rates.
    assert (answer.state, _text(answer)) == (WARNING if state == GOOD and last_noise == 0.0 else state, text)
    assert ("different tabs" in answer.notes[-1].text()) == (last_noise == 0.0)


def test_a_rate_that_was_not_calculated_is_not_too_fast():
    def answer(*heights):
        cases = [
            SimpleNamespace(
                rate=rate, target=1e-12, config=SimpleNamespace(noise_rms=0.0), is_beyond_model=height is None, is_too_much_jitter=False,
            ) for rate, height in zip(("8 GT/s", "16 GT/s", "32 GT/s"), heights)
        ]
        found = {
            case.rate: None if height is None else SimpleNamespace(opening=SmallestOpening(height, 0.7, 1e-14))
            for case, height in zip(cases, heights)
        }
        return rate_answer(cases, found, lambda _rate: UNITS)

    assert _text(answer(0.2, None, None)) == "These work: 8 GT/s"
    assert answer(0.2, None, None).notes[-1].text().startswith("Not calculated: 16 GT/s, 32 GT/s.")
    assert _text(answer(0.0, 0.0, None)) == "None of these work: 8 GT/s, 16 GT/s"
    assert answer(None, None, None).state == PLAIN


def test_without_a_size_nothing_is_called_large_enough():
    view = SimpleNamespace(values=np.arange(2), format=lambda value: f"{value} dB")
    points = [SimpleNamespace(opening=SmallestOpening(height, 0.01, 1e-14)) for height in (0.001, 0.0)]
    pam4, free = EyeUnits("64 GT/s", True, 800.0, 6.0, 0.1), EyeUnits("8 GT/s", True, 800.0)
    # Too small for the target of the limits, so a stricter one must not turn it green.
    assert sweep_answer(view, points, 0, 1e-6, pam4).state == WARNING
    strict = sweep_answer(view, points, 0, 1e-12, pam4)
    assert (strict.state, _text(strict)) == (PLAIN, "The eye is open up to 0 dB") and "error rate of 1e-6" in strict.notes[-1].text()
    without = sweep_answer(view, points, 0, 1e-12, free)
    assert (without.state, _text(without)) == (GOOD, "The eye is open up to 0 dB") and "8 GT/s" in without.notes[-1].text()


def test_a_relative_height_does_not_change_with_the_swing(monkeypatch):
    monkeypatch.setattr(window_answers, "changed_settings", lambda *_: [("Preset", "P4", "P5")])

    def answer(is_physical):
        before, after = (EyeUnits("16 GT/s", is_physical, swing, 15.0, 0.3) for swing in (800.0, 1000.0))
        measured = SimpleNamespace(eye=_eye(1e-14, 0.2))
        return _text(compare_answer((SimpleNamespace(units=before), measured), (None, measured), 1e-12, after))

    assert answer(False) == "The eye is as high as before" and answer(True) == "The eye is 20.0 mV higher"


def test_a_lower_eye_is_not_green_if_no_size_is_known(monkeypatch):
    monkeypatch.setattr(window_answers, "changed_settings", lambda *_: [("Preset", "P4", "P5")])
    free = EyeUnits("8 GT/s", True, 800.0)

    def answer(*heights):
        before, after = ((SimpleNamespace(units=free), SimpleNamespace(eye=_eye(1e-14, height))) for height in heights)
        return compare_answer(before, after, 1e-12, free).state

    assert answer(0.2, 0.1) == PLAIN and answer(0.1, 0.2) == GOOD


def test_a_kind_of_jitter_that_is_off_is_never_the_worst():
    config = SimpleNamespace(jitter_rms=0.0, jitter_dj=0.0, jitter_dcd=0.001)
    answer = jitter_answer(config, {kind: _eye(1e-14) for kind in BREAKDOWN}, 1e-12, UNITS)
    assert "duty cycle distortion (DCD)" in _text(answer)


def test_impedance():
    def answer(low, high, parts=()):
        return tdr_answer(SimpleNamespace(extremes=lambda: (low, high), delay_s=1e-9), 85.0, parts)

    assert _text(answer((84.0, 1e-10), (87.0, 5e-10))) == "Almost nowhere inside the line: the largest difference is 87 Ω"
    parts = [("Board", 0.4), ("Connector", 0.6), ("Card", 1.0)]
    assert _text(answer((60.0, 5e-10), (90.0, 1e-10), parts)) == "Mostly in Connector, 500 ps after the input: 60 Ω"
    assert _text(answer((60.0, 5e-10), (90.0, 1e-10))) == "Mostly 500 ps after the input: 60 Ω"
    assert tdr_answer(None, None, ()).has_nothing


@pytest.mark.parametrize("height, state", [(0.2, GOOD), (0.01, WARNING)])
def test_the_colors_mean_the_same_in_every_window(height, state, monkeypatch):
    monkeypatch.setattr(window_answers, "changed_settings", lambda *_: [("Preset", "P4", "P5")])
    opening = SmallestOpening(height, 0.7, 1e-14)
    view = SimpleNamespace(
        best=SimpleNamespace(openings={1e-12: opening}), height=lambda cell: cell.openings[1e-12].height, nearest_cell=lambda *_: None,
        taps_text=lambda _: "here", height_text=lambda _: "",
    )
    assert map_answer(view, (0.0, 0.0), 1e-12, UNITS).state == state
    config = SimpleNamespace(jitter_rms=0.01, jitter_dj=0.0, jitter_dcd=0.0)
    eyes = {kind: _eye(1e-14, height) for kind in BREAKDOWN}
    assert jitter_answer(config, eyes, 1e-12, UNITS).state == state
    # Even if the eye has become better or worse.
    for before in (0.0, 0.005, 0.5):
        sides = [
            (SimpleNamespace(units=UNITS), SimpleNamespace(eye=_eye(1e-14, size))) for size in (before, height)
        ]
        assert compare_answer(*sides, 1e-12, UNITS).state == state


def test_bursts():
    def answer(plain, precoded, ideal=(1, 1)):
        bursts = [SimpleNamespace(sizes=np.array(sizes, dtype=int)) for sizes in (plain, precoded, ideal)]
        return burst_answer(SimpleNamespace(symbols=1000, plain=bursts[0], precoded=bursts[1], ideal=bursts[2]))

    assert answer([], []).has_nothing
    many = answer([1, 3] * 100, [1] * 200)
    assert many.state == WARNING and _text(many) == "Yes: 2.00 wrong symbols each time, on average" and len(many.notes) == 2
    few = answer([1, 1], [2, 2])
    assert few.state == GOOD and "only 2 bursts" in few.notes[2].text()
    # Very frequent errors are close together also without the DFE.
    chance = answer([1, 3] * 100, [1] * 200, [1, 3] * 100)
    assert chance.state == GOOD and chance.notes[0].text() == "If the DFE did not pass errors on: 2.00."


# ---------- Windows ----------

@pytest.mark.parametrize("tab", [0, 1])
@pytest.mark.parametrize("name", QUESTIONS)
def test_every_window_begins_with_its_question(win, name, tab):
    win.tabs.setCurrentIndex(tab)
    next(action for action in win.findChildren(QAction) if action.text().replace("&", "").rstrip(".") == name).trigger()
    window = next(dialog for dialog in win.findChildren(QDialog) if dialog.isVisible())
    head = window.head
    assert window.layout().itemAt(0).widget() is head and head.question_label.text() == QUESTIONS[name]
    assert head.main_label.text() and head.setup_label.text() == win.window_setup(name)
    set_language(CHINESE)
    assert head.main_label.text() == head.answer.main.text(translate)
    assert re.search("[\u4e00-\u9fff]", head.main_label.text())


def test_the_answer_is_gray_while_it_belongs_to_former_settings(win):
    window = win.nrz_statistical
    win.nrz_page.use_setup(GOOD_LINK)
    window.show_window()
    _wait(window)
    ready = window.head.main_label.styleSheet()
    assert window.head.answer.state == GOOD
    win.nrz_page.use_setup(START)
    assert window.is_busy() and window.head.main_label.styleSheet() != ready
    _wait(window)
    assert window.head.answer.state == BAD


@pytest.mark.parametrize("tab, name", [
    (0, "nrz_jitter"), (1, "pam4_jitter"), (0, "nrz_tdr"), (1, "pam4_tdr"), (1, "pam4_error_bursts"),
])
def test_an_empty_window_offers_an_example_and_undo_goes_back(win, tab, name):
    win.tabs.setCurrentIndex(tab)
    window, before = getattr(win, name), win.undo_history.current_state()
    is_busy = getattr(window, "is_busy", lambda: False)
    window.show_window()
    while is_busy():
        QTest.qWait(5)
    head = window.head
    assert "Undo" in head.note_label.text()
    assert head.answer.has_nothing and head.example_button.isVisible() and not head.reading_label.isVisible()
    head.example_button.click()
    while is_busy():
        QTest.qWait(5)
    assert not head.answer.has_nothing and not head.example_button.isVisible() and head.reading_label.isVisible()
    assert head.answer.state in (GOOD, WARNING)
    win.undo_history.undo()
    assert win.undo_history.current_state() == before


def test_the_comparison_names_only_what_the_user_has_changed(win):
    window = win.nrz_compare
    window.show_window()
    _wait(window)
    assert window.head.answer.state == PLAIN
    win.nrz_page.on_auto_ctle()
    _wait(window)
    assert window.head.answer.state == GOOD and window.head.answer.notes[0].text() == "You have changed: CTLE."
    # The eye on the left is closed, so there is no pink line to explain.
    assert "pink" not in window.head.reading_label.text() and "cross" in window.head.reading_label.text()
    window.keep_current()
    assert "pink" in window.head.reading_label.text()
    win.nrz_page.use_setup(Setup(adc_db=-9, loss_db=22.0))
    _wait(window)
    assert window.head.answer.state in (WARNING, BAD) and "Channel" in window.head.answer.notes[0].text()


def test_presets_have_bars_and_hide_the_columns_for_experts(win):
    win.nrz_page.use_setup(GOOD_LINK)
    window = win.nrz_preset_table
    window.show_table()
    _wait(window)
    table = window.table
    bars = [table.item(row, 2).data(BAR_ROLE) for row in range(table.rowCount())]
    best = int(np.argmax(bars))
    assert max(bars) == 1.0 and min(bars) > 0.0 and table.item(best, 0).text().endswith("(best)")
    assert [table.isColumnHidden(column) for column in range(8)] == [False] * 4 + [True] * 4
    # The column of the DFE taps comes and goes with the DFE.
    window.columns_box.setChecked(True)
    win.nrz_page.on_dfe_off()
    _wait(window)
    win.nrz_page.use_setup(GOOD_LINK)
    window.columns_box.setChecked(False)
    _wait(window)
    assert [table.isColumnHidden(column) for column in range(8)] == [False] * 4 + [True] * 4
    table.cellClicked.emit(best, 0)
    _wait(window)
    assert window.head.answer.notes[0].text() == "You are using it already."


def test_the_sweep_begins_with_the_loss_and_marks_where_the_eye_is_too_small(win):
    win.nrz_page.use_setup(GOOD_LINK)
    window = win.nrz_sweep
    window.show_window()
    assert window.setting_combo.currentText() == "Line Loss"
    _wait(window)
    assert "up to" in window.head.main_label.text() and len(window.too_small) == 2
    start, end = window.too_small[0][1].getRegion()
    assert start > 20.0 and end > window.inputs.sweep.values[-1]
    window.setting_combo.setCurrentText("CTLE")
    _wait(window)
    assert not window.too_small


def test_the_tap_map_shows_the_state_of_its_best_cell(win):
    window = win.nrz_tap_map
    window.show_window()
    _wait(window)
    assert window.head.answer.state in (WARNING, BAD)
    win.nrz_page.use_setup(GOOD_LINK)
    _wait(window)
    # It has no widths, so it must not say that the eye is too narrow.
    assert window.head.answer.state == GOOD and "Best at" in window.head.main_label.text()


def test_the_menu_ends_with_what_is_only_for_experts(win):
    for page in win.pages:
        groups, actions = [[]], page.controls.analysis_actions
        for action in actions:
            groups.append([]) if action is None else groups[-1].append(action)
        assert [len(group) for group in groups[:2]] == [3, 2]
        assert groups[0][0] is win.action_statistical_eye and win.action_tdr in groups[2] and win.action_jitter_breakdown in groups[2]


def test_an_outdated_search_does_not_claim_to_have_the_best_setting(win):
    win.nrz_page.use_setup(GOOD_LINK)
    window = win.nrz_eq_search
    window.show_window()
    _wait(window)
    assert "is the best" in window.head.main_label.text()
    win.nrz_page.use_setup(START)
    assert window.head.answer is window_answers.OUTDATED


def test_the_first_start_shows_mv_and_a_chosen_unit_is_kept(win):
    assert win.units.is_physical and "mV" in win.nrz_page.verdict.needed_label.text()
    win.units.use_physical(False)
    assert not Units(win).is_physical


def test_a_failed_calculation_does_not_go_on_calculating(win, monkeypatch):
    window = win.nrz_statistical

    def fail(_inputs):
        raise ValueError("broken")

    monkeypatch.setattr(window, "_calculate", fail)
    window.show_window()
    _wait(window)
    assert window.head.answer is window_answers.NO_ANSWER and "broken" in window.status.text()
    assert len(window.findChildren(AnswerHead)) == 1
    # Another target or unit calculates nothing.
    window.target_combo.setCurrentIndex(0)
    win.units.use_physical(False)
    assert not window.is_busy() and window.head.answer is window_answers.NO_ANSWER
    # A new attempt does, and it can succeed.
    monkeypatch.undo()
    window.update_now()
    assert window.head.answer == window_answers.waiting_answer()
    _wait(window)
    assert window.head.answer.state == BAD


def test_a_failed_search_stays_failed_in_another_unit(win, monkeypatch):
    def fail(*_):
        raise ValueError("broken")

    for name in ("eq_search_window", "rate_window"):
        monkeypatch.setattr(f"pcie_eq.gui.{name}.search_equalization", fail)
    for window in (win.nrz_eq_search, win.nrz_rates):
        window.show_window()
        _wait(window)
        win.units.use_physical(not win.units.is_physical)
        assert window.head.answer is window_answers.NO_ANSWER and "broken" in window.summary.text()


def test_failed_presets_are_not_called_closed(win, monkeypatch):
    def fail(_result):
        raise ValueError("broken")

    monkeypatch.setattr("pcie_eq.gui.preset_table.preset_statistical_eye", fail)
    window = win.nrz_preset_table
    window.show_table()
    _wait(window)
    assert window.head.answer is window_answers.NO_ANSWER


def test_a_failed_impedance_profile_does_not_call_the_line_even(win, monkeypatch):
    window = win.nrz_tdr
    window.show_window()
    window.head.example_button.click()
    monkeypatch.setattr("pcie_eq.gui.tdr_window.take_tdr", lambda *_: (None, "broken"))
    window.rise_combo.setCurrentIndex(1)
    assert window.head.answer is window_answers.NO_ANSWER and not window.head.example_button.isVisible()
    assert window.message.text() == "broken" and window.message.isVisible()


def test_the_cross_is_explained_while_only_the_reference_has_one(win):
    window = win.nrz_compare
    window.show_window()
    _wait(window)
    win.nrz_page.controls.channel_menu.rate_combo.setCurrentText("8 GT/s")
    _wait(window)
    assert not win.units.for_tab(False).has_limits and "cross" in window.head.reading_label.text()
    # It has become lower, and nobody knows whether that is enough.
    assert "lower" not in window.head.main_label.text() or window.head.answer.state == PLAIN
