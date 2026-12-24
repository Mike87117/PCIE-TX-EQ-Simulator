"""PAM4 receiver controls, views, preset table and cursor chart in the window."""

import sys

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.auto_tune import auto_pam4_dfe_taps
from pcie_eq.pipeline import PAM4_WARMUP_SYMBOLS, run_simulation

VIEWS = ("Channel (Before RX EQ)", "CTLE", "DFE (Sample Margin)")
STAGES = ("Channel", "CTLE", "DFE")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


@pytest.fixture
def win(qapp):
    window = PCIeTxEqSimulator()
    window.show()
    window.tabs.setCurrentWidget(window.pam4_tab)
    qapp.processEvents()
    yield window
    window.close()


def _noisy_receiver(win):
    """A lossy, noisy channel in which the DFE still makes some wrong decisions."""
    win.pam4_slider_alpha["slider"].setValue(35)
    win.pam4_slider_noise["slider"].setValue(80)
    win.pam4_slider_ctle["slider"].setValue(200)
    win.btn_pam4_auto_dfe.click()


def _status(win):
    return {label.text(): value.text() for label, value in win.pam4_status_items.values()}


def test_receiver_starts_off(win):
    assert (win.pam4_ctle_boost_current, win.pam4_dfe_taps_current) == (0.0, [0.0, 0.0, 0.0])
    assert win.pam4_rx_view_combo.currentText() == VIEWS[0]
    assert not any(item.isVisible() for item in (win.pam4_dfe_points, win.pam4_error_points, *win.pam4_threshold_lines))
    assert win.pam4_rx_curve.getOriginalDataset()[1] is None or len(win.pam4_rx_curve.getOriginalDataset()[1]) == 0


@pytest.mark.parametrize("view, stage", list(zip(VIEWS, STAGES)))
def test_each_view_shows_the_values_of_its_stage(win, view, stage):
    _noisy_receiver(win)
    win.pam4_rx_view_combo.setCurrentText(view)
    expected = run_simulation(win.pam4_config()).stages[stage]
    status = _status(win)
    assert status["Min Eye:"] == f"{expected.eye_metrics['minimum_eye']:.4f}"
    assert status["Sym / Bit Errors:"] == f"{expected.symbol_errors} / {expected.bit_errors}"
    assert expected.symbol_errors > 0


def test_eye_and_waveform_follow_the_view(win):
    _noisy_receiver(win)
    result = run_simulation(win.pam4_config())
    shown = 64 * win.pam4_config().spb

    win.pam4_rx_view_combo.setCurrentText("CTLE")
    np.testing.assert_array_equal(win.pam4_rx_curve.getOriginalDataset()[1], result.ctle_wave[:shown])
    ctle_eye = win.pam4_eye_curve.getOriginalDataset()[1]
    np.testing.assert_array_equal(ctle_eye[:64], result.ctle_wave[20 * 32:20 * 32 + 64])
    assert "CTLE" in win.pam4_eye_plot.plotItem.titleLabel.text

    win.pam4_rx_view_combo.setCurrentText(VIEWS[0])
    np.testing.assert_array_equal(win.pam4_eye_curve.getOriginalDataset()[1][:64], result.ch_wave[20 * 32:20 * 32 + 64])
    assert win.pam4_rx_curve.getOriginalDataset()[1] is None or len(win.pam4_rx_curve.getOriginalDataset()[1]) == 0


def test_dfe_view_marks_every_wrong_decision_and_the_thresholds(win):
    _noisy_receiver(win)
    result = run_simulation(win.pam4_config())
    right, wrong = win.pam4_dfe_points.getOriginalDataset(), win.pam4_error_points.getOriginalDataset()
    assert len(wrong[0]) == win.pam4_symbol_errors > 0
    assert len(right[0]) + len(wrong[0]) == win.pam4_measured_symbols
    x = np.concatenate([right[0], wrong[0]]).astype(int)
    np.testing.assert_array_equal(np.sort(x), np.arange(PAM4_WARMUP_SYMBOLS, len(win.pam4_symbols)))
    np.testing.assert_array_equal(np.concatenate([right[1], wrong[1]]), result.dfe_corrected_samples[x])
    assert [line.value() for line in win.pam4_threshold_lines] == pytest.approx(result.stages["DFE"].thresholds)
    assert all(line.isVisible() for line in win.pam4_threshold_lines)


@pytest.mark.parametrize("density", [False, True])
def test_leaving_the_dfe_view_restores_the_eye(win, density):
    win.action_density_eye.setChecked(density)
    _noisy_receiver(win)
    assert not win.pam4_eye_mode_combo.isEnabled()
    assert not win.pam4_eye_curve.isVisible() and not win.pam4_eye_density.isVisible()
    win.pam4_rx_view_combo.setCurrentText("CTLE")
    assert win.pam4_eye_mode_combo.isEnabled()
    assert (win.pam4_eye_curve.isVisible(), win.pam4_eye_density.isVisible()) == (not density, density)
    assert not any(item.isVisible() for item in (win.pam4_dfe_points, win.pam4_error_points, *win.pam4_threshold_lines))
    assert win.pam4_eye_plot.plotItem.getAxis("bottom").labelText == "UI"


def test_auto_dfe_sets_exact_taps_shows_the_view_and_opens_the_eye(win):
    win.pam4_slider_alpha["slider"].setValue(30)
    closed = win.pam4_eye_metrics["minimum_eye"]
    win.btn_pam4_auto_dfe.click()
    assert win.pam4_dfe_taps_current == auto_pam4_dfe_taps(win.pam4_config())
    assert [row["edit"].text() for row in win.pam4_slider_dfe] == [f"{tap:.3f}" for tap in win.pam4_dfe_taps_current]
    assert win.pam4_rx_view_combo.currentText() == VIEWS[2]
    assert closed < 0 < win.pam4_eye_metrics["minimum_eye"]


def test_reset_rx_keeps_the_view_and_everything_else(win):
    _noisy_receiver(win)
    win.gen6_preset_combo.setCurrentText("Q4")
    win.btn_pam4_reset_rx.click()
    assert (win.pam4_ctle_boost_current, win.pam4_dfe_taps_current) == (0.0, [0.0, 0.0, 0.0])
    assert [row["slider"].value() for row in (win.pam4_slider_ctle, *win.pam4_slider_dfe)] == [0] * 4
    assert win.pam4_rx_view_combo.currentText() == VIEWS[2]
    assert (win.gen6_preset_current, win.pam4_noise_rms_current, win.pam4_alpha_current) == ("Q4", 0.08, 0.035)


def test_tx_and_channel_resets_keep_the_receiver(win):
    _noisy_receiver(win)
    receiver = win.pam4_ctle_boost_current, list(win.pam4_dfe_taps_current)
    win.btn_pam4_reset_eq.click()
    win.btn_pam4_reset_channel.click()
    assert (win.pam4_ctle_boost_current, win.pam4_dfe_taps_current) == receiver


def test_receiver_controls_do_not_touch_nrz(win):
    before = [np.array(curve.getOriginalDataset()[1]) for curve in (win.rx_curve, win.eye_curve)]
    _noisy_receiver(win)
    assert (win.ctle_boost_current, win.dfe_tap1_current) == (0.0, 0.0)
    for curve, old in zip((win.rx_curve, win.eye_curve), before):
        np.testing.assert_array_equal(curve.getOriginalDataset()[1], old)


@pytest.mark.parametrize("index, typed, expected", [
    (0, "0.1234", 0.1234), (0, "9", 1.0), (0, "-1", 0.0), (0, "x", 0.0),
    (1, "-0.0567", -0.0567), (2, "9", 0.5), (3, "-9", -0.5), (3, "", 0.0),
])
def test_text_boxes_are_limited_and_keep_typed_digits(win, index, typed, expected):
    row = [win.pam4_slider_ctle, *win.pam4_slider_dfe][index]
    row["edit"].setText(typed)
    win.on_pam4_rx_edit_change(index)
    values = [win.pam4_ctle_boost_current, *win.pam4_dfe_taps_current]
    assert values == [expected if i == index else 0.0 for i in range(4)]
    assert row["edit"].text() == f"{expected:.3f}"
    assert row["slider"].value() == round(expected * 1000)


@pytest.mark.parametrize("view, stage", list(zip(VIEWS, STAGES)))
def test_applied_preset_gives_the_values_in_the_table(win, view, stage):
    _noisy_receiver(win)
    win.pam4_rx_view_combo.setCurrentText(view)
    table = win.pam4_preset_table
    table.show_table()
    assert table.summary.text().startswith(f"Measured after: {stage}")
    assert table.table.columnCount() == (6 if stage == "DFE" else 5)
    for row in (0, 3, 9):
        result = table.results[row]
        table.table.cellClicked.emit(row, 0)
        assert win.gen6_preset_current == result.preset
        assert win.pam4_eye_metrics["minimum_eye"] == result.eye
        assert win.pam4_symbol_errors == result.errors


def test_cursor_chart_shows_what_auto_dfe_removes(win):
    win.pam4_slider_alpha["slider"].setValue(35)
    win.pam4_slider_ctle["slider"].setValue(200)
    win.btn_pam4_auto_dfe.click()
    win.pam4_channel_menu.chart_button.click()
    bars = {stage: np.array(item.opts["height"]) for stage, item in win.pam4_channel_menu._chart.cursor_bars.items()}
    main = 3  # The chart starts at cursor -3.
    assert np.all(np.abs(bars["CTLE"][main + 1:main + 4]) > 0.01)
    np.testing.assert_allclose(bars["DFE"][main + 1:main + 4], 0, atol=0.0005 + 1e-9)
    np.testing.assert_allclose(bars["DFE"][main + 4:], bars["CTLE"][main + 4:])
    assert not np.allclose(bars["Channel"], bars["CTLE"])
