# -*- mode: python ; coding: utf-8 -*-
"""
packup.spec — PyInstaller build configuration for Chessovix (onedir, no console window)

Usage (project root, ASCII-only path, .venv activated and pyinstaller installed):
    pyinstaller --noconfirm --clean packup.spec

Output: dist\\Chessovix\\Chessovix.exe (since PyInstaller 6 the data lives in dist\\Chessovix\\_internal\\)

The folders map to resourcePath() in the program:
    assets/   icons / fonts / eco / prompts
    engines/  Stockfish, Perfect2023.bin, Perfect2023-LICENSE.txt
    root      LICENSE / THIRD_PARTY_NOTICES.md / TRADEMARK.md (read by "View full text" on the About page)

"""

import os

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(SPECPATH)    # SPECPATH is injected by PyInstaller: the folder containing this spec


def _p(*parts):
    return os.path.join(ROOT, *parts)


### Required Files Check ###
# Abort here if anything is missing, instead of building an exe that only fails at run time.
_REQUIRED = [
    _p("main.py"),
    _p("assets"),
    _p("assets", "prompts"),
    _p("assets", "eco"),
    _p("assets", "fonts", "UbuntuMono-Regular.ttf"),
    _p("engines", "stockfish-windows-x86-64-universal.exe"),
    _p("engines", "Perfect2023.bin"),
    _p("engines", "Perfect2023-LICENSE.txt"),
    _p("LICENSE"),
    _p("THIRD_PARTY_NOTICES.md"),
    _p("TRADEMARK.md"),
]
_missing = [path for path in _REQUIRED if not os.path.exists(path)]
if _missing:
    raise SystemExit(
        "[packup.spec] Build aborted, required files are missing:\n  " + "\n  ".join(_missing)
        + "\n(Run from the project root, and make sure engines/ contains Stockfish and the opening book)"
    )

### Icon ###
# Use the official .ico if it exists, otherwise the placeholder shipped in the repo (same logic as app_info.py).
_OFFICIAL    = _p("assets", "icons", "app_official.ico")
_PLACEHOLDER = _p("assets", "icons", "app_placeholder.ico")
ICON = _OFFICIAL if os.path.exists(_OFFICIAL) else _PLACEHOLDER

### Data Files: (source, relative path in the bundle) ###
datas = [
    (_p("assets"),                 "assets"),
    (_p("engines"),                "engines"),
    (_p("LICENSE"),                "."),
    (_p("THIRD_PARTY_NOTICES.md"), "."),
    (_p("TRADEMARK.md"),           "."),
]
binaries      = []
hiddenimports = []

# groq depends on httpx / pydantic / anyio and others; collect the whole package so nothing is missed (a safeguard)
_g_datas, _g_binaries, _g_hidden = collect_all("groq")
datas         += _g_datas
binaries      += _g_binaries
hiddenimports += _g_hidden

a = Analysis(
    ["main.py"],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,    # onedir: binaries are handed to COLLECT below
    name="Chessovix",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                # No compression: UPX is often flagged by antivirus, and there is no need to touch the bundled engine
    console=False,            # Do not show a black console window
    icon=ICON,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Chessovix",
)
