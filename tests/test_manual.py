"""The program still has what docs/MANUAL_zh-TW.html describes."""

import base64
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest
from PyQt5.QtWidgets import QAbstractButton, QAction, QComboBox, QDialog, QGroupBox, QLabel

import manual_walk
from main import OverviewSimulator
from pcie_eq.gui.units import DEFAULT_LIMITS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "docs"))
from build_manual import build_manual  # noqa: E402

GITHUB = "https://github.com/Mike87117/PCIE-TX-EQ-Simulator/blob/main/"


class _Manual(HTMLParser):
    """Collects the text, the names, the shortcuts, the links and the pictures, and checks that every tag is closed."""

    def __init__(self, source):
        super().__init__()
        self.text, self.names, self.shortcuts, self.rows = "", [], [], []
        self.links, self.pictures, self.ids, self.open = [], [], [], []
        self.feed(source)
        self.close()
        assert self.open == []

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        if tag not in ("meta", "img"):
            self.open.append(tag)
        if "id" in attributes:
            self.ids.append(attributes["id"])
        if tag == "a":
            self.links.append(attributes["href"])
        elif tag == "img":
            assert attributes["alt"]
            self.pictures.append(attributes["src"])
        elif tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            self.rows[-1].append("")

    def handle_endtag(self, tag):
        assert self.open.pop() == tag

    def handle_data(self, data):
        if self.open and self.open[-1] in ("style", "script"):
            return
        self.text += data
        if self.open and self.open[-1] == "b":
            self.names.append(data)
        elif self.open and self.open[-1] == "kbd":
            self.shortcuts.append((self.names[-1] if self.names else "", data))
        if "td" in self.open or "th" in self.open:
            self.rows[-1][-1] += data


MANUAL = _Manual((ROOT / "docs" / "MANUAL_zh-TW.html").read_text(encoding="utf-8"))


@pytest.fixture
def window():
    win = OverviewSimulator()
    win.show()
    yield win
    win.close()


def _clean(text):
    return text.replace("&", "").removesuffix("...")


def test_names_exist(window):
    for dialog in window.findChildren(QDialog):
        if dialog.layout() is None and hasattr(dialog, "_build"):
            dialog._build()
    names = {
        _clean(widget.text()) for kind in (QLabel, QAbstractButton) for widget in window.findChildren(kind)
        if not window.is_out_of_sight(widget)
    }
    names |= {_clean(action.text()) for action in window.findChildren(QAction)}
    names |= {box.title() for box in window.findChildren(QGroupBox)}
    names |= {
        combo.itemText(index) for combo in window.findChildren(QComboBox) if not window.is_out_of_sight(combo)
        for index in range(combo.count())
    }
    assert len(set(MANUAL.names)) > 50
    assert set(MANUAL.names) <= names, set(MANUAL.names) - names


def test_every_shortcut_is_listed_with_its_function(window):
    shortcuts = {
        _clean(action.text()): action.shortcut().toString()
        for menu in window.menuBar().actions() for action in menu.menu().actions() if action.text()
    }
    # The name of the Feature Guide comes after its key.
    del shortcuts["Feature Guide"]
    written = {(name, key) for name, key in MANUAL.shortcuts if key != "F1"}
    assert written == set(shortcuts.items()) and "按 F1 開啟 Feature Guide" in MANUAL.text


def test_walkthrough(window):
    first, summary = manual_walk.walkthrough(window)
    assert first[0] == "Preset 5" and first[2] == "Adc -7 dB" and "Preset 5 搭配 Adc -7 dB" in MANUAL.text
    height, width = re.search(r"height ([\d.]+ mV)   width ([\d.]+ ps)", summary).groups()
    assert f"眼高是 {height}，眼寬是 {width}。" in MANUAL.text
    assert "Passed, with" in summary


def test_the_usual_limits():
    written = {
        f"{rate} GT/s": limits for rates, *limits in filter(None, MANUAL.rows) if re.fullmatch(r"[\d、]+ GT/s", rates)
        for rate in rates.removesuffix(" GT/s").split("、")
    }
    assert written == {rate: [f"{height:g} mV", f"{width:g} UI"] for rate, (height, width) in DEFAULT_LIMITS.items()}


def test_the_manual_can_be_given_away_as_one_file(tmp_path):
    path = build_manual(tmp_path)
    assert [file.name for file in tmp_path.iterdir()] == [path.name]
    single = _Manual(path.read_text(encoding="utf-8"))
    assert single.text == MANUAL.text and len(single.pictures) == len(MANUAL.pictures) > 0
    for picture, source in zip(single.pictures, MANUAL.pictures):
        assert picture.startswith("data:image/")
        assert base64.b64decode(picture.split(",")[1]) == (ROOT / "docs" / source).read_bytes()


def test_links_and_pictures_exist():
    assert len(set(MANUAL.ids)) == len(MANUAL.ids)
    for link in MANUAL.links:
        if link.startswith("#"):
            assert link[1:] in MANUAL.ids, link
        else:
            assert link.startswith(GITHUB) and (ROOT / link.removeprefix(GITHUB)).is_file(), link
    assert all((ROOT / "docs" / picture).is_file() for picture in MANUAL.pictures)
    assert {f"images/manual/{path.name}" for path in manual_walk.IMAGES.iterdir()} <= set(MANUAL.pictures)
    for file in ("README.md", "docs/USER_GUIDE_zh-TW.md"):
        assert "MANUAL_zh-TW.html" in (ROOT / file).read_text(encoding="utf-8")
