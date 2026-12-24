"""File > Export Report: settings, plots and results of the shown tab in one HTML file."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime

from PyQt5.QtCore import QBuffer, QIODevice, QObject, Qt, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import QFileDialog, QMessageBox, QProgressDialog

from pcie_eq.gui.background_job import BackgroundJob
from pcie_eq.gui.constants import MAX_EYE_TRACES, SPB
from pcie_eq.gui.preset_table import format_numbers, opening_texts, preset_headers, preset_texts
from pcie_eq.gui.statistical_window import NRZ_EYES, PAM4_EYES, POLL_MS, TARGETS, StatisticalWindow, format_rate
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import (
    best_opening, compare_nrz_presets, compare_pam4_presets, measure_nrz_stage, preset_statistical_eye, smallest_opening,
)
from pcie_eq.report_html import Heading, Picture, Table, Text, report_html
from pcie_eq.statistical_eye import STAGES, StatisticalEye, calculate_statistical_eye
from pcie_eq.tx_eq import calc_levels

__all__ = ["ReportExporter"]

FILE_FILTER = "Report (*.html);;All files (*)"
LIMITS = (
    "This report comes from a simplified teaching model. It is not a compliance result, small differences are not "
    "meaningful, and the values are not recommended settings for real hardware."
)
# In device-independent pixels.
STATISTICAL_SIZE = 900, 900

_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="report")


@dataclass(frozen=True)
class _Results:
    """Everything that is calculated for the report."""
    simulation: object
    eye: StatisticalEye
    presets: list
    preset_eyes: list


def _calculate(config, is_pam4, stage, phase, report):
    # The presets take almost all of the time.
    presets = (compare_pam4_presets if is_pam4 else compare_nrz_presets)(config, stage)
    preset_eyes = []
    for done, result in enumerate(presets):
        report(done, len(presets))
        preset_eyes.append(preset_statistical_eye(result))
    report(len(presets), len(presets))
    return _Results(run_simulation(config), calculate_statistical_eye(config, stage, phase), presets, preset_eyes)


def _png(widget):
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    widget.grab().save(buffer, "PNG")
    return bytes(buffer.data())


def _settings_rows(window, is_pam4, config):
    if is_pam4:
        channel_menu, ctle_menu, preset = window.pam4_channel_menu, window.pam4_ctle_menu, window.gen6_preset_current
        c0 = 1.0 - abs(config.cm2) - abs(config.cm1) - abs(config.cp1)
        transmitter = [
            ("TX Taps (C-2 / C-1 / C0 / C+1)", format_numbers([config.cm2, config.cm1, c0, config.cp1], 4)),
        ]
        pattern, phase = "Random PAM4", window.pam4_t_center_phase
    else:
        channel_menu, ctle_menu, preset = window.channel_menu, window.ctle_menu, window.current_preset
        c0 = calc_levels(window.cm1_current, window.cp1_current)[0]
        transmitter = [
            ("Preshoot / De-emphasis (dB)", format_numbers([config.pre_db, config.de_db], 2)),
            ("TX Taps (C-1 / C0 / C+1)", format_numbers([window.cm1_current, c0, window.cp1_current], 4)),
        ]
        pattern, phase = window.pattern_combo.currentText(), config.sampling_phase
    boost = config.ctle_gain
    return [
        ("Data Rate", channel_menu.rate),
        ("Test Pattern", f"{pattern}, {len(config.symbols)} symbols"),
        ("TX Preset", preset),
        *transmitter,
        ("Channel", channel_menu.full_description(config.channel_alpha)),
        ("RX Noise (RMS)", format_numbers([config.noise_rms], 3)),
        ("TX Jitter (RMS)", f"{format_numbers([config.jitter_rms], 3)} UI"),
        ("CTLE", ctle_menu.describe(boost) if ctle_menu.is_reference else f"Simplified, boost {boost:.3f}"),
        ("DFE Taps", format_numbers(config.dfe_taps, 3)),
        ("Sampling Phase", f"{format_numbers([phase / SPB], 3)} UI" + (", chosen automatically" if is_pam4 else "")),
    ]


def _simulation_table(simulation, config, is_pam4):
    if is_pam4:
        names = ("lower_eye", "middle_eye", "upper_eye", "minimum_eye")
        return Table(headers=("Measured After", "Lower Eye", "Middle Eye", "Upper Eye", "Smallest Eye", "Symbol Errors"), rows=[
            [stage, *(format_numbers([simulation.stages[stage].eye_metrics[name]], 4) for name in names),
             f"{simulation.stages[stage].symbol_errors} of {simulation.measured_symbols}"]
            for stage in STAGES
        ])
    rows = []
    for stage in STAGES:
        eye, errors, measured = measure_nrz_stage(simulation, config, stage)
        rows.append([stage, format_numbers([eye], 4), f"{errors} of {measured}"])
    return Table(headers=("Measured After", "Eye Height", "Bit Errors"), rows=rows)


def _statistical_table(eye, names):
    """Height and width of every eye at every target, and the error rate at the sampling point."""
    rows = []
    for index, name in enumerate(names):
        cells = [
            " x ".join(opening_texts(found)) if (found := eye.opening(index, target)).height > 0.0 else "closed"
            for target in TARGETS.values()
        ]
        rows.append([name, *cells, format_rate(found.error_rate)])
    return Table(headers=("Eye", *(f"At {target}" for target in TARGETS), "Error Rate"), rows=rows)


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
        self._config = config = window.pam4_config() if is_pam4 else window.nrz_config(MAX_EYE_TRACES)
        self._stage = window.pam4_rx_stage() if is_pam4 else window.nrz_rx_stage()
        self._phase = window.pam4_t_center_phase if is_pam4 else config.sampling_phase
        table = window.pam4_preset_table if is_pam4 else window.nrz_preset_table
        self._target = table.target_combo.currentText()
        self._settings = _settings_rows(window, is_pam4, self._config)
        self._time = datetime.now().strftime("%Y-%m-%d %H:%M")
        plots = (
            (window.pam4_wave_plot, window.pam4_eye_plot) if is_pam4 else (window.wave_plot, window.eye_plot)
        )
        self._plots = [
            Picture(_png(plot), description) for plot, description in zip(plots, ("Waveform", "Eye diagram"))
        ]

        self._progress = QProgressDialog("Calculating the report...", "Cancel", 0, 0, window)
        self._progress.setWindowTitle("Export Report")
        self._progress.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._progress.setWindowModality(Qt.WindowModal)
        self._progress.setMinimumDuration(0)
        self._progress.setAutoReset(False)
        self._progress.canceled.connect(self.cancel)
        self._progress.show()
        self._job = BackgroundJob(_WORKER, _calculate, self._config, is_pam4, self._stage, self._phase)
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
            text = report_html(self._title(), self._parts(self._job.future.result()))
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

    def _title(self):
        return f"PCIe {'PAM4' if self._is_pam4 else 'NRZ'} Equalization Report"

    def _parts(self, results):
        names = [name for name, _, _ in (PAM4_EYES if self._is_pam4 else NRZ_EYES)]
        openings = [smallest_opening(eye, TARGETS[self._target]) for eye in results.preset_eyes]
        best = best_opening(openings)
        return [
            Text(f"Created {self._time} with the PCIe TX/RX EQ Teaching Simulator."),
            Text(LIMITS),
            Heading("Settings"),
            Table(rows=self._settings),
            Heading("Simulation"),
            Text("Measured in one short sequence. An eye of 0 or less is closed. The plots show what the program showed."),
            _simulation_table(results.simulation, self._config, self._is_pam4),
            *self._plots,
            Heading("Statistical Eye"),
            Text(
                f"Measured after: {self._stage}. Height x width (UI) for endless random data, where decisions are wrong "
                "at most as often as the target error rate says. The last column is the error rate at the sampling point."
            ),
            _statistical_table(results.eye, names),
            *self._statistical_plots(results.eye),
            Heading("Preset Comparison"),
            Text(
                f"Measured after: {self._stage}, with the same channel, noise, jitter and CTLE. Every preset uses its own "
                f"automatic sampling phase{' and DFE taps' if self._stage == 'DFE' else ''}. Height and width are "
                f"statistical values at an error rate of {self._target}, and the largest height is the best."
                + ("" if best is not None else " No preset reaches this error rate.")
            ),
            Table(
                headers=preset_headers(self._stage, self._is_pam4), best=best,
                rows=[
                    preset_texts(result, opening_texts(opening), self._is_pam4)
                    for result, opening in zip(results.presets, openings)
                ],
            ),
        ]

    def _statistical_plots(self, eye):
        """Draw the plots of the statistical eye window without showing it."""
        window = StatisticalWindow(self._window, "", self._is_pam4, None)
        try:
            window.setAttribute(Qt.WA_DontShowOnScreen)
            window.show_result(eye, self._stage)
            window.resize(*STATISTICAL_SIZE)
            window.show()
            return [
                Picture(_png(window.eye_plot), f"Statistical eye with the contour at {window.target_combo.currentText()}"),
                Picture(_png(window.bathtub_plot), "Bathtub curve"),
            ]
        finally:
            window.close()
            window.deleteLater()


def on_export_report(window):
    kind = "pam4" if window.tabs.currentWidget() is window.pam4_tab else "nrz"
    path, _ = QFileDialog.getSaveFileName(window, "Export Report", f"pcie_eq_{kind}_report.html", FILE_FILTER)
    if path:
        ReportExporter(window, path)
