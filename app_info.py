# -*- coding: utf-8 -*-
"""app_info.py — Product information constants shared by the whole application.

Why they live here:
  1. When chesscom_loader.py calls the official chess.com Published-Data API, the User-Agent must be
     a meaningful string that includes contact information (otherwise Cloudflare blocks the request
     with a 403). It is assembled from the constants here and must not be hard-coded at the call
     site.
  2. The "App Info" panel (showing product name, author, version, GitHub link, etc.) reads these
     same constants, so both places always show identical information. Releasing a new version or
     changing the contact details only requires editing this one file, with no strings to hunt down
     elsewhere.
"""

import os

from paths import resourcePath

APP_NAME      = "Chessovix"
APP_VERSION   = "1.0.0"
AUTHOR        = "294Ryan"
GITHUB_URL    = "https://github.com/294Ryan/Chessovix"
DESCRIPTION   = "A local Stockfish-powered chess game analyzer with AI coaching."

# chess.com's Published-Data API requires a meaningful User-Agent with contact information; build it
# from the constants above.
USER_AGENT = f"{APP_NAME}/{APP_VERSION} (personal desktop app; contact: {GITHUB_URL})"

# Application icon: the official .ico if present (not tracked in Git), otherwise the placeholder
# shipped in the repo, so forks and runs from source do not break.
_OFFICIAL_ICON    = resourcePath("assets", "icons", "app_official.ico")
_PLACEHOLDER_ICON = resourcePath("assets", "icons", "app_placeholder.ico")
APP_ICON = _OFFICIAL_ICON if os.path.exists(_OFFICIAL_ICON) else _PLACEHOLDER_ICON


### About Page Content ###
# Read by the About tab in settings.py. Fields marked TODO are filled in by the author; verify the
# third-party license fields against each project's official page before release.

COPYRIGHT_NOTICE = "© 2026 294Ryan"    # Leave empty to hide this row
CONTACT          = "https://github.com/294Ryan/Chessovix/issues"    # Leave empty to hide this row

LICENSE_SUMMARY = (
    "Chessovix is free software licensed under GPL-3.0-or-later. "
    "Source code and artwork are covered by the GPL. "
    "Bundled files in engines/ keep their own licenses "
    "(Stockfish: GPL-3.0; Perfect2023.bin: freeware, non-commercial, may not be sold). "
    "The product name and official app icon are trademarks and are not "
    "licensed for use in derivative products."
)

# The project's own licenses, split by scope (the order is the display order).
#   scope   : Scope name (left column)
#   covers  : Which files / content it covers
#   license : License name (shown in bold)
#   note    : Extra note (optional)
LICENSE_SCOPES = [
    {
        "scope": "Application source code",
        "covers": "*.py (main / widgets / settings / analyzer / coach ...)",
        "license": "GPL-3.0-or-later",
        "note": "",
    },
    {
        "scope": "AI Coach prompts",
        "covers": "assets/prompts/",
        "license": "GPL-3.0-or-later",
        "note": "",
    },
    {
        "scope": "Icons",
        "covers": "assets/icons (original artwork by the author)",
        "license": "GPL-3.0-or-later",
        "note": "The official app icon is excluded (see below).",
    },
    {
        "scope": "Bundled engine & opening book",
        "covers": "engines/ (Stockfish, Perfect2023.bin)",
        "license": "Their own licenses",
        "note": "Stockfish: GPL-3.0. Perfect2023.bin: freeware, non-commercial, unmodified, not for sale.",
    },
    {
        "scope": "Product name & app icon",
        "covers": "\"Chessovix\" name and the official app icon (app_official.ico)",
        "license": "Trademark (no rights granted by the GPL)",
        "note": "Forks must use a different name and icon. See Trademark policy.",
    },
]

# Targets of the "View full text" buttons on the License card: {button text: resourcePath path
# parts}.
# The files are LICENSE / THIRD_PARTY_NOTICES.md / TRADEMARK.md in the project root; when packaging,
# the datas of packup.spec place them in the root of the packaged app.
LICENSE_TEXT_FILES = {
    "Project license":     ("LICENSE",),
    "Third-party notices": ("THIRD_PARTY_NOTICES.md",),
    "Trademark policy":    ("TRADEMARK.md",),
    "Perfect2023 license": ("engines", "Perfect2023-LICENSE.txt"),
}

THIRD_PARTY = [
    {
        "name": "Stockfish",
        "use": "Chess engine (bundled in engines/, unmodified)",
        "license": "GPL-3.0",
        "url": "https://github.com/official-stockfish/Stockfish",
    },
    {
        "name": "python-chess",
        "use": "Chess logic / UCI",
        "license": "GPL-3.0-or-later",
        "url": "https://github.com/niklasf/python-chess",
    },
    {
        "name": "PyQt5",
        "use": "GUI toolkit",
        "license": "GPL-3.0 / Riverbank Commercial License",
        "url": "https://www.riverbankcomputing.com/software/pyqt/",
    },
    {
        "name": "Groq SDK",
        "use": "AI Coach API client",
        "license": "Apache-2.0",
        "url": "https://github.com/groq/groq-python",
    },
    {
        "name": "Ubuntu Mono",
        "use": "UI font",
        "license": "Ubuntu Font Licence 1.0 (Ubuntu-font-1.0)",
        "url": "https://ubuntu.com/legal/font-licence",
    },
    {
        "name": "lichess chess-openings",
        "use": "Opening names (ECO TSV)",
        "license": "CC0-1.0",
        "url": "https://github.com/lichess-org/chess-openings",
    },
    {
        "name": "Perfect2023.bin",
        "use": "Opening book (Polyglot BIN, bundled in engines/, unmodified)",
        "license": "Freeware: free non-commercial distribution only; may not be sold",
        "url": "https://sites.google.com/site/computerschess/perfect-2023-books",
    },
]