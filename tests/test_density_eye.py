"""Density eye calculation, drawing and switching."""

import ast
import sys
from pathlib import Path

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq import eye_density
from pcie_eq.eye_density import accumulate_eye_density
from pcie_eq.gui.constants import SPB


def test_flat_levels_fill_one_row_each():
    wave = np.concatenate([np.full(10, 0.5), np.full(10, -0.5)])
    density = accumulate_eye_density(wave, [0, 2, 10], 8, 1.0, rows=4, columns_per_sample=2)
    assert density.shape == (14, 4)
    np.testing.assert_allclose(density, np.tile([0.0, 1.0, 0.0, 2.0], (14, 1)))


def test_edges_share_their_count_over_the_rows_they_cross():
    # One step from the bottom row to the top row crosses all ten rows in a single column.
    density = accumulate_eye_density(np.array([-0.95, 0.95]), [0], 2, 1.0, rows=10, columns_per_sample=1)
    np.testing.assert_allclose(density, np.full((1, 10), 0.1))


@pytest.mark.parametrize("rows, columns_per_sample", [(1, 1), (37, 3), (200, 4)])
def test_every_trace_adds_one_to_every_column_without_gaps(rows, columns_per_sample):
    wave = np.random.RandomState(1).normal(0, 0.4, 5000)
    starts = np.arange(0, 4900, 32)
    density = accumulate_eye_density(wave, starts, 64, 1.0, rows, columns_per_sample)
    np.testing.assert_allclose(density.sum(axis=1), starts.size)
    assert density.min() >= 0.0
    single = accumulate_eye_density(wave, starts[:1], 64, 1.0, rows, columns_per_sample) > 0
    for column in single:
        used = np.flatnonzero(column)
        assert np.all(np.diff(used) == 1)


def test_values_outside_the_limits_and_no_traces():
    density = accumulate_eye_density(np.array([5.0, 5.0, -5.0, -5.0]), [0, 2], 2, 1.0, rows=3, columns_per_sample=1)
    np.testing.assert_allclose(density, [[1.0, 0.0, 1.0]])
    assert not accumulate_eye_density(np.zeros(4), [], 4, 1.0).any()


def test_core_has_no_gui_imports():
    tree = ast.parse(Path(eye_density.__file__).read_text(encoding="utf-8"))
    modules = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    modules |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    assert modules == {"numpy"}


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
    qapp.processEvents()
    yield window
    window.close()


def _status(win):
    items = [*win.status_items.values(), *win.pam4_status_items.values()]
    return [value.text() for _, value in items]


def test_switching_changes_only_the_drawing(win):
    # The axis padding depends on the plot's final size.
    win.redraw_all()
    win.pam4_redraw_all()
    lines = [np.array(axis) for curve in (win.eye_curve, win.pam4_eye_curve) for axis in curve.getOriginalDataset()]
    status, ranges = _status(win), (win.eye_plot.viewRange(), win.pam4_eye_plot.viewRange())
    assert not win.action_density_eye.isChecked()
    assert not win.eye_density.isVisible() and not win.pam4_eye_density.isVisible()

    win.action_density_eye.trigger()
    assert win.eye_density.image.any() and win.pam4_eye_density.image.any()
    assert win.eye_density.isVisible()
    assert not win.eye_curve.isVisible() and not win.pam4_eye_curve.isVisible()
    assert _status(win) == status
    np.testing.assert_allclose((win.eye_plot.viewRange(), win.pam4_eye_plot.viewRange()), ranges)

    win.action_density_eye.trigger()
    assert not win.eye_density.isVisible()
    assert win.eye_curve.isVisible()
    again = [np.array(axis) for curve in (win.eye_curve, win.pam4_eye_curve) for axis in curve.getOriginalDataset()]
    for before, after in zip(lines, again):
        np.testing.assert_array_equal(before, after)


def test_dfe_view_stays_a_scatter_plot(win):
    win.action_density_eye.trigger()
    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    assert not win.eye_density.isVisible()
    assert win.eye_curve.isVisible() and win.eye_curve.opts["symbol"] == "o"
    win.rx_view_combo.setCurrentText("CTLE")
    assert win.eye_density.isVisible() and win.eye_sample_line.isVisible()
    assert not win.eye_curve.isVisible() and not win.eye_zero_line.isVisible()


def test_image_follows_the_settings(win):
    win.action_density_eye.trigger()
    nrz, pam4 = win.eye_density.image.copy(), win.pam4_eye_density.image.copy()
    win.slider_noise["slider"].setValue(50)
    win.pam4_eye_mode_combo.setCurrentText("Common t_center Eye")
    assert not np.array_equal(win.eye_density.image, nrz)
    assert not np.array_equal(win.pam4_eye_density.image, pam4)


@pytest.mark.parametrize("height", [700, 850, 1100])
def test_thin_levels_are_drawn_at_every_window_size(qapp, win, height):
    """Rows smaller than a pixel would make some of the four lossless levels disappear."""
    win.tabs.setCurrentIndex(1)
    win.pam4_channel_menu.combo.setCurrentText("Lossless")
    win.action_density_eye.trigger()
    win.resize(1200, height)
    for _ in range(3):
        qapp.processEvents()
    image = win.pam4_eye_density.image
    assert image.shape[1] <= win.pam4_eye_plot.getViewBox().height()
    column = image[SPB // 2]
    assert np.count_nonzero(column) == 4
    assert column[column > 0].min() > 200

    # Look at the painted pixels too, between the two edges and between grid lines.
    box = win.pam4_eye_plot.getViewBox()
    picture = win.pam4_eye_plot.grab().toImage()
    x = win.pam4_eye_plot.mapFromScene(box.mapViewToScene(box.viewRect().center())).x() + 7
    bright = [picture.pixelColor(x, y).lightness() > 170 for y in range(picture.height())]
    runs = np.count_nonzero(np.diff(np.array(bright, dtype=int)) == 1)
    title_and_labels = [y for y, on in enumerate(bright) if on and not box.sceneBoundingRect().contains(x, y)]
    assert runs - (1 if title_and_labels else 0) >= 4


def test_rare_traces_stay_visible(win):
    """The smallest count must not be drawn as empty."""
    win.slider_jitter["slider"].setValue(100)
    win.action_density_eye.trigger()
    wave, starts, limit = win.eye_density._traces
    image = win.eye_density.image
    density = accumulate_eye_density(wave, starts, 2 * SPB, limit, rows=image.shape[1])
    np.testing.assert_array_equal(image > 0, density > 0)
    assert starts.size > 400


def test_moving_pam4_alpha_keeps_the_preset(win):
    win.gen6_preset_combo.setCurrentText("Q6")
    taps = (win.pam4_cm2_current, win.pam4_cm1_current, win.pam4_cp1_current)
    win.pam4_slider_alpha["slider"].setValue(150)
    assert win.pam4_alpha_current == 0.15
    assert win.gen6_preset_current == win.gen6_preset_combo.currentText() == "Q6"
    assert (win.pam4_cm2_current, win.pam4_cm1_current, win.pam4_cp1_current) == taps
    win.pam4_slider_cm1["slider"].setValue(-100)
    assert win.gen6_preset_current == "Custom"
