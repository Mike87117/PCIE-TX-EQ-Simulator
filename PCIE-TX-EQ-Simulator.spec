# Build a single-file Windows program: pyinstaller PCIE-TX-EQ-Simulator.spec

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
