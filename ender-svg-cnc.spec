# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Creality SVG CNC standalone builds.

import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve()
BINARIES = []
if sys.platform == "win32":
    BINARIES.append((str(ROOT / "bin" / "svg2gcode.exe"), "bin"))
else:
    BINARIES.append((str(ROOT / "bin" / "svg2gcode"), "bin"))

datas = [
    (str(ROOT / "web" / "static"), "web/static"),
    (str(ROOT / "settings"), "settings"),
    (str(ROOT / "examples"), "examples"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "THIRD_PARTY_NOTICES.md"), "."),
    (str(ROOT / "README.md"), "."),
]

a = Analysis(
    [str(ROOT / "start-web.py")],
    pathex=[str(ROOT)],
    binaries=BINARIES,
    datas=datas,
    hiddenimports=["serial", "serial.tools.list_ports"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ender-svg-cnc",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="ender-svg-cnc",
)
