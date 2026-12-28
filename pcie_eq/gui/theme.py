"""Colors and style sheets of the redesigned tabs, in one place so that they stay the same everywhere."""

from pcie_eq.auto_advice import MARKED_COLOR

__all__ = ["ALERT", "CARD_STYLE", "CHOICE_STYLE", "MUTED", "PANEL_STYLE", "STAGE_STYLE", "TEXT"]

TEXT, MUTED, ALERT = "#1b1f24", "#59636e", "#c62828"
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
CARD_STYLE = f"""
ResultCard {{ background: transparent; border: none; border-bottom: 1px solid {_HOVER}; }}
ResultCard QLabel {{ background: transparent; color: {MUTED}; }}
"""
