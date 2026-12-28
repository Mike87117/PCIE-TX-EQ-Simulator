"""The window must show the values in use, and react visibly to every control."""

import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QScrollArea, QToolTip

from main import PCIeTxEqSimulator
from pcie_eq.gui.channel_menu import REFLECTION

CHANNEL, CTLE, DFE = "Channel (Before RX EQ)", "CTLE", "DFE (Sample Margin)"


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def win(qapp):
    window = PCIeTxEqSimulator()
    window.show()
    qapp.processEvents()
    yield window
    window.close()


class Tab:
    """The receiver controls of one tab under common names."""

    def __init__(self, win, name):
        nrz = name == "NRZ"
        self.win, self.nrz = win, nrz
        win.tabs.setCurrentIndex(0 if nrz else 1)
        self.view = win.rx_view_combo if nrz else win.pam4_rx_view_combo
        self.ctle = win.slider_ctle if nrz else win.pam4_slider_ctle
        self.taps = [win.slider_dfe1, win.slider_dfe2, win.slider_dfe3] if nrz else win.pam4_slider_dfe
        self.alpha = win.slider_alpha if nrz else win.pam4_slider_alpha
        self.cm1 = win.slider_cm1 if nrz else win.pam4_slider_cm1
        self.cp1 = win.slider_cp1 if nrz else win.pam4_slider_cp1
        self.menu = win.channel_menu if nrz else win.pam4_channel_menu
        self.preset = win.preset_combo if nrz else win.gen6_preset_combo
        self.legend = win.wave_legend if nrz else win.pam4_wave_legend
        self.plots = (win.wave_plot, win.eye_plot) if nrz else (win.pam4_wave_plot, win.pam4_eye_plot)
        self.page = win.nrz_tab if nrz else win.pam4_tab

    def tap_values(self):
        win = self.win
        if self.nrz:
            return [win.dfe_tap1_current, win.dfe_tap2_current, win.dfe_tap3_current]
        return list(win.pam4_dfe_taps_current)

    def value(self, name):
        return getattr(self.win, {
            "alpha": ("channel_alpha_current", "pam4_alpha_current"),
            "cm1": ("cm1_current", "pam4_cm1_current"),
            "cp1": ("cp1_current", "pam4_cp1_current"),
        }[name][0 if self.nrz else 1])


@pytest.fixture(params=["NRZ", "PAM4"])
def tab(win, request):
    return Tab(win, request.param)


def _type(row, text, key=Qt.Key_Return):
    edit = row["edit"]
    edit.window().activateWindow()
    edit.setFocus()
    edit.selectAll()
    QTest.keyClick(edit, Qt.Key_Delete)
    QTest.keyClicks(edit, text)
    QTest.keyClick(edit, key)
    return edit.text()


# ---------- Views ----------

@pytest.mark.parametrize("start, after_ctle", [(CHANNEL, CTLE), (CTLE, CTLE), (DFE, DFE)])
def test_moving_ctle_shows_a_view_that_includes_it(tab, start, after_ctle):
    tab.view.setCurrentText(start)
    tab.ctle["slider"].setValue(300)
    assert tab.view.currentText() == after_ctle


@pytest.mark.parametrize("start", [CHANNEL, CTLE, DFE])
@pytest.mark.parametrize("index", [0, 1, 2])
def test_moving_a_dfe_tap_shows_the_dfe_view(tab, start, index):
    tab.view.setCurrentText(start)
    tab.taps[index]["slider"].setValue(100)
    assert tab.view.currentText() == DFE


def test_typed_receiver_values_also_switch_the_view(tab):
    _type(tab.ctle, "0.3")
    assert tab.view.currentText() == CTLE
    _type(tab.taps[1], "0.1")
    assert tab.view.currentText() == DFE


def test_other_controls_and_resets_keep_the_view(tab):
    tab.alpha["slider"].setValue(50)
    tab.cm1["slider"].setValue(-50)
    (tab.win.action_reset_rx.trigger if tab.nrz else tab.win.btn_pam4_reset_rx.click)()
    assert tab.view.currentText() == CHANNEL
    # A chosen view stays until a receiver value changes.
    tab.ctle["slider"].setValue(300)
    tab.view.setCurrentText(CHANNEL)
    tab.alpha["slider"].setValue(60)
    assert tab.view.currentText() == CHANNEL


def test_moving_ctle_keeps_exact_typed_taps(tab):
    """The sliders only hold three decimals. Reading them all would round the taps and look like a DFE change."""
    _type(tab.taps[0], "0.123")
    exact = [0.1234, -0.0456, 0.0078]
    if tab.nrz:
        tab.win.dfe_tap1_current, tab.win.dfe_tap2_current, tab.win.dfe_tap3_current = exact
        tab.win.full_refresh()
    else:
        tab.win.pam4_dfe_taps_current = list(exact)
        tab.win.pam4_full_refresh()
    tab.view.setCurrentText(CHANNEL)
    tab.ctle["slider"].setValue(300)
    assert tab.tap_values() == exact
    assert tab.view.currentText() == CTLE


# ---------- Number boxes ----------

@pytest.mark.parametrize("key", [Qt.Key_Return, Qt.Key_Tab])
@pytest.mark.parametrize("name, text, expected", [
    ("alpha", "0.9", 0.3), ("alpha", "0", 0.001), ("alpha", "", 0.08), ("cm1", "0.1", -0.1), ("cm1", "-0.5", None),
])
def test_rejected_text_never_stays_on_screen(tab, qapp, name, text, expected, key):
    if expected is None:
        # Only the NRZ waveform stops changing before -0.3.
        expected = -0.2494 if tab.nrz else -0.3
    if tab.nrz:
        tab.win.signal_chain.select("channel" if name == "alpha" else "tx")
    row = getattr(tab, name)
    _type(row, text, key)
    assert tab.value(name) == pytest.approx(expected)
    assert float(row["edit"].text()) == pytest.approx(expected)
    if text:
        for _ in range(100):  # Windows fades tooltips in.
            if QToolTip.isVisible():
                break
            QTest.qWait(20)
        assert QToolTip.isVisible() and "Allowed range" in QToolTip.text()


def test_the_lowest_nrz_c_minus_1_is_explained(win):
    win.tabs.setCurrentIndex(0)
    # Every step of the slider changes the waveform.
    assert (win.slider_cm1["slider"].minimum(), win.pam4_slider_cm1["slider"].minimum()) == (-249, -300)
    assert _type(win.slider_cm1, "-0.28") == "-0.2494"
    assert win.pre_db_current == pytest.approx(6.0, abs=1e-3)
    for text in (win.slider_cm1["edit"]._explanation, win.slider_cm1["edit"].toolTip()):
        assert "Allowed range: -0.2494 to 0\n" in text and "6 dB" in text
    assert "6 dB" not in win.slider_cp1["edit"].toolTip() + win.pam4_slider_cm1["edit"].toolTip()


@pytest.mark.parametrize("text", ["9", "1.469"])
def test_largest_sampling_phase_can_be_typed(win, text):
    """It is 1.46875, which the box shows as 1.469. That must not count as too large."""
    assert _type(win.slider_phase, text) == "1.469"
    assert win.sampling_phase_current == 47


def test_box_shows_the_limited_tap_at_once_and_leaving_it_changes_nothing(tab, qapp):
    """C-1 and C+1 limit each other. The box used to keep the typed number and apply it a second time."""
    _type(tab.cp1, "-0.25")
    shown = _type(tab.cm1, "-0.3")
    before = tab.value("cm1"), tab.value("cp1")
    assert float(shown) == pytest.approx(before[0], abs=5e-5)
    tab.cm1["edit"].clearFocus()
    qapp.processEvents()
    assert (tab.value("cm1"), tab.value("cp1")) == before


def test_visiting_a_box_without_typing_changes_nothing(tab, qapp):
    tab.preset.setCurrentIndex(8)
    name, before = tab.preset.currentText(), (tab.value("cm1"), tab.value("cp1"))
    for row in (tab.cm1, tab.cp1, tab.ctle, tab.taps[0]):
        row["edit"].setFocus()
        QTest.keyClick(row["edit"], Qt.Key_Return)
        row["edit"].clearFocus()
    qapp.processEvents()
    assert tab.preset.currentText() == name
    assert (tab.value("cm1"), tab.value("cp1")) == before
    assert tab.view.currentText() == CHANNEL


def test_focused_box_follows_its_slider(tab, qapp):
    tab.win.activateWindow()
    tab.alpha["edit"].setFocus()
    qapp.processEvents()
    tab.alpha["slider"].setValue(120)
    assert tab.alpha["edit"].text() == "0.120"
    tab.alpha["edit"].clearFocus()
    assert tab.value("alpha") == 0.12


def test_reflection_boxes_are_corrected_too(tab):
    tab.menu.combo.setCurrentText(REFLECTION)
    assert _type(tab.menu.strength_row, "0.9") == "0.500"
    assert _type(tab.menu.delay_row, "99") == "16.00"
    assert (tab.menu.strength, tab.menu.delay_ui) == (0.5, 16.0)


# ---------- Legend and layout ----------

def _names(legend):
    return [label.text for _, label in legend.items]


def test_legend_lists_the_curves_that_are_drawn(tab):
    assert _names(tab.legend) == ["TX", "After channel"]
    for view in (CTLE, DFE):
        tab.view.setCurrentText(view)
        assert _names(tab.legend) == ["TX", "After channel", "After CTLE"]
    tab.view.setCurrentText(CHANNEL)
    assert _names(tab.legend) == ["TX", "After channel"]


@pytest.mark.parametrize("height", [700, 850, 1100])
def test_controls_use_the_full_height_and_the_eye_is_the_largest_plot(qapp, tab, height):
    """
    The controls once had a fixed maximum height, which cut off rows even in a maximized window.
    Exact sizes are not checked, because the offscreen platform has no real fonts.
    """
    tab.win.resize(1280, height)
    tab.menu.combo.setCurrentText(REFLECTION)
    for _ in range(3):
        qapp.processEvents()
    wave, eye = tab.plots
    if tab.nrz:
        area = tab.win.stage_area
        assert area.height() == area.sizeHint().height() or eye.height() == eye.minimumHeight()
        assert eye.height() == wave.height() and eye.width() > wave.width()
    else:
        assert tab.page.findChild(QScrollArea).height() >= tab.page.height() - 40
        assert eye.height() > 1.3 * wave.height()


@pytest.mark.parametrize("prefix, exact, moved", [
    ("", {"cm1": -0.1658, "cp1": -0.2494}, "cp1"), ("", {"cm1": -0.0527, "cp1": -0.2494}, "cm1"),
    ("pam4_", {"cm2": 0.0416, "cm1": -0.2083, "cp1": -0.0417}, "cp1"),
    ("pam4_", {"cm2": 0.0416, "cm1": -0.2083, "cp1": -0.0417}, "cm2"),
])
def test_moving_a_tx_tap_keeps_the_exact_other_taps(win, prefix, exact, moved):
    rows = {name: getattr(win, f"{prefix}slider_{name}") for name in exact}
    for name, value in exact.items():
        rows[name]["edit"].setText(f"{value:.4f}")
        rows[name]["edit"].committed.emit()
    assert {name: row["slider"].value() for name, row in rows.items()} == {
        name: round(1000 * value) for name, value in exact.items()
    }
    position = 30 if moved == "cm2" else -30
    rows[moved]["slider"].setValue(position)
    for name, row in rows.items():
        expected = position / 1000 if name == moved else exact[name]
        assert getattr(win, f"{prefix}{name}_current") == pytest.approx(expected, abs=1e-12)
        assert float(row["edit"].text()) == pytest.approx(expected, abs=1e-12)


def test_moving_a_tap_away_from_a_preset_keeps_its_other_tap(win):
    win.preset_combo.setCurrentText("Preset 7")
    preset = win.cm1_current
    win.slider_cp1["slider"].setValue(-200)
    assert win.cm1_current == preset and win.current_preset == "Custom"
