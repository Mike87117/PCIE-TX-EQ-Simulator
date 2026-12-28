"""The signal chain at the top of the NRZ tab, the controls of its stages, and what is next to them."""

import pytest
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.gui.choice_buttons import ChoiceButtons
from pcie_eq.gui.signal_chain import SignalChain
from pcie_eq.pipeline import run_simulation

STAGES = ["tx", "channel", "noise", "ctle", "dfe"]


@pytest.fixture
def make_window():
    windows = []

    def make():
        window = PCIeTxEqSimulator()
        windows.append(window)
        window.show()
        QApplication.processEvents()
        return window

    yield make
    for window in windows:
        window.close()


@pytest.fixture
def win(make_window):
    return make_window()


def _visible(win):
    return [key for key, panel in win.signal_chain.panels.items() if panel.isVisible()]


# ---------- Stages ----------

def test_a_click_shows_the_controls_of_a_stage_only(win):
    assert list(win.signal_chain.panels) == STAGES and _visible(win) == ["tx"]
    controls = {
        "tx": win.slider_cp1["slider"], "channel": win.channel_menu, "noise": win.slider_noise["slider"],
        "ctle": win.ctle_menu, "dfe": win.slider_dfe1["slider"],
    }
    for stage, button in win.signal_chain.buttons.items():
        QTest.mouseClick(button, Qt.LeftButton)
        assert win.signal_chain.selected() == stage and _visible(win) == [stage]
        assert [name for name, control in controls.items() if control.isVisible()] == [stage]


def test_selecting_a_stage_changes_no_setting_and_no_view(win):
    win.btn_auto_dfe.click()
    config, view, summaries = win.nrz_config(), win.rx_view_mode, win.describe_stages()
    win.undo_history.mark_saved()
    for stage in STAGES:
        win.signal_chain.select(stage)
    assert win.rx_view_mode == view and win.describe_stages() == summaries
    assert win.nrz_config().dfe_taps == config.dfe_taps and not win.undo_history.has_unsaved_changes()


def test_a_pinned_stage_stays_and_is_kept_for_the_next_start(win, make_window):
    chain = win.signal_chain
    chain.panels["tx"].pin_button.click()
    chain.select("dfe")
    assert _visible(win) == ["tx", "dfe"]
    other = make_window()
    assert _visible(other) == ["tx"]
    other.signal_chain.select("ctle")
    assert _visible(other) == ["tx", "ctle"]
    chain.panels["tx"].pin_button.click()
    assert _visible(win) == ["dfe"]


def test_an_unknown_pinned_stage_is_ignored(win):
    from pcie_eq.gui.help_language import preferences

    preferences().setValue("test_pins", "gone,b")
    chain = SignalChain([("a", "A", "First."), ("b", "B", "Second.")], "test_pins")
    assert [key for key, panel in chain.panels.items() if not panel.isHidden()] == ["a", "b"]


def test_the_summaries_follow_the_settings(win):
    chain = win.signal_chain

    def shown():
        return [chain.summary(stage) for stage in STAGES]

    assert shown() == ["Custom, 1.5 / -3.5 dB", "Low-pass 0.080", "None", "Off", "0.500 UI, DFE off"]
    win.preset_combo.setCurrentText("Preset 4")
    win.channel_menu.combo.setCurrentText("Lossy Line")
    win.slider_noise["slider"].setValue(5)
    win.slider_dj["slider"].setValue(20)
    win.crosstalk_menu.combo.setCurrentIndex(1)
    win.slider_ctle["slider"].setValue(300)
    win.slider_dfe1["slider"].setValue(125)
    assert shown() == [
        "Preset 4, 0.0 / 0.0 dB", "Line, 15.0 dB", "Noise 0.005, DJ 0.020, Crosstalk 0.020", "Boost 0.300",
        "0.500 UI, DFE 0.12 / 0.00 / 0.00",
    ]
    win.ctle_menu.combo.setCurrentIndex(1)
    assert chain.summary("ctle") == "PCIe, Adc -6 dB"
    win.action_reset_all.trigger()
    assert shown()[1:] == ["Low-pass 0.080", "None", "Off", "0.500 UI, DFE off"]


@pytest.mark.parametrize("model", ["Low-pass + Reflection", "Custom Impulse (CSV)", "S-parameters (.s2p, .s4p)"])
def test_the_summary_says_when_the_low_pass_channel_is_used(win, model):
    """Without a file, the file models use it too."""
    win.channel_menu.combo.setCurrentText(model)
    assert win.signal_chain.summary("channel").startswith("Low-pass 0.080")
    assert not win.slider_alpha["widget"].isHidden()


def test_low_pass_alpha_is_shown_only_when_it_is_used(win):
    win.signal_chain.select("channel")
    assert win.slider_alpha["slider"].isVisible()
    win.channel_menu.combo.setCurrentText("Lossless")
    assert not win.slider_alpha["slider"].isVisible()


def test_a_long_summary_is_cut_off_and_does_not_widen_the_window(win):
    width = win.minimumSizeHint().width()
    summary = win.signal_chain.buttons["noise"].summary
    win.signal_chain.show_summary("noise", "Noise 0.005, " * 30)
    QApplication.processEvents()
    assert summary.text().endswith("…") and win.signal_chain.summary("noise") == "Noise 0.005, " * 30
    assert win.minimumSizeHint().width() == width


def test_an_outdated_auto_result_is_marked_on_its_stage(win):
    """The button that says so is hidden while another stage is selected."""
    summary = win.signal_chain.buttons["dfe"].summary
    win.btn_auto_phase.click()
    win.btn_auto_dfe.click()
    for hint in (win.phase_hint, win.dfe_hint):
        hint.check()
    before = win.dfe_hint.is_marked() or win.phase_hint.is_marked()
    assert bool(summary.property("marked")) == before
    win.slider_alpha["slider"].setValue(20)
    win.dfe_hint.check()
    assert win.dfe_hint.is_marked() and summary.property("marked")
    win.btn_auto_phase.click()
    win.btn_auto_dfe.click()
    for hint in (win.phase_hint, win.dfe_hint):
        hint.check()
    assert summary.property("marked") == (win.dfe_hint.is_marked() or win.phase_hint.is_marked())


def test_the_width_of_the_controls_fits_every_stage(win):
    win.resize(win.minimumSizeHint())
    for stage in STAGES:
        win.signal_chain.select(stage)
        QApplication.processEvents()
        area = win.chain_column.stages
        assert area.widget().width() <= area.viewport().width(), stage
        assert win.signal_chain.panels[stage].width() >= win.signal_chain.panels[stage].minimumSizeHint().width(), stage


def test_nothing_moves_when_another_stage_is_selected(win):
    win.resize(1700, 1200)
    places = set()
    for stage in STAGES:
        win.signal_chain.select(stage)
        QApplication.processEvents()
        panel = win.signal_chain.panels[stage]
        places.add(tuple(
            (widget.mapTo(win, QPoint()).x(), widget.mapTo(win, QPoint()).y(), widget.width(), widget.height())
            for widget in (panel, win.stage_chart, win.wave_plot, win.eye_plot, win.link_tools.parentWidget())
        ))
    assert len(places) == 1
    panel, chart, wave, eye, link = places.pop()
    # Two columns with straight edges: controls, chart and link on the left, the plots on the right.
    assert (panel[0], panel[2]) == (chart[0], chart[2]) == (link[0], link[2]) and (eye[0], eye[2]) == (wave[0], wave[2])
    assert panel[1] < chart[1] < link[1] and eye[1] < wave[1]
    assert link[1] + link[3] == wave[1] + wave[3]  # Both columns end at the same height.


def test_a_larger_window_gives_its_space_to_the_plots(win):
    win.resize(1280, 850)
    QApplication.processEvents()
    before = win.chain_column.width(), win.eye_plot.width(), win.link_panel.height(), win.stage_chart.height()
    win.resize(1900, 1100)
    QApplication.processEvents()
    after = win.chain_column.width(), win.eye_plot.width(), win.link_panel.height(), win.stage_chart.height()
    assert after[0] == before[0] and after[2] == before[2]
    assert after[1] >= before[1] and after[3] > before[3]


def test_the_selected_stage_is_visible_next_to_many_pinned_ones(win):
    for stage in ("tx", "channel", "noise"):
        win.signal_chain.panels[stage].pin_button.click()
    for stage in ("dfe", "tx"):
        win.signal_chain.select(stage)
        QTest.qWait(50)
        panel, viewport = win.signal_chain.panels[stage], win.chain_column.stages.viewport()
        assert 0 <= panel.mapTo(viewport, QPoint()).y() <= max(0, viewport.height() - panel.height()) + 1, stage


# ---------- Next to the controls ----------

def test_every_tool_button_opens_what_the_menu_opens(win, monkeypatch):
    opened = []
    names = {action.text().replace("&", "").removesuffix("...") for action in win.menuBar().actions()[2].menu().actions()}
    for name, button in win.tool_buttons.items():
        assert name in names and button.toolTip()
    # The rest belongs to the other tab, or changes how results are shown.
    assert names - set(win.tool_buttons) == {"", "Density Eye", "PAM4 Error Bursts", "Units and Eye Limits"}
    monkeypatch.setattr(win.nrz_tdr, "show_window", lambda: opened.append("tdr"))
    win.tool_buttons["Impedance Profile (TDR)"].click()
    assert opened == ["tdr"]


def test_the_functions_of_one_stage_are_shown_with_it(win):
    of_stage = {
        "tx": ["Compare Presets", "TX Tap Map"], "channel": ["Impedance Profile (TDR)"], "noise": ["Jitter Breakdown"],
        "ctle": [], "dfe": [],
    }
    of_link = ["Statistical Eye", "Find Best Equalization", "Compare with Reference", "Parameter Sweep", "Compare Data Rates"]
    for stage, expected in of_stage.items():
        win.signal_chain.select(stage)
        assert [name for name, button in win.tool_buttons.items() if button.isVisible()] == expected + of_link


def test_all_resets_are_in_one_menu(win):
    actions = [action for action in win.btn_reset.menu().actions() if not action.isSeparator()]
    assert [action.text() for action in actions] == ["Reset to TX EQ", "Reset Channel", "Reset RX EQ", "Reset All"]
    assert all(action.toolTip() != action.text() for action in actions)


def test_a_typed_value_is_kept_when_another_stage_is_selected(win):
    win.activateWindow()
    win.signal_chain.select("ctle")
    win.slider_ctle["edit"].setFocus()
    QApplication.processEvents()
    win.slider_ctle["edit"].setText("0.700")
    QTest.mouseClick(win.signal_chain.buttons["dfe"], Qt.LeftButton)
    assert win.ctle_boost_current == 0.7


def test_without_the_waveform_the_eye_is_larger_also_after_the_next_start(win, make_window):
    height = win.eye_plot.height()
    win.waveform_box.click()
    QApplication.processEvents()
    assert not win.wave_plot.isVisible() and win.eye_plot.height() > 1.3 * height
    other = make_window()
    assert not other.wave_plot.isVisible() and not other.waveform_box.isChecked()
    other.waveform_box.click()
    assert other.wave_plot.isVisible()


def test_wrong_bits_are_always_shown_as_the_receiver_decides_them(win):
    card = win.result_cards.cards["Wrong Bits"]
    assert card.isVisible() and card.value_label.text() == "0"
    win.slider_alpha["slider"].setValue(5)
    errors = run_simulation(win.nrz_config()).dfe_eye_metrics["error_count"]
    assert errors > 0 and card.value_label.text() == str(errors)


# ---------- Choice buttons ----------

def test_choice_buttons_work_like_a_combo_box():
    choice, seen = ChoiceButtons(["A", "B", "C"], "Choose."), []
    choice.currentIndexChanged.connect(seen.append)
    choice.buttons[1].click()
    choice.buttons[1].click()  # The same choice again is no change.
    choice.setCurrentText("C")
    choice.setCurrentText("missing")
    assert seen == [1, 2] and choice.currentText() == "C" and choice.currentIndex() == 2
    choice.blockSignals(True)
    choice.setCurrentIndex(0)
    choice.blockSignals(False)
    assert seen == [1, 2] and [button.isChecked() for button in choice.buttons] == [True, False, False]
    assert (choice.count(), choice.findText("B"), choice.findText("x"), choice.itemText(1)) == (3, 1, -1, "B")
