"""The program still shows what docs/USER_GUIDE_zh-TW.md says."""

import base64
import re
import sys
from html import unescape
from pathlib import Path

import pytest
from PyQt5.QtWidgets import QAbstractButton, QAction, QComboBox, QGroupBox, QLabel, QTabWidget

import user_guide_walk as walk
from main import OverviewSimulator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "docs"))
import build_manual  # noqa: E402
from build_manual import GITHUB, build_documents  # noqa: E402

GUIDE = (ROOT / "docs" / "USER_GUIDE_zh-TW.md").read_text(encoding="utf-8")
# Maps the number of a step to its text.
SECTIONS = {int(part[0]): part for part in GUIDE.split("\n## ") if part[0].isdigit()}
UPDATE_HINT = "If the change is intended, correct the guide and run python tests/user_guide_walk.py for new pictures."


@pytest.fixture
def window():
    win = OverviewSimulator()
    win.show()
    return win


def _check_step(win, step):
    """Check that all shown values are in the guide. Return the exact values of the guide and of the program."""
    section = SECTIONS[int(step.__name__.removeprefix("step_"))]
    shown = step(win)
    missing = [text for text in shown if text not in section]
    assert not missing, f"{step.__name__}: the program shows {missing}, but not the guide. {UPDATE_HINT}"
    return set(re.findall(r"-?\d+\.\d{3,}", section)), set(re.findall(r"-?\d+\.\d{3,}", " ".join(shown)))


def _check_steps(win, steps):
    """The guide may repeat values of earlier steps, but no value with three or more decimals is only in the guide."""
    known = set()
    for step in steps:
        in_guide, shown = _check_step(win, step)
        known |= shown
        assert in_guide <= known, f"{step.__name__}: nothing shows {in_guide - known}. {UPDATE_HINT}"


def test_nrz_steps(window):
    _check_steps(window, walk.STEPS[:7])


def test_data_rate_and_pam4_steps(window):
    """Apart from the other steps, so that both can run at the same time."""
    for step in walk.FAST_STEPS_BEFORE_8:
        step(window)
    _check_steps(window, walk.STEPS[7:])


def _names(win):
    """Return all names that a user can read in the windows that the guide mentions."""
    for action in (win.action_parameter_sweep, win.action_compare_rates):
        action.trigger()
    names = set()
    for kind in (QLabel, QAbstractButton):
        names |= {widget.text() for widget in win.findChildren(kind) if not win.is_out_of_sight(widget)}
    names |= {action.text() for action in win.findChildren(QAction)}
    for combo in win.findChildren(QComboBox):
        if not win.is_out_of_sight(combo):
            names |= {combo.itemText(index) for index in range(combo.count())}
    for tabs in win.findChildren(QTabWidget):
        names |= {tabs.tabText(index) for index in range(tabs.count())}
    names |= {box.title() for box in win.findChildren(QGroupBox)}
    return {name.replace("&", "").removesuffix("...") for name in names}


def test_names_and_shortcuts_exist(window):
    names = _names(window)
    window.nrz_sweep.close()
    window.nrz_rates.close()
    bold = set(re.findall(r"\*\*(.+?)\*\*", GUIDE))
    assert len(bold) > 30
    assert bold <= names, bold - names

    shortcuts = {
        action.text().replace("&", "").removesuffix("..."): action.shortcut().toString()
        for action in window.findChildren(QAction)
    }
    written = re.findall(r"\*\*([^*]+)\*\* （`(Ctrl\+.)`）", GUIDE)
    assert len(written) == GUIDE.count("Ctrl+")
    assert {name: shortcuts[name] for name, _ in written} == dict(written)


def test_the_guide_can_be_given_away_as_one_file(tmp_path):
    manual, path = build_documents(tmp_path)
    assert sorted(tmp_path.iterdir()) == sorted((manual, path))
    page = path.read_text(encoding="utf-8")
    pictures = re.findall(r"!\[[^\]]+\]\(([^)]+)\)", GUIDE)
    shown = re.findall(r'src="([^"]+)"', page)
    assert [base64.b64decode(picture.removeprefix("data:image/png;base64,")) for picture in shown] == [
        (ROOT / "docs" / picture).read_bytes() for picture in pictures
    ]
    # Every word of the guide is there, and no sign of Markdown is left.
    body = re.sub(r'src="[^"]+"', "", page[page.index("<body>"):page.index("<script>")])
    text = unescape(re.sub("<[^>]+>", "", re.sub("<nav.*?</nav>", "", body, flags=re.S)))
    assert not re.search(r"\*\*|\]\(|`|^#|^\|", text, re.M)
    source = re.sub(r"```\w*|^\|[-|]+\|$|^#+ |^- |^\d+\. (?!.*\n\n)|!?\[([^\]]+)\]\([^)]+\)", lambda found: found[1] or "", GUIDE, flags=re.M)
    assert _letters(text) == _letters(source)
    for link in re.findall(r'href="([^"]+)"', body):
        if link.startswith("#"):
            assert f'id="{link[1:]}"' in body
        else:
            assert link == manual.name or (ROOT / "docs" / link.removeprefix(GITHUB)).is_file(), link


@pytest.mark.parametrize("text", ["> A quotation", "#### Too deep", "- first\n  - inside", "| a | b |\n|---|\n| c |", "```\nopen"])
def test_the_page_refuses_what_it_cannot_show(text):
    with pytest.raises(ValueError):
        build_manual._block(text)


def _letters(text):
    return re.sub(r"[\s*`|\d.]", "", text)


def test_pictures_and_links_exist():
    links = set(re.findall(r"\]\(([^)]+)\)", GUIDE))
    assert all((ROOT / "docs" / link).is_file() for link in links)
    pictures = {f"images/user_guide/{path.name}" for path in walk.IMAGES.iterdir()}
    assert pictures == {link for link in links if link.endswith(".png")}
    assert "docs/USER_GUIDE_zh-TW.md" in (ROOT / "README.md").read_text(encoding="utf-8")
