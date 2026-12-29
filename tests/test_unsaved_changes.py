"""Closing the window with unsaved settings, and saving without risk for the old file."""

import json

import pytest
from PyQt5.QtCore import QSaveFile
from PyQt5.QtWidgets import QFileDialog, QMessageBox

from main import PCIeTxEqSimulator
from pcie_eq.gui import safe_file, settings_file

# The shared test setup replaces this function.
ASK_TO_SAVE = settings_file.ask_to_save


@pytest.fixture
def win():
    window = PCIeTxEqSimulator()
    window.show()
    return window


@pytest.fixture
def answer(monkeypatch):
    """Answers the question. asked counts how often it was asked."""
    class Answer:
        value, asked = QMessageBox.Cancel, 0

        def __call__(self, window):
            self.asked += 1
            return self.value

    answer = Answer()
    monkeypatch.setattr(settings_file, "ask_to_save", answer)
    return answer


def _choose_file(monkeypatch, path):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))


def test_unchanged_window_closes_without_a_question(win, answer):
    assert win.close() and not win.isVisible()
    assert answer.asked == 0


@pytest.mark.parametrize("change", [
    lambda win: win.slider_alpha["slider"].setValue(50),
    lambda win: win.btn_new_wave.click(),
    lambda win: win.gen6_preset_combo.setCurrentText("Q5"),
    lambda win: win.channel_menu.rate_combo.setCurrentText("32 GT/s"),
])
def test_cancel_keeps_the_window_and_its_other_windows_open(win, answer, change):
    win.on_statistical_eye()
    win.on_compare_presets()
    win.channel_menu.chart_button.click()
    change(win)
    others = win.nrz_statistical, win.nrz_preset_table, win.channel_menu._chart
    assert not win.close()
    assert win.isVisible() and all(other.isVisible() for other in others)
    answer.value = QMessageBox.Discard
    assert win.close()
    assert answer.asked == 2
    assert not win.isVisible() and not any(other.isVisible() for other in others)


def test_view_changes_and_undone_changes_need_no_saving(win, answer):
    win.rx_view_combo.setCurrentText("CTLE")
    win.tabs.setCurrentWidget(win.pam4_tab)
    win.slider_alpha["slider"].setValue(50)
    win.action_undo.trigger()
    assert win.close()
    assert answer.asked == 0


def test_saved_and_loaded_settings_need_no_saving(win, answer, tmp_path):
    path = str(tmp_path / "settings.json")
    win.slider_alpha["slider"].setValue(50)
    win.save_settings(path)
    assert not win.undo_history.has_unsaved_changes()
    win.on_reset_all()
    assert win.undo_history.has_unsaved_changes()
    win.load_settings(path)
    assert win.close()
    assert answer.asked == 0


def test_text_still_being_typed_counts_as_a_change(win, answer, monkeypatch):
    edit = win.slider_alpha["edit"]
    monkeypatch.setattr(win, "focusWidget", lambda: edit)
    monkeypatch.setattr(edit, "clearFocus", edit.editingFinished.emit)
    edit.setText("0.050")
    assert not win.close()
    assert win.channel_alpha_current == 0.05


def test_save_answer_saves_and_closes(win, answer, monkeypatch, tmp_path):
    answer.value = QMessageBox.Save
    win.slider_alpha["slider"].setValue(50)
    _choose_file(monkeypatch, "")  # The file dialog is canceled.
    assert not win.close() and win.isVisible()

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warnings.append(text))
    _choose_file(monkeypatch, tmp_path / "missing" / "settings.json")
    assert not win.close() and win.isVisible()
    assert "Could not save" in warnings.pop()

    path = tmp_path / "settings.json"
    _choose_file(monkeypatch, path)
    assert win.close() and not win.isVisible()
    assert json.loads(path.read_text(encoding="utf-8"))["nrz"]["channel"]["lowpass_alpha"] == 0.05


def test_question_offers_save_discard_and_cancel(win, monkeypatch):
    seen = []
    monkeypatch.setattr(QMessageBox, "question", lambda *args: seen.append(args) or QMessageBox.Discard)
    assert ASK_TO_SAVE(win) == QMessageBox.Discard
    assert seen[0][3:] == (QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)


@pytest.mark.parametrize("failure", ["write", "commit"])
def test_failed_save_keeps_the_old_file(win, monkeypatch, tmp_path, failure):
    path = tmp_path / "settings.json"
    win.save_settings(str(path))
    before = path.read_bytes()

    class FullDisk(QSaveFile):
        def write(self, data):
            return super().write(data[:100]) if failure == "write" else super().write(data)

        def commit(self):
            self.cancelWriting()
            return super().commit()

    monkeypatch.setattr(safe_file, "QSaveFile", FullDisk)
    win.slider_alpha["slider"].setValue(50)
    with pytest.raises(OSError):
        win.save_settings(str(path))
    assert path.read_bytes() == before
    assert [file.name for file in tmp_path.iterdir()] == ["settings.json"]
    assert win.undo_history.has_unsaved_changes()
