"""File > Export Report: settings, plots and results of the shown tab in one HTML file."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from PyQt5.QtCore import QBuffer, QIODevice, QObject, Qt, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import QFileDialog, QMessageBox, QProgressDialog

from pcie_eq.gui.background_job import BackgroundJob
from pcie_eq.gui.settings_summary import settings_rows
from pcie_eq.gui.statistical_window import POLL_MS, StatisticalWindow
from pcie_eq.report_html import Picture, report_html
from pcie_eq.report_view import PICTURES, calculate_report, report_file_name, report_parts, report_title

__all__ = ["ReportExporter"]

FILE_FILTER = "Report (*.html);;All files (*)"
# In device-independent pixels.
STATISTICAL_SIZE = 900, 900

_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="report")


def _png(widget):
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    widget.grab().save(buffer, "PNG")
    return bytes(buffer.data())


class ReportExporter(QObject):
    """
    Exports one report. It takes all settings and plots at the start, so later changes do not matter.

    finished is None while the calculation runs, then True if the file was written.
    """

    def __init__(self, window, path):
        super().__init__(window)
        window.finish_editing()
        self.path, self.finished = path, None
        self._window = window
        self._is_pam4 = is_pam4 = window.tabs.currentWidget() is window.pam4_tab
        self._config = config = window.pam4_config() if is_pam4 else window.nrz_config()
        self._stage = window.pam4_rx_stage() if is_pam4 else window.nrz_rx_stage()
        self._phase = window.pam4_t_center_phase if is_pam4 else config.sampling_phase
        table = window.pam4_preset_table if is_pam4 else window.nrz_preset_table
        self._target = table.target_combo.currentText()
        self._units = window.units.for_tab(is_pam4)
        self._settings = settings_rows(window, is_pam4, self._config)
        self._time = datetime.now().strftime("%Y-%m-%d %H:%M")
        plots = (
            (window.pam4_wave_plot, window.pam4_eye_plot) if is_pam4 else (window.wave_plot, window.eye_plot)
        )
        self._plots = [
            Picture(_png(plot), description) for plot, description in zip(plots, PICTURES)
        ]

        self._progress = QProgressDialog("Calculating the report...", "Cancel", 0, 0, window)
        self._progress.setWindowTitle("Export Report")
        self._progress.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._progress.setWindowModality(Qt.WindowModal)
        self._progress.setMinimumDuration(0)
        self._progress.setAutoReset(False)
        self._progress.canceled.connect(self.cancel)
        self._progress.show()
        self._job = BackgroundJob(_WORKER, calculate_report, self._config, self._stage, self._phase)
        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._check_job)
        self._poll.start()

    def cancel(self):
        if self.finished is None:
            self._job.is_stopped = True
            self._finish(False)

    def _finish(self, is_written):
        self._poll.stop()
        self.finished = is_written
        self._progress.canceled.disconnect(self.cancel)
        self._progress.close()
        self._progress.deleteLater()
        self.deleteLater()

    def _check_job(self):
        if not self._window.isVisible():  # The program is being closed.
            self.cancel()
            return
        self._progress.setMaximum(self._job.total)
        # This can handle other events, so the export can already be finished afterwards.
        self._progress.setValue(self._job.done)
        if self.finished is not None or not self._job.future.done():
            return
        name = os.path.basename(self.path)
        try:
            results = self._job.future.result()
            text = report_html(report_title(self._config), report_parts(
                results, self._config, self._stage, settings=self._settings, units=self._units, target_text=self._target,
                time=self._time, plots=self._plots, statistical_plots=self._statistical_plots(results.eye),
            ))
            with open(self.path, "w", encoding="utf-8") as file:
                file.write(text)
        except Exception as error:
            self._finish(False)
            QMessageBox.warning(self._window, "Export Report", f"Could not create {name}.\n\n{error}")
            return
        self._finish(True)
        self._offer_to_open(name)

    def _offer_to_open(self, name):
        box = QMessageBox(QMessageBox.Information, "Export Report", f"Saved {name}.", QMessageBox.Close, self._window)
        open_button = box.addButton("Open", QMessageBox.AcceptRole)
        box.exec_()
        if box.clickedButton() is open_button:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(self.path)))

    def _statistical_plots(self, eye):
        """Draw the plots of the statistical eye window without showing it."""
        window = StatisticalWindow(self._window, "", self._is_pam4, None)
        try:
            window.setAttribute(Qt.WA_DontShowOnScreen)
            window.show_result(eye, self._stage, self._units)
            window.resize(*STATISTICAL_SIZE)
            window.show()
            return [
                Picture(_png(window.eye_plot), PICTURES[2].format(window.target_combo.currentText())),
                Picture(_png(window.bathtub_plot), PICTURES[3]),
            ]
        finally:
            window.close()
            window.deleteLater()


def on_export_report(window):
    name = report_file_name(window.tabs.currentWidget() is window.pam4_tab)
    path, _ = QFileDialog.getSaveFileName(window, "Export Report", name, FILE_FILTER)
    if path:
        ReportExporter(window, path)
