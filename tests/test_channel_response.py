"""Channel response measurement and its chart window."""

import sys

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.channel_response import measure_channel_response
from pcie_eq.gui.channel_menu import CUSTOM, LOSSLESS, REFLECTION, build_reflection_channel
from pcie_eq.impulse_source import ImpulseSourceConfig

SPB = 32


def test_lossless_channel_is_flat():
    response = measure_channel_response(ChannelConfig(mode="none"))
    np.testing.assert_allclose(response.gain_db, 0.0, atol=1e-9)
    assert response.impulse[response.time_ui == 0.0].tolist() == [1.0]
    assert response.impulse.sum() == 1.0


@pytest.mark.parametrize("alpha", [0.01, 0.08, 0.3])
def test_lowpass_gain_matches_the_analytic_formula(alpha):
    response = measure_channel_response(ChannelConfig(mode="legacy_lowpass", alpha=alpha))
    angle = 2 * np.pi * response.frequency / SPB
    expected = 20 * np.log10(np.abs(alpha / (1 - (1 - alpha) * np.exp(-1j * angle))))
    np.testing.assert_allclose(response.gain_db, expected, atol=1e-6)
    assert response.nyquist_loss_db == pytest.approx(-np.interp(0.5, response.frequency, expected))


def test_reflection_ripples_the_gain():
    """An echo of 0.2 after 3 UI multiplies the gain by |1 + 0.2 exp(-j 2 pi 3 f)|."""
    plain = measure_channel_response(build_reflection_channel(0.08, 0.0, 3 * SPB))
    echo = measure_channel_response(build_reflection_channel(0.08, 0.2, 3 * SPB))
    expected = 20 * np.log10(np.abs(1 + 0.2 * np.exp(-2j * np.pi * 3 * echo.frequency)))
    np.testing.assert_allclose(echo.gain_db - plain.gain_db, expected, atol=1e-6)


@pytest.mark.parametrize("zero_index", [0, 8191])
def test_longest_custom_response_is_fully_captured(zero_index):
    values = np.full(8192, 1e-4)
    source = ImpulseSourceConfig(source_type="user_defined", length=None, amplitude=None, impulse_zero_index=zero_index, values=tuple(values))
    response = measure_channel_response(ChannelConfig(mode="impulse_response", impulse_source=source))
    assert response.impulse.sum() == pytest.approx(values.sum())
    assert response.time_ui[np.flatnonzero(response.impulse > 5e-5)[0]] == -zero_index / SPB


def test_nulls_stay_finite():
    source = ImpulseSourceConfig(source_type="user_defined", length=None, amplitude=None, values=(0.5,) + (0.0,) * (SPB - 1) + (0.5,))
    response = measure_channel_response(ChannelConfig(mode="impulse_response", impulse_source=source))
    assert response.nyquist_loss_db == pytest.approx(100.0)
    assert np.all(np.isfinite(response.gain_db))


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


@pytest.fixture(params=["nrz", "pam4"])
def tab(qapp, request):
    win = PCIeTxEqSimulator()
    win.show()
    nrz = request.param == "nrz"
    win.nrz_tab.parentWidget().parentWidget().setCurrentIndex(0 if nrz else 1)
    yield (win.channel_menu, win.slider_alpha) if nrz else (win.pam4_channel_menu, win.pam4_slider_alpha)
    win.close()


def test_chart_opens_and_follows_the_settings(tab, tmp_path):
    menu, alpha = tab
    assert menu._chart is None
    menu.chart_button.click()
    chart = menu._chart
    assert chart.isVisible()

    def state():
        return chart.summary.text(), chart.gain_curve.getOriginalDataset()[1].tolist()

    path = tmp_path / "channel.csv"
    path.write_text("0.5\n0.3\n")
    seen = [state()]
    for change in (
        lambda: alpha["slider"].setValue(200),
        lambda: menu.combo.setCurrentText(REFLECTION),
        lambda: menu.strength_row["slider"].setValue(-300),
        lambda: menu.combo.setCurrentText(LOSSLESS),
        lambda: menu.combo.setCurrentText(CUSTOM),
        lambda: menu.load_csv(str(path)),
    ):
        change()
        assert state()[0] != seen[-1][0] and state()[1] != seen[-1][1]
        seen.append(state())
    assert "Custom CSV" in seen[-1][0] and f"{20 * np.log10(0.8):.2f} dB" in seen[-1][0]


def test_closed_chart_is_not_updated_and_refreshes_when_reopened(tab):
    menu, alpha = tab
    menu.chart_button.click()
    chart = menu._chart
    chart.close()
    before = chart.summary.text()
    alpha["slider"].setValue(150)
    assert chart.summary.text() == before
    menu.chart_button.click()
    assert menu._chart is chart
    assert "0.150" in chart.summary.text()


def test_chart_closes_with_the_main_window(tab):
    menu, _ = tab
    menu.chart_button.click()
    menu.window().close()
    assert not menu._chart.isVisible()
