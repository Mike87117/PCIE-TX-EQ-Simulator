"""
The walkthrough of docs/MANUAL_zh-TW.html, done with the controls of the program.

test_manual.py compares what the program then shows with the manual. This file makes the pictures of the manual:

    python tests/manual_walk.py
"""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from PyQt5.QtCore import QSettings
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from pcie_eq.gui import help_language
from pcie_eq.gui.screen_fit import use_interface_font
from user_guide_walk import _click, _row, wait

IMAGES = Path(__file__).resolve().parents[1] / "docs" / "images" / "manual"
EYE_TRACES = 90


def _no_picture(name, widget):
    pass


def walkthrough(win, picture=_no_picture):
    """Return the first row of the search, and the summary of the statistical eye."""
    menu = win.channel_menu
    menu.combo.setCurrentText("Lossy Line")
    menu.rate_combo.setCurrentText("16 GT/s")
    menu.loss_row["slider"].setValue(40)
    win.slider_noise["slider"].setValue(5)
    win.slider_jitter["slider"].setValue(10)
    win.ctle_menu.combo.setCurrentText("PCIe Reference")
    win.action_find_best_eq.trigger()
    search = win.nrz_eq_search
    wait(search)
    first = _row(search.table, "")
    _click(search.table, 0)
    search.close()
    win.action_units.trigger()
    combo = win.units_window.unit_combo
    combo.setCurrentText("mV and ps")
    combo.activated.emit(combo.currentIndex())
    picture("units", win.units_window)
    win.units_window.close()
    win.action_statistical_eye.trigger()
    wait(win.nrz_statistical)
    picture("statistical_eye", win.nrz_statistical)
    return first, win.nrz_statistical.summary.text()


def save_eye(win, name, color):
    """Save the eye diagram of the NRZ tab as a drawing, scaled to its own voltage range."""
    times, voltages = win.eye_curve.getData()
    limit = np.nanmax(np.abs(voltages)) * 1.08
    x, y = times * 300, 150 - voltages / limit * 150
    starts = np.flatnonzero(times == times[0])
    traces = [slice(start, end) for start, end in zip(starts, [*starts[1:], times.size])][:EYE_TRACES]
    paths = "".join(
        "M" + "L".join(f"{a:.0f} {b:.1f}" for a, b in zip(x[trace][::2], y[trace][::2]) if np.isfinite(b)) for trace in traces
    )
    (IMAGES / f"{name}.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 581 300" preserveAspectRatio="none" fill="none">'
        f'<path stroke="{color}" stroke-opacity=".7" stroke-width="1.6" d="{paths}"/></svg>\n',
        encoding="utf-8", newline="\n",
    )


def _save_pictures():
    import tempfile

    from main import PCIeTxEqSimulator

    IMAGES.mkdir(parents=True, exist_ok=True)

    def picture(name, widget):
        QTest.qWait(500)  # Windows draw their final colors a moment after they open.
        widget.grab().save(str(IMAGES / f"{name}.png"))

    with tempfile.TemporaryDirectory() as folder:
        # The unit must not stay changed for the user of this computer.
        help_language._settings = lambda: QSettings(f"{folder}/preferences.ini", QSettings.IniFormat)
        win = PCIeTxEqSimulator()
        win.show()
        # The line of the walkthrough without any equalization.
        win.preset_combo.setCurrentText("Preset 4")
        win.channel_menu.combo.setCurrentText("Lossy Line")
        win.channel_menu.loss_row["slider"].setValue(40)
        save_eye(win, "eye_before", "#58a6ff")
        print(*walkthrough(win, picture), sep="\n", flush=True)
        win.rx_view_combo.setCurrentText("CTLE")
        save_eye(win, "eye_after", "#46d369")


if __name__ == "__main__":
    import os

    application = QApplication(sys.argv)
    use_interface_font()
    _save_pictures()
    os._exit(0)  # The windows need no orderly end.
