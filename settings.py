import os
import json
import copy
import math
import threading

import base64
import tempfile
import sys
import platform
import html

import app_info
from paths import userDataDir, resourcePath
from alert_dialog import alertWarning, showTextViewer
from popup_style import TOOLTIP_QSS, COMBO_POPUP_QSS, polishComboPopups


_SETTINGS_FILENAME = "settings.json"


def loadPersistedSettings():
    """Load the settings saved last time at startup and auto-correct them.

    - Only invalid values (wrong type, out of range, not among the options) are corrected: that
      field falls back to the new default; valid user settings are always kept.
    - Missing fields get their default value; old fields that no longer exist in DEFAULT_SETTINGS
      are removed.
    - Whenever anything was corrected, the file is written back immediately (no backup).

    A missing file means first launch: return the defaults without writing a file. A corrupted file
    (not valid JSON, or not an object) counts as entirely invalid: the whole file is reset to the
    defaults and written back. Other read errors (permissions, etc.) only fall back to the defaults
    without overwriting the file.
    """
    result = copy.deepcopy(DEFAULT_SETTINGS)
    path = os.path.join(userDataDir(), _SETTINGS_FILENAME)
    needsWrite = False
    try:
        with open(path, "r", encoding="utf-8") as f:
            saved = json.load(f)
    except FileNotFoundError:
        return result
    except ValueError:        # JSONDecodeError and UnicodeDecodeError are both ValueError
        saved = None
    except OSError:
        return result

    if not isinstance(saved, dict):
        needsWrite = True
    else:
        validators = _settingValidators()
        for key in DEFAULT_SETTINGS:
            if key not in saved:
                needsWrite = True
            elif validators[key](saved[key]):
                result[key] = copy.deepcopy(saved[key])
            else:
                needsWrite = True
        if any(key not in DEFAULT_SETTINGS for key in saved):
            needsWrite = True

    if needsWrite:
        savePersistedSettings(result)
    return result


def savePersistedSettings(settingsDict):
    """Write %APPDATA%\\Chessovix\\settings.json and return whether it succeeded.

    The caller (_onOk()) shows a warning on failure, so a failed save is never silent. It writes a
    temporary file in the same folder first and then calls os.replace(), so an interruption cannot
    leave a half-written settings file (startup auto-correction writes this file too).
    """
    path = os.path.join(userDataDir(), _SETTINGS_FILENAME)
    tmpPath = path + ".tmp"
    try:
        with open(tmpPath, "w", encoding="utf-8") as f:
            json.dump(settingsDict, f, ensure_ascii=False, indent=2)
        os.replace(tmpPath, path)
        return True
    except OSError:
        try:
            os.remove(tmpPath)
        except OSError:
            pass
        return False

### Embedded Base64 PNGs ###
_UP_ARROW_B64   = "iVBORw0KGgoAAAANSUhEUgAAAAoAAAAGCAYAAAD68A/GAAAAKElEQVR4nGNgQAOrVq36jy6GAUCKYJgoRTgVY1OEoRifIhTFxCgEYQA5qWiY15b9RQAAAABJRU5ErkJggg=="
_DOWN_ARROW_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAoAAAAGCAYAAAD68A/GAAAAI0lEQVR4nGNYtWrVf2IwA1GKYIAoRfgUYyjCphinImTF2MQBVz9omOfFlv8AAAAASUVORK5CYII="
_CHECK_B64      = "iVBORw0KGgoAAAANSUhEUgAAAAwAAAAICAYAAADN5B7xAAAAH0lEQVR4nGNgIAD+QwEhdQOt+D8WQLSpRDuDZHcTCwC5/ke5gntLTAAAAABJRU5ErkJggg=="

_tmpDir   = None
_iconPaths = {}     # {name: path}

def _ensureIcons():
    """Write the embedded PNGs to a temp dir on the first call and cache the paths.

    Later calls return the cached paths directly.
    """
    global _tmpDir
    if _iconPaths:
        return
    _tmpDir = tempfile.mkdtemp(prefix="chess_settings_")
    icons = {
        "up_arrow":   _UP_ARROW_B64,
        "down_arrow": _DOWN_ARROW_B64,
        "check":      _CHECK_B64,
    }
    for name, b64 in icons.items():
        path = os.path.join(_tmpDir, f"{name}.png")
        with open(path, "wb") as f:
            f.write(base64.b64decode(b64))
        _iconPaths[name] = path.replace("\\", "/")    # Qt stylesheets need forward slashes
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QDoubleSpinBox, QComboBox, QCheckBox, QLineEdit, QFrame,
    QSizePolicy, QWidget, QListWidget, QStackedWidget, QGridLayout, QScrollArea,
    QApplication, QPlainTextEdit
)
from PyQt5.QtCore import Qt, pyqtSignal, QTimer, QT_VERSION_STR, PYQT_VERSION_STR


def _esc(text):
    return html.escape(str(text or ""))


def _aboutLink(url):
    """Format a link for the About page.

    Only http(s) becomes a clickable link; anything else is shown as plain text.
    """
    url = str(url or "")
    if url.lower().startswith(("http://", "https://")):
        return f'<a href="{html.escape(url, quote=True)}" style="color:#4a9eff;">{_esc(url)}</a>'
    return _esc(url)


### Default Settings ###
DEFAULT_SETTINGS = {
    "threads":      1,
    "hash":         128,
    "multipv":      3,
    # Analysis mode, amber arrow: the opponent's best next move after the move (off by default)
    "showArrow":    False,
    # Analysis mode, blue arrow: the better move the mover originally had; hidden when the move
    # played is already the top choice (on by default)
    "showBestArrow": True,
    "coachApiKey":  "",
    "coachModel":   "",
    "varAnalysisMode": "fast",
    # Main-line analysis mode chosen with the ▾ next to Analyze: fast/standard/deep/custom
    "analysisMode":    "standard",
    "customDepth":     None,
    "customMaxTime":   None,    # Milliseconds, None = not set
    "moveNotation":    "san",   # "san" | "unicode"
    "chartKeyClasses": ["Brilliant", "Great", "Mistake", "Blunder"],
    "winpLossClasses": ["Inaccuracy", "Mistake", "Blunder", "Great", "Brilliant"],
    "coachLanguage":   "English",
    "rightPanelFontScale": 1.0,  # Text scale of the Moves list + Analysis/Coach/Summary panels
    ### Game (Play Against the Computer) ###
    "gameDifficulty":  "intermediate",   # intermediate/advanced/expert/master/genius/max/custom
    "gameCustomElo":   None,    # None = no strength limit (Custom only); when set it must be within 1320–3190
    "gameCustomTime":  None,    # Seconds; None = use the fixed default of 1.5 seconds (Custom only)
    "gameLiveAnalysis": False,
    # Game amber arrow (the best next move when it is the user's turn), off by default; depends on
    # gameLiveAnalysis
    "gameShowArrow":    False,
    # Game blue arrow (the better move for the move just played), off by default; depends on
    # gameLiveAnalysis
    "gameShowBestArrow": False,
}

### Game Difficulty Presets: (key, label, elo, timeMin, timeMax) ###
# elo=None means no strength limit (Max); the elo/time of Custom are resolved separately in
# resolvePlayConfig().
# Stockfish 19's UCI_Elo only accepts 1320–3190, so the lowest tier is Intermediate 1350.
PLAY_DIFFICULTIES = [
    ("intermediate", "Intermediate", 1350, 0.8, 1.5),
    ("advanced",     "Advanced",     1700, 0.8, 1.7),
    ("expert",       "Expert",       2000, 0.8, 1.9),
    ("master",       "Master",       2500, 0.8, 2.1),
    ("genius",       "Genius",       3000, 0.8, 2.4),
    ("max",          "Max",          None, 0.0, 3.0),
    ("custom",       "Custom",       None, None, None),
]
DEFAULT_GAME_DIFFICULTY = "intermediate"

CUSTOM_ELO_MIN = 1320    # Lower / upper bounds of Stockfish 19's UCI_Elo
CUSTOM_ELO_MAX = 3190
_CUSTOM_TIME_MAX = 10.0

_PLAY_CUSTOM_DEFAULT_TIME = 1.5    # Fixed default thinking time (seconds) when Custom leaves the time empty


def _difficultyPreset(key):
    """Find the difficulty preset row by key.

    If it is not found (in theory this cannot happen after auto-correction), fall back to the
    default difficulty.
    """
    for p in PLAY_DIFFICULTIES:
        if p[0] == key:
            return p
    return next(p for p in PLAY_DIFFICULTIES if p[0] == DEFAULT_GAME_DIFFICULTY)


def resolvePlayConfig(settingsDict):
    """Resolve the current game parameters in Settings into an immutable play-config snapshot.

    Call timing: only once, at the moment a new game is started. The whole game then keeps using
    this snapshot instead of reading the live Settings. Changes to difficulty/Elo/time made by the
    user during a game only apply to the next game; the caller (LiveGameEngine) holds the snapshot
    instead of reading settings live.
    """
    difficulty = settingsDict.get("gameDifficulty", DEFAULT_GAME_DIFFICULTY)
    preset = _difficultyPreset(difficulty)
    difficulty, label, presetElo, tMin, tMax = preset

    if difficulty == "custom":
        elo = settingsDict.get("gameCustomElo")
        customTime = settingsDict.get("gameCustomTime")
        if customTime is None:
            tMin = tMax = _PLAY_CUSTOM_DEFAULT_TIME
        else:
            tMin = tMax = float(customTime)
    else:
        elo = presetElo

    return {
        "difficulty":          difficulty,
        "label":               label,
        "elo":                 elo,
        "timeMin":             tMin,
        "timeMax":             tMax,
        "liveAnalysis":        bool(settingsDict.get("gameLiveAnalysis", False)),
        "showBestArrow":       bool(settingsDict.get("gameShowBestArrow", False)),
        "showNextArrow":       bool(settingsDict.get("gameShowArrow", False)),
    }


def opponentDisplayName(playConfig):
    """Format the computer's name for the name field above the board and the game-over panel.

    The same function is shared by both places. playConfig should be the
    snapshot returned by resolvePlayConfig(), so the name cannot change during a game just because
    the user adjusts Settings midway.
    """
    difficulty = playConfig["difficulty"]
    elo = playConfig["elo"]
    if difficulty == "custom":
        if elo:
            return f"Stockfish-{elo}ELO"
        # Custom with an empty Elo = full strength; reuse the Max presentation to avoid a value-less
        # XXXXELO
        return "Stockfish-Max"
    if difficulty == "max":
        return "Stockfish-Max"
    return f"Stockfish-{playConfig['label']}"

### Move Classification List (Same Order as the Summary Panel) ###
_CLS_ORDER = [
    "Brilliant", "Great", "Book", "Best", "Excellent",
    "Good", "Inaccuracy", "Mistake", "Blunder",
]

### Moves List Win-Rate Classifications (Book Excluded) ###
_WINP_CLS_ORDER = [c for c in _CLS_ORDER if c != "Book"]

### Reply Language Dropdown Options (the Last One Is Custom Input) ###
_LANGUAGES = [
    "English", "繁體中文", "簡體中文", "日本語", "한국어",
    "Español", "Français", "Deutsch", "Custom...",
]

### Analyze / Branch Analysis Mode Options (Custom Replaces the Old Max) ###
_MODE_OPTIONS = [
    ("fast",     "Fast"),
    ("standard", "Standard"),
    ("deep",     "Deep"),
    ("custom",   "Custom"),
]

### Hash Dropdown Options (Shared by the Settings Window and the Auto-Correction) ###
_HASH_OPTIONS = [16, 64, 128, 256, 512]


### Validators for Settings Auto-Correction: Every DEFAULT_SETTINGS Key Needs One ###
def _isInt(v):
    return type(v) is int          # Exclude bool (bool is a subclass of int)


def _isNum(v):
    return type(v) in (int, float) and math.isfinite(v)


def _isBool(v):
    return type(v) is bool


def _isStr(v):
    return isinstance(v, str)


def _optInt(lo, hi):
    return lambda v: v is None or (_isInt(v) and lo <= v <= hi)


def _choice(options):
    """Return a validator that requires v to appear in options with the same type and an equal value.

    This keeps True == 1 and 128.0 == 128 from slipping through.
    """
    return lambda v: any(type(v) is type(o) and v == o for o in options)


def _classList(order):
    return lambda v: isinstance(v, list) and all(_isStr(c) and c in order for c in v)


def _settingValidators():
    modeKeys = [k for k, _ in _MODE_OPTIONS]
    return {
        "threads":          lambda v: _isInt(v) and 1 <= v <= (os.cpu_count() or 8),
        "hash":             _choice(_HASH_OPTIONS),
        "multipv":          lambda v: _isInt(v) and 3 <= v <= 5,
        "showArrow":        _isBool,
        "showBestArrow":    _isBool,
        "coachApiKey":      _isStr,
        "coachModel":       _isStr,
        "varAnalysisMode":  _choice(modeKeys),
        "analysisMode":     _choice(modeKeys),
        "customDepth":      _optInt(1, 40),
        "customMaxTime":    _optInt(1, 60000),
        "moveNotation":     _choice(["san", "unicode"]),
        "chartKeyClasses":  _classList(_CLS_ORDER),
        "winpLossClasses":  _classList(_WINP_CLS_ORDER),
        "coachLanguage":    lambda v: _isStr(v) and v.strip() != "",
        "rightPanelFontScale": lambda v: _isNum(v) and 0.8 <= v <= 1.5,
        "gameDifficulty":   _choice([p[0] for p in PLAY_DIFFICULTIES]),
        "gameCustomElo":    _optInt(CUSTOM_ELO_MIN, CUSTOM_ELO_MAX),
        "gameCustomTime":   lambda v: v is None or (_isNum(v) and 0 < v <= _CUSTOM_TIME_MAX),
        "gameLiveAnalysis": _isBool,
        "gameShowArrow":    _isBool,
        "gameShowBestArrow": _isBool,
    }


class _EloSpinBox(QSpinBox):
    """Custom Elo input spin box.

    The minimum value CUSTOM_ELO_MIN-1 acts as "Unlimited" (it shows special text); the other values
    are CUSTOM_ELO_MIN–CUSTOM_ELO_MAX. The arrow keys never stop at an intermediate value other than
    1319 (Unlimited): Unlimited ↑ goes straight to 1320, and going down below 1320 returns to
    Unlimited.
    """

    def stepBy(self, steps):
        v = self.value()
        if v == self.minimum():
            if steps > 0:
                self.setValue(CUSTOM_ELO_MIN)
            return
        target = v + steps * self.singleStep()
        self.setValue(self.minimum() if target < CUSTOM_ELO_MIN else target)


class SettingsDialog(QDialog):
    _fetchSuccess = pyqtSignal(list)
    _fetchFail    = pyqtSignal(str)

    def __init__(self, settings: dict, availableModels: list = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumSize(820, 480)
        self.resize(850, 560)
        self.setModal(True)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        self._settings = dict(settings)    # Working copy; not applied on Cancel
        self._fetchedModels = list(availableModels) if availableModels else []

        self._fetchSuccess.connect(self._applyFetchedModels)
        self._fetchFail.connect(self._applyFetchError)
        self._hasCachedModels = bool(self._fetchedModels)

        outerLayout = QVBoxLayout(self)
        outerLayout.setContentsMargins(0, 0, 0, 0)
        outerLayout.setSpacing(0)

        bodyLayout = QHBoxLayout()
        bodyLayout.setContentsMargins(0, 0, 0, 0)
        bodyLayout.setSpacing(0)

        ### Left Category Navigation ###
        navContainer = QWidget()
        navContainer.setObjectName("navContainer")
        navLayout = QVBoxLayout(navContainer)
        navLayout.setContentsMargins(0, 14, 0, 14)
        navLayout.setSpacing(2)

        navTitle = QLabel("SETTINGS")
        navTitle.setObjectName("navTitle")
        navTitle.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        navTitle.setContentsMargins(0, 0, 0, 10)
        navLayout.addWidget(navTitle)

        self._navList = QListWidget()
        self._navList.setObjectName("navList")
        self._navList.setFixedWidth(170)
        self._navList.setFrameShape(QFrame.Shape.NoFrame)
        self._navList.addItems(["Stockfish", "Analysis Modes", "Board / Display", "AI Coach", "Game"])
        self._navList.currentRowChanged.connect(self._onNavChanged)
        navLayout.addWidget(self._navList, stretch=1)

        # About sits on its own at the bottom of the navigation bar, using a second QListWidget with
        # the same objectName so the stylesheet is shared. The two lists are mutually exclusive, see
        # _onNavChanged / _onAboutNavChanged.
        self._navAbout = QListWidget()
        self._navAbout.setObjectName("navList")
        self._navAbout.setFixedWidth(170)
        self._navAbout.setFrameShape(QFrame.Shape.NoFrame)
        self._navAbout.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._navAbout.addItem("ⓘ ABOUT")
        self._navAbout.currentRowChanged.connect(self._onAboutNavChanged)
        navLayout.addWidget(self._navAbout)

        bodyLayout.addWidget(navContainer)

        ### Right Content Area (Pages + Bottom Button Row) ###
        rightLayout = QVBoxLayout()
        rightLayout.setContentsMargins(20, 18, 20, 14)
        rightLayout.setSpacing(12)

        # Every page is wrapped in its own QScrollArea (as needed): the scrollbar appears only when
        # that page's content (including wrapped text) is taller than the viewport, independent of
        # other pages, and is re-evaluated on resize.
        self._stack = QStackedWidget()
        self._pageScrolls = []
        for build in (self._buildStockfishPage, self._buildAnalysisModesPage,
                      self._buildDisplayPage, self._buildAiCoachPage,
                      self._buildPlayPage, self._buildAboutPage):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            scroll.setWidget(build())
            self._pageScrolls.append(scroll)
            self._stack.addWidget(scroll)
        rightLayout.addWidget(self._stack, stretch=1)
        rightLayout.addWidget(self._buildButtonRow())

        bodyLayout.addLayout(rightLayout, stretch=1)
        outerLayout.addLayout(bodyLayout)

        self._applyStyle()
        polishComboPopups(self)    # The item style of the dropdown list only takes effect with a delegate
        self._repolishStack()
        # The About list has one row, so fix its height to one row (measured after the stylesheet is
        # applied)
        self._navAbout.setFixedHeight(
            max(self._navAbout.sizeHintForRow(0), 36) + 2 * self._navAbout.frameWidth() + 2
        )
        self._navList.setCurrentRow(0)

        # If a cached model list was passed in, show the dropdown directly (no need to Fetch again)
        if self._hasCachedModels:
            self._applyFetchedModels(self._fetchedModels)

    def _showPage(self, index):
        self._stack.setCurrentIndex(index)
        bar = self._pageScrolls[index].verticalScrollBar()
        bar.setValue(0)
        # Reset to zero once more after the layout is recalculated
        QTimer.singleShot(0, lambda: bar.setValue(0))

    def _onNavChanged(self, row):
        if row >= 0:
            self._showPage(row)
            # The two lists are mutually exclusive: selecting one above clears the About selection
            self._navAbout.blockSignals(True)
            self._navAbout.setCurrentRow(-1)
            self._navAbout.blockSignals(False)
            self._updateButtonRow()

    def _onAboutNavChanged(self, row):
        if row >= 0:
            self._showPage(self._stack.count() - 1)
            self._navList.blockSignals(True)
            self._navList.setCurrentRow(-1)
            self._navList.blockSignals(False)
            self._updateButtonRow()

    ### Page Builders ###

    def _pageTitle(self, text):
        lbl = QLabel(text)
        lbl.setObjectName("pageTitle")
        return lbl

    def _sectionLabel(self, text):
        lbl = QLabel(text)
        lbl.setStyleSheet("font-size: 12px; font-weight: bold; color: #bbbbbb;")
        return lbl

    def _noteLabel(self, text):
        lbl = QLabel(text)
        lbl.setStyleSheet("font-size: 11px; color: #8d96a0;")
        lbl.setWordWrap(True)
        return lbl

    def _makeCard(self, title=None, note=None):
        """Build a light-background card container and return (frame, innerLayout).

        title/note are optional and are placed at the very top of the card.
        """
        frame = QFrame()
        frame.setObjectName("card")
        # Request Expanding horizontally: otherwise a card with narrow content (for example the
        # Branch Mode card, with a single dropdown and no title/note) shrinks to its sizeHint, the
        # card background covers only the label, and the input box ends up outside it.
        frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(14, 12, 14, 12)
        inner.setSpacing(8)
        if title:
            inner.addWidget(self._sectionLabel(title))
        if note:
            inner.addWidget(self._noteLabel(note))
        return frame, inner

    def _buildStockfishPage(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        layout.addWidget(self._pageTitle("Stockfish"))

        card, cardLayout = self._makeCard(
            note="Changes in this section will take effect on the next analysis."
        )
        cardLayout.addLayout(self._buildParamRow(
            "Threads",
            self._makeThreadsSpinBox(),
            "More threads = faster analysis. Set this to the number of CPU cores "
            "on your machine. Setting it too high won't help and may slow things down."
        ))
        cardLayout.addLayout(self._buildParamRow(
            "Hash",
            self._makeHashComboBox(),
            "More memory = engine can think deeper without repeating work. "
            "128 MB is a good default for most machines."
        ))
        cardLayout.addLayout(self._buildParamRow(
            "MultiPV",
            self._makeMultiPvSpinBox(),
            "How many alternative moves the engine suggests. "
            "More options = slower analysis. 3 is recommended."
        ))
        layout.addWidget(card)

        layout.addStretch()
        return page

    def _buildAnalysisModesPage(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        layout.addWidget(self._pageTitle("Analysis Modes"))

        modeCard, modeCardLayout = self._makeCard()
        modeCardLayout.addLayout(self._buildParamRow(
            "Branch Mode",
            self._makeVarModeComboBox(),
            "Which engine mode to use when analyzing moves played while exploring "
            "a variation off the main line (dragging a piece on the board)."
        ))
        layout.addWidget(modeCard)

        customCard, customCardLayout = self._makeCard(
            title="Custom Mode Parameters",
            note="Used when the main Analyze mode or the Branch mode above is set to "
                 "Custom. Fill in at least one — the engine stops at whichever is hit first."
        )
        customCardLayout.addLayout(self._buildParamRow(
            "Depth",
            self._makeCustomDepthSpinBox(),
            "Search depth (plies). Leave at \"Not set\" to skip this limit."
        ))
        customCardLayout.addLayout(self._buildParamRow(
            "Max Time (ms)",
            self._makeCustomMaxTimeSpinBox(),
            "Maximum time per move in milliseconds. Leave at \"Not set\" to skip this limit."
        ))
        layout.addWidget(customCard)

        layout.addStretch()
        return page

    def _buildDisplayPage(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        layout.addWidget(self._pageTitle("Board / Display"))

        boardCard, boardCardLayout = self._makeCard()
        self._chkBestArrow = QCheckBox("Show better move for the side that just moved (blue arrow)")
        self._chkBestArrow.setToolTip("Hidden when the move played was already the engine's top choice.")
        self._chkBestArrow.setChecked(self._settings.get("showBestArrow", True))
        boardCardLayout.addWidget(self._chkBestArrow)
        self._chkArrow = QCheckBox("Show best reply for the opponent's next move (amber arrow)")
        self._chkArrow.setChecked(self._settings.get("showArrow", False))
        boardCardLayout.addWidget(self._chkArrow)
        boardCardLayout.addLayout(self._buildParamRow(
            "Move Notation",
            self._makeNotationComboBox(),
            "How moves are shown in move lists and panels: standard algebraic "
            "(Qe4) or Unicode chess piece symbols (♛e4)."
        ))
        boardCardLayout.addLayout(self._buildParamRow(
            "Right Panel Text Size",
            self._makeFontScaleSpinBox(),
            "Text size for the Moves list and the Analysis/Coach/Summary panel "
            "on the right (80%–150%). Applies as soon as you press OK."
        ))
        layout.addWidget(boardCard)

        dotsCard, dotsCardLayout = self._makeCard(
            title="Chart Key Classification Dots",
            note="Which move classifications get a marker dot on the win-rate chart below the board."
        )
        dotsCardLayout.addLayout(self._makeClassCheckGrid(
            "chartKeyClasses", ["Brilliant", "Great", "Mistake", "Blunder"], _CLS_ORDER, "_chkClass"))
        layout.addWidget(dotsCard)

        winpCard, winpCardLayout = self._makeCard(
            title="Move List Win-Rate Change",
            note="Which move classifications show their win-rate change (e.g. -3.2%) next to the move in the Moves list."
        )
        winpCardLayout.addLayout(self._makeClassCheckGrid(
            "winpLossClasses", ["Inaccuracy", "Mistake", "Blunder", "Great", "Brilliant"],
            _WINP_CLS_ORDER, "_chkWinpClass"))
        layout.addWidget(winpCard)

        layout.addStretch()
        return page

    def _buildAiCoachPage(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        layout.addWidget(self._pageTitle("AI Coach"))

        connCard, connCardLayout = self._makeCard()

        ### API Key Row ###
        keyRow = QHBoxLayout()
        keyLabel = QLabel("API Key")
        keyLabel.setObjectName("paramLabel")
        keyLabel.setFixedWidth(100)
        keyLabel.setStyleSheet("color: #aaaaaa; font-size: 12px;")

        self._editApiKey = QLineEdit()
        self._editApiKey.setPlaceholderText("gsk_...")
        self._editApiKey.setEchoMode(QLineEdit.EchoMode.Password)
        self._editApiKey.setText(self._settings.get("coachApiKey", ""))

        self._btnFetch = QPushButton("Fetch ▸")
        self._btnFetch.setFixedWidth(70)
        self._btnFetch.setObjectName("fetchBtn")
        self._btnFetch.clicked.connect(self._onFetchModels)

        keyRow.addWidget(keyLabel)
        keyRow.addWidget(self._editApiKey)
        keyRow.addWidget(self._btnFetch)
        connCardLayout.addLayout(keyRow)

        ### Model Row ###
        modelRow = QHBoxLayout()
        modelLabel = QLabel("Model")
        modelLabel.setObjectName("paramLabel")
        modelLabel.setFixedWidth(100)
        modelLabel.setStyleSheet("color: #aaaaaa; font-size: 12px;")

        self._editModel = QLineEdit()
        self._editModel.setPlaceholderText("e.g. qwen/qwen3.8-27b")
        self._editModel.setText(self._settings.get("coachModel", ""))

        self._comboModel = QComboBox()
        self._comboModel.setVisible(False)

        modelRow.addWidget(modelLabel)
        modelRow.addWidget(self._editModel, 1)
        modelRow.addWidget(self._comboModel, 1)
        connCardLayout.addLayout(modelRow)

        ### Fetch Status Label ###
        self._fetchStatus = QLabel("")
        self._fetchStatus.setStyleSheet("font-size: 11px; color: #8d96a0;")
        connCardLayout.addWidget(self._fetchStatus)

        ### Groq Hint ###
        hintLabel = QLabel(
            'Get a free API key at <a href="https://console.groq.com" style="color:#4a9eff;">'
            'console.groq.com</a>'
        )
        hintLabel.setOpenExternalLinks(True)
        hintLabel.setStyleSheet("font-size: 11px; color: #8d96a0;")
        connCardLayout.addWidget(hintLabel)

        layout.addWidget(connCard)

        ### Reply Language Card ###
        langCard, langCardLayout = self._makeCard(title="Reply Language")

        langRow = QHBoxLayout()
        langLabel = QLabel("Language")
        langLabel.setObjectName("paramLabel")
        langLabel.setFixedWidth(100)
        langLabel.setStyleSheet("color: #aaaaaa; font-size: 12px;")

        self._comboLanguage = QComboBox()
        for opt in _LANGUAGES:
            self._comboLanguage.addItem(opt)
        self._comboLanguage.currentTextChanged.connect(self._onLanguageChanged)

        langRow.addWidget(langLabel)
        langRow.addWidget(self._comboLanguage, 1)
        langCardLayout.addLayout(langRow)

        customLangRow = QHBoxLayout()
        customLangLabel = QLabel("Custom")
        customLangLabel.setObjectName("paramLabel")
        customLangLabel.setFixedWidth(100)
        customLangLabel.setStyleSheet("color: #aaaaaa; font-size: 12px;")

        self._editCustomLanguage = QLineEdit()
        self._editCustomLanguage.setPlaceholderText("Type a language, e.g. Portuguese")

        customLangRow.addWidget(customLangLabel)
        customLangRow.addWidget(self._editCustomLanguage)
        self._customLangRowWidget = QWidget()
        self._customLangRowWidget.setLayout(customLangRow)
        self._customLangRowWidget.setVisible(False)
        langCardLayout.addWidget(self._customLangRowWidget)

        savedLang = self._settings.get("coachLanguage", "English")
        if savedLang in _LANGUAGES and savedLang != "Custom...":
            idx = self._comboLanguage.findText(savedLang)
            self._comboLanguage.setCurrentIndex(idx if idx >= 0 else 0)
        else:
            idx = self._comboLanguage.findText("Custom...")
            self._comboLanguage.setCurrentIndex(idx)
            self._editCustomLanguage.setText(savedLang)
            self._customLangRowWidget.setVisible(True)

        layout.addWidget(langCard)

        layout.addStretch()
        return page

    def _onLanguageChanged(self, text):
        self._customLangRowWidget.setVisible(text == "Custom...")

    def _buildPlayPage(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        layout.addWidget(self._pageTitle("Game"))

        diffCard, diffCardLayout = self._makeCard(
            note="Difficulty, Elo and think-time changes only apply to your "
                 "next game — they never alter a game already in progress."
        )
        diffCardLayout.addLayout(self._buildParamRow(
            "Difficulty",
            self._makePlayDifficultyComboBox(),
            "Preset strength and think-time for Stockfish in a game."
        ))
        layout.addWidget(diffCard)

        self._customCard, customCardLayout = self._makeCard(
            title="Custom Parameters",
            note="Elo left empty = unlimited strength (Stockfish at full power). "
                 "Think time left empty = fixed 1.5 seconds per move."
        )
        customCardLayout.addLayout(self._buildParamRow(
            "Elo",
            self._makePlayCustomEloSpinBox(),
            "Target playing strength via UCI_Elo (1320–3190). Leave at \"Unlimited\" for full-strength Stockfish."
        ))
        customCardLayout.addLayout(self._buildParamRow(
            "Think Time (s)",
            self._makePlayCustomTimeSpinBox(),
            "Seconds Stockfish spends per move. Leave at \"Default\" to use 1.5s."
        ))
        layout.addWidget(self._customCard)
        self._customCard.setVisible(self._comboPlayDifficulty.currentData() == "custom")

        gameCard, gameCardLayout = self._makeCard(title="During Game")
        self._chkPlayLiveAnalysis = QCheckBox("Live analysis during game")
        self._chkPlayLiveAnalysis.setChecked(self._settings.get("gameLiveAnalysis", False))
        self._chkPlayLiveAnalysis.setToolTip(
            "When on, each move is analyzed in the background during the game: the "
            "evaluation bar, WinP chart and move classifications update live. "
            "When off, the Analysis panel shows \"In game…\" and nothing updates "
            "until the game is analyzed afterwards."
        )
        self._chkPlayLiveAnalysis.toggled.connect(self._onPlayLiveAnalysisToggled)
        gameCardLayout.addWidget(self._chkPlayLiveAnalysis)

        self._chkPlayShowBestArrow = QCheckBox("Show better move for the side that just moved (blue arrow)")
        self._chkPlayShowBestArrow.setToolTip("Hidden when the move played was already the engine's top choice.")
        self._chkPlayShowBestArrow.setChecked(self._settings.get("gameShowBestArrow", False))
        gameCardLayout.addWidget(self._chkPlayShowBestArrow)

        self._chkPlayShowArrow = QCheckBox("Show best reply for the opponent's next move (amber arrow)")
        self._chkPlayShowArrow.setChecked(self._settings.get("gameShowArrow", False))
        gameCardLayout.addWidget(self._chkPlayShowArrow)

        self._lblArrowDependency = self._noteLabel(
            "The amber arrow is only shown on your turn (never reveals the computer's move). "
            "Both arrows require live analysis above — they stay hidden if live analysis is off."
        )
        gameCardLayout.addWidget(self._lblArrowDependency)
        self._onPlayLiveAnalysisToggled(self._chkPlayLiveAnalysis.isChecked())
        layout.addWidget(gameCard)

        layout.addStretch()
        return page

    def _onPlayLiveAnalysisToggled(self, checked):
        self._chkPlayShowBestArrow.setEnabled(checked)
        self._chkPlayShowArrow.setEnabled(checked)

    def _makePlayDifficultyComboBox(self):
        self._comboPlayDifficulty = QComboBox()
        for key, label, elo, *_rest in PLAY_DIFFICULTIES:
            # Max / Custom have no fixed elo (None = no strength limit), so they keep the plain
            # text; the other difficulties get the actual UCI_Elo value next to the name.
            displayLabel = f"{label} ({elo})" if elo is not None else label
            self._comboPlayDifficulty.addItem(displayLabel, key)
        saved = self._settings.get("gameDifficulty", DEFAULT_GAME_DIFFICULTY)
        idx = next((i for i, (k, *_r) in enumerate(PLAY_DIFFICULTIES)
                    # If not found, select the first item (Intermediate = the default difficulty)
                    if k == saved), 0)
        self._comboPlayDifficulty.setCurrentIndex(idx)
        self._comboPlayDifficulty.setMinimumWidth(150)
        self._comboPlayDifficulty.currentIndexChanged.connect(self._onPlayDifficultyChanged)
        return self._comboPlayDifficulty

    def _onPlayDifficultyChanged(self, _index):
        self._customCard.setVisible(self._comboPlayDifficulty.currentData() == "custom")

    def _makePlayCustomEloSpinBox(self):
        self._spinPlayCustomElo = _EloSpinBox()
        # The minimum value = Unlimited
        self._spinPlayCustomElo.setRange(CUSTOM_ELO_MIN - 1, CUSTOM_ELO_MAX)
        self._spinPlayCustomElo.setSingleStep(50)
        self._spinPlayCustomElo.setSpecialValueText("Unlimited")
        saved = self._settings.get("gameCustomElo")
        self._spinPlayCustomElo.setValue(saved if saved else self._spinPlayCustomElo.minimum())
        self._spinPlayCustomElo.setMinimumWidth(100)
        return self._spinPlayCustomElo

    def _makePlayCustomTimeSpinBox(self):
        self._spinPlayCustomTime = QDoubleSpinBox()
        self._spinPlayCustomTime.setRange(0.0, 10.0)
        self._spinPlayCustomTime.setSingleStep(0.1)
        self._spinPlayCustomTime.setDecimals(1)
        self._spinPlayCustomTime.setSpecialValueText("Default")
        saved = self._settings.get("gameCustomTime")
        self._spinPlayCustomTime.setValue(saved if saved else 0.0)
        self._spinPlayCustomTime.setMinimumWidth(100)
        return self._spinPlayCustomTime

    def _buildAboutPage(self):
        """Build the About page.

        All content comes from app_info.py (product info, license scope table, third-party software
        table); this method only handles layout, so changing the text, the version number or adding
        and removing license entries only touches app_info.py.
        """
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        layout.addWidget(self._pageTitle("About"))

        ### Product Info ###
        card, cl = self._makeCard()
        nameLabel = QLabel(app_info.APP_NAME)
        nameLabel.setStyleSheet("font-size: 18px; font-weight: bold; color: #ffffff;")
        cl.addWidget(nameLabel)
        cl.addWidget(self._noteLabel(f"Version {app_info.APP_VERSION}"))
        descLabel = QLabel(app_info.DESCRIPTION)
        descLabel.setWordWrap(True)
        descLabel.setStyleSheet("font-size: 12px; color: #cccccc;")
        cl.addWidget(descLabel)
        cl.addSpacing(4)
        cl.addLayout(self._aboutRow("Developer", _esc(app_info.AUTHOR)))
        cl.addLayout(self._aboutRow("GitHub", _aboutLink(app_info.GITHUB_URL)))
        if app_info.CONTACT:
            cl.addLayout(self._aboutRow("Contact", _aboutLink(app_info.CONTACT)))
        if app_info.COPYRIGHT_NOTICE:
            cl.addLayout(self._aboutRow("Copyright", _esc(app_info.COPYRIGHT_NOTICE)))
        layout.addWidget(card)

        ### License (Split by Scope) ###
        card, cl = self._makeCard(title="License", note=app_info.LICENSE_SUMMARY or None)
        for item in app_info.LICENSE_SCOPES:
            detail = _esc(item.get("covers", ""))
            if item.get("note"):
                detail += f" — {_esc(item['note'])}"
            value = f"<b>{_esc(item.get('license', ''))}</b>"
            if detail:
                value += f"<br><span style='color:#8d96a0;'>{detail}</span>"
            cl.addLayout(self._aboutRow(item.get("scope", ""), value))
        btnRow = QHBoxLayout()
        for title, parts in app_info.LICENSE_TEXT_FILES.items():
            btn = QPushButton(title)
            btn.setObjectName("aboutBtn")
            btn.clicked.connect(lambda _=False, t=title, p=parts: self._showTextFile(t, p))
            btnRow.addWidget(btn)
        btnRow.addStretch()
        cl.addLayout(btnRow)
        layout.addWidget(card)

        ### Third-Party Software ###
        card, cl = self._makeCard(title="Third-party software")
        for item in app_info.THIRD_PARTY:
            value = f"<b>{_esc(item.get('license', ''))}</b>"
            if item.get("use"):
                value += f" · {_esc(item['use'])}"
            if item.get("url"):
                value += f"<br>{_aboutLink(item['url'])}"
            cl.addLayout(self._aboutRow(item.get("name", ""), value))
        layout.addWidget(card)

        ### System Info (for Bug Reports) ###
        card, cl = self._makeCard(title="System info")
        sysLabel = QLabel(_esc(self._systemInfoText()).replace("\n", "<br>"))
        sysLabel.setTextFormat(Qt.TextFormat.RichText)
        sysLabel.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        sysLabel.setStyleSheet("font-size: 11px; color: #aaaaaa;")
        cl.addWidget(sysLabel)
        self._btnCopyInfo = QPushButton("Copy info")
        self._btnCopyInfo.setObjectName("aboutBtn")
        self._btnCopyInfo.clicked.connect(self._onCopyInfo)
        copyRow = QHBoxLayout()
        copyRow.addWidget(self._btnCopyInfo)
        copyRow.addStretch()
        cl.addLayout(copyRow)
        layout.addWidget(card)

        layout.addStretch()
        return page

    def _aboutRow(self, label, valueHtml):
        """Build a row with a gray label in the left column and rich text in the right column.

        The rich text has clickable links and is selectable and copyable.
        """
        row = QHBoxLayout()
        row.setSpacing(12)
        lab = QLabel(label)
        lab.setFixedWidth(120)
        lab.setWordWrap(True)
        lab.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        lab.setStyleSheet("font-size: 12px; color: #8d96a0;")
        val = QLabel(valueHtml)
        val.setTextFormat(Qt.TextFormat.RichText)
        val.setOpenExternalLinks(True)
        val.setWordWrap(True)
        val.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        val.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextBrowserInteraction | Qt.TextInteractionFlag.TextSelectableByMouse
        )
        val.setStyleSheet("font-size: 12px; color: #dddddd;")
        row.addWidget(lab)
        row.addWidget(val, stretch=1)
        return row

    def _systemInfoText(self):
        try:
            import chess
            chessVer = chess.__version__
        except Exception:
            chessVer = "unknown"
        lines = [
            f"{app_info.APP_NAME} {app_info.APP_VERSION}"
            + (" (packaged)" if getattr(sys, "frozen", False) else " (source)"),
            f"Python {platform.python_version()}",
            f"Qt {QT_VERSION_STR} / PyQt {PYQT_VERSION_STR}",
            f"python-chess {chessVer}",
            f"OS {platform.platform()}",
        ]
        return "\n".join(lines)

    def _onCopyInfo(self):
        QApplication.clipboard().setText(self._systemInfoText())
        self._btnCopyInfo.setText("Copied!")
        QTimer.singleShot(900, lambda: self._btnCopyInfo.setText("Copy info"))

    def _showTextFile(self, title, parts):
        """Show a license / notice text file shipped with the app (under resourcePath).

        It does not crash if the file has not been put in yet.
        """
        path = resourcePath(*parts)
        missing = False
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            missing = True
            text = f"This file hasn't been added to the project yet.\nExpected at: {path}"
        showTextViewer(self, title, parts[-1], text, missing=missing)

    def _buildButtonRow(self):
        frame = QFrame()
        frame.setObjectName("btnRow")
        row = QHBoxLayout(frame)
        row.setContentsMargins(0, 10, 0, 0)
        row.addStretch()

        btnCancel = QPushButton("Cancel")
        btnCancel.setObjectName("cancelBtn")
        btnCancel.clicked.connect(self.reject)

        btnOk = QPushButton("OK")
        btnOk.setObjectName("okBtn")
        btnOk.clicked.connect(self._onOk)

        # The About page has no editable settings, so Cancel / OK are replaced by a single Close.
        # Close is equivalent to Cancel: unconfirmed changes on other pages are not saved.
        btnClose = QPushButton("Close")
        btnClose.setObjectName("cancelBtn")
        btnClose.clicked.connect(self.reject)
        btnClose.setVisible(False)

        self._btnCancel, self._btnOk, self._btnClose = btnCancel, btnOk, btnClose

        row.addWidget(btnCancel)
        row.addSpacing(8)
        row.addWidget(btnOk)
        row.addWidget(btnClose)
        return frame

    def _updateButtonRow(self):
        """Switch the bottom buttons according to the current page.

        The About page only shows Close; the other pages show Cancel / OK.
        """
        isAbout = self._stack.currentIndex() == self._stack.count() - 1
        self._btnCancel.setVisible(not isAbout)
        self._btnOk.setVisible(not isAbout)
        self._btnClose.setVisible(isAbout)

    ### Helper Builders ###

    def _buildParamRow(self, label, widget, tooltip):
        """Build one labeled parameter row.

        The widget takes the remaining width via a stretch factor, so spin boxes and combo boxes
        fill the row like the QLineEdit fields on the AI Coach page (their default size policy does
        not stretch).
        """
        row = QHBoxLayout()
        lbl = QLabel(label)
        lbl.setObjectName("paramLabel")
        lbl.setFixedWidth(100)
        lbl.setStyleSheet("color: #aaaaaa; font-size: 12px;")
        lbl.setToolTip(tooltip)
        widget.setToolTip(tooltip)
        row.addWidget(lbl)
        row.addWidget(widget, 1)
        return row

    def _makeThreadsSpinBox(self):
        self._spinThreads = QSpinBox()
        maxCores = os.cpu_count() or 8
        self._spinThreads.setRange(1, maxCores)
        self._spinThreads.setValue(self._settings.get("threads", 1))
        self._spinThreads.setMinimumWidth(100)
        return self._spinThreads

    def _makeHashComboBox(self):
        self._comboHash = QComboBox()
        options = _HASH_OPTIONS
        for v in options:
            self._comboHash.addItem(f"{v} MB", v)
        saved = self._settings.get("hash", 128)
        idx = next((i for i, v in enumerate(options) if v == saved), 2)
        self._comboHash.setCurrentIndex(idx)
        self._comboHash.setMinimumWidth(120)
        return self._comboHash

    def _makeMultiPvSpinBox(self):
        self._spinMultiPv = QSpinBox()
        self._spinMultiPv.setRange(3, 5)
        self._spinMultiPv.setValue(self._settings.get("multipv", 3))
        self._spinMultiPv.setMinimumWidth(100)
        return self._spinMultiPv

    def _makeVarModeComboBox(self):
        self._comboVarMode = QComboBox()
        for key, label in _MODE_OPTIONS:
            self._comboVarMode.addItem(label, key)
        saved = self._settings.get("varAnalysisMode", "fast")
        idx = next((i for i, (k, _) in enumerate(_MODE_OPTIONS) if k == saved), 0)
        self._comboVarMode.setCurrentIndex(idx)
        self._comboVarMode.setMinimumWidth(120)
        return self._comboVarMode

    def _makeCustomDepthSpinBox(self):
        self._spinCustomDepth = QSpinBox()
        self._spinCustomDepth.setRange(0, 40)
        self._spinCustomDepth.setSpecialValueText("Not set")
        saved = self._settings.get("customDepth")
        self._spinCustomDepth.setValue(saved if saved else 0)
        self._spinCustomDepth.setMinimumWidth(100)
        return self._spinCustomDepth

    def _makeCustomMaxTimeSpinBox(self):
        self._spinCustomMaxTime = QSpinBox()
        self._spinCustomMaxTime.setRange(0, 60000)
        self._spinCustomMaxTime.setSingleStep(100)
        self._spinCustomMaxTime.setSpecialValueText("Not set")
        saved = self._settings.get("customMaxTime")
        self._spinCustomMaxTime.setValue(saved if saved else 0)
        self._spinCustomMaxTime.setMinimumWidth(100)
        return self._spinCustomMaxTime

    def _makeNotationComboBox(self):
        self._comboNotation = QComboBox()
        self._comboNotation.addItem("Standard (Qe4)", "san")
        self._comboNotation.addItem("Unicode (♛e4)", "unicode")
        saved = self._settings.get("moveNotation", "san")
        self._comboNotation.setCurrentIndex(0 if saved == "san" else 1)
        self._comboNotation.setMinimumWidth(150)
        return self._comboNotation

    def _makeFontScaleSpinBox(self):
        self._spinFontScale = QSpinBox()
        self._spinFontScale.setRange(80, 150)
        self._spinFontScale.setSingleStep(5)
        self._spinFontScale.setSuffix("%")
        saved = self._settings.get("rightPanelFontScale", 1.0)
        self._spinFontScale.setValue(round(saved * 100))
        self._spinFontScale.setMinimumWidth(90)
        return self._spinFontScale

    def _makeClassCheckGrid(self, settingKey, default, order, attrName):
        """Build a 2-column category checkbox grid without icons.

        The checkboxes are stored in self.<attrName> ({category: QCheckBox}).
        """
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(4)
        saved = set(self._settings.get(settingKey, default))
        chks = {}
        rows = (len(order) + 1) // 2
        for i, cls in enumerate(order):
            chk = QCheckBox(cls)
            chk.setChecked(cls in saved)
            chks[cls] = chk
            grid.addWidget(chk, i % rows, i // rows)
        setattr(self, attrName, chks)
        return grid

    ### Fetch Models ###

    def _onFetchModels(self):
        apiKey = self._editApiKey.text().strip()
        if not apiKey:
            self._fetchStatus.setText("Please enter an API key first.")
            self._fetchStatus.setStyleSheet("font-size: 11px; color: #e06c6c;")
            return

        self._btnFetch.setEnabled(False)
        self._fetchStatus.setText("Fetching models...")
        self._fetchStatus.setStyleSheet("font-size: 11px; color: #777777;")

        threading.Thread(target=self._fetchModelsThread, args=(apiKey,), daemon=True).start()

    def _fetchModelsThread(self, apiKey):
        try:
            from groq import Groq
            client = Groq(api_key=apiKey)
            models = client.models.list()

            modelIds = sorted(m.id for m in models.data)
            self._onFetchSuccess(modelIds)
        except Exception as e:
            self._onFetchFail(str(e))

    def _onFetchSuccess(self, modelIds):
        self._fetchSuccess.emit(modelIds)

    def _onFetchFail(self, errMsg):
        self._fetchFail.emit(errMsg)

    def _applyFetchedModels(self, modelIds):
        self._btnFetch.setEnabled(True)
        if not modelIds:
            self._fetchStatus.setText("No models found.")
            self._fetchStatus.setStyleSheet("font-size: 11px; color: #e06c6c;")
            return

        self._fetchedModels = list(modelIds)
        self._comboModel.clear()
        for m in modelIds:
            self._comboModel.addItem(m)

        # If a model was entered before, try to keep the selection
        saved = self._editModel.text().strip()
        idx = self._comboModel.findText(saved)
        if idx >= 0:
            self._comboModel.setCurrentIndex(idx)

        self._editModel.setVisible(False)
        self._comboModel.setVisible(True)
        if self._hasCachedModels:
            self._fetchStatus.setText(f"{len(modelIds)} models available.")
        else:
            self._fetchStatus.setText(f"Loaded {len(modelIds)} models.")
        self._fetchStatus.setStyleSheet("font-size: 11px; color: #6cbf6c;")

    def _applyFetchError(self, errMsg):
        self._btnFetch.setEnabled(True)
        short = errMsg[:80] + "..." if len(errMsg) > 80 else errMsg
        self._fetchStatus.setText(f"Failed: {short}")
        self._fetchStatus.setStyleSheet("font-size: 11px; color: #e06c6c;")

    ### OK / Result ###

    def _onOk(self):
        self._settings["threads"] = self._spinThreads.value()
        self._settings["hash"]    = self._comboHash.currentData()
        self._settings["multipv"] = self._spinMultiPv.value()
        self._settings["showArrow"] = self._chkArrow.isChecked()
        self._settings["showBestArrow"] = self._chkBestArrow.isChecked()

        self._settings["varAnalysisMode"] = self._comboVarMode.currentData()
        depth = self._spinCustomDepth.value()
        self._settings["customDepth"] = depth if depth > 0 else None
        maxTime = self._spinCustomMaxTime.value()
        self._settings["customMaxTime"] = maxTime if maxTime > 0 else None

        self._settings["moveNotation"] = self._comboNotation.currentData()
        self._settings["rightPanelFontScale"] = self._spinFontScale.value() / 100.0
        self._settings["chartKeyClasses"] = [cls for cls, chk in self._chkClass.items() if chk.isChecked()]
        self._settings["winpLossClasses"] = [cls for cls, chk in self._chkWinpClass.items() if chk.isChecked()]

        self._settings["coachApiKey"] = self._editApiKey.text().strip()
        if self._comboModel.isVisible():
            self._settings["coachModel"] = self._comboModel.currentText()
        else:
            self._settings["coachModel"] = self._editModel.text().strip()

        self._settings["gameDifficulty"] = self._comboPlayDifficulty.currentData()
        customElo = self._spinPlayCustomElo.value()
        self._settings["gameCustomElo"] = customElo if customElo >= CUSTOM_ELO_MIN else None
        customTime = self._spinPlayCustomTime.value()
        self._settings["gameCustomTime"] = customTime if customTime > 0 else None
        self._settings["gameLiveAnalysis"] = self._chkPlayLiveAnalysis.isChecked()
        self._settings["gameShowArrow"] = self._chkPlayShowArrow.isChecked()
        self._settings["gameShowBestArrow"] = self._chkPlayShowBestArrow.isChecked()

        langText = self._comboLanguage.currentText()
        if langText == "Custom...":
            self._settings["coachLanguage"] = self._editCustomLanguage.text().strip() or "English"
        else:
            self._settings["coachLanguage"] = langText

        # Block saving an API key without a model: every Coach call in main.py needs both, so such a
        # state would look configured but never act.
        if self._settings["coachApiKey"] and not self._settings["coachModel"]:
            self._navList.setCurrentRow(3)
            self._fetchStatus.setText(
                "Please set a Model first — click Fetch ▸ to pick one, or type a model ID manually."
            )
            self._fetchStatus.setStyleSheet("font-size: 11px; color: #e06c6c;")
            return

        if not savePersistedSettings(self._settings):
            alertWarning(
                self, "Couldn't save settings",
                "Your changes apply for this session, but won't be remembered "
                "next time you start the app.",
                detail=os.path.join(userDataDir(), _SETTINGS_FILENAME),
            )
        self.accept()

    def getSettings(self):
        return dict(self._settings)

    def getAvailableModels(self):
        return list(self._fetchedModels)

    ### Style ###

    def _repolishStack(self):
        """Force every page and child widget of the stack to re-polish with the current stylesheet.

        The first page (Stockfish) is already current when setStyleSheet() is called and never goes
        through the show/polish transition the other pages get when first selected, so it stays in
        the native look (square corners, faint borders). Calling unpolish()/polish() explicitly on
        every page and child widget fixes that.
        """
        style = self.style()
        for i in range(self._stack.count()):
            page = self._stack.widget(i)
            widgets = [page] + page.findChildren(QWidget)
            for w in widgets:
                style.unpolish(w)
                style.polish(w)
                w.update()

    def _applyStyle(self):
        _ensureIcons()
        upArrow   = _iconPaths["up_arrow"]
        downArrow = _iconPaths["down_arrow"]
        checkIcon = _iconPaths["check"]
        self.setStyleSheet(f"""
            QDialog, QWidget {{
                background-color: #252525;
                color: #dddddd;
            }}
            QLabel {{ color: #dddddd; background: transparent; }}
            QLabel#paramLabel {{
                background: transparent;
                border: none;
                padding-left: 2px;
            }}
            QLabel#pageTitle {{
                font-size: 15px;
                font-weight: bold;
                color: #ffffff;
                padding-bottom: 4px;
                border-bottom: 1px solid #3a3a3a;
            }}
            QFrame#card {{
                background-color: #2b2b2b;
                border-radius: 8px;
            }}
            QFrame#btnRow {{
                border-top: 1px solid #333333;
            }}
            #navContainer {{
                background-color: #202020;
                border-right: 1px solid #333333;
            }}
            QLabel#navTitle {{
                font-size: 11px;
                font-weight: bold;
                color: #777777;
                letter-spacing: 1px;
                padding-left: 1px;    /* letter-spacing leaves an extra 1px after the last character; compensating gives true centering */
            }}
            QListWidget#navList {{
                background-color: transparent;
                border: none;
                outline: none;
                font-size: 12px;
                font-weight: bold;
            }}
            QListWidget#navList::item {{
                padding: 8px 12px;
                margin: 1px 8px;
                color: #9a9a9a;
                border-radius: 6px;
            }}
            QListWidget#navList::item:selected {{
                background-color: #2d5a8e;
                color: #ffffff;
            }}
            QListWidget#navList::item:hover:!selected {{
                background-color: #2c2c2c;
                color: #dddddd;
            }}
            QSpinBox, QDoubleSpinBox, QComboBox, QLineEdit {{
                background-color: #1e1e1e;
                color: #dddddd;
                border: 1px solid #444444;
                border-radius: 4px;
                padding: 4px 8px;
                font-size: 12px;
                min-height: 26px;
            }}
            QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QLineEdit:focus {{
                border: 1px solid #4a9eff;
            }}
            QSpinBox::up-button, QSpinBox::down-button,
            QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
                width: 18px;
                background-color: #3a3a3a;
                border: none;
                border-radius: 2px;
            }}
            QSpinBox::up-button:hover, QSpinBox::down-button:hover,
            QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
                background-color: #505050;
            }}
            QSpinBox::up-arrow, QDoubleSpinBox::up-arrow     {{ image: url("{upArrow}");   width: 10px; height: 6px; }}
            QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{downArrow}"); width: 10px; height: 6px; }}
            QComboBox::drop-down {{
                border: none;
                width: 22px;
                background-color: #3a3a3a;
                border-left: 1px solid #444444;
                border-radius: 0 3px 3px 0;
            }}
            QComboBox::drop-down:hover {{ background-color: #505050; }}
            QComboBox::down-arrow {{ image: url("{downArrow}"); width: 10px; height: 6px; }}
            QCheckBox {{ color: #dddddd; background: transparent; font-size: 12px; spacing: 8px; }}
            QCheckBox::indicator {{
                width: 16px; height: 16px;
                border: 1px solid #555555;
                border-radius: 3px;
                background-color: #1e1e1e;
            }}
            QCheckBox::indicator:checked {{
                background-color: #2196F3;
                border-color: #2196F3;
                image: url("{checkIcon}");
            }}
            QPushButton {{
                background-color: #2d5a8e;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 7px 18px;
                font-size: 12px;
                min-height: 26px;
            }}
            QPushButton:hover    {{ background-color: #3a6ca6; }}
            QPushButton:disabled {{ background-color: #444444; color: #888888; }}
            QPushButton#cancelBtn {{
                background-color: transparent;
                color: #d8d8d8;
                border: 1px solid #555555;
            }}
            QPushButton#cancelBtn:hover {{ background-color: #333333; }}
            QPushButton#fetchBtn {{
                padding: 4px 8px;
            }}
            QPushButton#aboutBtn {{
                background-color: #333333;
                color: #cccccc;
                padding: 4px 14px;
            }}
            QPushButton#aboutBtn:hover {{ background-color: #4a4a4a; color: #ffffff; }}
            {TOOLTIP_QSS}
            {COMBO_POPUP_QSS}
        """)