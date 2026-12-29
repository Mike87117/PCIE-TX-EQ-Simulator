"""The area between the traces of an eye and its opening at the target error rate."""

import time

import numpy as np
import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest

from pcie_eq.gui.overview import OverviewSimulator
from pcie_eq.gui.tab_layout import CHANNEL_COLOR
from pcie_eq.lessons import LESSONS, PAM4_LESSONS, START, Setup
from pcie_eq.rare_view import find_rare_area, sharp_contour
from pcie_eq.statistical_eye import calculate_statistical_eye

SHOWN = 1 / 492
NOISY = Setup(preset=7, adc_db=-7, loss_db=18.5, noise_rms=0.041)


@pytest.fixture
def win():
    window = OverviewSimulator()
    window.show()
    yield window
    window.close()


@pytest.fixture
def eye(win):
    win.nrz_page.use_setup(NOISY)
    return calculate_statistical_eye(win.nrz_config(), "CTLE")


def _at_sample(area):
    """Return the voltages and the levels at the sampling point."""
    levels = area.levels[area.levels.shape[0] // 2]
    return np.linspace(*area.voltage_range, levels.size), levels


def test_the_area_reaches_from_the_traces_to_the_opening(eye):
    area = find_rare_area(eye, 1e-12, SHOWN)
    voltages, levels = _at_sample(area)
    used = ~np.isnan(levels)
    inner, outer = eye.opening(0, 1e-12).voltages, eye.opening(0, SHOWN).voltages
    step = voltages[1] - voltages[0]
    gap = voltages[~used & (voltages > outer[0]) & (voltages < outer[1])]
    assert gap.min() == pytest.approx(inner[0], abs=3 * step) and gap.max() == pytest.approx(inner[1], abs=3 * step)
    # Fewer and fewer bits on the way to the opening.
    is_between = used & (voltages > 0) & (voltages < outer[1])
    assert (np.diff(levels[is_between]) >= 0).all() and levels[is_between][0] < 0.1 and levels[is_between][-1] > 0.9
    # Behind the traces it fades out, so that there is neither a gap nor an edge.
    is_behind = used & (voltages > outer[1])
    assert is_behind.sum() > 3 and (np.diff(levels[is_behind]) <= 0).all() and levels[is_behind][-1] < 0.3


def test_without_a_gap_between_the_traces_there_is_no_area(win):
    win.nrz_page.use_setup(START)
    assert find_rare_area(calculate_statistical_eye(win.nrz_config(), "Channel"), 1e-12, SHOWN) is None


@pytest.mark.parametrize("tab, setup, target", [(0, NOISY, 1e-12), (1, PAM4_LESSONS[5].setup, 1e-6)])
def test_the_border_keeps_its_points_and_gets_pointed_ends(win, tab, setup, target):
    page = win.pages[tab]
    page.use_setup(setup)
    eye = calculate_statistical_eye(page.config(), "CTLE")
    step = eye.offset_ui[1] - eye.offset_ui[0]
    for index in range(len(eye.errors)):
        times, voltages = eye.contour(index, target)
        sharp_times, sharp_voltages = sharp_contour(eye, index, target)
        assert np.nanmin(sharp_voltages) == np.nanmin(voltages) and np.nanmax(sharp_voltages) == np.nanmax(voltages)
        assert 0 <= np.nanmin(times) - np.nanmin(sharp_times) <= step and 0 <= np.nanmax(sharp_times) - np.nanmax(times) <= step
        assert np.isin(times[~np.isnan(times)], sharp_times).all()
    assert sharp_contour(eye, 0, 1e-300)[0].size == 0


def _wait(page):
    end = time.monotonic() + 60
    while page.contour_finder.is_busy():
        assert time.monotonic() < end
        QTest.qWait(5)


def test_the_eye_shows_the_area_and_hides_an_old_one(win):
    page = win.nrz_page
    page.use_setup(NOISY)
    _wait(page)
    marks = page.opening_marks
    assert marks.rare.isVisible() and marks.contour.getData()[0].size
    page.show_stage("TX EQ")
    assert not marks.rare.isVisible()
    page.show_stage("CTLE")
    _wait(page)
    assert marks.rare.isVisible()
    page.use_setup(START)
    assert not marks.rare.isVisible()
    _wait(page)
    assert not marks.rare.isVisible()


def test_the_names_are_those_of_what_is_visible(win):
    page = win.nrz_page
    names = page.opening_marks.names
    page.use_setup(START)
    assert names.shown == ["traces", "needed", "marked"]
    page.use_setup(Setup(preset=5, adc_db=-9, noise_rms=0.03))  # Closed, but the traces leave a gap.
    assert names.shown == ["traces", "rare", "needed", "marked"]
    page.use_setup(NOISY)
    assert names.shown == ["traces", "rare", "left", "needed", "marked"]
    page.show_stage("TX EQ")
    assert names.shown == ["marked"]


def test_an_eye_that_is_open_beside_the_sample_has_its_names(win):
    page = win.nrz_page
    page.use_setup(NOISY)
    win.sampling_phase_current = (win.sampling_phase_current + 16) % 32
    page.redraw()
    assert page.opening_marks.names.shown == ["traces", "needed", "marked"]
    _wait(page)
    assert page.opening_marks.names.shown == ["traces", "rare", "left", "needed", "marked"]


def test_the_samples_beside_the_names_are_drawn_again(win):
    page = win.nrz_page
    page.use_setup(NOISY)
    QTest.qWait(50)
    names = page.opening_marks.names
    changed = []
    win.eye_plot.scene().changed.connect(changed.extend)
    page.show_stage("Channel")
    QTest.qWait(50)
    sample = names.items[0][0]
    assert sample.item.opts["pen"].color().getRgb()[:3] == CHANNEL_COLOR
    assert any(area.contains(sample.sceneBoundingRect()) for area in changed)
    for names in (names, page.bit_plot.names):
        for sample, _ in names._entries.values():
            assert -sample.boundingRect().left() >= sample.item.opts["pen"].widthF() / 2 if sample.item.opts["pen"] else True


def _rows(names):
    return len({label.pos().y() for _, label in names.items})


@pytest.mark.parametrize("tab", [0, 1])
def test_the_names_are_above_the_plots_and_fit_to_every_width(win, tab):
    win.tabs.setCurrentIndex(tab)
    page = win.pages[tab]
    page.use_setup(NOISY if tab == 0 else PAM4_LESSONS[5].setup)
    eye, bits = page.controls.eye_plot, page.bit_plot
    rows = []
    for width, stage in ((1500, None), (1280, None), (1100, None), (1280, "ctle")):
        win.resize(width, 850)
        page.show_settings_of(stage)
        QTest.qWait(30)
        for plot, names in ((eye, page.opening_marks.names), (bits, page.bit_plot.names)):
            top = plot.getViewBox().sceneBoundingRect().top()
            for _, label in names.items:
                area = label.mapRectToScene(label.itemRect())
                # The letters of this test are wide. A name that is alone in its line cannot do better.
                is_alone = sum(other.pos().y() == label.pos().y() for _, other in names.items) == 1
                assert (area.right() <= plot.width() or is_alone) and area.bottom() <= top + 1, (width, stage, label.text)
                assert area.top() >= plot.plotItem.titleLabel.sceneBoundingRect().bottom() - 6
        # The same voltage is at the same height in both plots.
        assert eye.getViewBox().sceneBoundingRect().top() == pytest.approx(bits.getViewBox().sceneBoundingRect().top(), abs=0.5)
        rows.append(_rows(page.opening_marks.names))
    assert rows == sorted(rows) and rows[-1] > rows[0]


def test_the_plot_does_not_jump_when_the_eye_closes(win):
    page = win.nrz_page
    tops = []
    for noise in (0.03, 0.08, 0.3):
        page.use_setup(Setup(preset=7, adc_db=-7, loss_db=18.5, noise_rms=noise))
        _wait(page)
        tops.append(win.eye_plot.getViewBox().sceneBoundingRect().top())
    assert len(set(tops)) == 1


def test_the_eye_shows_every_tried_bit_and_the_area_is_behind(win):
    page = win.nrz_page
    page.use_setup(NOISY)
    times, _ = win.eye_curve.getData()
    # The signal ends within the trace of the last bit.
    assert page._drawn[0].measured == 492 and np.isnan(times).sum() >= 491
    rare = page.opening_marks.rare
    assert rare.zValue() < win.eye_density.zValue() < win.eye_curve.zValue()


def test_the_signal_before_the_ctle_is_a_pale_line_in_the_color_of_the_channel(win):
    page = win.nrz_page
    page.use_setup(NOISY)
    pen = page.bit_plot.reference.opts["pen"]
    assert pen.style() == Qt.SolidLine and pen.color().getRgb()[:3] == CHANNEL_COLOR and pen.color().alpha() < 160
    page.show_stage("TX EQ")
    assert page.bit_plot.reference.opts["pen"].style() == Qt.DashLine


def test_the_area_has_the_color_of_the_traces(win):
    page = win.nrz_page
    page.use_setup(LESSONS[5].setup)
    colors = []
    for stage in ("Channel", "CTLE", "DFE"):
        page.show_stage(stage)
        colors.append(tuple(page.opening_marks.rare.lut[0][:3]))
    win.action_density_eye.setChecked(True)
    page.show_stage("CTLE")
    colors.append(tuple(page.opening_marks.rare.lut[0][:3]))
    assert len(set(colors)) == 4
