"""Exported report: the HTML, its contents, and the export from the window."""

import ast
import base64
import re
import time
from html.parser import HTMLParser
from pathlib import Path

import pytest
from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import QApplication, QFileDialog, QMessageBox, QProgressDialog

from main import PCIeTxEqSimulator
from pcie_eq import report_html as report_module
from pcie_eq.gui import report_export
from pcie_eq.gui.background_job import Stopped
from pcie_eq.gui.channel_menu import CUSTOM, REFLECTION
from pcie_eq.gui.preset_table import format_numbers
from pcie_eq.gui.report_export import ReportExporter
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import compare_nrz_presets, preset_statistical_eye, smallest_opening
from pcie_eq.report_html import Heading, Picture, Table, Text, report_html
from pcie_eq.statistical_eye import calculate_statistical_eye


class _Reader(HTMLParser):
    """Collects the tables, pictures and texts, and checks that every tag is closed."""

    def __init__(self, text):
        super().__init__()
        self.tables, self.pictures, self.best, self.tags, self.open, self.text = [], [], [], [], [], ""
        self.feed(text)
        self.close()
        assert self.open == []

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        self.tags.append(tag)
        if tag not in ("meta", "img"):
            self.open.append(tag)
        if tag == "table":
            self.tables.append([])
        elif tag == "tr":
            self.tables[-1].append([])
            if attributes.get("class") == "best":
                self.best.append(len(self.tables[-1]) - 1)
        elif tag in ("td", "th"):
            self.tables[-1][-1].append("")
        elif tag == "img":
            self.pictures.append((attributes["src"], attributes["alt"]))

    def handle_endtag(self, tag):
        assert self.open.pop() == tag

    def handle_data(self, data):
        self.text += data
        if self.open and self.open[-1] in ("td", "th"):
            self.tables[-1][-1][-1] += data


@pytest.fixture
def win(monkeypatch):
    monkeypatch.setattr(ReportExporter, "_offer_to_open", lambda self, name: None)
    window = PCIeTxEqSimulator()
    window.show()
    QApplication.processEvents()
    yield window
    window.close()


def _wait(exporter):
    end = time.monotonic() + 60
    while exporter.finished is None:
        assert time.monotonic() < end, "The export did not finish."
        QApplication.processEvents()
        time.sleep(0.002)
    return exporter.finished


def _export(win, path):
    assert _wait(ReportExporter(win, str(path)))
    return _Reader(path.read_text(encoding="utf-8"))


# ---------- HTML ----------

def test_html_module_needs_no_gui():
    tree = ast.parse(Path(report_module.__file__).read_text(encoding="utf-8"))
    names = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert set(names) == {"base64", "dataclasses", "html"}


def test_every_text_is_escaped():
    bad = '<script>alert("x")</script>&amp;'
    text = report_html(bad, [
        Heading(bad), Text(bad), Table(rows=[[bad, bad]]), Table(headers=(bad,), rows=[[bad]]), Picture(b"\x89PNG", bad),
    ])
    reader = _Reader(text)
    assert "script" not in reader.tags
    assert reader.tables == [[[bad, bad]], [[bad], [bad]]]
    assert reader.pictures == [("data:image/png;base64," + base64.b64encode(b"\x89PNG").decode(), bad)]


def test_best_row_is_marked():
    reader = _Reader(report_html("x", [Table(headers=("a",), rows=[["1"], ["2"], ["3"]], best=1)]))
    assert reader.best == [2]  # After the header row.
    assert _Reader(report_html("x", [Table(headers=("a",), rows=[["1"]])])).best == []


# ---------- Contents ----------

def test_nrz_report_agrees_with_the_program(win, tmp_path):
    win.slider_noise["slider"].setValue(20)
    win.slider_jitter["slider"].setValue(15)
    win.slider_ctle["slider"].setValue(250)
    win.slider_dfe1["slider"].setValue(40)
    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    reader = _export(win, tmp_path / "報告.html")
    settings, simulation, statistical, presets = reader.tables

    values = dict(settings)
    assert values["TX Preset"] == win.current_preset
    assert values["Data Rate"] == win.channel_menu.rate
    assert values["Channel"] == "Low-pass, alpha 0.080"
    assert (values["RX Noise (RMS)"], values["TX Jitter (RMS)"]) == ("0.020 = 8.0 mV", "0.015 UI = 0.938 ps")
    assert values["CTLE"] == "Simplified, boost 0.250"
    assert values["DFE Taps"] == "0.040 / 0.000 / 0.000"
    assert values["Sampling Phase"] == "0.500 UI"
    assert values["TX Taps (C-1 / C0 / C+1)"].split(" / ")[1] == f"{1 - abs(win.cm1_current) - abs(win.cp1_current):.4f}"

    assert [row[0] for row in simulation] == ["Measured After", "Channel", "CTLE", "DFE"]
    assert simulation[3][1:] == [f"{win.eye_metrics['eye_height']:.4f}", "0 of 492"]
    config = win.nrz_config()
    eye = calculate_statistical_eye(config, "DFE")
    found = eye.opening(0, 1e-12)
    assert statistical[1][4] == f"{found.height:.4f} x {found.width_ui:.3f}"

    results = compare_nrz_presets(config, "DFE")
    openings = [smallest_opening(preset_statistical_eye(result), 1e-12) for result in results]
    assert [row[0] for row in presets[1:]] == [f"Preset {result.preset}" for result in results]
    assert [row[2] for row in presets[1:]] == [f"{opening.height:.4f}" for opening in openings]
    assert [row[7] for row in presets[1:]] == [format_numbers(result.dfe_taps, 3) for result in results]
    heights = [opening.height for opening in openings]
    assert reader.best == [1 + heights.index(max(heights))]


def test_pam4_report_agrees_with_the_program(win, tmp_path):
    win.tabs.setCurrentIndex(1)
    win.gen6_preset_combo.setCurrentText("Q3")
    win.pam4_slider_noise["slider"].setValue(15)
    win.pam4_slider_ctle["slider"].setValue(200)
    win.pam4_slider_dfe[0]["slider"].setValue(40)
    win.pam4_rx_view_combo.setCurrentIndex(0)
    win.pam4_preset_table.target_combo.setCurrentText("1e-4")
    reader = _export(win, tmp_path / "r.html")
    settings, simulation, statistical, presets = reader.tables
    values = dict(settings)
    assert values["TX Preset"] == "Q3"
    assert values["TX Taps (C-2 / C-1 / C0 / C+1)"] == "0.0000 / 0.0000 / 0.9170 / -0.0830"
    assert values["Sampling Phase"] == f"{win.pam4_t_center_phase / 32:.3f} UI, chosen automatically after the CTLE"
    metrics = win.pam4_eye_metrics
    assert simulation[1][1:] == [
        *(f"{metrics[name]:.4f}" for name in ("lower_eye", "middle_eye", "upper_eye", "minimum_eye")),
        f"{win.pam4_symbol_errors} of {win.pam4_measured_symbols}",
    ]
    stages = run_simulation(win.pam4_config()).stages
    smallest = [f"{stages[stage].eye_metrics['minimum_eye']:.4f}" for stage in ("Channel", "CTLE", "DFE")]
    assert [row[4] for row in simulation[1:]] == smallest and len(set(smallest)) == 3
    assert [row[0] for row in statistical] == ["Eye", "Lower", "Middle", "Upper"]
    eye = calculate_statistical_eye(win.pam4_config(), "Channel", win.pam4_t_center_phase)
    found = [eye.opening(index, 1e-4) for index in range(3)]
    assert [row[1] for row in statistical[1:]] == [f"{one.height:.4f} x {one.width_ui:.3f}" for one in found]
    assert found[0].height != found[1].height
    assert [row[0] for row in presets[1:]] == [f"Q{index}" for index in range(10)]
    assert "at an error rate of 1e-4" in reader.text and "Measured after: Channel" in reader.text


def test_plots_are_complete_pictures(win, tmp_path):
    reader = _export(win, tmp_path / "r.html")
    assert [name for _, name in reader.pictures] == [
        "Waveform", "Eye diagram", "Statistical eye with the contour at 1e-12", "Bathtub curve",
    ]
    for source, _ in reader.pictures:
        image = QImage.fromData(base64.b64decode(source.split(",")[1]), "PNG")
        assert image.width() > 400 and image.height() > 150
        colors = {image.pixel(x, y) for x in range(0, image.width(), 5) for y in range(0, image.height(), 5)}
        assert len(colors) > 3
    # Nothing is loaded from elsewhere.
    text = (tmp_path / "r.html").read_text(encoding="utf-8")
    assert not re.search(r"https?://|<script|<link", text)


def test_report_without_an_open_eye_says_so(win, tmp_path):
    win.slider_noise["slider"].setValue(win.slider_noise["slider"].maximum())
    reader = _export(win, tmp_path / "r.html")
    assert reader.best == [] and "No preset reaches this error rate." in reader.text
    assert set(row[2] for row in reader.tables[3][1:]) == {"closed"}


def test_channel_descriptions(win, tmp_path):
    menu = win.channel_menu
    assert menu.full_description(0.08) == "Low-pass, alpha 0.080"
    menu.combo.setCurrentText(CUSTOM)
    assert menu.full_description(0.08) == "Custom Impulse (CSV) without a file, so Low-pass, alpha 0.080"
    path = tmp_path / "a very long file name of a measured channel.csv"
    path.write_text("0.5\n0.3\n", encoding="utf-8")
    menu.load_csv(str(path))
    text = menu.full_description(0.08)
    assert path.name in text and "DC gain 0.800" in text and str(tmp_path) not in text
    menu.combo.setCurrentText(REFLECTION)
    menu.strength_row["slider"].setValue(-150)
    menu.delay_row["slider"].setValue(24)
    assert menu.full_description(0.05).startswith("Low-pass + Reflection, alpha 0.050, strength -0.150, delay ")


# ---------- Export ----------

def test_later_changes_do_not_reach_the_report(win, tmp_path):
    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    before = _export(win, tmp_path / "a.html")
    exporter = ReportExporter(win, str(tmp_path / "b.html"))
    win.slider_noise["slider"].setValue(50)
    win.slider_dfe1["slider"].setValue(90)
    win.on_generate_new_waveform()
    win.tabs.setCurrentIndex(1)
    assert _wait(exporter)
    after = _Reader((tmp_path / "b.html").read_text(encoding="utf-8"))
    assert after.tables == before.tables


def test_export_leaves_the_program_unchanged(win, tmp_path):
    win.undo_history.record()
    windows = len(win.findChildren(report_export.StatisticalWindow))
    undo = win.action_undo.isEnabled()
    _export(win, tmp_path / "r.html")
    QApplication.sendPostedEvents(None, 52)  # DeferredDelete
    assert len(win.findChildren(report_export.StatisticalWindow)) == windows
    assert win.findChildren(QProgressDialog) == [] and win.findChildren(ReportExporter) == []
    assert not win.nrz_statistical.isVisible() and win.action_undo.isEnabled() == undo


def test_cancel_writes_nothing(win, tmp_path):
    path = tmp_path / "r.html"
    exporter = ReportExporter(win, str(path))
    job = exporter._job
    exporter._progress.canceled.emit()
    assert exporter.finished is False
    assert isinstance(job.future.exception(timeout=60), Stopped)
    QApplication.processEvents()
    assert not path.exists()


def test_closing_the_program_cancels_the_export(win, tmp_path):
    path = tmp_path / "r.html"
    exporter = ReportExporter(win, str(path))
    win.close()
    assert _wait(exporter) is False and not path.exists()


def test_a_file_that_cannot_be_written_is_reported(win, tmp_path, monkeypatch):
    messages = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: messages.append(text))
    exporter = ReportExporter(win, str(tmp_path / "missing" / "r.html"))
    assert _wait(exporter) is False
    assert len(messages) == 1 and messages[0].startswith("Could not create r.html.")


@pytest.mark.parametrize("tab, name", [(0, "pcie_eq_nrz_report.html"), (1, "pcie_eq_pam4_report.html")])
def test_menu_asks_for_the_file(win, tmp_path, monkeypatch, tab, name):
    asked, started = [], []
    answers = iter(["", str(tmp_path / "x.html")])
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (asked.append(args[2]) or next(answers), ""))
    monkeypatch.setattr(report_export, "ReportExporter", lambda window, path: started.append(path))
    win.tabs.setCurrentIndex(tab)
    win.action_export_report.trigger()
    assert started == []
    win.action_export_report.trigger()
    assert asked == [name] * 2 and started == [str(tmp_path / "x.html")]
