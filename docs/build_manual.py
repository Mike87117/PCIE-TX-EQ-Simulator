"""
Write the manual as one HTML file that contains its pictures, so that it can be given to others without a folder.

    python docs/build_manual.py

The result is in dist. Building the program with PyInstaller writes it too.
"""

import base64
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parent
SOURCE = DOCS / "MANUAL_zh-TW.html"
FILE_NAME = "PCIE-TX-EQ-Simulator_使用說明.html"
_TYPES = {".png": "image/png", ".svg": "image/svg+xml"}


def _embed(match):
    path = DOCS / match[1]
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f'src="data:{_TYPES[path.suffix]};base64,{data}"'


def build_manual(folder):
    """Write the manual into a folder and return its path."""
    text = re.sub(r'src="(images/[^"]+)"', _embed, SOURCE.read_text(encoding="utf-8"))
    path = Path(folder) / FILE_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


if __name__ == "__main__":
    print(build_manual(DOCS.parent / "dist"))
