"""Undo and redo must return exactly to earlier settings."""

import json
from types import SimpleNamespace

import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from main import OverviewSimulator, PCIeTxEqSimulator
from pcie_eq.gui.channel_menu import CUSTOM, LOSSLESS, LOWPASS, REFLECTION, TOUCHSTONE
from pcie_eq.gui.settings_file import apply_settings, check_settings, collect_settings
from pcie_eq.undo_steps import differences
from test_settings_file import _write_s4p


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def win(qapp):
    window = PCIeTxEqSimulator()
    window.show()
    window.activateWindow()
    qapp.processEvents()
    yield window
    window.close()


def _shown(win):
    """The settings, and every value that the window shows for them."""
    settings = collect_settings(win)
    settings.pop("active_tab")
    status = [
        (label.text(), value.text())
        for items in (win.status_items, win.pam4_status_items) for label, value in items.values()
        if not label.isHidden()
    ]
    return settings, status


def _steps(tmp_path):
    csv = tmp_path / "channel.csv"
    csv.write_text("0.5\n0.3\n0.2\n")
    s4p = str(_write_s4p(tmp_path / "channel.s4p"))
    return {
        "nrz preset": lambda w: w.preset_combo.setCurrentText("Preset 7"),
        "nrz tap": lambda w: w.slider_cm1["slider"].setValue(-200),
        "nrz alpha": lambda w: w.slider_alpha["slider"].setValue(30),
        "nrz noise": lambda w: w.slider_noise["slider"].setValue(20),
        "nrz crosstalk": lambda w: (
            w.crosstalk_menu.combo.setCurrentIndex(1), w.crosstalk_menu.strength_row["slider"].setValue(50)
        ),
        "pam4 crosstalk": lambda w: w.pam4_crosstalk_menu.combo.setCurrentIndex(2),
        "nrz jitter": lambda w: w.slider_jitter["slider"].setValue(20),
        "nrz dj": lambda w: w.slider_dj["slider"].setValue(50),
        "pam4 dcd": lambda w: w.pam4_slider_dcd["slider"].setValue(50),
        "nrz pattern": lambda w: w.pattern_combo.setCurrentText("PRBS7"),
        "nrz waveform": lambda w: w.btn_new_wave.click(),
        "nrz phase": lambda w: w.slider_phase["slider"].setValue(20),
        "nrz ctle": lambda w: w.slider_ctle["slider"].setValue(400),
        "nrz reference ctle": lambda w: (
            w.ctle_menu.combo.setCurrentIndex(1), w.ctle_menu.adc_row["slider"].setValue(-9)
        ),
        "nrz reference rate": lambda w: (
            w.channel_menu.rate_combo.setCurrentText("32 GT/s"), w.ctle_menu.combo.setCurrentIndex(1),
            w.ctle_menu.adc_row["slider"].setValue(-15), w.channel_menu.rate_combo.setCurrentText("2.5 GT/s"),
        ),
        "nrz auto ctle": lambda w: (
            w.channel_menu.rate_combo.setCurrentText("32 GT/s"), w.ctle_menu.combo.setCurrentIndex(1),
            w.ctle_menu.auto_button.click(),
        ),
        "nrz dfe": lambda w: w.slider_dfe2["slider"].setValue(100),
        "nrz auto dfe": lambda w: w.btn_auto_dfe.click(),
        "nrz auto phase": lambda w: (w.slider_alpha["slider"].setValue(20), w.btn_auto_phase.click()),
        "nrz lossless": lambda w: w.channel_menu.combo.setCurrentText(LOSSLESS),
        "nrz reflection": lambda w: (
            w.channel_menu.combo.setCurrentText(REFLECTION), w.channel_menu.strength_row["slider"].setValue(-300)
        ),
        "nrz csv": lambda w: (w.channel_menu.combo.setCurrentText(CUSTOM), w.channel_menu.load_csv(str(csv))),
        "nrz s4p": lambda w: (
            w.channel_menu.combo.setCurrentText(TOUCHSTONE), w.channel_menu.load_sparameters(s4p),
            w.channel_menu.rate_combo.setCurrentText("8 GT/s"),
        ),
        "pam4 preset": lambda w: w.gen6_preset_combo.setCurrentText("Q5"),
        "pam4 tap": lambda w: w.pam4_slider_cm2["slider"].setValue(50),
        "pam4 alpha": lambda w: w.pam4_slider_alpha["slider"].setValue(200),
        "pam4 noise": lambda w: w.pam4_slider_noise["slider"].setValue(20),
        "pam4 waveform": lambda w: w.btn_pam4_new_wave.click(),
        "pam4 ctle": lambda w: w.pam4_slider_ctle["slider"].setValue(400),
        "pam4 reference ctle": lambda w: (
            w.pam4_ctle_menu.combo.setCurrentIndex(1), w.pam4_ctle_menu.adc_row["slider"].setValue(-9)
        ),
        "pam4 dfe": lambda w: w.pam4_slider_dfe[1]["slider"].setValue(100),
        "pam4 auto dfe": lambda w: w.btn_pam4_auto_dfe.click(),
        "pam4 s4p": lambda w: (
            w.pam4_channel_menu.combo.setCurrentText(TOUCHSTONE), w.pam4_channel_menu.load_sparameters(s4p)
        ),
    }


STEP_NAMES = [
    "nrz preset", "nrz tap", "nrz alpha", "nrz noise", "nrz jitter", "nrz dj", "pam4 dcd", "nrz crosstalk", "nrz pattern", "nrz waveform",
    "nrz phase", "pam4 crosstalk",
    "nrz ctle", "nrz reference ctle", "nrz reference rate", "nrz auto ctle", "nrz dfe", "nrz auto dfe", "nrz auto phase", "nrz lossless", "nrz reflection", "nrz csv", "nrz s4p",
    "pam4 preset", "pam4 tap", "pam4 alpha", "pam4 noise", "pam4 waveform", "pam4 ctle", "pam4 reference ctle", "pam4 dfe",
    "pam4 auto dfe", "pam4 s4p",
]


def _undo_all(win):
    count = 0
    while win.action_undo.isEnabled():
        win.action_undo.trigger()
        count += 1
    return count


@pytest.mark.parametrize("name", STEP_NAMES)
def test_every_change_can_be_undone_and_redone(win, tmp_path, name):
    before = _shown(win)
    assert not win.action_undo.isEnabled()
    _steps(tmp_path)[name](win)
    after = _shown(win)
    assert after[0] != before[0]

    count = _undo_all(win)
    assert _shown(win) == before
    for _ in range(count):
        win.action_redo.trigger()
    assert _shown(win) == after
    assert not win.action_redo.isEnabled()


def test_a_long_session_returns_through_the_same_states(win, tmp_path):
    seen = [_shown(win)]
    for step in _steps(tmp_path).values():
        win.undo_history._last_names.clear()
        step(win)
        if _shown(win) != seen[-1]:  # New bits, for example, need the Random pattern.
            seen.append(_shown(win))
    assert len(seen) > 20
    final = seen[-1]
    remaining = seen[:-1]
    count = 0
    while win.action_undo.isEnabled():
        win.action_undo.trigger()
        count += 1
        # A step may consist of several changes, so there are states in between.
        if remaining and _shown(win)[0] == remaining[-1][0]:
            assert _shown(win) == remaining.pop()
    assert not remaining
    for _ in range(count):
        win.action_redo.trigger()
    assert _shown(win) == final


@pytest.mark.parametrize("reset, change, value", [
    (lambda w: w.action_reset_all.trigger(), lambda w: w.slider_cm1["slider"].setValue(-123), lambda w: w.cm1_current),
    (lambda w: w.action_reset_channel.trigger(), lambda w: w.slider_alpha["slider"].setValue(20), lambda w: w.channel_alpha_current),
    (lambda w: w.action_reset_rx.trigger(), lambda w: w.slider_ctle["slider"].setValue(300), lambda w: w.ctle_boost_current),
    (lambda w: w.btn_pam4_reset_eq.click(), lambda w: w.pam4_slider_cm1["slider"].setValue(-100), lambda w: w.pam4_cm1_current),
])
def test_reset_right_after_a_change_is_its_own_step(win, reset, change, value):
    change(win)
    adjusted = value(win)
    reset(win)
    assert value(win) != adjusted
    win.action_undo.trigger()
    assert value(win) == adjusted


def _drag(slider, values):
    slider.setSliderDown(True)
    for value in values:
        slider.setValue(value)
    slider.setSliderDown(False)


@pytest.mark.parametrize("name", ["slider_alpha", "slider_cm1", "pam4_slider_alpha"])
def test_one_drag_is_one_step(win, name):
    slider = getattr(win, name)["slider"]
    start = slider.value()
    middle, end = ((-100, -290) if start < 0 else (100, 250))
    # The end pushes the other NRZ tap to its limit, which must not split the step.
    win.slider_cp1["slider"].setValue(-240)
    win.undo_history.start()
    steps = len(win.undo_history._undo)
    _drag(slider, range(start, middle, 1 if middle > start else -1))
    slider.setSliderDown(True)
    slider.setSliderDown(False)
    first = slider.value()
    assert len(win.undo_history._undo) == steps + 1
    _drag(slider, [middle, end])
    assert len(win.undo_history._undo) == steps + 2
    win.action_undo.trigger()
    assert slider.value() == first
    win.action_undo.trigger()
    assert slider.value() == start


@pytest.mark.parametrize("tab, name, values, others", [
    (0, "loss", (30, 28, 26), "sampling_phase_current"), (1, "pam4_slider_cm1", (-2, -4, -6), "pam4_dfe_taps_current"),
])
def test_what_follows_a_drag_belongs_to_its_step(tab, name, values, others):
    """Some redraws are left out while a slider is held, so other settings can follow only when it is released."""
    window = OverviewSimulator()
    window.tabs.setCurrentIndex(tab)
    window.show()
    window.pam4_page.dfe_auto.click()
    # Only the first change is drawn at once, as in a quick drag.
    turns = iter([True, False, False])
    window.realtime_eye_timer = window._pam4_timer = SimpleNamespace(hasExpired=lambda _ms: next(turns), restart=lambda: None)
    slider = window.nrz_page.loss_knob.slider if name == "loss" else getattr(window, name)["slider"]
    start, before = window.undo_history.current_state(), getattr(window, others)
    steps = len(window.undo_history._undo)
    _drag(slider, values)
    assert getattr(window, others) != before and len(window.undo_history._undo) == steps + 1
    QApplication.processEvents()
    after = window.undo_history.current_state()
    # A change without pressing anything is not a part of the drag any more.
    window.nrz_page.preset_knob.setCurrentIndex(3)
    assert len(window.undo_history._undo) == steps + 2
    window.action_undo.trigger()
    assert differences(after, window.undo_history.current_state()) == set()
    window.action_undo.trigger()
    assert differences(start, window.undo_history.current_state()) - {"auto_results"} == set()
    window.close()


def test_quick_key_presses_are_one_step_and_other_settings_are_not(win):
    slider = win.slider_alpha["slider"]
    slider.setFocus()
    for _ in range(5):
        QTest.keyClick(slider, Qt.Key_Right)
    win.slider_noise["slider"].setValue(10)
    win.action_undo.trigger()
    assert (win.noise_rms_current, slider.value()) == (0.0, 85)
    win.action_undo.trigger()
    assert slider.value() == 80


def test_looking_around_is_not_a_step_and_keeps_redo(win):
    win.slider_alpha["slider"].setValue(30)
    win.action_undo.trigger()
    win.rx_view_combo.setCurrentText("CTLE")
    win.pam4_eye_mode_combo.setCurrentIndex(1)
    win.tabs.setCurrentIndex(1)
    win.action_density_eye.toggle()
    assert not win.action_undo.isEnabled()
    win.action_redo.trigger()
    assert win.channel_alpha_current == 0.03


def test_a_new_change_ends_redo(win):
    win.slider_alpha["slider"].setValue(30)
    win.action_undo.trigger()
    win.slider_noise["slider"].setValue(10)
    assert not win.action_redo.isEnabled()


def test_undo_shows_the_tab_that_changed(win):
    win.slider_alpha["slider"].setValue(30)
    win.tabs.setCurrentIndex(1)
    win.pam4_slider_alpha["slider"].setValue(30)
    win.action_undo.trigger()
    assert win.tabs.currentWidget() is win.pam4_tab
    win.action_undo.trigger()
    assert win.tabs.currentWidget() is win.nrz_tab


def test_opening_a_settings_file_is_one_step(win):
    before = _shown(win)
    data = json.loads(json.dumps(collect_settings(win)))
    data["nrz"]["noise_rms"] = data["pam4"]["noise_rms"] = 0.05
    data["pam4"]["channel"]["model"] = LOSSLESS
    apply_settings(win, check_settings(data))
    after = _shown(win)
    win.action_undo.trigger()
    assert _shown(win) == before
    assert not win.action_undo.isEnabled()
    win.action_redo.trigger()
    assert _shown(win) == after


def test_a_kept_step_is_not_changed_by_later_edits(win):
    win.pam4_slider_dfe[0]["slider"].setValue(100)
    win.undo_history._last_names.clear()
    edit = win.pam4_slider_dfe[0]["edit"]
    edit.setText("0.2")
    edit.committed.emit()  # Changes the list of taps in place.
    assert win.pam4_dfe_taps_current[0] == 0.2
    win.action_undo.trigger()
    assert win.pam4_dfe_taps_current[0] == 0.1


def test_ctrl_z_in_a_box_undoes_typing_first_and_then_the_setting(win, qapp):
    edit = win.slider_alpha["edit"]
    edit.setFocus()
    edit.selectAll()
    QTest.keyClicks(edit, "0.05")
    QTest.keyClick(edit, Qt.Key_Z, Qt.ControlModifier)
    assert win.channel_alpha_current == 0.08
    assert edit.text() != "0.05"

    edit.selectAll()
    QTest.keyClicks(edit, "0.05")
    QTest.keyClick(edit, Qt.Key_Return)
    assert win.channel_alpha_current == 0.05
    QTest.keyClick(edit, Qt.Key_Z, Qt.ControlModifier)
    assert (win.channel_alpha_current, edit.text()) == (0.08, "0.080")
    QTest.keyClick(edit, Qt.Key_Y, Qt.ControlModifier)
    assert (win.channel_alpha_current, edit.text()) == (0.05, "0.050")


def test_the_menu_undoes_a_value_that_is_still_being_typed(win):
    edit = win.slider_alpha["edit"]
    edit.setFocus()
    edit.selectAll()
    QTest.keyClicks(edit, "0.05")
    win.undo_history.undo()
    assert (win.channel_alpha_current, edit.text()) == (0.08, "0.080")
    win.action_redo.trigger()
    assert win.channel_alpha_current == 0.05


def test_undo_waits_while_a_slider_is_held(win):
    slider = win.slider_alpha["slider"]
    slider.setSliderDown(True)
    slider.setValue(100)
    win.action_undo.trigger()
    assert win.channel_alpha_current == 0.1
    slider.setSliderDown(False)
    win.action_undo.trigger()
    assert win.channel_alpha_current == 0.08


def test_history_is_limited(win):
    for index in range(130):
        win.undo_history._last_names.clear()
        win.slider_alpha["slider"].setValue(100 + index)
    assert _undo_all(win) == 100


def test_loaded_file_stays_available_after_undo(win, tmp_path):
    path = str(_write_s4p(tmp_path / "channel.s4p"))
    win.channel_menu.combo.setCurrentText(TOUCHSTONE)
    win.channel_menu.load_sparameters(path)
    label, tip = win.channel_menu.s21_label.text(), win.channel_menu.s21_label.toolTip()
    win.action_reset_all.trigger()
    assert win.channel_menu.model == LOWPASS
    win.action_undo.trigger()
    assert win.channel_menu.model == TOUCHSTONE
    assert (win.channel_menu.s21_label.text(), win.channel_menu.s21_label.toolTip()) == (label, tip)


@pytest.mark.parametrize("compare, apply, preset, rows", [
    ("compare_presets_now", "apply_compared_preset", "current_preset", (2, 3)),
    ("compare_pam4_presets_now", "apply_compared_pam4_preset", "gen6_preset_current", (1, 2)),
])
def test_two_quick_clicks_in_a_preset_table_are_two_steps(win, compare, apply, preset, rows):
    _, results = getattr(win, compare)()
    before = getattr(win, preset)
    getattr(win, apply)(results[rows[0]])
    first = getattr(win, preset)
    getattr(win, apply)(results[rows[1]])
    win.action_undo.trigger()
    assert getattr(win, preset) == first != before
    win.action_undo.trigger()
    assert getattr(win, preset) == before
