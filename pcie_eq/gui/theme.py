"""Colors and style sheets of the redesigned tabs, in one place so that they stay the same everywhere."""

from pcie_eq.auto_advice import MARKED_COLOR

__all__ = [
    "ALERT", "CARD_STYLE", "CHOICE_STYLE", "GOOD", "LESSON_STYLE", "MAIN_BUTTON_STYLE", "MUTED", "PANEL_STYLE", "STAGE_STYLE", "TEXT", "TILE_STYLE",
    "WORSENED", "verdict_style",
]

TEXT, MUTED, ALERT = "#1b1f24", "#59636e", "#c62828"
# Of a difference. A smaller eye is not a problem in itself, so it is not as red as a closed one.
GOOD, WORSENED = "#1a7f37", "#a04b00"
_ACCENT, _ACCENT_LIGHT, _BORDER, _HOVER = "#1f6feb", "#e3eefc", "#c4cad1", "#f1f4f8"

STAGE_STYLE = f"""
StageButton {{ background: white; border: 1px solid {_BORDER}; border-radius: 6px; }}
StageButton:hover {{ background: {_HOVER}; }}
StageButton:focus {{ border: 1px solid {_ACCENT}; }}
StageButton:checked {{ background: {_ACCENT_LIGHT}; border: 2px solid {_ACCENT}; }}
StageButton QLabel {{ background: transparent; color: {TEXT}; }}
StageButton QLabel#summary {{ color: {MUTED}; }}
StageButton QLabel#summary[marked="true"] {{ background: rgb{MARKED_COLOR}; color: black; border-radius: 3px; }}
"""
PANEL_STYLE = f"""
StagePanel, LinkPanel {{ background: white; border: 1px solid {_BORDER}; border-radius: 6px; }}
QLabel#panelTitle {{ font-weight: bold; }}
"""
CHOICE_STYLE = f"""
QPushButton {{ background: white; border: 1px solid {_BORDER}; border-radius: 4px; padding: 3px 10px; }}
QPushButton:hover {{ background: {_HOVER}; }}
QPushButton:focus {{ border: 1px solid {_ACCENT}; }}
QPushButton:checked {{ background: {_ACCENT_LIGHT}; border: 1px solid {_ACCENT}; color: {_ACCENT}; }}
"""
MAIN_BUTTON_STYLE = f"""
QPushButton {{ background: {_ACCENT}; color: white; border: none; border-radius: 4px; padding: 6px 14px; font-weight: bold; }}
QPushButton:hover {{ background: #1a5fd0; }}
QPushButton:focus {{ border: 1px solid {TEXT}; }}
"""
CARD_STYLE = f"""
ResultCard {{ background: transparent; border: none; border-bottom: 1px solid {_HOVER}; }}
ResultCard QLabel {{ background: transparent; color: {MUTED}; }}
"""
TILE_STYLE = f"""
StageTile {{ background: white; border: 2px solid {_BORDER}; border-radius: 6px; }}
StageTile:hover {{ border-color: #8ab4f0; }}
StageTile[selected="true"] {{ background: #f3f8ff; border-color: {_ACCENT}; }}
StageTile QLabel {{ background: transparent; }}
QLabel#tileTitle {{ font-weight: bold; font-size: 14px; }}
QLabel#tileText {{ color: {MUTED}; }}
"""
LESSON_STYLE = """
LessonStrip { background: #fff8e1; border: 1px solid #f0d47a; border-radius: 6px; }
LessonStrip[done="true"] { background: #e6f4ea; border: 1px solid #8bc79a; }
LessonStrip QLabel { background: transparent; font-size: 14px; }
"""


def verdict_style(name, color):
    """The panel with the verdict, in a light shade of the color of its word."""
    background = {GOOD: "#e6f4ea", WORSENED: "#fff1e5"}.get(color, "#fdecea")
    return f"{name} {{ background: {background}; border: 1px solid {_BORDER}; border-radius: 6px; }}"
