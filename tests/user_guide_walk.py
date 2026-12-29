"""
The steps of docs/USER_GUIDE_zh-TW.md, done with the controls of the program.

test_user_guide.py compares what the program then shows with the guide. This file makes the pictures of the guide:

    python tests/user_guide_walk.py
"""

import sys
import time
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtCore import QSettings, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from pcie_eq.gui import help_language
from pcie_eq.gui.screen_fit import use_interface_font

IMAGES = Path(__file__).resolve().parents[1] / "docs" / "images" / "user_guide"


def _no_picture(name, widget):
    pass


def wait(window, seconds=200):
    """Wait until a window has finished its calculation."""
    end = time.monotonic() + seconds
    while window.is_busy() or (hasattr(window, "_follow") and window._follow.isActive()):
        if time.monotonic() > end:
            raise TimeoutError(window.windowTitle())
        QApplication.processEvents()
        time.sleep(0.002)


def _click(table, row):
    QTest.mouseClick(table.viewport(), Qt.LeftButton, pos=table.visualItemRect(table.item(row, 0)).center())


def _row(table, first):
    """Return the texts of the row that starts with this text."""
    for row in range(table.rowCount()):
        if table.item(row, 0).text().startswith(first):
            return [table.item(row, column).text() for column in range(table.columnCount())]
    raise LookupError(first)


def _result(win):
    """Return the word and the number of the result."""
    return [win.nrz_page.verdict.word_label.text(), win.nrz_page.verdict.value_label.text()]


def _taps(win):
    return " / ".join(row["edit"].text() for row in (win.slider_dfe1, win.slider_dfe2, win.slider_dfe3))


def _statistical_eye(win):
    """Return the height and the width that the statistical eye of the NRZ tab shows."""
    wait(win.nrz_statistical)
    parts = win.nrz_statistical.summary.text().split("\n")[1].split("   ")
    return [parts[1].removeprefix("height "), parts[2].removeprefix("width ")]


def step_1(win, picture=_no_picture):
    """The start: a line with 20 dB, without equalization."""
    picture("0_start", win)
    win.nrz_page.lesson_button.setChecked(False)  # As Free Mode does.
    win.nrz_page.show_stage("Channel")
    picture("1_no_eq", win.nrz_page.bit_plot)
    return [
        *_result(win), win.nrz_page.verdict.change_label.text().removeprefix("Error rate "), win.nrz_page.verdict.bits_label.text(),
        win.nrz_page.verdict.needed_label.text(),
    ]


def step_2(win, picture=_no_picture):
    """TX equalization alone."""
    win.action_compare_presets.trigger()
    window = win.nrz_preset_table
    wait(window)
    picture("2_presets", window)
    best = next(row for row in range(window.table.rowCount()) if "(best)" in window.table.item(row, 0).text())
    shown = [window.table.item(best, column).text().removesuffix(" (best)") for column in (0, 1, 2, 3, 4)]
    shown += _row(window.table, "Preset 4")[4:6]
    _click(window.table, best)
    window.close()
    win.nrz_page.show_stage("TX EQ")
    picture("2_best_preset", win)
    win.nrz_page.show_stage("Channel")
    return [*shown, *_result(win), win.nrz_page.verdict.bits_label.text()]


def step_3(win, picture=_no_picture):
    """The CTLE."""
    win.nrz_page.ctle_auto.click()
    assert win.nrz_page.shown_stage == "CTLE"
    picture("3_ctle", win)
    win.action_statistical_eye.trigger()  # It stays open until the end of step 5.
    return [win.nrz_page.adc_knob.value_label.text(), *_result(win), win.nrz_page.verdict.change_label.text(), *_statistical_eye(win)]


def step_4(win, picture=_no_picture):
    """The DFE, and the CTLE that fits to it."""
    win.nrz_page.dfe_auto.click()
    assert win.nrz_page.shown_stage == "DFE"
    picture("4_dfe", win)
    shown = [_taps(win), *_statistical_eye(win)]
    win.nrz_page.ctle_auto.click()
    return [*shown, win.nrz_page.adc_knob.value_label.text(), _taps(win), *_statistical_eye(win)]


def step_5(win, picture=_no_picture):
    """Noise, jitter and the error rate."""
    win.nrz_page.more_buttons["noise"].click()
    win.slider_noise["slider"].setValue(5)
    win.slider_jitter["slider"].setValue(10)
    win.nrz_page.show_settings_of(None)
    shown = [win.slider_noise["edit"].text(), win.slider_jitter["edit"].text(), *_result(win), *_statistical_eye(win)]
    picture("5_statistical_eye", win.nrz_statistical)
    win.nrz_statistical.close()
    return shown


def step_6(win, picture=_no_picture):
    """The best preset and CTLE together."""
    win.nrz_page.find_button.click()
    window = win.nrz_eq_search
    wait(window)
    _click(window.table, 0)
    picture("6_best_equalization", window)
    shown = [window.table.item(0, column).text() for column in (0, 1, 2, 3, 4)]
    window.close()
    return [*shown, _taps(win)]


def step_7(win, picture=_no_picture):
    """How much loss is possible."""
    win.action_parameter_sweep.trigger()
    window = win.nrz_sweep
    window.setting_combo.setCurrentText("Line Loss")
    wait(window)
    picture("7_loss_sweep", window)
    line = window.summary.text().split("\n")[2]
    window.close()
    return [line]


def step_8(win, picture=_no_picture):
    """The same line at other data rates."""
    win.pam4_slider_noise["slider"].setValue(1)
    win.pam4_slider_jitter["slider"].setValue(5)
    win.tabs.setCurrentIndex(0)
    win.action_compare_rates.trigger()
    window = win.nrz_rates
    window._stop()  # The options are switched on before the first result.
    window.noise_box.click()
    window._stop()
    window.jitter_box.click()
    wait(window)
    picture("8_data_rates", window)
    shown = [win.pam4_slider_noise["edit"].text(), win.pam4_slider_jitter["edit"].text()]
    shown += [text for rate in ("8 GT/s", "16 GT/s", "32 GT/s", "64 GT/s") for text in _row(window.table, rate)]
    _click(window.table, 2)
    shown.append(win.channel_menu.keep_label.text())
    win.action_undo.trigger()
    wait(window)
    _click(window.table, 3)
    window.close()
    return shown


def step_9(win, picture=_no_picture):
    """PAM4, from the last row of the data rates."""
    page = win.pam4_page
    shown = [win.pam4_channel_menu.keep_label.text(), page.verdict.word_label.text(), page.verdict.value_label.text()]
    assert page.shown_stage == "DFE"
    page.lesson_button.setChecked(False)
    picture("9_pam4", win)
    win.action_statistical_eye.trigger()
    window = win.pam4_statistical
    wait(window)
    picture("9_pam4_statistical", window)
    shown += _pam4_heights(window)
    page.more_buttons["dfe"].click()
    win.pam4_tap_count_combo.setCurrentIndex(1)
    wait(window)
    shown.append(min(_pam4_heights(window)))
    shown.append(win.pam4_more_taps_label.text().split("limits: ")[1].split(",")[0])
    picture("9_pam4_limit", win)
    window.close()
    page.show_settings_of(None)
    page.find_button.click()
    window = win.pam4_eq_search
    wait(window)
    _click(window.table, 0)
    picture("9_pam4_best_equalization", window)
    shown += [window.table.item(0, column).text() for column in (0, 2, 3, 4)]
    shown.append(page.verdict.value_label.text())
    window.close()
    return shown


def _pam4_heights(window):
    lines = window.summary.text().split("\n")[1:]
    return [line.split("height ")[1].split()[0] for line in lines if not line.startswith("Limits")]


# The data rates need only the line, the noise and the jitter from the steps before them.
FAST_STEPS_BEFORE_8 = step_1, step_3, step_4, step_5
STEPS = step_1, step_2, step_3, step_4, step_5, step_6, step_7, step_8, step_9


def _save_pictures(folder):
    from main import OverviewSimulator

    # The guide begins like the first start of a new user, whatever the user of this computer has chosen.
    help_language._settings = lambda: QSettings(f"{folder}/preferences.ini", QSettings.IniFormat)

    help_language.set_language(help_language.CHINESE)  # As on the computers of most readers.
    IMAGES.mkdir(parents=True, exist_ok=True)

    def picture(name, widget):
        QTest.qWait(500)  # Windows draw their final colors a moment after they open.
        while any(page.contour_finder.is_busy() for page in win.pages):
            QTest.qWait(50)
        widget.grab().save(str(IMAGES / f"{name}.png"))

    win = OverviewSimulator()
    win.show()
    for step in STEPS:
        start = time.monotonic()
        print(step.__name__, step(win, picture), f"{time.monotonic() - start:.0f} s", flush=True)


if __name__ == "__main__":
    import os
    import tempfile

    application = QApplication(sys.argv[:1])
    use_interface_font()
    with tempfile.TemporaryDirectory() as preferences_folder:
        _save_pictures(preferences_folder)
    os._exit(0)  # Closing the window would ask whether to save the settings.
