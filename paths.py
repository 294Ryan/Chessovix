# -*- coding: utf-8 -*-
"""paths.py — Centralized path resolution for the whole project.

Two independent categories; do not mix them:

  1. resourcePath()  — read-only resources (Stockfish engine, opening book, ECO tsv, icons, prompts,
     fonts). Resolves correctly in a development run (python main.py), in PyInstaller onedir, and in
     onefile, regardless of the working directory.

  2. userDataDir()  — where user records (JSON/txt) are written. Always %APPDATA%\\Chessovix,
     separate from the install location (which may be Program Files without write permission) and
     left untouched when Inno Setup uninstalls.

Import this module for any file path instead of repeating
os.path.dirname(os.path.abspath(__file__)).
"""

import os
import sys

if getattr(sys, "frozen", False):
    # PyInstaller sets sys._MEIPASS: the temporary extraction folder in onefile mode, the exe folder
    # in onedir mode. It does not exist in a development run, so checking sys.frozen is enough.
    _baseDir = sys._MEIPASS
else:
    # Development run: base the path on this file rather than the caller's __file__ (the entry
    # script's __file__ is not always reliable).
    _baseDir = os.path.dirname(os.path.abspath(__file__))


def resourcePath(*parts):
    """Build the absolute path of a read-only resource.

    Usage examples:
        resourcePath("assets", "icons", "best.png")
        resourcePath("engines", "Perfect2023.bin")
    """
    return os.path.join(_baseDir, *parts)


def userDataDir():
    """Return the read/write user data directory (%APPDATA%\\Chessovix), creating it if needed.

    Write user records here, never to the install directory that resourcePath() points to.
    """
    baseDir = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(baseDir, "Chessovix")
    os.makedirs(path, exist_ok=True)
    return path