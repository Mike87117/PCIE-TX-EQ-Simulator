"""The report of a tab. The page draws its plots, and has the slow calculations done in another worker."""

from datetime import datetime

from pcie_eq.report_html import Picture, report_html
from pcie_eq.report_view import PICTURES, calculate_report, report_file_name, report_parts, report_title
from pcie_eq.result_texts import NRZ_EYES, PAM4_EYES, target_name
from webapp.drawing import Sheet
from webapp.windows import Job, draw_statistical_eye

__all__ = ["Report"]


class Report:
    """One report. It takes the settings at the start, so later changes do not matter."""

    def __init__(self, tab, preset_target):
        """preset_target names the error rate that the presets are compared at."""
        self._config, self._stage, self._units = tab.config(), tab.stage, tab.units
        self._settings, self._preset_target = tab.describe_settings(self._config), preset_target
        self._target, self._is_pam4 = tab.target, tab.key == "pam4"
        self._time = datetime.now().strftime("%Y-%m-%d %H:%M")
        self._results = None
        self.error, self.name = "", report_file_name(self._is_pam4)
        self.job = Job(object(), calculate_report, (self._config, self._stage, tab.phase(self._config)))

    def finish(self, job, results, error=""):
        self._results, self.error = results, error

    def sheet(self):
        """Return a Sheet with the two plots of the statistical eye."""
        sheet = Sheet()
        if self._results is not None:
            eyes = PAM4_EYES if self._is_pam4 else NRZ_EYES
            draw_statistical_eye(sheet, self._results.eye, eyes, self._target, self._units)
        return sheet

    def text(self, pictures):
        """Return the file. pictures are the waveform, the eye and the plots of sheet(), as the bytes of PNG files."""
        names = [name.format(target_name(self._target)) for name in PICTURES]
        shown = [Picture(bytes(picture), name) for picture, name in zip(pictures, names, strict=True)]
        return report_html(report_title(self._config), report_parts(
            self._results, self._config, self._stage, settings=self._settings, units=self._units,
            target_text=self._preset_target, time=self._time, plots=shown[:2], statistical_plots=shown[2:],
        ))
