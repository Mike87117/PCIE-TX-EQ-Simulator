# Build a single-file Windows program, and the manual as one HTML file: pyinstaller PCIE-TX-EQ-Simulator.spec

import os
import sys

sys.path.insert(0, os.path.join(SPECPATH, "docs"))
from build_manual import build_manual

a = Analysis(
    ["main.py"],
    excludes=["tkinter", "pytest", "matplotlib", "scipy"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="PCIE-TX-EQ-Simulator",
    console=False,
    upx=False,
)
build_manual(DISTPATH)
