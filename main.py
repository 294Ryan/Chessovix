import os
import sys

# Works around PyQt5 sometimes not finding the platform plugin in the development venv by
# hard-coding its Lib/site-packages layout. Skipped when frozen: PyInstaller's PyQt5 hook already
# sets the correct plugin path, and overriding it with a nonexistent path causes "no Qt platform
# plugin could be initialized".
if not getattr(sys, "frozen", False):
    _qtBase = os.path.join(os.path.dirname(sys.executable), "..", "Lib", "site-packages", "PyQt5", "Qt5", "plugins", "platforms")
    os.environ.setdefault("QT_QPA_PLATFORM_PLUGIN_PATH", os.path.abspath(_qtBase))

import chess
import chess.pgn
import chess.engine
import chess.polyglot
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTextEdit, QPushButton, QLabel, QProgressBar,
    QMenu, QAction, QActionGroup, QSizePolicy,
    QTabWidget, QShortcut, QSplitter
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt5.QtGui import QKeySequence, QIcon

from alert_dialog import alertWarning, alertError, alertInfo, alertConfirm, alertAction
from popup_style import TOOLTIP_QSS, styleMenu

import io
import time
import types
import random
import datetime
from dataclasses import dataclass, field
from analyzer import (analyzeGame, parsePgn, ANALYSIS_MODES, DEFAULT_MODE,
                      loadEcoTable, _fenKey, STOCKFISH_PATH, BOOK_PATH,
                      POPEN_KWARGS)
from paths import resourcePath
import app_info
from safe_thread import SafeThread, waitAll

### Delayed Display of the Game-Over Panel ###
# Pause a little after the board animation ends, so the user can see the last move before the
# game-over panel pops up
GAME_OVER_SETTLE_MS   = 300
# Maximum wait time; in case the animation state never finishes, the panel will not stay hidden
# forever
GAME_OVER_WAIT_CAP_MS = 3000

@dataclass(eq=False)
class VarNode:
    """Node of the variation tree.

    eq=False keeps identity comparison: the nodes reference each other through children/parent, so
    the dataclass default (compare all fields) could recurse deeply and treat different branches
    with identical fields as the same node.
    """
    fen:      str
    moveUci:  str
    moveSan:  str
    result:   dict        # Engine analysis result; None until the analysis finishes
    parent:   object      # VarNode | None
    children: list = field(default_factory=list)
    opening:  str  = None    # Opening name this move belongs to (live ECO lookup + inherited upward)
    selectedChild: int = 0   # Index of the currently active child branch; forward navigation follows it
    coachCache: dict = None  # {"autoComment": str, "history": [...], "classification": str}
    # Set only on nodes played in a game. Headers live on the node rather than in global state: all
    # nodes of one game share one dict, so Copy PGN reads them from the nodes on the current path
    # and games never mix.
    gameSession: int  = 0      # >0: played in game number N (_playSessionId); 0 = a branch the user explored
    gameHeaders: dict = None


class VarAnalysisWorker(SafeThread):
    finished = pyqtSignal(dict)
    error    = pyqtSignal(str)

    def __init__(self, posFen, prevFen, threads=1, hashMb=128, multipv=3,
                 mode="fast", customDepth=None, customMaxTime=None):
        """Analyze a variation move from the positions before and after it.

        posFen : FEN after the move (to analyze bestMoves)
        prevFen: FEN before the move (to get winpBefore)
        """
        super().__init__()
        self.posFen  = posFen
        self.prevFen = prevFen
        self.threads = threads
        self.hashMb  = hashMb
        self.multipv = multipv
        self.mode          = mode
        self.customDepth   = customDepth
        self.customMaxTime = customMaxTime

    def run(self):
        import chess.engine, chess.polyglot
        from analyzer import (STOCKFISH_PATH, BOOK_PATH,
                              _makeLimit, _evalFromInfo, _extractBestMoves,
                              classifyMove, cpToWinP, _classifyBookMove, _classifySpecial)
        try:
            boardAfter  = chess.Board(self.posFen)
            boardBefore = chess.Board(self.prevFen)
            limit       = _makeLimit(self.mode, self.customDepth, self.customMaxTime)

            movedUci = self._getMovedUci(boardBefore, boardAfter)
            movedMove = chess.Move.from_uci(movedUci) if movedUci else None

            with chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH, **POPEN_KWARGS) as engine, \
                 chess.polyglot.open_reader(BOOK_PATH) as bookReader:
                engine.configure({"Threads": self.threads, "Hash": self.hashMb})

                infoListBefore = engine.analyse(boardBefore, limit, multipv=self.multipv)
                # Analyze the position after the move (nextBestMoves feeds the board's
                # recommendation arrow, so it needs the full MultiPV, not just cpAfter).
                infoListAfter  = engine.analyse(boardAfter,  limit, multipv=self.multipv)

                # The Book check must run inside the with block, while bookReader is still open.
                bookClass = None
                if movedMove is not None:
                    bookClass = _classifyBookMove(bookReader, boardBefore, movedMove)

            # Who made this move (boardAfter.turn has already switched, so the mover is the other
            # side).
            movedColor = "black" if boardAfter.turn == chess.WHITE else "white"

            # White's point of view: CP / mate distance
            cpBefore, mateBefore = _evalFromInfo(infoListBefore[0])
            winpBefore  = cpToWinP(cpBefore)
            if movedColor == "black":
                winpBefore = 1 - winpBefore

            cpAfter, mateIn = _evalFromInfo(infoListAfter[0], boardAfter.turn)
            winpAfter       = cpToWinP(cpAfter)
            if movedColor == "white":
                winpAfterFromSide = winpAfter
            else:
                winpAfterFromSide = 1 - winpAfter

            winpLoss = max(0.0, winpBefore - winpAfterFromSide)

            bestMoves = _extractBestMoves(infoListBefore, movedColor)

            # Recommended moves for the position after the move (for the board arrow; the point of
            # view is that of the side to move in the position after the move)
            nextColor     = "white" if boardAfter.turn == chess.WHITE else "black"
            nextBestMoves = _extractBestMoves(infoListAfter, nextColor)

            if bookClass:
                classification = bookClass
            else:
                specialClass = None
                if movedMove is not None:
                    specialClass = _classifySpecial(
                        boardBefore, movedMove, winpAfterFromSide, winpLoss, bestMoves,
                        mateBefore, mateIn,
                    )
                classification = specialClass if specialClass else classifyMove(winpLoss)

            self.finished.emit({
                "cpAfter":        cpAfter,
                "mateIn":         mateIn,
                "winpBefore":     round(winpBefore, 4),
                "winpAfter":      round(winpAfterFromSide, 4),
                "winpLoss":       round(winpLoss, 4),
                "classification": classification,
                "bestMoves":      bestMoves,
                "nextBestMoves":  nextBestMoves,
                "fen":            self.posFen,
                # Position before the move: the panel uses it to convert the engine suggestions from
                # UCI to SAN
                "prevFen":        self.prevFen,
            })
        except Exception as e:
            self.error.emit(str(e))

    @staticmethod
    def _getMovedUci(boardBefore, boardAfter):
        for move in boardBefore.legal_moves:
            b = boardBefore.copy()
            b.push(move)
            if b.fen().split()[0] == boardAfter.fen().split()[0]:
                return move.uci()
        return None
### Position Analysis Worker (Single Position, No Move Classification) ###
class PositionAnalysisWorker(SafeThread):
    finished = pyqtSignal(dict)
    error    = pyqtSignal(str)

    def __init__(self, fen, token, threads=1, hashMb=128, multipv=3,
                 mode="standard", customDepth=None, customMaxTime=None):
        super().__init__()
        self.fen    = fen
        # Generation number at load time; if it differs from the current one when the result
        # returns, the result is stale and is discarded
        self.token  = token
        self.threads = threads
        self.hashMb  = hashMb
        self.multipv = multipv
        self.mode          = mode
        self.customDepth   = customDepth
        self.customMaxTime = customMaxTime

    def run(self):
        from analyzer import (_makeLimit, _evalFromInfo, _extractBestMoves, cpToWinP)
        try:
            board = chess.Board(self.fen)
            limit = _makeLimit(self.mode, self.customDepth, self.customMaxTime)
            with chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH, **POPEN_KWARGS) as engine:
                engine.configure({"Threads": self.threads, "Hash": self.hashMb})
                infoList = engine.analyse(board, limit, multipv=self.multipv)
            cp, mateIn = _evalFromInfo(infoList[0], board.turn)    # White's point of view
            color      = "white" if board.turn == chess.WHITE else "black"
            self.finished.emit({
                "cpAfter":   cp,
                "mateIn":    mateIn,
                "winpWhite": round(cpToWinP(cp), 4),
                "turn":      color,
                # winp is from the side to move's point of view
                "bestMoves": _extractBestMoves(infoList, color),
                "fen":       self.fen,
            })
        except Exception as e:
            self.error.emit(str(e))


from widgets import (BoardWidget, MoveListWidget, WinPChartWidget, MoveDetailWidget,
                     EvalBarWidget, MoveListPanel, PlayerInfoWidget, calcCaptured, COORD_MARGIN,
                     setMoveNotationMode, setWinpLossClasses, ENGINE_HOVER_NONE, setRightFontScale, refreshRightPanelFonts,
                     GameOverModal)
from settings import (SettingsDialog, resolvePlayConfig, opponentDisplayName,
                      loadPersistedSettings, savePersistedSettings)
from coach import (CoachReviewWorker, CoachMoveWorker, CoachFollowUpWorker, CoachGameQaWorker,
                   CoachPositionWorker)
from chesscom_loader import isChessComGameUrl, fetchPgnFromChessComUrl, ChessComFetchError

### AI Coach Readiness Check ###
# The Coach needs both an API key and a model; when either is missing the user must see a message
# instead of the call silently doing nothing.
def _coachNotReadyMsg(apiKey, model):
    if not apiKey:
        return (
            "No API key set.\n"
            "Go to Settings → AI Coach and enter your Groq API key."
        )
    return (
        "No model selected.\n"
        "Go to Settings → AI Coach, click Fetch ▸ to pick one from your account, "
        "or type a model ID manually."
    )


def _findRawMoveToken(text, moveNo, isWhite):
    """Find the move string originally written in the PGN movetext for the given move number and side.

    python-chess's read_game() silently skips unrecognizable tokens (for example "Rg0+"), and only
    the next legal token raises an error because of the wrong side to move, so its error points at
    the following move. The error location is therefore recovered by matching the expected move
    number and color against the original text; None if not found.
    """
    import re
    body = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("["))
    body = re.sub(r"\{[^}]*\}", " ", body)
    body = re.sub(r";[^\n]*", " ", body)
    body = re.sub(r"\$\d+", " ", body)
    prev = None
    while prev != body:                      # Remove variations from the inside out (nested)
        prev = body
        body = re.sub(r"\([^()]*\)", " ", body)
    for m in re.finditer(r"(\d+)\s*(\.\.\.|\.)\s*([^\s]+)", body):
        if int(m.group(1)) == moveNo and (m.group(2) == ".") == isWhite:
            return m.group(3)
    return None


def _pgnPlayerName(headers, key, fallback):
    """Get a player name from the PGN headers.

    Return fallback ("White" / "Black") when the name is missing, blank or "?" (python-chess
    defaults missing headers to "?", which is truthy).
    """
    name = (headers.get(key) or "").strip()
    if not name or name == "?":
        return fallback
    return name


class AnalysisWorker(SafeThread):
    progress = pyqtSignal(int, int)
    finished = pyqtSignal(list)
    error    = pyqtSignal(str)

    def __init__(self, pgnStr, mode, threads=1, hashMb=128, multipv=3,
                 customDepth=None, customMaxTime=None):
        super().__init__()
        self.pgnStr      = pgnStr
        self.mode        = mode
        self.threads     = threads
        self.hashMb      = hashMb
        self.multipv     = multipv
        self.customDepth   = customDepth
        self.customMaxTime = customMaxTime

    def run(self):
        try:
            results = analyzeGame(
                self.pgnStr, mode=self.mode,
                threads=self.threads, hashMb=self.hashMb, multipv=self.multipv,
                onProgress=self.progress.emit,
                customDepth=self.customDepth, customMaxTime=self.customMaxTime,
            )
            self.finished.emit(results)
        except Exception as e:
            self.error.emit(str(e))


### Game: Stockfish Process Kept Alive for the Whole Game ###
class LiveGameEngine:
    """Keep one Stockfish process alive for the whole game.

    Unlike AnalysisWorker / VarAnalysisWorker, which start a process per analysis, this SimpleEngine
    lives from the start of the game until it ends, is resigned, game mode is left or the program
    closes. The slow engine.play() call runs in EngineMoveWorker (QThread) so the UI stays
    responsive; this class is not a QThread, it only opens and closes the process, applies the
    difficulty and creates one EngineMoveWorker per move.
    """

    def __init__(self, playConfig):
        self.playConfig = playConfig
        self.engine     = None

    def start(self):
        self.engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH, **POPEN_KWARGS)
        elo = self.playConfig.get("elo")
        try:
            if elo:
                self.engine.configure({"UCI_LimitStrength": True, "UCI_Elo": elo})
            else:
                self.engine.configure({"UCI_LimitStrength": False})
        except chess.engine.EngineError:
            # Stockfish has a minimum UCI_Elo (about 1300~1350, depending on the version) and may
            # refuse lower values. This is a Stockfish limitation, so a failed setting does not
            # interrupt the game: it falls back to unlimited strength.
            pass

    def requestMove(self, board):
        """Return an EngineMoveWorker that has not been started.

        The caller connects the signals and calls start().
        """
        tMin = self.playConfig.get("timeMin", 0.8)
        tMax = self.playConfig.get("timeMax", 1.5)
        thinkTime = random.uniform(min(tMin, tMax), max(tMin, tMax))
        return EngineMoveWorker(self.engine, board, thinkTime)

    def stop(self):
        if self.engine is not None:
            try:
                self.engine.quit()
            except Exception:
                pass
            self.engine = None


class EngineMoveWorker(SafeThread):
    """Background worker that calls Stockfish for one move during a game.

    The engine process is owned and reused by LiveGameEngine; for every move this class just starts
    a lightweight new QThread.
    """
    moveReady = pyqtSignal(str)    # emit UCI string
    error     = pyqtSignal(str)

    def __init__(self, engine, board, thinkTime):
        super().__init__()
        self._engine    = engine
        self._board     = board.copy()
        self._thinkTime = max(0.0, thinkTime)

    def run(self):
        try:
            started = time.perf_counter()
            result  = self._engine.play(self._board, chess.engine.Limit(time=max(self._thinkTime, 0.05)))
            elapsed = time.perf_counter() - started
            remaining = self._thinkTime - elapsed
            # If the engine finishes early (for example a forced only move), wait until the delay
            # chosen for this move before playing, so the engine does not answer every move in the
            # exact same very short time, which would look unnatural.
            if remaining > 0:
                time.sleep(remaining)
            if result.move is None:
                self.error.emit("Stockfish did not return a move.")
                return
            self.moveReady.emit(result.move.uci())
        except Exception as e:
            self.error.emit(str(e))


class ChessComFetchWorker(SafeThread):
    """Fetch a PGN in the background from a pasted chess.com game link.

    This keeps the UI from blocking when a link is pasted into the PGN input box.
    """
    finished = pyqtSignal(str)
    error    = pyqtSignal(str)    # Error message that can be shown to the user directly

    def __init__(self, url):
        super().__init__()
        self._url = url

    def run(self):
        try:
            pgn = fetchPgnFromChessComUrl(self._url)
            self.finished.emit(pgn)
        except ChessComFetchError as e:
            self.error.emit(str(e))
        except Exception as e:
            self.error.emit(f"Unexpected error: {e}")


class StartupPreloadWorker(SafeThread):
    """Warm up heavy resources in the background at startup, so the first Analyze does not stall.

      - loadEcoTable(): parsing the tsv files under assets/eco and replaying every opening with
        python-chess is CPU-heavy.
      - Start Stockfish and open the polyglot book once, then close them, so the OS caches the
        engine executable, NNUE weights and book file and later popen_uci() calls are not cold
        starts.

    Each task has its own try/except: a failure only prints one line to the console and is skipped,
    never raising into the main thread or showing an error window, since this is not a
    user-triggered action. A real Analyze still reports errors through AnalysisWorker.error.
    loadEcoTable() guards its cache with a threading.Lock, so a manual Analyze during the warm-up at
    worst computes the table twice.
    """
    def run(self):
        try:
            loadEcoTable()
        except Exception as e:
            print(f"[startup-preload] ECO table warm-up failed (does not affect normal use): {e}")

        try:
            with chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH, **POPEN_KWARGS):
                pass
        except Exception as e:
            print(f"[startup-preload] Stockfish warm-up failed (does not affect normal use; the engine starts as usual on the first analysis): {e}")

        try:
            with chess.polyglot.open_reader(BOOK_PATH):
                pass
        except Exception as e:
            print(f"[startup-preload] Opening book warm-up failed (does not affect normal use): {e}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Chessovix")
        self.setMinimumSize(1000, 700)

        self.results      = []
        self.boardStates  = []
        self.currentIndex = -1
        self._playerInfo  = {
            "white": {"name": "White", "elo": None},
            "black": {"name": "Black", "elo": None},
        }
        # Load the persisted settings (%APPDATA%\Chessovix\settings.json; defaults on first run or
        # when the file is missing or broken). Settings OK saves them back through
        # savePersistedSettings().
        self._settings       = loadPersistedSettings()
        # Initial right-panel font scale (before _buildUi()); later changes are applied live by
        # _applySettings() through refreshRightPanelFonts().
        self._appliedFontScale = self._clampFontScale(self._settings.get("rightPanelFontScale", 1.0))
        setRightFontScale(self._appliedFontScale)

        # Minimum board side and fixed eval bar width: _buildUi() uses them for the minimum width of
        # the left splitter panel, and _updateBoardSize() uses the same numbers as the board's lower
        # bound. The eval bar width matches EvalBarWidget.setFixedWidth(24).
        self._BOARD_MIN_SIZE  = 300
        self._EVAL_BAR_WIDTH  = 24
        self._availableModels = []    # Cache of the fetched model list, kept across dialogs

        self._moveCache = {}    # key: index → {"autoComment": str, "history": [...], "classification": str}
        self._gameQaHistory = []

        ### Variation State ###
        self._varMode      = False
        self._varCurrent   = None
        self._varForkIndex = -1
        # List of running VarAnalysisWorkers (may run in parallel, see _startVarAnalysis)
        self._varWorkers   = []
        # Saved branches: {fork index (-1 = start position): [root VarNode, ...]}. Leaving a branch
        # keeps them (a badge next to the main-line move re-enters one); they are cleared only when
        # another PGN / FEN is loaded. MoveListWidget holds a reference to the same dict, so only
        # .clear() it, never reassign.
        self._branchRoots  = {}

        ### Start Position (FEN Input / SetUp FEN of a PGN) ###
        # _startBoard is the single source of the start position:
        #   · Pasting a FEN → _loadFen() sets it and enters FEN root mode (_fenRootMode)
        #   · A finished PGN analysis → _onAnalysisFinished() sets it to the PGN's start position
        self._startBoard        = chess.Board()
        # Computed from the same text right when startAnalysis() runs; only applied when the
        # analysis finishes
        self._pendingStartBoard = None
        # True = currently exploring from a custom FEN start; there are no main-line results
        self._fenRootMode       = False
        self._rootResult        = None
        self._rootStatus        = "none"   # none / loading / done / error / over / skipped
        self._rootMessage       = ""
        # Generation number: +1 every time a FEN is loaded / a PGN finishes analysis, which
        # invalidates old background analyses
        self._rootToken         = 0
        # Keep QThread references so they are not garbage-collected halfway through
        self._rootWorkers       = []
        # Coach state of the root position: only the .result / .coachCache fields are needed, so the
        # single-move comment flow (_onMoveCommentFinished, etc.) can reuse it directly as a "node".
        self._rootCoachNode     = types.SimpleNamespace(result=None, coachCache=None)

        ### Game State (the "Game Mode Spec") ###
        self._playMode       = False
        # While hovering an engine suggestion row, the blue arrow on the board temporarily shows
        # this move (UCI)
        self._hoverBestUci   = None
        # Position this hover belongs to (so it does not linger on another position after the
        # position changes)
        self._hoverKey       = None
        # resolvePlayConfig() snapshot, locked when a game starts; changing Settings midway does not
        # affect this game
        self._playConfig     = None
        self._playUserColor  = chess.WHITE
        self._playEngine     = None
        self._engineWorker   = None
        # Snapshot of _playerInfo before entering the game, restored after Exit game
        self._playerInfoBeforePlay = None
        self._playGameEnded  = False
        # {"outcome": "win"|"loss"|"draw", "reason": str}, used by Analyze Game / Copy PGN
        self._playResultInfo = None
        self._playStartDate  = None
        # +1 every time a game is entered, used to tell apart the nodes played in "this game"
        self._playSessionId  = 0
        # This game was started from the start position (only then does the Moves list have a Start
        # position row)
        self._gameStartIsRoot = False
        # The start position is being viewed during a game (view state only; the variation tree and
        # _varCurrent are untouched)
        self._gameAtStart    = False
        # Generation number for the delayed game-over panel: invalidated when leaving the game or
        # when another game ends, see _showGameOverWhenSettled
        self._gameOverToken  = 0
        # PGN headers specific to this game; the nodes played get a reference to it (see VarNode)
        self._playGameHeaders = None
        # Cursor position at the moment the computer starts thinking: while it thinks, the user can
        # still browse the history with the arrow keys, and when the computer's reply comes back it
        # must first return to the position of "the moment of the request" before being applied, to
        # avoid attaching it to the wrong node.
        self._engineThinkingNode  = None
        self._engineThinkingIndex = -1

        self._buildUi()
        self._buildShortcuts()
        self._applyStyle()
        self._updateRightPanelMinWidth()

        ### Game-Over Panel (Covers the Whole centralWidget) ###
        self._gameOverModal = GameOverModal(self.centralWidget())
        self._gameOverModal.copyPgnClicked.connect(self._onGameOverCopyPgn)
        self._gameOverModal.analyzeClicked.connect(self._onGameOverAnalyze)
        self._gameOverModal.closeClicked.connect(self._onGameOverClose)
        self._gameOverModal.exitClicked.connect(self._onGameOverExit)

        self._updatePlayerWidgets()

        self._applySettings()

        self.movePanel.connectAskCoach(self._onAskCoach)
        self.movePanel.connectSendMessage(self._onSendMessage)
        self.movePanel.connectCoachRetry(self._startCoachReview)
        self.movePanel.connectSendGameQuestion(self._onSendGameQuestion)

        # Start the warm-up after the event loop has begun (QTimer.singleShot): its CPU-heavy
        # pure-Python part (the ECO table) competes for the GIL with the main thread, which then
        # cannot paint the window and shows blank on Windows.
        self._preloadWorker = StartupPreloadWorker()
        QTimer.singleShot(300, self._preloadWorker.start)

    def _updateRightPanelMinWidth(self):
        """Return the minimum width of the right panel.

        It is the width at which the widest text state of each of the four buttons under Moves fits
        (text not squeezed or cut off). Every button switches its text, so the widest state must be
        used:
        PGN/FEN flash "Copied!" after copying, Play becomes "|| Pause", and ♙ game becomes "↩ exit"
        during a game. sizeHint() includes the stylesheet padding, so there is no need to guess it.
        """
        candidates = (
            (self.btnCopyPgn,    ["⎘ PGN", "Copied!"]),
            (self.btnCopyFen,    ["⎘ FEN", "Copied!"]),
            (self.btnPlayPause,  ["▶ Play", "|| Pause"]),
            (self.btnVsComputer, ["♙ game", "↩ exit"]),
        )
        total = 0
        for btn, texts in candidates:
            original = btn.text()
            widest = 0
            for txt in texts:
                btn.setText(txt)
                widest = max(widest, btn.sizeHint().width())
            btn.setText(original)
            total += widest
        m = self._moveToolsRow.contentsMargins()
        total += m.left() + m.right() + self._moveToolsRow.spacing() * (len(candidates) - 1)
        total += 16    # Buffer for the Moves tab frame / tab pane margins
        self._rightPanel.setMinimumWidth(max(260, total))

    def _buildUi(self):
        central = QWidget()
        self.setCentralWidget(central)
        mainLayout = QHBoxLayout(central)
        mainLayout.setContentsMargins(8, 8, 8, 8)
        mainLayout.setSpacing(0)    # Spacing is provided by the QSplitter handle

        ### Draggable Left/Right Splitter ###
        splitter = QSplitter(Qt.Orientation.Horizontal, central)
        # It cannot be dragged to disappear completely; the minimum width is locked separately below
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(6)
        splitter.setStyleSheet(
            "QSplitter::handle { background-color: #2a2a2a; }"
            "QSplitter::handle:hover { background-color: #4a4a4a; }"
        )
        mainLayout.addWidget(splitter)

        ### Left Panel ###
        leftPanel  = QWidget()
        leftLayout = QVBoxLayout(leftPanel)
        leftLayout.setContentsMargins(0, 0, 0, 0)
        leftLayout.setSpacing(6)

        self.topPlayerWidget    = PlayerInfoWidget("black")
        self.bottomPlayerWidget = PlayerInfoWidget("white")

        self.evalBar     = EvalBarWidget()
        self.boardWidget = BoardWidget()
        self.boardWidget.setInteractive(True)
        self.boardWidget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        ### Board Area ###
        # The top player row, board and bottom player row share one vertical container so their left
        # edges line up.
        boardAreaLayout = QVBoxLayout()
        boardAreaLayout.setContentsMargins(0, 0, 0, 0)
        boardAreaLayout.setSpacing(6)
        boardRowSpacing = 4

        ### Top Player Row ###
        topRow = QWidget()
        topRowLayout = QHBoxLayout(topRow)
        topRowLayout.setContentsMargins(0, 0, 0, 0)
        topRowLayout.setSpacing(0)
        
        self._topEvalSpacer = QWidget()
        # Initial width: evalBar(24) + boardRowSpacing(4) + COORD_MARGIN(18) = 46px
        self._topEvalSpacer.setFixedWidth(24 + boardRowSpacing + COORD_MARGIN)
        
        topRowLayout.addWidget(self._topEvalSpacer)
        topRowLayout.addWidget(self.topPlayerWidget)
        topRowLayout.addStretch()

        ### Middle Board Row ###
        boardRow = QWidget()
        boardRowLayout = QHBoxLayout(boardRow)
        boardRowLayout.setContentsMargins(0, 0, 0, 0)
        boardRowLayout.setSpacing(boardRowSpacing)
        
        boardRowLayout.addWidget(self.evalBar)
        boardRowLayout.addWidget(self.boardWidget)
        # Note: no addStretch here, so this row keeps its actual width and serves as the width
        # reference of the wrapper

        ### Bottom Player Row ###
        botRow = QWidget()
        botRowLayout = QHBoxLayout(botRow)
        botRowLayout.setContentsMargins(0, 0, 0, 0)
        botRowLayout.setSpacing(0)
        
        self._botEvalSpacer = QWidget()
        self._botEvalSpacer.setFixedWidth(24 + boardRowSpacing + COORD_MARGIN)
        
        botRowLayout.addWidget(self._botEvalSpacer)
        botRowLayout.addWidget(self.bottomPlayerWidget)
        botRowLayout.addStretch()

        boardAreaLayout.addWidget(topRow)
        boardAreaLayout.addWidget(boardRow)
        boardAreaLayout.addWidget(botRow)

        centerLayout = QHBoxLayout()
        centerLayout.addStretch()
        centerLayout.addLayout(boardAreaLayout)
        centerLayout.addStretch()

        leftLayout.addLayout(centerLayout)
        ### Eval Bar Spacer Sync ###

        # When the evalBar size changes, sync the width of the placeholder spacer dynamically, so
        # the two always stay aligned.
        _origEvalResize = self.evalBar.resizeEvent
        def _syncSpacers(e):
            _origEvalResize(e)
            w = self.evalBar.width()
            if w > 0:
                spacer_w = w + boardRowSpacing + COORD_MARGIN
                self._topEvalSpacer.setFixedWidth(spacer_w)
                self._botEvalSpacer.setFixedWidth(spacer_w)
        self.evalBar.resizeEvent = _syncSpacers

        self.chartWidget = WinPChartWidget()
        self.chartWidget.moveSelected.connect(self.jumpToMove)
        self.chartWidget.varPointSelected.connect(self._onVarMoveJump)
        leftLayout.addWidget(self.chartWidget)

        btnRow = QHBoxLayout()
        self.btnFlip = QPushButton("⇅ Flip Board")
        self.btnFlip.clicked.connect(self._onFlip)

        self.btnSettings = QPushButton("⛭ Settings")
        self.btnSettings.setObjectName("settingsBtn")
        self.btnSettings.clicked.connect(self._onOpenSettings)

        btnRow.addWidget(self.btnFlip)
        btnRow.addStretch()
        btnRow.addWidget(self.btnSettings)
        leftLayout.addLayout(btnRow)

        leftLayout.addStretch()

        # Recompute the board and win-rate chart sizes when the left panel is resized.
        #
        # The board side is the smaller of what the height and the width allow, so the board shrinks
        # when the user drags the splitter to make the left side narrow. The chart's width follows
        # leftLayout automatically.
        def _updateBoardSize():
            panelH    = leftPanel.height()
            panelW    = leftPanel.width()
            chartH    = max(80, panelH // 6)
            btnH      = 40
            playerH   = self.topPlayerWidget.height() + self.bottomPlayerWidget.height()
            spacing   = 24
            boardSizeByHeight = panelH - chartH - btnH - playerH - spacing
            # When dragging the splitter, the left side must not become narrower than board + eval
            # bar: the ideal board side comes from the height, and the left side's minimum width is
            # locked to that side + eval bar + spacing, so boardSizeByWidth >= boardSizeByHeight. It
            # depends only on the height, so resizeEvent cannot form a feedback loop.
            idealBoard = max(self._BOARD_MIN_SIZE, boardSizeByHeight)
            minLeftW   = idealBoard + self._EVAL_BAR_WIDTH + boardRowSpacing
            if leftPanel.minimumWidth() != minLeftW:
                leftPanel.setMinimumWidth(minLeftW)
            boardSizeByWidth  = panelW - self._EVAL_BAR_WIDTH - boardRowSpacing
            boardSize = max(self._BOARD_MIN_SIZE, min(boardSizeByHeight, boardSizeByWidth))
            self.boardWidget.setFixedSize(boardSize, boardSize)
            self.evalBar.setFixedHeight(boardSize)
            self.chartWidget.setFixedHeight(chartH)

        def _onLeftPanelResize(e):
            QWidget.resizeEvent(leftPanel, e)
            _updateBoardSize()

        leftPanel.resizeEvent = _onLeftPanelResize
        # splitterMoved also needs to trigger it manually, see below
        self._updateBoardSize = _updateBoardSize

        # Minimum width of the left block = board minimum side + eval bar width + spacing (the same
        # numbers _updateBoardSize() uses)
        leftPanel.setMinimumWidth(self._BOARD_MIN_SIZE + self._EVAL_BAR_WIDTH + boardRowSpacing)

        ### Right Panel ###
        rightPanel = QWidget()
        # When font scaling is applied live, styles are re-applied downward from this root
        self._rightPanel = rightPanel
        # Rough minimum width: the lower limit at which the PGN/FEN box, the Moves list and the
        # Analysis/Coach/Summary tabs still fit; the user sizes the panel by dragging the splitter.
        rightPanel.setMinimumWidth(260)
        rightLayout = QVBoxLayout(rightPanel)
        rightLayout.setContentsMargins(0, 0, 0, 0)
        rightLayout.setSpacing(6)

        ### Top Right: QTabWidget (PGN/FEN Tab + Moves Tab) ###
        self.inputTabWidget = QTabWidget()
        self.inputTabWidget.setMaximumHeight(220)
        self.inputTabWidget.setStyleSheet("""
            QTabWidget::pane {
                background-color: #1e1e1e;
                border: 1px solid #444444;
                border-radius: 4px;
            }
            QTabBar::tab {
                background-color: #2b2b2b;
                color: #888888;
                padding: 4px 14px;
                font-size: 12px;
                border: none;
                border-bottom: 2px solid transparent;
            }
            QTabBar::tab:selected {
                color: #dddddd;
                border-bottom: 2px solid #2196F3;
            }
            QTabBar::tab:hover { color: #aaaaaa; }
        """)

        ### Tab 0: PGN / FEN ###
        pgnTab       = QWidget()
        pgnTabLayout = QVBoxLayout(pgnTab)
        pgnTabLayout.setContentsMargins(6, 6, 6, 6)
        pgnTabLayout.setSpacing(4)

        self.pgnInput = QTextEdit()
        self.pgnInput.setObjectName("pgnInput")    # Used by the italic rule QTextEdit#pgnInput in _applyStyle
        self.pgnInput.setPlaceholderText("Paste PGN or FEN or Chess.com game link here...")

        ### Split Analyze Button (Main Button + ▾ Dropdown) ###
        analyzeRow = QHBoxLayout()
        analyzeRow.setSpacing(1)

        self._modeLabels   = {
            "fast":     "Fast   (~200ms/move)",
            "standard": "Standard (~500ms/move)",
            "deep":     "Deep  (~1000ms/move)",
            "custom":   "Custom (set in Settings)",
        }
        # Restore the analysis mode chosen last time (if the saved value is not in the list, for
        # example because it was edited into something broken, fall back to standard)
        savedMode = self._settings.get("analysisMode", "standard")
        self._currentMode = savedMode if savedMode in self._modeLabels else "standard"

        self.btnAnalyze = QPushButton("Analyze")
        self.btnAnalyze.setObjectName("analyzeMain")
        self.btnAnalyze.setToolTip(self._modeLabels[self._currentMode])
        self.btnAnalyze.clicked.connect(self.startAnalysis)

        self.btnModeDropdown = QPushButton("▾")
        self.btnModeDropdown.setFixedWidth(24)
        self.btnModeDropdown.setObjectName("modeDropdown")

        modeMenu = QMenu(self)
        styleMenu(modeMenu, "check")
        self._modeActionGroup = QActionGroup(self)
        self._modeActionGroup.setExclusive(True)
        self._modeActions = {}
        for key, label in self._modeLabels.items():
            action = QAction(label, self)
            action.setData(key)
            action.setCheckable(True)
            action.setChecked(key == self._currentMode)
            action.triggered.connect(lambda checked, k=key: self._onModeSelected(k))
            self._modeActionGroup.addAction(action)
            modeMenu.addAction(action)
            self._modeActions[key] = action

        self.btnModeDropdown.clicked.connect(
            lambda: modeMenu.exec_(
                self.btnModeDropdown.mapToGlobal(
                    self.btnModeDropdown.rect().bottomLeft()
                )
            )
        )

        analyzeRow.addWidget(self.btnAnalyze, stretch=1)
        analyzeRow.addWidget(self.btnModeDropdown)

        self.progressBar = QProgressBar()
        self.progressBar.setVisible(False)
        self.progressBar.setTextVisible(True)

        pgnTabLayout.addWidget(self.pgnInput)
        pgnTabLayout.addLayout(analyzeRow)
        pgnTabLayout.addWidget(self.progressBar)

        ### Tab 1: Moves (Move List) ###
        movesTab       = QWidget()
        movesTabLayout = QVBoxLayout(movesTab)
        movesTabLayout.setContentsMargins(0, 0, 0, 0)
        movesTabLayout.setSpacing(0)

        self.moveListWidget = MoveListWidget(onMoveSelected=self._onMoveListSelected)
        movesTabLayout.addWidget(self.moveListWidget, stretch=1)

        ### Toolbar Below the Moves Panel: Copy PGN / Copy FEN / Play-Pause / ♙ game (Game) ###
        moveToolsRow = QHBoxLayout()
        moveToolsRow.setContentsMargins(4, 4, 4, 4)
        # Leave gaps between the buttons (_updateRightPanelMinWidth reads spacing(), so it follows
        # automatically)
        moveToolsRow.setSpacing(6)

        self.btnCopyPgn = QPushButton("⎘ PGN")
        self.btnCopyPgn.setToolTip("Copy the main-line PGN to clipboard")
        self.btnCopyPgn.setEnabled(False)
        self.btnCopyPgn.clicked.connect(self._onCopyPgn)

        self.btnCopyFen = QPushButton("⎘ FEN")
        self.btnCopyFen.setToolTip("Copy the current position's FEN to clipboard")
        self.btnCopyFen.clicked.connect(self._onCopyFen)

        self.btnPlayPause = QPushButton("▶ Play")
        self.btnPlayPause.setToolTip("Auto-play the current line from here")
        self.btnPlayPause.clicked.connect(self._onTogglePlay)

        self.btnVsComputer = QPushButton("♙ game")
        self.btnVsComputer.setToolTip("Start a game against Stockfish from the current position")
        self.btnVsComputer.clicked.connect(self._onVsComputerClicked)

        for btn in (self.btnCopyPgn, self.btnCopyFen, self.btnPlayPause, self.btnVsComputer):
            moveToolsRow.addWidget(btn, stretch=1)
        self._moveToolsRow = moveToolsRow

        movesTabLayout.addLayout(moveToolsRow)

        # Timer for auto-play: every tick calls the existing nextMove(), which naturally reuses the
        # navigation logic the main line / branches already have (inside a branch it only follows
        # the currently selected continuation and never jumps to other branches), so no separate
        # move-navigation logic needs to be implemented.
        self._playTimer = QTimer(self)
        self._playTimer.setInterval(500)    # Interval per move; the piece movement animation itself is 210ms
        self._playTimer.timeout.connect(self._onPlayTick)
        self._isPlaying = False

        self.inputTabWidget.addTab(pgnTab,   "PGN / FEN")
        self.inputTabWidget.addTab(movesTab, "Moves")

        rightLayout.addWidget(self.inputTabWidget)

        self.movePanel = MoveListPanel(onMoveSelected=self.jumpToMove)
        rightLayout.addWidget(self.movePanel, stretch=1)

        ### Assemble Left and Right ###
        splitter.addWidget(leftPanel)
        splitter.addWidget(rightPanel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 0)
        # Safety net: connect splitterMoved explicitly so the board and chart follow the width even
        # when resizeEvent has not fired yet during a drag.
        splitter.splitterMoved.connect(lambda pos, idx: self._updateBoardSize())

    def _onModeSelected(self, key):
        self._currentMode = key
        self.btnAnalyze.setToolTip(self._modeLabels[key])
        # Save it once chosen, so it is restored at the next launch. The file is only written when
        # the value really changed; a failed write shows no warning (this is a small dropdown
        # action, not worth interrupting the user), and at worst it is simply not remembered next
        # time.
        if self._settings.get("analysisMode") != key:
            self._settings["analysisMode"] = key
            savePersistedSettings(self._settings)

    @staticmethod
    def _clampFontScale(scale):
        """Clamp the right panel font scale to 80%~150%.

        Out-of-range values in old settings files are clamped back as well.
        """
        try:
            return max(0.8, min(1.5, float(scale)))
        except (TypeError, ValueError):
            return 1.0

    def _applySettings(self):
        hasKey = bool(self._settings.get("coachApiKey", ""))
        self.movePanel.setApiKeyPresent(hasKey)
        setMoveNotationMode(self._settings.get("moveNotation", "san"))
        setWinpLossClasses(self._settings.get("winpLossClasses"))    # None → use the default
        self._refreshBoardArrows()
        self.chartWidget.setKeyClasses(
            self._settings.get("chartKeyClasses", ["Brilliant", "Great", "Mistake", "Blunder"])
        )
        newScale = self._clampFontScale(self._settings.get("rightPanelFontScale", 1.0))
        if newScale != self._appliedFontScale:
            setRightFontScale(newScale)
            self._appliedFontScale = newScale
            refreshRightPanelFonts(self._rightPanel)

    def _onOpenSettings(self):
        dlg = SettingsDialog(self._settings, availableModels=self._availableModels, parent=self)
        if dlg.exec_() == SettingsDialog.DialogCode.Accepted:
            self._settings        = dlg.getSettings()
            self._availableModels = dlg.getAvailableModels()
            self._applySettings()
            # Apply the notation mode live by redrawing the move list (skipped in branch mode; it
            # applies the next time a branch is entered or left).
            if not self._varMode and self.results:
                self.moveListWidget.loadResults(self.results)

    ### Coach Review (Full-Game Review in the Coach Tab) ###
    def _startCoachReview(self):
        apiKey = self._settings.get("coachApiKey", "")
        model  = self._settings.get("coachModel", "")
        if not apiKey or not model:
            self.movePanel.setCoachReviewError(_coachNotReadyMsg(apiKey, model), False)
            return

        self.movePanel.setCoachWaiting()
        pgnStr = self.pgnInput.toPlainText().strip()

        language = self._settings.get("coachLanguage", "English")
        self._reviewWorker = CoachReviewWorker(pgnStr, self.results, apiKey, model, language)
        self._reviewWorker.finished.connect(self._onReviewFinished)
        self._reviewWorker.error.connect(self._onReviewError)
        self._reviewWorker.start()

    def _onReviewFinished(self, coachData):
        self.movePanel.setCoachReviewResult(coachData)

    def _onReviewError(self, errMsg, shouldRemove):
        # Problem of the model itself, wrong API key, terms acceptance required → retrying is
        # pointless
        _noRetryKeywords = (
            "does not support chat", "token limit", "empty response",
            "chat format", "Invalid API Key", "terms acceptance",
        )
        canRetry = not shouldRemove and not any(kw in errMsg for kw in _noRetryKeywords)
        self.movePanel.setCoachReviewError(errMsg, canRetry)
        if shouldRemove:
            self._removeCurrentModel()

    ### Coach Move (Single-Move Comment + Conversation) ###

    def _getCoachContext(self):
        """Get the player info and opening name of the current step.

        In branch mode the opening name uses node.opening.
        """
        try:
            game    = chess.pgn.read_game(io.StringIO(self.pgnInput.toPlainText().strip()))
            headers = game.headers if game else {}
        except Exception:
            headers = {}
        white = _pgnPlayerName(headers, "White", "White")
        black = _pgnPlayerName(headers, "Black", "Black")
        if self._varMode and self._varCurrent is not None:
            opening = self._varCurrent.opening
        else:
            opening = next((r["opening"] for r in reversed(self.results) if r.get("opening")), None)
        return white, black, opening

    def _varNodeToResultDict(self, node):
        """Convert a VarNode into a dict of the same shape as self.results[i].

        This lets branches directly reuse the CoachMoveWorker / _buildMovePrompt of the main line,
        with no need to write a branch-specific prompt assembly in coach.py.
        """
        board   = chess.Board(node.fen)
        movedBy = not board.turn    # After the move the turn has switched, so the mover is "not turn"
        moveNum = board.fullmove_number
        if movedBy == chess.BLACK:
            moveNum -= 1    # Black's move increments the move number; restore the pre-move value
        d = dict(node.result) if node.result else {}
        d["moveNumber"] = moveNum
        d["color"]      = "white" if movedBy == chess.WHITE else "black"
        d["moveSan"]    = node.moveSan
        d["fen"]        = node.fen
        d.setdefault("winpBefore",     0.5)
        d.setdefault("winpAfter",      0.5)
        d.setdefault("winpLoss",       0.0)
        d.setdefault("classification", "Good")
        d.setdefault("bestMoves",      [])
        return d

    def _buildVarCoachResults(self):
        """Join the main line up to the fork point with the current variation path.

        The result is a list of the same shape as self.results, fed to the Coach. This way the
        context the Coach sees also includes the moves really played before entering the branch,
        which makes the comments more accurate and needs no change to the prompt logic in coach.py.
        Return (results, targetIndex).
        """
        base    = self.results[: self._varForkIndex + 1] if self._varForkIndex >= 0 else []
        varPath = self._collectVarPath()
        synth   = list(base) + [self._varNodeToResultDict(n) for n in varPath]
        targetIdx = len(base) + varPath.index(self._varCurrent)
        return synth, targetIdx

    def _onAskCoach(self):
        apiKey = self._settings.get("coachApiKey", "")
        model  = self._settings.get("coachModel", "")
        if not apiKey or not model:
            self.movePanel.setMoveError(_coachNotReadyMsg(apiKey, model))
            return

        if self._atFenRoot():
            self._askCoachAboutRoot(apiKey, model)
            return

        if self._varMode:
            if self._varCurrent is None or self._varCurrent.result is None:
                # The engine analysis is not finished yet, so asking is not allowed (the context
                # would be incomplete)
                return
            if self._varCurrent.coachCache:
                return
            results, index = self._buildVarCoachResults()
            targetNode, targetIdx = self._varCurrent, None
        else:
            if self.currentIndex < 0 or not self.results:
                return
            if self.currentIndex in self._moveCache:
                return
            results, index = self.results, self.currentIndex
            targetNode, targetIdx = None, self.currentIndex

        self.movePanel.setMoveAsking()
        white, black, opening = self._getCoachContext()

        self._moveWorker = CoachMoveWorker(
            results, index,
            white, black, opening,
            apiKey, model,
            self._settings.get("coachLanguage", "English"),
            startFen=self._startFen() if self._hasCustomStart() else None,
        )
        # The target (node / main-line index) is bound to this request: by the time the reply
        # arrives the user may have moved on, and asking "where we are now" would write the reply
        # into another move.
        self._moveWorker.finished.connect(
            lambda text, n=targetNode, i=targetIdx: self._onMoveCommentFinished(text, n, i))
        self._moveWorker.error.connect(
            lambda msg, rm, n=targetNode, i=targetIdx: self._onMoveCommentError(msg, rm, n, i))
        self._moveWorker.start()

    def _askCoachAboutRoot(self, apiKey, model):
        r = self._rootResult
        if r is None or self._rootCoachNode.coachCache:
            return
        node = self._rootCoachNode
        self.movePanel.setMoveAsking()
        white, black, _ = self._getCoachContext()
        self._moveWorker = CoachPositionWorker(
            self._startFen(), r, white, black, apiKey, model,
            self._settings.get("coachLanguage", "English"),
        )
        self._moveWorker.finished.connect(
            lambda text, n=node: self._onMoveCommentFinished(text, n, None))
        self._moveWorker.error.connect(
            lambda msg, rm, n=node: self._onMoveCommentError(msg, rm, n, None))
        self._moveWorker.start()

    def _coachTargetStillShown(self, node, idx=None):
        """Check whether the asked position is still shown when the Coach reply returns.

        While waiting for the reply the user may have left the branch, changed node, or moved to
        another main-line move; in that case the reply can only be written into the cache and must
        not touch the current panel, otherwise the comment of that move would pop up on the panel of
        another move.
        node=None means a main-line move, and idx is the main-line result index at the moment of
        asking.
        """
        if node is None:
            return (not self._varMode) and idx is not None and self.currentIndex == idx
        if node is self._rootCoachNode:
            return self._atFenRoot()
        return self._varMode and node is self._varCurrent

    def _onMoveCommentFinished(self, text, node, idx):
        if node is not None:
            classification = node.result.get("classification") if node.result else None
            node.coachCache = {
                "autoComment":  text,
                "history":      [],
                "classification": classification,
            }
        else:
            classification = self.results[idx].get("classification")
            self._moveCache[idx] = {
                "autoComment":  text,
                "history":      [],
                "classification": classification,
            }
        if self._coachTargetStillShown(node, idx):
            self.movePanel.setInitialComment(text, classification)

    def _onMoveCommentError(self, errMsg, shouldRemove, node, idx):
        if self._coachTargetStillShown(node, idx):
            self.movePanel.setMoveError(errMsg)
        if shouldRemove:
            self._removeCurrentModel()

    def _onSendMessage(self, userText):
        apiKey = self._settings.get("coachApiKey", "")
        model  = self._settings.get("coachModel", "")
        if not apiKey or not model:
            self.movePanel.setMoveError(_coachNotReadyMsg(apiKey, model))
            return

        if self._atFenRoot():
            r = self._rootResult
            if r is None:
                return
            cache = self._rootCoachNode.coachCache or {
                "autoComment": "", "history": [], "classification": None,
            }
            targetNode, targetIdx = self._rootCoachNode, None
            self.movePanel.appendUserMessage(userText)
            white, black, _ = self._getCoachContext()
            self._followUpWorker = CoachPositionWorker(
                self._startFen(), r, white, black, apiKey, model,
                self._settings.get("coachLanguage", "English"),
                history=cache["history"], userMessage=userText,
            )
            self._followUpWorker.finished.connect(
                lambda text, n=targetNode, i=targetIdx, u=userText: self._onFollowUpFinished(text, n, i, u))
            self._followUpWorker.error.connect(
                lambda msg, rm, n=targetNode, i=targetIdx: self._onFollowUpError(msg, rm, n, i))
            self._followUpWorker.start()
            return

        if self._varMode:
            if self._varCurrent is None or self._varCurrent.result is None:
                return
            results, index = self._buildVarCoachResults()
            cache = self._varCurrent.coachCache or {
                "autoComment": "", "history": [], "classification": None,
            }
            targetNode, targetIdx = self._varCurrent, None
        else:
            if self.currentIndex < 0 or not self.results:
                return
            results, index = self.results, self.currentIndex
            cache = self._moveCache.get(index, {"autoComment": "", "history": [], "classification": None})
            targetNode, targetIdx = None, self.currentIndex

        self.movePanel.appendUserMessage(userText)
        white, black, opening = self._getCoachContext()

        self._followUpWorker = CoachFollowUpWorker(
            results, index,
            white, black, opening,
            cache["history"], userText,
            apiKey, model,
            self._settings.get("coachLanguage", "English"),
            startFen=self._startFen() if self._hasCustomStart() else None,
        )
        self._followUpWorker.finished.connect(
            lambda text, n=targetNode, i=targetIdx, u=userText: self._onFollowUpFinished(text, n, i, u))
        self._followUpWorker.error.connect(
            lambda msg, rm, n=targetNode, i=targetIdx: self._onFollowUpError(msg, rm, n, i))
        self._followUpWorker.start()

    def _onFollowUpFinished(self, text, node, idx, userMessage):
        if node is not None:
            if node.coachCache is None:
                node.coachCache = {
                    "autoComment": "", "history": [],
                    "classification": node.result.get("classification") if node.result else None,
                }
            node.coachCache["history"].append({"role": "user",      "content": userMessage})
            node.coachCache["history"].append({"role": "assistant", "content": text})
        else:
            if idx in self._moveCache:
                self._moveCache[idx]["history"].append({"role": "user",      "content": userMessage})
                self._moveCache[idx]["history"].append({"role": "assistant", "content": text})
        if self._coachTargetStillShown(node, idx):
            self.movePanel.appendCoachReply(text)

    def _onFollowUpError(self, errMsg, shouldRemove, node, idx):
        if self._coachTargetStillShown(node, idx):
            self.movePanel.setMoveError(errMsg)
        if shouldRemove:
            self._removeCurrentModel()

    ### Coach Tab Full-Game Q&A (Separate from the Single-Move Comment, Asks About the Whole Game) ###

    def _onSendGameQuestion(self, userText):
        apiKey = self._settings.get("coachApiKey", "")
        model  = self._settings.get("coachModel", "")
        if not apiKey or not model:
            self.movePanel.setGameQaError(_coachNotReadyMsg(apiKey, model))
            return
        if not self.results:
            return

        self.movePanel.appendGameQaUserMessage(userText)
        pgnStr = self.pgnInput.toPlainText().strip()

        self._gameQaWorker = CoachGameQaWorker(
            pgnStr, self.results,
            self._gameQaHistory, userText,
            apiKey, model,
            self._settings.get("coachLanguage", "English"),
        )
        self._gameQaWorker.finished.connect(self._onGameQaFinished)
        self._gameQaWorker.error.connect(self._onGameQaError)
        self._gameQaWorker.start()

    def _onGameQaFinished(self, text):
        userMessage = self._gameQaWorker.userMessage
        self._gameQaHistory.append({"role": "user",      "content": userMessage})
        self._gameQaHistory.append({"role": "assistant", "content": text})
        self.movePanel.appendGameQaCoachReply(text)

    def _onGameQaError(self, errMsg, shouldRemove):
        self.movePanel.setGameQaError(errMsg)
        if shouldRemove:
            self._removeCurrentModel()

    def _removeCurrentModel(self):
        """Remove the currently configured model from the available list.

        Called when the model itself does not support conversation.
        """
        model = self._settings.get("coachModel", "")
        if model and model in self._availableModels:
            self._availableModels.remove(model)

    def _onFlip(self):
        self.boardWidget.flip()
        flipped = self.boardWidget.flipped
        self.evalBar.setFlipped(flipped)
        self.chartWidget.setFlipped(flipped)
        self._updatePlayerWidgets()
        # Branch mode must use the position of self._varCurrent: in a branch started from the
        # initial screen self.currentIndex is still -1, which would recompute the captured pieces
        # from the starting board and clear them.
        if self._varMode and self._varCurrent is not None:
            self._updateCaptured(chess.Board(self._varCurrent.fen))
        elif self.currentIndex >= 0:
            self._updateCaptured(self.boardStates[self.currentIndex])
        else:
            self._updateCaptured(self._startBoard)

    def _buildShortcuts(self):
        QShortcut(QKeySequence(Qt.Key_Left),   self).activated.connect(self.prevMove)
        QShortcut(QKeySequence(Qt.Key_Right),  self).activated.connect(self.nextMove)
        QShortcut(QKeySequence(Qt.Key_Escape), self).activated.connect(self._onEscapePressed)
        self.boardWidget.moveMade.connect(self._onBoardMove)
        self.movePanel.moveDetail.engineMoveHovered.connect(self._onEngineMoveHover)
        self.movePanel.moveDetail.engineMoveClicked.connect(self._onEngineMoveClicked)
        self.moveListWidget.backToMainLine.connect(self._onBackToMainLineClicked)
        self.moveListWidget.varMoveJump.connect(self._onVarMoveJump)
        self.moveListWidget.varBranchSwitch.connect(self._onVarBranchSwitch)
        self.moveListWidget.varStartClicked.connect(self._onGameStartClicked)
        self.moveListWidget.setBranchStore(self._branchRoots)
        self.moveListWidget.mainBranchSelected.connect(self._onMainBranchSelected)
        self.movePanel.connectVarMovePicked(None)    # No-op, kept for call compatibility

    def _applyStyle(self):
        self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #2b2b2b;
                color: #dddddd;
            }
            QTextEdit {
                background-color: #1e1e1e;
                color: #dddddd;
                border: 1px solid #444444;
                border-radius: 4px;
                font-size: 12px;
            }
            QTextEdit#pgnInput { font-style: italic; }    /* Distinguishes it from other text blocks */
            QPushButton {
                background-color: #3c7a3c;
                color: #ffffff;
                border: none;
                border-radius: 4px;
                padding: 6px 12px;
                font-size: 13px;
            }
            QPushButton:hover    { background-color: #4a9a4a; }
            QPushButton:disabled { background-color: #444444; color: #888888; }
            QPushButton#analyzeMain {
                border-top-right-radius: 0px;
                border-bottom-right-radius: 0px;
            }
            QPushButton#modeDropdown {
                border-left: 1px solid #2a5a2a;
                border-radius: 0px;
                border-top-right-radius: 4px;
                border-bottom-right-radius: 4px;
                padding: 6px 4px;
                font-size: 11px;
            }
            QPushButton#settingsBtn {
                background-color: #3a3a3a;
                color: #aaaaaa;
                font-size: 12px;
                padding: 6px 12px;
            }
            QPushButton#settingsBtn:hover { background-color: #4a4a4a; color: #dddddd; }
            QPushButton#askCoachBtn {
                background-color: #2d5a8e;
                color: #dddddd;
                font-size: 12px;
                border-radius: 4px;
            }
            QPushButton#askCoachBtn:hover    { background-color: #3a6fa8; }
            QPushButton#askCoachBtn:disabled { background-color: #333333; color: #666666; }
            QLineEdit#coachInput {
                background-color: #1e1e1e;
                color: #dddddd;
                border: 1px solid #444444;
                border-radius: 4px;
                padding: 2px 6px;
                font-size: 12px;
            }
            QLineEdit#coachInput:focus { border-color: #2d5a8e; }

            QListWidget {
                background-color: #1e1e1e;
                border: 1px solid #444444;
                border-radius: 4px;
                font-size: 13px;
            }
            QListWidget::item:selected { background-color: #2d5a8e; }
            QProgressBar {
                background-color: #1e1e1e;
                border: 1px solid #444444;
                border-radius: 4px;
                text-align: center;
            }
            QProgressBar::chunk { background-color: #3c7a3c; }

        """)

    ### Player Info ###
    def _parsePgnHeader(self, text):
        try:
            game = chess.pgn.read_game(io.StringIO(text))
            if game is None:
                return
            headers = game.headers
            self._playerInfo["white"]["name"] = _pgnPlayerName(headers, "White", "White")
            self._playerInfo["black"]["name"] = _pgnPlayerName(headers, "Black", "Black")
            # An unknown Elo in a PGN is often written as "?" (for example the human side of an
            # exported game) and is not treated as a valid number
            self._playerInfo["white"]["elo"]  = self._cleanElo(headers.get("WhiteElo"))
            self._playerInfo["black"]["elo"]  = self._cleanElo(headers.get("BlackElo"))
        except Exception:
            pass
        self._updatePlayerWidgets()

    @staticmethod
    def _cleanElo(value):
        value = (value or "").strip()
        return value if value and value not in ("?", "-", "0") else None

    def _updatePlayerWidgets(self):
        flipped     = self.boardWidget.flipped
        topColor    = "black" if not flipped else "white"
        bottomColor = "white" if not flipped else "black"
        for widget, color in ((self.topPlayerWidget, topColor),
                              (self.bottomPlayerWidget, bottomColor)):
            widget.setColor(color)
            info = self._playerInfo[color]
            widget.setPlayerInfo(info["name"], info["elo"])

    def _updateCaptured(self, board):
        whiteCap, blackCap, whiteScore, blackScore = calcCaptured(board)
        flipped = self.boardWidget.flipped
        if not flipped:
            self.topPlayerWidget.setCaptured(blackCap, blackScore)
            self.bottomPlayerWidget.setCaptured(whiteCap, whiteScore)
        else:
            self.topPlayerWidget.setCaptured(whiteCap, whiteScore)
            self.bottomPlayerWidget.setCaptured(blackCap, blackScore)

    ### Analysis ###
    def _validatePgn(self, text):
        """Check that the PGN is valid before analysis and show an alert if not; return True to continue.

        python-chess's read_game() is lenient: garbage yields an empty game, and an illegal move is
        only recorded in game.errors with the following moves dropped, so an empty or truncated
        analysis would run silently. Handling:
          · Nothing parsed / no moves / illegal start position → warn and abort
          · Illegal move midway → say at which move, and ask whether to analyze only the legal part
        """
        import re
        try:
            game = chess.pgn.read_game(io.StringIO(text))
        except Exception as e:
            alertWarning(self, "Couldn't read this PGN",
                         "The text couldn't be parsed as a PGN.", detail=str(e))
            return False

        if game is None:
            alertWarning(self, "No game found",
                         "The input doesn't contain a PGN game. Paste a valid PGN or FEN and try again.")
            return False

        try:
            board = game.board()    # An invalid SetUp/FEN header raises ValueError here
        except ValueError as e:
            alertWarning(self, "Invalid starting position",
                         "The FEN header in this PGN isn't valid.", detail=str(e))
            return False

        moves = list(game.mainline_moves())
        errors = list(game.errors)
        if not moves:
            detail = None
            if errors:
                detail = "First problem: " + str(errors[0]).splitlines()[0][:200]
            alertWarning(self, "Couldn't read this PGN",
                         "No valid moves were found. Paste a valid PGN or FEN and try again.",
                         detail=detail)
            return False

        if not errors:
            return True

        # There are moves but an error occurs midway: work out where the error appears (the move
        # after the last successfully parsed one)
        for mv in moves:
            board.push(mv)
        moveNo = board.fullmove_number
        side   = "White" if board.turn == chess.WHITE else "Black"
        raw    = str(errors[0]).splitlines()[0]
        rawTok   = _findRawMoveToken(text, moveNo, board.turn == chess.WHITE)
        sanMatch = re.search(r"san: '([^']+)'", raw)
        badSan   = rawTok or (sanMatch.group(1) if sanMatch else "")
        badMove  = f" '{badSan}'" if badSan else ""
        return alertConfirm(
            self, "Illegal move in PGN",
            f"An illegal or unreadable move{badMove} was found at move {moveNo} ({side}). "
            f"Only the first {len(moves)} half-moves before it could be read. "
            "Analyze just those moves?",
            confirmText="Analyze valid part", cancelText="Cancel",
        )

    def startAnalysis(self):
        text = self.pgnInput.toPlainText().strip()
        if not text:
            alertWarning(self, "Nothing to analyze",
                         "Paste a PGN, FEN, or chess.com game link first.")
            return

        # Same as the Analyze button: if the input box holds a chess.com game link, fetch the PGN in
        # the background first, then replace the input box content with the real PGN and go straight
        # on with the normal analysis flow
        if isChessComGameUrl(text):
            self._startChessComFetch(text)
            return

        # FEN: load it as a "custom start position" and analyze that position (validation and error
        # messages are all inside _loadFen)
        if self._isFen(text):
            self._loadFen(text)
            return

        if not self._validatePgn(text):
            # Invalid PGN: an alert was already shown; do not apply player names and do not start
            # analysis
            return

        self._parsePgnHeader(text)
        # The start position is computed from the same text right at the moment analysis starts and
        # is only applied when the analysis finishes, independent of the input box content at
        # completion (it may have been edited meanwhile, same lesson as _buildBoardStates)
        self._pendingStartBoard = self._startBoardFromPgn(text)

        mode = self._currentMode
        customDepth   = self._settings.get("customDepth")
        customMaxTime = self._settings.get("customMaxTime")
        if mode == "custom" and not (customDepth or customMaxTime):
            if alertAction(self, "Custom mode isn't set up",
                           "Set a Depth or Max Time in Settings, Analysis Modes, then try again.",
                           "Open Settings"):
                QTimer.singleShot(0, self._onOpenSettings)
            return

        self.btnAnalyze.setEnabled(False)
        self.btnModeDropdown.setEnabled(False)
        self.progressBar.setVisible(True)
        self.progressBar.setValue(0)


        self.worker = AnalysisWorker(
            text, mode,
            threads=self._settings.get("threads", 1),
            hashMb=self._settings.get("hash", 128),
            multipv=self._settings.get("multipv", 3),
            customDepth=customDepth, customMaxTime=customMaxTime,
        )
        self.worker.progress.connect(self._onProgress)
        self.worker.finished.connect(self._onAnalysisFinished)
        self.worker.error.connect(self._onAnalysisError)
        self.worker.start()

    def _startChessComFetch(self, url):
        self.btnAnalyze.setEnabled(False)
        self.btnModeDropdown.setEnabled(False)
        self.progressBar.setVisible(True)
        # A fixed range with value=0 shows an "empty" progress bar without a marquee animation; the
        # text of setFormat alone tells the user what is going on
        self.progressBar.setRange(0, 100)
        self.progressBar.setValue(0)
        self.progressBar.setFormat("Fetching game from chess.com…")

        self._chesscomWorker = ChessComFetchWorker(url)
        self._chesscomWorker.finished.connect(self._onChessComFetched)
        self._chesscomWorker.error.connect(self._onChessComFetchError)
        self._chesscomWorker.start()

    def _onChessComFetched(self, pgn):
        self.progressBar.setVisible(False)
        self.btnAnalyze.setEnabled(True)
        self.btnModeDropdown.setEnabled(True)
        self.pgnInput.setPlainText(pgn)
        self.startAnalysis()

    def _onChessComFetchError(self, msg):
        self.progressBar.setVisible(False)
        self.progressBar.setRange(0, 100)
        self.btnAnalyze.setEnabled(True)
        self.btnModeDropdown.setEnabled(True)
        alertError(self, "Couldn't load chess.com game", msg)

    def _isFen(self, text):
        # A single-line PGN can contain "/" (for example the "1/2-1/2" result), so a FEN must have a
        # board layout (at least 3 "/") in its first field; a mistyped FEN still goes through the
        # FEN flow and gets a clear error.
        if "\n" in text or len(text) >= 120:
            return False
        parts = text.split()
        return bool(parts) and parts[0].count("/") >= 3

    ### FEN Start Position ###

    _FEN_STATUS_TEXT = {
        "EMPTY":                 "The board is empty.",
        "NO_WHITE_KING":         "White has no king.",
        "NO_BLACK_KING":         "Black has no king.",
        "TOO_MANY_KINGS":        "There is more than one king for a side.",
        "TOO_MANY_WHITE_PAWNS":  "White has more than 8 pawns.",
        "TOO_MANY_BLACK_PAWNS":  "Black has more than 8 pawns.",
        "PAWNS_ON_BACKRANK":     "There are pawns on the first or eighth rank.",
        "TOO_MANY_WHITE_PIECES": "White has more than 16 pieces.",
        "TOO_MANY_BLACK_PIECES": "Black has more than 16 pieces.",
        "OPPOSITE_CHECK":        "The side that is not to move is in check.",
        "TOO_MANY_CHECKERS":     "The side to move is checked by too many pieces.",
        "IMPOSSIBLE_CHECK":      "The check on the side to move is impossible.",
    }

    @classmethod
    def _parseFenInput(cls, text):
        """Validate and parse a FEN. Return (board, None) or (None, error message).

        Stockfish 19 terminates the engine process when it gets an illegal position, so such
        positions must be blocked before they reach the engine. Flaws in the "castling rights / en
        passant square" are common and harmless, so they are corrected automatically before
        validation; everything else (missing king, pawns on the back rank, the side not to move
        being in check, ...) is rejected with the reason explained.
        """
        text = " ".join(text.split())
        try:
            board = chess.Board(text)
        except ValueError as e:
            return None, f"This FEN could not be read:\n{e}"
        status = board.status()
        if status & chess.Status.INVALID_EP_SQUARE:
            board.ep_square = None
        if status & chess.Status.BAD_CASTLING_RIGHTS:
            board.castling_rights = board.clean_castling_rights()
        status = board.status()
        if status:
            problems = []
            for name, msg in cls._FEN_STATUS_TEXT.items():
                flag = getattr(chess.Status, name, None)
                if flag is not None and (status & flag):
                    problems.append(msg)
            if not problems:
                problems.append("The position is not legal.")
            return None, "This position is not legal:\n- " + "\n- ".join(problems)
        return board, None

    @staticmethod
    def _startBoardFromPgn(text):
        try:
            game = chess.pgn.read_game(io.StringIO(text))
            if game is not None:
                return game.board()
        except Exception:
            pass
        return chess.Board()

    def _hasCustomStart(self):
        return self._fenRootMode or self._startBoard.fen() != chess.Board().fen()

    def _atFenRoot(self):
        """Return whether the app is currently at the FEN root position.

        That means no move made yet, not in a branch, and not in a game.
        """
        return (self._fenRootMode and not self._varMode
                and not self._playMode and self.currentIndex < 0)

    @staticmethod
    def _gameOverText(board):
        if board.is_checkmate():
            loser = "White" if board.turn == chess.WHITE else "Black"
            return f"Checkmate — {loser} has no legal moves."
        if board.is_stalemate():
            return "Stalemate — the side to move has no legal moves."
        if board.is_insufficient_material():
            return "Draw by insufficient material."
        return "The game is already over in this position."

    def _loadFen(self, fenStr):
        board, err = self._parseFenInput(fenStr)
        if err:
            alertError(self, "Invalid FEN", err)
            return
        try:
            self._stopPlayback()
            self._exitVariation()
            self._clearBranches()
            self._rootToken  += 1    # Any FEN root analysis still running becomes stale from now on
            self._startBoard  = board
            self._fenRootMode = True
            self._rootResult  = None
            self._rootStatus  = "none"
            self._rootMessage = ""
            self._rootCoachNode.result     = None
            self._rootCoachNode.coachCache = None

            self.results      = []
            self.boardStates  = []
            self.currentIndex = -1
            self._moveCache     = {}
            self._gameQaHistory = []
            # A FEN has no player info: the name / Elo go back to the defaults instead of keeping
            # the previous game's
            self._playerInfo = {
                "white": {"name": "White", "elo": None},
                "black": {"name": "Black", "elo": None},
            }
            self._updatePlayerWidgets()

            self.moveListWidget.loadResults([])
            self.movePanel.loadResults([])
            self.movePanel.clearCoachReview()
            self.movePanel.setFenRootMode(True)
            # winpData=[0.5]: slot 0 serves as the starting point and is replaced with the real
            # evaluation after the analysis
            self.chartWidget.loadResults([])
            self.chartWidget.setStartMarker(True, "FEN")

            self.boardWidget.setPosition(board.copy(), arrows=[])
            self.boardWidget.setInteractive(True)
            self._updateCaptured(board)
            self._updateCopyPgnEnabled()

            if board.is_game_over():
                self._rootStatus  = "over"
                self._rootMessage = self._gameOverText(board)
            else:
                self._startRootAnalysis()
            self._applyRootDisplay(updateBoard=False)
        except Exception as e:
            alertError(self, "Couldn't set up this position",
                       "Something went wrong while loading the FEN.", detail=str(e))

    def _startRootAnalysis(self):
        """Start the background analysis of the FEN start position.

        It uses the analysis mode currently selected in the main window.
        """
        mode          = self._currentMode
        customDepth   = self._settings.get("customDepth")
        customMaxTime = self._settings.get("customMaxTime")
        if mode == "custom" and not (customDepth or customMaxTime):
            if alertAction(self, "Custom mode isn't set up",
                           "Set a Depth or Max Time in Settings, Analysis Modes, then try again.",
                           "Open Settings"):
                QTimer.singleShot(0, self._onOpenSettings)
            self._rootStatus  = "skipped"
            self._rootMessage = "Position not analyzed (Custom mode isn't configured)."
            return
        worker = PositionAnalysisWorker(
            self._startFen(), self._rootToken,
            threads=self._settings.get("threads", 1),
            hashMb=self._settings.get("hash", 128),
            multipv=self._settings.get("multipv", 3),
            mode=mode, customDepth=customDepth, customMaxTime=customMaxTime,
        )
        self._rootWorkers.append(worker)
        worker.finished.connect(lambda res, w=worker: self._onRootAnalysisFinished(res, w))
        worker.error.connect(lambda msg, w=worker: self._onRootAnalysisError(msg, w))
        self._rootStatus = "loading"
        worker.start()

    def _startFen(self):
        return self._startBoard.fen()

    def _onRootAnalysisFinished(self, result, worker):
        if worker in self._rootWorkers:
            self._rootWorkers.remove(worker)
        if worker.token != self._rootToken or not self._fenRootMode:
            return
        self._rootResult = result
        self._rootStatus = "done"
        self._rootCoachNode.result = result
        self.chartWidget.setRootWinp(result["winpWhite"])
        if self._atFenRoot():
            self._applyRootDisplay(updateBoard=True)

    def _onRootAnalysisError(self, msg, worker):
        if worker in self._rootWorkers:
            self._rootWorkers.remove(worker)
        if worker.token != self._rootToken or not self._fenRootMode:
            return
        self._rootStatus  = "error"
        self._rootMessage = msg
        if self._atFenRoot():
            self._applyRootDisplay(updateBoard=False)

    def _applyRootDisplay(self, updateBoard=True):
        r = self._rootResult
        if r is not None:
            mateIn = r.get("mateIn")
            if mateIn is not None:
                self.evalBar.setMate(mateIn)
            else:
                self.evalBar.setCp(r["cpAfter"])
        else:
            self.evalBar.clear()
        self.movePanel.showRootPosition(
            r, self._startBoard.turn == chess.WHITE,
            self._rootStatus, self._rootMessage, node=self._rootCoachNode,
        )
        if updateBoard:
            self.boardWidget.setPosition(self._startBoard.copy(), arrows=self._buildArrows(-1))

    def _onProgress(self, current, total):
        self.progressBar.setMaximum(total)
        self.progressBar.setValue(current)
        self.progressBar.setFormat(f"Analyzing move {current} / {total}")

    def _onAnalysisError(self, msg):
        self.progressBar.setVisible(False)
        self.btnAnalyze.setEnabled(True)
        self.btnModeDropdown.setEnabled(True)
        alertError(self, "Analysis failed",
                   "Something went wrong during analysis.", detail=msg)


    def _buildBoardStates(self):
        """Rebuild self.boardStates from the fen stored in every result.

        The results carry the position after each move, so they always match results one to one;
        re-parsing pgnInput would not, because the input box can change while the background
        analysis runs.
        """
        self.boardStates = [chess.Board(r["fen"]) for r in self.results]

    def _onAnalysisFinished(self, results):
        self._stopPlayback()
        # Safety net: make sure the game / Play buttons and the chart are in the non-game state when
        # a new result arrives, even if _exitPlayMode() was skipped earlier.
        if self._playMode:
            self._exitPlayMode()
        else:
            self.btnVsComputer.setText("♙ game")
            self._setPlayButtonRole("autoplay")
            self.chartWidget.setPlayHidden(False)
        self._exitVariation()
        self._clearBranches()
        # Leave FEN start mode: the start position becomes this PGN's start (usually the standard
        # opening, or the SetUp/FEN position)
        self._rootToken  += 1
        self._fenRootMode = False
        self._rootResult  = None
        self._rootStatus  = "none"
        self._rootMessage = ""
        self._startBoard  = (self._pendingStartBoard.copy()
                             if self._pendingStartBoard is not None else chess.Board())
        self._pendingStartBoard = None
        self.movePanel.setFenRootMode(False)
        self.results     = results
        self._moveCache  = {}
        self._gameQaHistory = []
        self._buildBoardStates()
        self._updateCopyPgnEnabled()

        self.progressBar.setVisible(False)
        self.btnAnalyze.setEnabled(True)
        self.btnModeDropdown.setEnabled(True)

        self.moveListWidget.loadResults(results)
        self.movePanel.loadResults(results)
        self.chartWidget.loadResults(results)
        # A PGN that starts from a SetUp/FEN also gets its start marked (a line only, no text)
        self.chartWidget.setStartMarker(self._hasCustomStart())

        if results:
            self.inputTabWidget.setCurrentIndex(1)
            self._showInitialBoard()
            # The start position (move 0) does not show Ask Coach, so showAskButton() is not called
            # here
            self._startCoachReview()
            self.boardWidget.setInteractive(True)

    def _showInitialBoard(self, animateBackFrom=None):
        self.currentIndex = -1
        initialBoard = self._startBoard.copy()
        arrows = self._buildArrows(-1)
        if animateBackFrom is not None:
            self.boardWidget.setPosition(
                initialBoard, lastMove=animateBackFrom, arrows=arrows,
                animate=True, reverse=True, finalLastMove=None,
            )
        else:
            self.boardWidget.setPosition(initialBoard, arrows=arrows)
        self._updateCaptured(initialBoard)
        self.moveListWidget.selectMove(-1)
        if self._fenRootMode:
            self._applyRootDisplay(updateBoard=False)
        else:
            self.movePanel.clearDetail()
            self.evalBar.setCp(0)
        self.chartWidget.setCurrentIndex(-1)

    ### Navigation ###
    def _preMoveFen(self, index):
        """Return the FEN of the position before move index.

        Return None if unavailable; the panel then falls back to showing UCI.
        """
        try:
            return self.results[index - 1]["fen"] if index > 0 else self._startBoard.fen()
        except Exception:
            return None

    def _onMoveListSelected(self, index):
        """Handle a click on a row of the Moves list.

        -1 = the fixed Start position row at the top, which returns to the initial start board
        (empty board or FEN position).
        """
        if index < 0:
            self._showInitialBoard()
        else:
            self.jumpToMove(index)

    def jumpToMove(self, index, animate=False, animateBackFrom=None):
        """Jump to a move of the main line.

        animate         : True = play the forward animation "moving to this move".
        animateBackFrom : Given a chess.Move = play the animation of "this move being taken back"
        (the
                          piece slides from the move's destination back to its origin), used when
                          pressing
                          ← on the first move of a branch to return to the main-line fork point.
        """
        if not self.results or index < 0 or index >= len(self.results):
            return
        # Guard: do not just raise an exception when the position table and the results are out of
        # sync
        if index >= len(self.boardStates):
            self._buildBoardStates()
            if index >= len(self.boardStates):
                return

        self.currentIndex = index
        board  = self.boardStates[index]
        result = self.results[index]

        arrows = self._buildArrows(index)

        lastMove = chess.Move.from_uci(result["moveUci"])
        if animateBackFrom is not None:
            # Take-back animation: the piece slides from the destination of the first branch move
            # back to its origin; from the start of the animation the highlight switches to the move
            # at the fork point
            self.boardWidget.setPosition(
                board,
                lastMove=animateBackFrom,
                arrows=arrows,
                classification=result.get("classification"),
                animate=True, reverse=True, finalLastMove=lastMove,
            )
        else:
            self.boardWidget.setPosition(
                board,
                lastMove=lastMove,
                arrows=arrows,
                classification=result.get("classification"),
                animate=animate,
            )
        self._updateCaptured(board)
        self.moveListWidget.selectMove(index)
        cacheEntry = self._moveCache.get(index)
        self.movePanel.loadMove(result, cacheEntry=cacheEntry, preFen=self._preMoveFen(index))
        self.chartWidget.setCurrentIndex(index)

        mateIn = result.get("mateIn")
        if mateIn is not None:
            self.evalBar.setMate(mateIn)
        else:
            self.evalBar.setCp(result["cpAfter"])

    @staticmethod
    def _uciArrow(uci, kind):
        """Convert a UCI string → (fromSq, toSq, kind); return None if it is invalid."""
        if not uci or len(uci) < 4:
            return None
        try:
            return (chess.parse_square(uci[:2]), chess.parse_square(uci[2:4]), kind)
        except ValueError:
            return None

    def _currentArrowKey(self):
        if self._varMode and self._varCurrent is not None:
            return ("var", id(self._varCurrent))
        return ("main", self.currentIndex)

    def _blueArrow(self, result, key, enabled):
        """Build the blue arrow.

        While hovering an engine suggestion row it draws that suggestion (regardless of the setting
        toggle); while hovering the "move actually played" row it only hides the blue arrow (amber
        is unaffected); otherwise it draws "the better move for the mover" according to the
        settings.
        """
        if self._hoverBestUci and self._hoverKey == key and not self._playMode:
            if self._hoverBestUci == ENGINE_HOVER_NONE:
                return None
            return self._uciArrow(self._hoverBestUci, "best")
        return self._betterMoveArrow(result) if enabled else None

    def _onEngineMoveHover(self, uci):
        if self._playMode:
            return
        self._hoverBestUci = uci or None
        self._hoverKey     = self._currentArrowKey() if uci else None
        self._refreshBoardArrows()

    def _onEngineMoveClicked(self, uci):
        """Handle a click on an engine suggestion row.

        The move originally played is replaced with this one, entering a branch exploration from
        "the position before this move".
          Main line: go back to the previous position and play the new move (equivalent to pressing
          ← and
                     then playing a move).
          Branch: if the same parent node already has the same move, just switch to it, otherwise
          add a
                  new branch under the parent node; for the first move of a branch (no parent node),
                  go
                  back to the fork point and add a new branch there (or switch to the saved
                  identical
                  move); the original branch is kept as is and can be entered again through the
                  number
                  badge next to the main-line move.
        """
        if self._playMode or not uci:
            return
        self._hoverBestUci = None
        self._hoverKey     = None
        self._stopPlayback()
        self.boardWidget.finishAnimNow()
        if self._varMode:
            node = self._varCurrent
            if node is None:
                return
            parent = node.parent
            if parent is None:
                self._exitVariation()
            else:
                for i, child in enumerate(parent.children):
                    if child.moveUci == uci:
                        self._onVarBranchSwitch(parent, i)
                        return
                self._setVarCurrent(parent)
                self._refreshVarBoard(animate=False)
        else:
            idx = self.currentIndex
            if idx < 0 or idx >= len(self.results):
                return
            if idx >= 1:
                self.jumpToMove(idx - 1)
            else:
                self._showInitialBoard()
        self._enterVariation(uci, animate=True)

    def _betterMoveArrow(self, result):
        """Build the blue arrow: the better move the mover originally had.

        The move is the engine's first choice in the position before the move.

        Return None (nothing shown) when the move played is the first choice itself.
        """
        bestMoves = result.get("bestMoves") or []
        if not bestMoves or bestMoves[0]["move"] == result.get("moveUci"):
            return None
        return self._uciArrow(bestMoves[0]["move"], "best")

    def _buildVarArrows(self, node):
        """Build the arrows of a branch / game node.

        It uses the first entry of the node's own nextBestMoves as "the opponent's best next move"
        (amber), and optionally adds "the better move for the mover" (blue). nextBestMoves is
        analyzed on the position after the move, so it exists even for branch leaf nodes.
        """
        if node is None or not node.result:
            return []
        nextBest = node.result.get("nextBestMoves") or []
        if self._playMode:
            # A game has its own set of toggles (both off by default; when liveAnalysis is off,
            # node.result is always None, which is already blocked above). When it is Stockfish's
            # turn, the computer's own recommended move must not be leaked, so the amber "opponent's
            # best next move" arrow is only drawn when it is the user's turn. The blue arrow is an
            # after-the-fact suggestion for the move just played, does not involve the computer's
            # next move, and is not subject to this restriction.
            showBest = bool(self._playConfig.get("showBestArrow"))
            showNext = bool(self._playConfig.get("showNextArrow"))
            if chess.Board(node.fen).turn != self._playUserColor:
                showNext = False
        else:
            showBest = bool(self._settings.get("showBestArrow", True))
            showNext = bool(self._settings.get("showArrow", False))
        arrows = [self._blueArrow(node.result, ("var", id(node)), showBest)]
        if showNext and nextBest:
            arrows.append(self._uciArrow(nextBest[0]["move"], "next"))
        return [a for a in arrows if a]

    def _buildArrows(self, index):
        """Return the arrows after main-line move index has been played.

        Blue = the better move for the mover, amber = the opponent's best next move.
        """
        arrows = []
        if 0 <= index < len(self.results):
            arrows.append(self._blueArrow(self.results[index], ("main", index),
                                          bool(self._settings.get("showBestArrow", True))))
        if self._settings.get("showArrow", False):
            if index < 0 and self._fenRootMode:
                # FEN root position: there are no main-line results, so the recommendation arrow
                # comes from the root position's own analysis
                bestMoves = (self._rootResult or {}).get("bestMoves") or []
            else:
                nextIdx = index + 1
                bestMoves = (self.results[nextIdx].get("bestMoves") or []) if 0 <= nextIdx < len(self.results) else []
            if bestMoves:
                arrows.append(self._uciArrow(bestMoves[0]["move"], "next"))
        return [a for a in arrows if a]

    def _refreshBoardArrows(self):
        if getattr(self, "_varMode", False):
            node = getattr(self, "_varCurrent", None)
            if node is None:
                return
            arrows = [] if getattr(self, "_gameAtStart", False) else self._buildVarArrows(node)
        elif getattr(self, "results", None) or getattr(self, "_fenRootMode", False):
            arrows = self._buildArrows(self.currentIndex)
        else:
            return
        self.boardWidget.arrows = arrows
        self.boardWidget.update()

    def prevMove(self):
        if self._varMode:
            self._varNavigate(-1)    # Stay inside the variation, never run out to the main line
            return
        if self.currentIndex > 0:
            self.boardWidget.finishAnimNow()
            curResult     = self.results[self.currentIndex]
            targetIdx     = self.currentIndex - 1
            targetBoard   = self.boardStates[targetIdx]
            lastMove      = chess.Move.from_uci(curResult["moveUci"])
            targetResult  = self.results[targetIdx]
            finalLastMove = chess.Move.from_uci(targetResult["moveUci"])
            arrows        = self._buildArrows(targetIdx)
            self.boardWidget.setPosition(
                targetBoard, lastMove=lastMove, arrows=arrows,
                classification=targetResult.get("classification"),
                animate=True, reverse=True, finalLastMove=finalLastMove,
            )
            self.currentIndex = targetIdx
            self.moveListWidget.selectMove(targetIdx)
            cacheEntry = self._moveCache.get(targetIdx)
            self.movePanel.loadMove(targetResult, cacheEntry=cacheEntry, preFen=self._preMoveFen(targetIdx))
            self.chartWidget.setCurrentIndex(targetIdx)
            mateIn = targetResult.get("mateIn")
            if mateIn is not None:
                self.evalBar.setMate(mateIn)
            else:
                self.evalBar.setCp(targetResult["cpAfter"])
        elif self.currentIndex == 0:
            self.boardWidget.finishAnimNow()
            # Move 1 → move 0: the piece slides back to its origin (consistent with the take-back
            # animation of other moves)
            firstMove = chess.Move.from_uci(self.results[0]["moveUci"])
            self._showInitialBoard(animateBackFrom=firstMove)

    def nextMove(self):
        if self._varMode:
            self._varNavigate(+1)
            return
        maxIndex = min(len(self.results), len(self.boardStates)) - 1
        if self.currentIndex < maxIndex:
            self.boardWidget.finishAnimNow()
            self.jumpToMove(self.currentIndex + 1, animate=True)

    ### Copy PGN / Copy FEN / Play-Pause ###

    def _buildMainLinePgnText(self):
        """Regenerate the main-line PGN text from self.results, without branches.

        It does not hand back the text the user originally pasted as is: headers are reused from the
        originally parsed ones as far as possible (if any), while the moves are always rebuilt from
        the moveUci of self.results, so the exported content matches the actual analysis result (for
        example when loaded through a chess.com link, or edited midway).
        """
        pgnStr      = self.pgnInput.toPlainText().strip()
        headers     = None
        setupBoard  = self._startBoard
        # If this line contains nodes played in a game, use the headers specific to that game (taken
        # from "the nodes on the path", not from any global state, so they stay complete after
        # leaving the game and different games never get mixed up)
        gameHeaders, gameTerminal = self._currentGameHeaders()
        # A game line does not reuse the old PGN headers from the input box (that is another game
        # pasted before the game started; its Event / Date / Elo have nothing to do with this one)
        if pgnStr and not self._isFen(pgnStr) and gameHeaders is None:
            try:
                parsed = parsePgn(pgnStr)
                if parsed is not None:
                    headers = parsed.headers
            except Exception:
                pass

        game = chess.pgn.Game()
        if headers is not None:
            for k, v in headers.items():
                if k in ("SetUp", "FEN"):
                    # These two headers are rewritten by game.setup() below according to the actual
                    # start position
                    continue
                game.headers[k] = v
        if gameHeaders is not None:
            for k, v in gameHeaders.items():
                # Termination / Result are only written when "this line is the final line of that
                # game": for a line that deviated midway through the game, the result is not the
                # result of the original game
                if not gameTerminal and k in ("Termination", "Result"):
                    continue
                game.headers[k] = v
        elif headers is None:
            game.headers["White"] = self._playerInfo["white"]["name"] or "White"
            game.headers["Black"] = self._playerInfo["black"]["name"] or "Black"
        if setupBoard.fen() != chess.Board().fen():
            # Automatically writes [SetUp "1"] and [FEN "..."], and the move numbering after it
            # starts from there as well
            game.setup(setupBoard)

        node = game
        if self._varMode and self._varCurrent is not None:
            # Branch / game mode: export "the main-line prefix before the fork point" + "the full
            # path of the currently selected branch (the game line)", not only the main line, and
            # without mixing in unrelated sibling branches
            for i, r in enumerate(self.results):
                if i > self._varForkIndex:
                    break
                node = node.add_variation(chess.Move.from_uci(r["moveUci"]))
            for varNode in self._collectVarPath():
                node = node.add_variation(chess.Move.from_uci(varNode.moveUci))
        else:
            for r in self.results:
                node = node.add_variation(chess.Move.from_uci(r["moveUci"]))

        if gameTerminal and gameHeaders.get("Result"):
            game.headers["Result"] = gameHeaders["Result"]
        elif self._varMode and self._varCurrent is not None:
            finalBoard = chess.Board(self._varCurrent.fen)
            finalOutcome = finalBoard.outcome(claim_draw=True)
            if finalOutcome is not None:
                game.headers["Result"] = finalOutcome.result()

        return str(game)

    def _playTerminationText(self):
        """Return the sentence used for the PGN Termination, or None if the game has not ended.

        Examples: "Player won by checkmate", "Stockfish-Max won by checkmate", "Draw by stalemate".
        """
        info = self._playResultInfo
        if info is None:
            return None
        outcome, reason = info["outcome"], info["reason"]
        if outcome == "draw":
            return f"Draw by {reason}"
        if outcome == "win":
            return f"Player won by {reason}"
        engKey = "black" if self._playUserColor == chess.WHITE else "white"
        return f"{self._playerInfo[engKey]['name']} won by {reason}"

    def _buildPlayGameHeaders(self):
        """Build the PGN headers specific to this game (Event / Site / Date / Round / both names and Elo).

        One is created when entering the game, and all nodes played afterwards share the same dict;
        Termination / Result are only known at the end of the game and are added to the same dict by
        _finalizePlayGameHeaders().
        """
        userIsWhite = self._playUserColor == chess.WHITE
        # Elo is only meaningful for the computer side: put in the strength configured for this
        # game; the human side (and the Max full-strength mode) get "?"
        sfElo = self._playConfig.get("elo")
        sfElo = str(sfElo) if sfElo else "?"
        return {
            "Event":    "vs Computer",
            "Site":     f"{app_info.APP_NAME} - by {app_info.AUTHOR}",
            "Date":     (self._playStartDate or datetime.date.today()).strftime("%Y.%m.%d"),
            "Round":    "?",
            "White":    self._playerInfo["white"]["name"] or "White",
            "Black":    self._playerInfo["black"]["name"] or "Black",
            "WhiteElo": "?" if userIsWhite else sfElo,
            "BlackElo": sfElo if userIsWhite else "?",
        }

    def _finalizePlayGameHeaders(self):
        if self._playGameHeaders is None or self._playResultInfo is None:
            return
        outcome = self._playResultInfo["outcome"]
        userIsWhite = self._playUserColor == chess.WHITE
        if outcome == "win":
            result = "1-0" if userIsWhite else "0-1"
        elif outcome == "loss":
            result = "0-1" if userIsWhite else "1-0"
        else:
            result = "1/2-1/2"
        self._playGameHeaders["Termination"] = self._playTerminationText()
        self._playGameHeaders["Result"]      = result

    def _currentGameHeaders(self):
        """Return (headers dict or None, whether this line is the final line of that game).

        Branch mode: from the current path, find the first game node from deep to shallow and use
        its headers. Right after a game starts and before any move (no node): use this game's
        headers, so even an empty game can be copied with complete headers.
        """
        if self._varMode and self._varCurrent is not None:
            path  = self._collectVarPath()
            owner = next((n for n in reversed(path) if n.gameHeaders is not None), None)
            if owner is None:
                return None, False
            return owner.gameHeaders, path[-1].gameHeaders is owner.gameHeaders
        if self._playMode and self._playGameHeaders is not None:
            return self._playGameHeaders, False
        return None, False

    def _flashButtonText(self, button, flashText, revertText):
        """Briefly replace a button's text with flashText as copy feedback."""
        button.setText(flashText)
        QTimer.singleShot(900, lambda: button.setText(revertText))

    def _updateCopyPgnEnabled(self):
        """Compute the enabled state of the Copy PGN button in one place.

        It can be copied when there are main-line results, a game is in progress, or branch mode is
        active (a branch can exist without any main-line results).
        """
        self.btnCopyPgn.setEnabled(
            bool(self.results)
            or self._playMode
            or (self._varMode and self._varCurrent is not None)
        )

    def _onCopyPgn(self):
        # A game can start from an empty board with no main-line results, so self.results alone
        # cannot decide whether there is anything to copy. Right after a game starts and before any
        # move, _varMode is still False, but copying must still give an empty-game PGN with complete
        # headers.
        if not self._playMode and not self.results and not (self._varMode and self._varCurrent is not None):
            return
        QApplication.clipboard().setText(self._buildMainLinePgnText())
        self._flashButtonText(self.btnCopyPgn, "Copied!", "⎘ PGN")

    def _onCopyFen(self):
        # Always copy "the position actually shown on the board right now": whether it is the
        # main-line cursor position, a position inside a branch, or just a loaded FEN that has not
        # been analyzed, self.boardWidget.board is the same real source of what is on screen, so
        # there is no need to decide per mode which position to use.
        QApplication.clipboard().setText(self.boardWidget.board.fen())
        self._flashButtonText(self.btnCopyFen, "Copied!", "⎘ FEN")

    def _onTogglePlay(self):
        if self._isPlaying:
            self._stopPlayback()
            return
        if self._varMode:
            canAdvance = self._varCurrent is not None and bool(self._varCurrent.children)
        else:
            maxIndex   = min(len(self.results), len(self.boardStates)) - 1
            canAdvance = self.currentIndex < maxIndex
        if not canAdvance:
            return
        self._isPlaying = True
        self.btnPlayPause.setText("|| Pause")
        self._playTimer.start()

    def _stopPlayback(self):
        if not self._isPlaying:
            return
        self._isPlaying = False
        self._playTimer.stop()
        self.btnPlayPause.setText("▶ Play")

    def _onPlayTick(self):
        if self._varMode:
            beforeNode = self._varCurrent
            self.nextMove()
            reachedEnd = (self._varCurrent is beforeNode)
        else:
            beforeIdx = self.currentIndex
            self.nextMove()
            reachedEnd = (self.currentIndex == beforeIdx)
        if reachedEnd:
            self._stopPlayback()

    ### Game Mode ###

    def _currentLiveBoard(self):
        if self._gameAtStart:
            return self._startBoard.copy()
        if self._varMode and self._varCurrent is not None:
            return chess.Board(self._varCurrent.fen)
        if self.currentIndex >= 0:
            return self.boardStates[self.currentIndex].copy()
        return self._startBoard.copy()

    def _setPlayButtonRole(self, role):
        """Set the role of the Play/Pause button, whose position is reused during a game.

        role is "autoplay" (normal mode) / "resign" (during a game) / "analyze" (after the game
        ended).
        """
        try:
            self.btnPlayPause.clicked.disconnect()
        except TypeError:
            pass
        if role == "resign":
            self.btnPlayPause.setText("Resign")
            self.btnPlayPause.clicked.connect(self._onResignClicked)
        elif role == "analyze":
            self.btnPlayPause.setText("Analyze Game")
            self.btnPlayPause.clicked.connect(self._onGameOverAnalyze)
        else:
            self.btnPlayPause.setText("|| Pause" if self._isPlaying else "▶ Play")
            self.btnPlayPause.clicked.connect(self._onTogglePlay)

    def _updatePlayInteractivity(self):
        userTurn = self.boardWidget.board.turn == self._playUserColor
        self.boardWidget.setInteractive(userTurn and not self._playGameEnded)

    def _onVsComputerClicked(self):
        if self._playMode:
            self._onExitPlayClicked()
        else:
            self._enterPlayMode()

    def _onEscapePressed(self):
        """Handle the ESC key.

        In game mode ESC acts as Exit game (confirming first if the game has not ended); calling
        _exitVariation() directly would clear _varCurrent while the game state stays alive, and the
        next move or engine reply would crash.
        """
        if self._playMode:
            self._onExitPlayClicked()
        else:
            self._exitVariation()

    def _enterPlayMode(self):
        # Block entering a game on a finished position (checkmate, stalemate, draw rules): there is
        # no legal move, so the board would be unresponsive.
        if self._currentLiveBoard().is_game_over(claim_draw=True):
            alertInfo(
                self, "Game already over",
                "This position has no legal moves left (checkmate, stalemate, "
                "or an automatic draw). Go to an earlier move before starting "
                "a game.",
            )
            return

        self._stopPlayback()
        self._playConfig     = resolvePlayConfig(self._settings)
        self._playUserColor  = chess.BLACK if self.boardWidget.flipped else chess.WHITE
        self._playMode        = True
        self.movePanel.moveDetail.setEngineInteractive(False)
        self._playGameEnded   = False
        self._playResultInfo  = None
        self._playStartDate   = datetime.date.today()
        # Hide the "back to main line" breadcrumb during a game, so the Exit game confirmation
        # cannot be bypassed.
        self.moveListWidget.setPlayModeActive(True)
        # For a game started from the start position, the Moves list gets an extra Start position
        # row at the top (not done for games started from a main-line move or from a branch)
        self._gameStartIsRoot = (not self._varMode and self.currentIndex == -1)
        self._gameAtStart     = False
        self.moveListWidget.setVarStartRow(self._gameStartIsRoot)

        # Snapshot of the names before entering the game, restored after Exit game (shared naming
        # function)
        self._playerInfoBeforePlay = {
            "white": dict(self._playerInfo["white"]),
            "black": dict(self._playerInfo["black"]),
        }
        humanKey    = "white" if self._playUserColor == chess.WHITE else "black"
        computerKey = "black" if self._playUserColor == chess.WHITE else "white"
        self._playerInfo[humanKey]    = {"name": "You", "elo": None}
        self._playerInfo[computerKey] = {"name": opponentDisplayName(self._playConfig), "elo": None}
        self._updatePlayerWidgets()
        self._playSessionId  += 1
        self._playGameHeaders = self._buildPlayGameHeaders()

        self.btnVsComputer.setText("↩ exit")
        # Enable Copy PGN: _buildMainLinePgnText() builds the PGN from the variation tree, which is
        # all a game started from an empty board has.
        self.btnCopyPgn.setEnabled(True)
        self.btnFlip.setEnabled(False)
        self._setPlayButtonRole("resign")
        self.movePanel.setAiCoachLocked(True)
        # Lock the main Analyze button / PGN input during a game: starting a new analysis from here
        # would bypass _exitPlayMode() and leave _playMode set.
        self.btnAnalyze.setEnabled(False)
        self.btnModeDropdown.setEnabled(False)
        self.pgnInput.setReadOnly(True)

        if not self._playConfig.get("liveAnalysis", True):
            self.evalBar.clear()
            self.chartWidget.setPlayHidden(True)
            self.movePanel.showPlayHidden("", node=None)

        self._playEngine = LiveGameEngine(self._playConfig)
        self._playEngine.start()

        self._updatePlayInteractivity()
        self._maybeTriggerEngineMove()

    def _onExitPlayClicked(self):
        if not self._playGameEnded:
            if not alertConfirm(
                self, "Exit game?",
                "The game hasn't finished yet. Exit anyway?",
                confirmText="Exit game", cancelText="Keep playing", destructive=True,
            ):
                return
        self._exitPlayMode()

    def _exitPlayMode(self):
        wasAtStart            = self._gameAtStart
        self._gameAtStart     = False
        self._gameStartIsRoot = False
        # The Start position row only exists during a game; ordinary branches do not get one
        self.moveListWidget.setVarStartRow(False)
        self._stopEngineWorker()
        if self._playEngine is not None:
            self._playEngine.stop()
            self._playEngine = None
        self._playMode       = False
        self.movePanel.moveDetail.setEngineInteractive(True)
        self._playGameEnded  = False
        self._playResultInfo = None
        self._playConfig     = None
        # The headers are already attached to the nodes played in this game, so Copy PGN reads them
        # from the nodes after exiting
        self._playGameHeaders = None
        self._gameOverToken  += 1       # Invalidate any game-over panel still waiting to pop up
        # Safety net: even if Exit game is pressed before the game ended (_handlePlayGameOver has
        # not run yet), the breadcrumb must become visible / clickable again when leaving game mode
        self.moveListWidget.setPlayModeActive(False)

        if self._playerInfoBeforePlay is not None:
            self._playerInfo = self._playerInfoBeforePlay
            self._playerInfoBeforePlay = None
            self._updatePlayerWidgets()

        self.btnVsComputer.setText("♙ game")
        self.btnFlip.setEnabled(True)
        self._setPlayButtonRole("autoplay")
        self.movePanel.setAiCoachLocked(False)
        self.chartWidget.setPlayHidden(False)
        self.boardWidget.setInteractive(True)
        self.btnAnalyze.setEnabled(True)
        self.btnModeDropdown.setEnabled(True)
        self.pgnInput.setReadOnly(False)
        self._updateCopyPgnEnabled()
        # Keep the current line and restore the normal board / branch UI without destroying the
        # variation tree (exiting a game ≠ throwing away the game just played)
        if wasAtStart and self._varMode and self._varCurrent is not None:
            # Was viewing the start position when leaving: restore the board to the current position
            # of this line
            self._refreshVarBoard(animate=False)
        self._refreshVarAnalysis()
        if self._varMode and self._varCurrent is not None:
            self.moveListWidget.updateVarNodes(self._collectVarPath())
            self.moveListWidget.selectVarMove(self._varCurrent)
        if self._atFenRoot():
            # Exit before any move was made in a game started from a FEN position: restore the root
            # position panel
            self._applyRootDisplay(updateBoard=False)

    def _onResignClicked(self):
        if not alertConfirm(
            self, "Resign this game?",
            "The game ends and counts as a loss.",
            confirmText="Resign", cancelText="Keep playing", destructive=True,
        ):
            return
        board = self._currentLiveBoard()
        self._handlePlayGameOver(board, resigned=True)

    def _onPlayUserMove(self, uci, animate=True):
        if self.boardWidget.board.turn != self._playUserColor or self._playGameEnded:
            return    # Safety net: no move may be played when it is not the user's turn or the game has ended
        if self._gameAtStart:
            # Playing a different first move at the start position (the user's turn): the whole
            # existing line of this game is discarded and the game restarts with the new move
            self._discardGameLine()
        elif self._varMode and self._varCurrent is not None and self._varCurrent.children:
            # Rule specific to game mode: playing a different move on an earlier user turn discards
            # the existing content of "this game" after that move and continues the game with the
            # new move, without saving it as a branch. Only the nodes played in this game are
            # discarded: other branches already saved under the same node (explored by the user, or
            # from earlier games) are not content of this game and must not be cleared with it.
            cur = self._varCurrent
            cur.children[:] = [c for c in cur.children if c.gameSession != self._playSessionId]
        self._enterVariation(uci, animate=animate)
        self._afterPlayMoveApplied()

    def _discardGameLine(self):
        """Play a different first move at the start position: discard the whole line of this game.

        This extends the rule (playing a different move on an earlier user turn = discard what
        follows): the whole line played in this game is removed from _branchRoots, going back to the
        "no move played yet" state, after which _enterVariation creates a new root node. Other saved
        branches (explored by the user, or from earlier games) are left untouched.
        """
        roots = self._branchRoots.get(-1, [])
        roots[:] = [r for r in roots if r.gameSession != self._playSessionId]
        if not roots:
            self._branchRoots.pop(-1, None)
        # The computer is still computing a reply for the old line: invalidate it, it must not be
        # attached to the new line
        self._stopEngineWorker()
        self._engineThinkingNode = None
        self._gameAtStart  = False
        self._varMode      = False
        self._varCurrent   = None
        self._varForkIndex = -1
        self.currentIndex  = -1

    def _onGameStartClicked(self):
        if not (self._playMode and self._gameStartIsRoot and self._varMode and self._varCurrent is not None):
            return
        self._enterGameStartView()

    def _enterGameStartView(self, animateBackFrom=None):
        """Show the initial start board during a game (empty board or FEN position).

        This is only a view state: the variation tree and _varCurrent are untouched (_varCurrent is
        still the node from before leaving). The → key returns to the first move of this game,
        clicking any move in the list returns to that move, and on the user's turn, playing a move
        here = discard the whole existing line of this game and restart with the new move (see
        _discardGameLine).
        animateBackFrom: a chess.Move of the first move = play the animation of "the first move
        being taken back" (when pressing ← on the first move).
        """
        self.boardWidget.finishAnimNow()
        self._gameAtStart = True
        board = self._startBoard.copy()
        if animateBackFrom is not None:
            self.boardWidget.setPosition(
                board, lastMove=animateBackFrom, arrows=[],
                animate=True, reverse=True, finalLastMove=None,
            )
        else:
            self.boardWidget.setPosition(board, arrows=[])
        self._updateCaptured(board)
        if self._playConfig.get("liveAnalysis", True):
            self.movePanel.clearDetail()
            if self._fenRootMode:
                self.evalBar.clear()
            else:
                self.evalBar.setCp(0)
        else:
            self.evalBar.clear()
            self.movePanel.showPlayHidden("", node=None)
        self._refreshVarChart()
        self.moveListWidget.selectVarStart()
        self._updatePlayInteractivity()
        if self._engineWorker is not None:
            # The computer is still thinking: the start position cannot be changed into another move
            # now
            self.boardWidget.setInteractive(False)

    def _leaveGameStartView(self, node, animate=True):
        self._gameAtStart = False
        self._setVarCurrent(node)
        self._refreshVarBoard(animate=animate)
        self.moveListWidget.selectVarMove(node)
        self._refreshVarAnalysis(updateBoard=False)

    def _maybeTriggerEngineMove(self):
        if not self._playMode or self._playGameEnded:
            return
        if self.boardWidget.board.turn == self._playUserColor:
            self._updatePlayInteractivity()
            return
        self.boardWidget.setInteractive(False)
        board = self._currentLiveBoard()
        self._engineThinkingNode  = self._varCurrent if self._varMode else None
        self._engineThinkingIndex = self.currentIndex if not self._varMode else -1
        self._engineWorker = self._playEngine.requestMove(board)
        self._engineWorker.moveReady.connect(self._onEngineMoveReady)
        self._engineWorker.error.connect(self._onEngineError)
        self._engineWorker.start()

    def _onEngineMoveReady(self, uci):
        self._engineWorker = None
        if not self._playMode or self._playGameEnded:
            return
        # After the computer plays, the board jumps to the latest position and is no longer in the
        # start position view
        self._gameAtStart = False
        # While the computer thinks, the user may browse to another position with the arrow keys.
        # The reply always attaches after "the position at the moment of the request", so the cursor
        # is moved back first before applying it, to avoid attaching it to another node the user is
        # currently browsing.
        if self._varMode and self._engineThinkingNode is not None and self._varCurrent is not self._engineThinkingNode:
            self._setVarCurrent(self._engineThinkingNode)
            self._refreshVarBoard(animate=False)
        elif not self._varMode and self._engineThinkingIndex >= 0 and self.currentIndex != self._engineThinkingIndex:
            self.jumpToMove(self._engineThinkingIndex, animate=False)
        self._enterVariation(uci)
        self._afterPlayMoveApplied()

    def _onEngineError(self, msg):
        self._engineWorker = None
        if not self._playMode:
            return
        alertError(self, "Stockfish didn't respond",
                   "The computer couldn't make its move. Try again or restart the game.",
                   detail=msg)
        self._updatePlayInteractivity()

    def _stopEngineWorker(self):
        if self._engineWorker is not None:
            try:
                self._engineWorker.moveReady.disconnect(self._onEngineMoveReady)
            except TypeError:
                pass
            try:
                self._engineWorker.error.disconnect(self._onEngineError)
            except TypeError:
                pass
            self._engineWorker = None

    def _afterPlayMoveApplied(self):
        if self._varCurrent is None:
            return
        self._updatePlayInteractivity()
        board = chess.Board(self._varCurrent.fen)
        # Check the game end after every move has really been written into the game data structure,
        # so the last move is guaranteed to be in the PGN / branch data before the result is
        # triggered.
        if board.is_game_over(claim_draw=True):
            self._handlePlayGameOver(board)
            return
        self._maybeTriggerEngineMove()

    @staticmethod
    def _terminationReason(termination):
        for attrName, text in (
            ("CHECKMATE",              "checkmate"),
            ("STALEMATE",              "stalemate"),
            ("INSUFFICIENT_MATERIAL",  "insufficient material"),
            ("THREEFOLD_REPETITION",   "threefold repetition"),
            ("FIVEFOLD_REPETITION",    "fivefold repetition"),
            ("FIFTY_MOVES",            "the fifty-move rule"),
            ("SEVENTYFIVE_MOVES",      "the seventy-five-move rule"),
        ):
            t = getattr(chess.Termination, attrName, None)
            if t is not None and termination == t:
                # Lowercase phrase appended after "by " (shared by the game-over screen and the PGN
                # Termination)
                return text
        return "the rules"

    def _handlePlayGameOver(self, board, resigned=False):
        self._playGameEnded = True
        self._gameOverToken += 1
        # The game has ended: even if the user has not pressed Exit game, the "back to main line"
        # breadcrumb should reappear, so the user can go straight back to the main line without
        # pressing Exit game first
        self.moveListWidget.setPlayModeActive(False)
        self._stopEngineWorker()
        if self._playEngine is not None:
            # The game has ended, so the process does not need to be kept; Exit game also closes it
            # once more as a safety net
            self._playEngine.stop()
        self.boardWidget.setInteractive(False)

        if resigned:
            playerOutcome = "loss"
            reason        = "resignation"
        else:
            outcome = board.outcome(claim_draw=True)
            if outcome is None or outcome.winner is None:
                playerOutcome = "draw"
            elif outcome.winner == self._playUserColor:
                playerOutcome = "win"
            else:
                playerOutcome = "loss"
            reason = self._terminationReason(outcome.termination) if outcome is not None else "the rules"

        self._playResultInfo = {"outcome": playerOutcome, "reason": reason}
        self._finalizePlayGameHeaders()
        self._setPlayButtonRole("analyze")
        opponentName = opponentDisplayName(self._playConfig)
        userIsWhite  = self._playUserColor == chess.WHITE
        userName     = self._playerInfo["white" if userIsWhite else "black"]["name"] or "You"
        plies        = len(self._collectVarPath()) if self._varCurrent is not None else 0

        def showModal():
            self._gameOverModal.showResult(
                playerOutcome, opponentName, reason,
                userName=userName, userColor="White" if userIsWhite else "Black",
                moveCount=(plies + 1) // 2,
            )
        self._showGameOverWhenSettled(showModal, wait=not resigned)

    def _showGameOverWhenSettled(self, show, wait=True):
        """Show the game-over panel with a delay, so the panel does not cover the last move.

          · Checkmate (caused by the player or the computer): wait until the king-falling effect
            finishes before popping up;
          · Any other ending caused by the computer's move (draw, etc.): wait until the move
            animation finishes before popping up;
          · The player presses Resign (wait=False): do not wait, pop up directly.
        If no animation is playing (for example the player moved by dragging and it is not
        checkmate), pop up directly without an extra pause. If the game was left while waiting (Exit
        game / Analyze Game) or another game ended, the token becomes invalid and the panel no
        longer pops up.
        """
        if not wait or not self.boardWidget.isAnimating():
            show()
            return
        token  = self._gameOverToken
        waited = [0]

        def stillWanted():
            return token == self._gameOverToken and self._playMode

        def poll():
            if not stillWanted():
                return
            if self.boardWidget.isAnimating() and waited[0] < GAME_OVER_WAIT_CAP_MS:
                waited[0] += 50
                QTimer.singleShot(50, poll)
                return
            QTimer.singleShot(GAME_OVER_SETTLE_MS, lambda: show() if stillWanted() else None)
        poll()

    def _onGameOverAnalyze(self):
        if not self._playMode:
            # Guard: both the game-over modal button and the reused Resign→Analyze Game button are
            # connected to this method; on a double click the second call is no longer in game mode,
            # and without blocking it two AnalysisWorkers would run at the same time
            return
        pgnText = self._buildMainLinePgnText()
        self._gameOverModal.hide()
        self._exitPlayMode()
        self.pgnInput.setPlainText(pgnText)
        # The progress bar is on the PGN/FEN tab; without switching there the user cannot see the
        # analysis progress
        self.inputTabWidget.setCurrentIndex(0)
        self.startAnalysis()

    def _onGameOverCopyPgn(self):
        QApplication.clipboard().setText(self._buildMainLinePgnText())
        self._flashButtonText(self._gameOverModal.btnCopyPgn, "Copied!", "Copy PGN")

    def _onGameOverClose(self):
        # Top-right X: only closes the game-over panel and returns to the game screen; it does not
        # leave game mode (the original Resign position is now Analyze Game, and the Exit button
        # stays unchanged)
        self._gameOverModal.hide()

    def _onGameOverExit(self):
        # Exit game on the game-over screen: close the panel and apply the same exit flow as the ↩
        # exit button (the game has ended, so the "not finished yet" confirmation dialog is not
        # needed)
        if not self._playMode:
            return
        self._gameOverModal.hide()
        self._exitPlayMode()

    ### Variation State Machine ###

    def _onBoardMove(self, uci):
        # The user moved a piece manually by dragging / clicking: per the spec this must stop
        # auto-play
        self._stopPlayback()
        # Drag move: the piece was already placed on the target square by the user's own hand, so
        # the sliding animation is not played again (otherwise it would look like going home and
        # starting again); a move made by clicking the origin and then the destination still keeps
        # the animation
        animate = not self.boardWidget.lastMoveByDrag
        if self._playMode:
            self._onPlayUserMove(uci, animate=animate)
            return
        self._enterVariation(uci, animate=animate)

    def _setVarCurrent(self, node):
        """Set the active VarNode and update the selectedChild pointers of its ancestors.

        Forward navigation (_varNavigate(+1)) and the MoveList (_collectVarPath) follow
        selectedChild, so they follow the line currently being played instead of always taking
        children[0].
        """
        self._varCurrent = node
        child  = node
        parent = node.parent
        while parent is not None:
            try:
                parent.selectedChild = parent.children.index(child)
            except ValueError:
                break
            child  = parent
            parent = parent.parent

    def _resolveVarOpening(self, fen, parentNode):
        """Determine live which opening a variation move belongs to.

        It uses the same ECO lookup logic as the main-line analyzeGame: update the name when found,
        otherwise keep the opening name of the previous move / the fork point.
        """
        matched = loadEcoTable().get(_fenKey(fen))
        if matched:
            return matched
        if parentNode is not None:
            return parentNode.opening
        if self.currentIndex >= 0 and self.currentIndex < len(self.results):
            return self.results[self.currentIndex].get("opening")
        return None

    def _enterVariation(self, uci, animate=True):
        """Play a move from the current position, entering or extending a variation.

        animate=False: jump straight to the final state without the move animation.

        The resulting branch is kept (the root node in self._branchRoots, the others in the parent
        node's children) and remains after leaving the branch. Outside a game, if the same position
        already has the same move, just switch to it instead of adding a duplicate; a game always
        adds new nodes (each game is independent).
        """
        playHidden = self._playMode and not self._playConfig.get("liveAnalysis", True)
        if self._varMode:
            fromBoard  = chess.Board(self._varCurrent.fen)
            prevFen    = self._varCurrent.fen
            parentNode = self._varCurrent
            siblings   = self._varCurrent.children
        else:
            if self.currentIndex >= 0:
                fromBoard = self.boardStates[self.currentIndex].copy()
            else:
                fromBoard = self._startBoard.copy()
            prevFen    = fromBoard.fen()
            parentNode = None
            siblings   = self._branchRoots.get(self.currentIndex, [])

        try:
            move = chess.Move.from_uci(uci)
        except Exception:
            return
        if move not in fromBoard.legal_moves:
            return

        existing = None
        if not self._playMode:
            existing = next((c for c in siblings if c.moveUci == uci), None)
        # An existing node that has already been analyzed needs no new analysis; only new nodes, or
        # nodes whose analysis result has not come back yet, do
        needAnalysis = existing is None or existing.result is None

        if not playHidden and needAnalysis:
            varMode = self._settings.get("varAnalysisMode", "fast")
            if varMode == "custom" and not (self._settings.get("customDepth") or self._settings.get("customMaxTime")):
                if alertAction(self, "Custom mode isn't set up",
                               "Branch analysis is set to Custom mode, but Depth and Max Time "
                               "haven't been set in Settings, Analysis Modes yet.",
                               "Open Settings"):
                    QTimer.singleShot(0, self._onOpenSettings)
                return

        if existing is not None:
            newNode = existing
            moveSan = existing.moveSan
            newFen  = existing.fen
            opening = existing.opening
        else:
            moveSan = fromBoard.san(move)
            fromBoard.push(move)
            newFen  = fromBoard.fen()
            opening = self._resolveVarOpening(newFen, parentNode)
            newNode = VarNode(
                fen     = newFen,
                moveUci = uci,
                moveSan = moveSan,
                result  = None,
                parent  = parentNode,
                opening = opening,
            )
            if self._playMode:
                newNode.gameSession = self._playSessionId
                newNode.gameHeaders = self._playGameHeaders

        if self._varMode:
            if existing is None:
                self._varCurrent.children.append(newNode)
        else:
            self._varMode      = True
            self._varForkIndex = self.currentIndex
            if existing is None:
                self._branchRoots.setdefault(self._varForkIndex, []).append(newNode)

        self._setVarCurrent(newNode)
        # The branch can be copied as soon as it is created (even without main-line results)
        self._updateCopyPgnEnabled()
        varPath = self._collectVarPath()

        if len(varPath) == 1:
            forkSan = self.results[self._varForkIndex]["moveSan"] if self._varForkIndex >= 0 else ""
            self.moveListWidget.showVariation(varPath, forkSan, fenRoot=self._fenRootMode)
            self.inputTabWidget.setCurrentIndex(1)
        else:
            self.moveListWidget.updateVarNodes(varPath)

        self._refreshVarBoard(animate=animate)
        self.moveListWidget.selectVarMove(newNode)
        if playHidden:
            self.movePanel.showPlayHidden(moveSan, node=newNode)
        elif needAnalysis:
            self.movePanel.showVarLoading(moveSan, opening=opening, node=newNode)
        self._refreshVarChart()
        if not playHidden:
            if needAnalysis:
                self._startVarAnalysis(newFen, prevFen, newNode)
            else:
                # The board arrows were already supplied by _refreshVarBoard
                self._refreshVarAnalysis(updateBoard=False)

    def _startVarAnalysis(self, posFen, prevFen, targetNode):
        """Start the background analysis for targetNode.

        Every request carries its own targetNode, and the result is always written to that node
        first, wherever the cursor is by then; the UI is refreshed only if it is the node currently
        shown.
        Workers do not wait for each other and run in parallel (each starts its own Stockfish
        process, and fast mode only takes 0.2 seconds). Do not serialize with quit()+wait(): run()
        is overridden, so quit() has no effect and wait() would just block the GUI thread.
        """
        worker = VarAnalysisWorker(
            posFen   = posFen,
            prevFen  = prevFen,
            threads  = self._settings.get("threads", 1),
            hashMb   = self._settings.get("hash", 128),
            multipv  = self._settings.get("multipv", 3),
            mode          = self._settings.get("varAnalysisMode", "fast"),
            customDepth   = self._settings.get("customDepth"),
            customMaxTime = self._settings.get("customMaxTime"),
        )
        # Keep a Python reference so the worker is not garbage-collected halfway through
        self._varWorkers.append(worker)
        worker.finished.connect(lambda result, n=targetNode, w=worker: self._onVarAnalysisFinished(result, n, w))
        worker.error.connect(lambda msg, n=targetNode, w=worker: self._onVarAnalysisError(msg, n, w))
        worker.start()

    def _onVarAnalysisFinished(self, result, node, worker):
        if worker in self._varWorkers:
            self._varWorkers.remove(worker)
        node.result = result

        if not self._varMode:
            return
        if node is self._varCurrent:
            varPath = self._collectVarPath()
            self.moveListWidget.updateVarNodes(varPath)
            if self._gameAtStart:
                self.moveListWidget.selectVarStart()
                return
            self.moveListWidget.selectVarMove(self._varCurrent)
            self._refreshVarAnalysis()
        elif node in self._collectVarPath():
            # Not the current node but still on the currently shown path (for example the background
            # analysis was for the move that was just switched away from): redraw the list so the
            # classification icon updates from the "analyzing" default to the correct result
            self.moveListWidget.updateVarNodes(self._collectVarPath())
            self._refreshVarChart()

    def _onVarAnalysisError(self, msg, node, worker):
        if worker in self._varWorkers:
            self._varWorkers.remove(worker)
        if self._varMode and node is self._varCurrent:
            self.movePanel.showVarError(msg)

    def _collectVarPath(self):
        """Collect the linear path of the variation (root → the deepest currently active branch).

        It follows the selectedChild of every node (kept up to date by _setVarCurrent()), so the
        list shows the whole line being played, and clicking any index locates correctly.
        """
        root = self._varCurrent
        while root.parent is not None:
            root = root.parent
        path = []
        node = root
        while node is not None:
            path.append(node)
            if not node.children:
                break
            idx  = node.selectedChild if 0 <= node.selectedChild < len(node.children) else 0
            node = node.children[idx]
        return path

    def _refreshVarChart(self):
        if not self._varMode or self._varCurrent is None:
            self.chartWidget.clearVariation()
            return
        if self._playMode and not self._playConfig.get("liveAnalysis", True):
            self.chartWidget.setPlayHidden(True)
            return
        self.chartWidget.setPlayHidden(False)
        varPath = self._collectVarPath()
        try:
            currentVarIndex = varPath.index(self._varCurrent)
        except ValueError:
            currentVarIndex = -1
        if self._gameAtStart:
            currentVarIndex = -1    # Stopped at the start position: there is no current point on the chart
        self.chartWidget.setVariation(self._varForkIndex, varPath, currentVarIndex)

    def _refreshVarBoard(self, animate=False):
        if not self._varMode or self._varCurrent is None:
            return
        node     = self._varCurrent
        board    = chess.Board(node.fen)
        lastMove = chess.Move.from_uci(node.moveUci)
        self.boardWidget.setPosition(
            board, lastMove=lastMove,
            arrows=self._buildVarArrows(node) if node.result else [],
            classification=node.result.get("classification") if node.result else None,
            animate=animate,
        )
        self._updateCaptured(board)

    def _refreshVarAnalysis(self, updateBoard=True):
        """Refresh the EvalBar and the Analysis tab after the engine result comes back.

        updateBoard=True also calls boardWidget.setPosition() again (no animation, final state).
        _varNavigate passes updateBoard=False, because its own animated setPosition() would be ended
        immediately by the second call (setPosition finishes a running animation).
        """
        if not self._varMode or self._varCurrent is None:
            return
        if self._gameAtStart:
            # Viewing the start position: the board / eval bar / panel all keep the start position
            # look and are not overwritten by the result of the line's current node
            return
        if self._playMode:
            # Whenever any position is browsed, re-decide whether the board can be interacted with:
            # pieces can only be dragged when "the position currently shown" is the user's turn,
            # regardless of whether it is the end of the game (browsing to a position where it is
            # the user's turn lets the user change the move directly)
            self._updatePlayInteractivity()
        if self._playMode and not self._playConfig.get("liveAnalysis", True):
            self.evalBar.clear()
            if updateBoard:
                board    = chess.Board(self._varCurrent.fen)
                lastMove = chess.Move.from_uci(self._varCurrent.moveUci)
                self.boardWidget.setPosition(
                    board, lastMove=lastMove, arrows=[], classification=None,
                )
            self.movePanel.showPlayHidden(self._varCurrent.moveSan, node=self._varCurrent)
            self._refreshVarChart()
            return
        result = self._varCurrent.result
        if result is None:
            return
        mateIn = result.get("mateIn")
        if mateIn is not None:
            self.evalBar.setMate(mateIn)
        else:
            self.evalBar.setCp(result["cpAfter"])
        if updateBoard:
            arrows = self._buildVarArrows(self._varCurrent)
            board    = chess.Board(self._varCurrent.fen)
            lastMove = chess.Move.from_uci(self._varCurrent.moveUci)
            self.boardWidget.setPosition(
                board, lastMove=lastMove, arrows=arrows,
                classification=result.get("classification"),
            )
        self.movePanel.showVarMove(
            result, self._varCurrent.moveSan,
            opening=self._varCurrent.opening, node=self._varCurrent,
        )
        self._refreshVarChart()

    def _varNavigate(self, direction):
        """Navigate inside the variation tree.

        Pressing ← on the first move of a branch leaves the branch and returns to the main-line fork
        point (with a take-back animation).
        """
        if not self._varMode or self._varCurrent is None:
            return
        if self._gameAtStart:
            if direction > 0:
                self._leaveGameStartView(self._collectVarPath()[0])
            return
        if direction < 0:
            parent = self._varCurrent.parent
            if parent is None:
                if self._playMode:
                    # During a game the arrow keys must not leave the game line (leaving goes
                    # through the Exit game confirmation flow, see _onEscapePressed /
                    # _onBackToMainLineClicked). For a game started from the start position,
                    # pressing ← on the first move steps back to "the start position" (the Start
                    # position row of the Moves list)
                    if self._gameStartIsRoot:
                        self._enterGameStartView(animateBackFrom=chess.Move.from_uci(self._varCurrent.moveUci))
                    return
                firstMove = chess.Move.from_uci(self._varCurrent.moveUci)
                self._exitVariation(animateBackFrom=firstMove)
                return
            prevNode = self._varCurrent
            self._setVarCurrent(parent)
            board         = chess.Board(parent.fen)
            lastMove      = chess.Move.from_uci(prevNode.moveUci)
            finalLastMove = chess.Move.from_uci(parent.moveUci) if parent.parent else None
            self.boardWidget.setPosition(
                board, lastMove=lastMove,
                arrows=self._buildVarArrows(parent),
                classification=parent.result.get("classification") if parent.result else None,
                animate=True, reverse=True, finalLastMove=finalLastMove,
            )
            self._updateCaptured(board)
        else:
            if not self._varCurrent.children:
                return
            node = self._varCurrent
            idx  = node.selectedChild if 0 <= node.selectedChild < len(node.children) else 0
            self._setVarCurrent(node.children[idx])
            board    = chess.Board(self._varCurrent.fen)
            lastMove = chess.Move.from_uci(self._varCurrent.moveUci)
            self.boardWidget.setPosition(
                board, lastMove=lastMove,
                arrows=self._buildVarArrows(self._varCurrent),
                classification=self._varCurrent.result.get("classification") if self._varCurrent.result else None,
                animate=True,
            )
            self._updateCaptured(board)

        self.moveListWidget.selectVarMove(self._varCurrent)
        self._refreshVarAnalysis(updateBoard=False)

    def _onVarMoveJump(self, index):
        if not self._varMode:
            return
        varPath = self._collectVarPath()
        if index < 0 or index >= len(varPath):
            return
        self._gameAtStart = False
        self._setVarCurrent(varPath[index])
        self._refreshVarBoard(animate=False)
        self.moveListWidget.selectVarMove(self._varCurrent)
        self._refreshVarAnalysis()

    def _onVarBranchSwitch(self, node, childIndex):
        """Handle a different continuation chosen in the branch badge popover.

        Switch the selectedChild of that node, jump to the new branch, and redraw the whole MoveList
        (once selectedChild changes, the whole expanded path content changes as well).
        """
        if not self._varMode or node is None:
            return
        if childIndex < 0 or childIndex >= len(node.children):
            return
        self._setVarCurrent(node.children[childIndex])
        varPath = self._collectVarPath()
        self.moveListWidget.updateVarNodes(varPath)
        self.moveListWidget.selectVarMove(self._varCurrent)
        # Like the MoveList click jump (_onVarMoveJump), play no animation here: the switched node
        # is not necessarily "one step forward from where we stand now"; it may be an earlier node
        # on the path, possibly several steps away from the current position, and a single-step
        # slide animation would be misleading
        self._refreshVarBoard(animate=False)
        self._refreshVarAnalysis()

    def _onMainBranchSelected(self, forkIndex, rootIndex):
        """Handle a saved branch chosen in the badge popover next to a main-line move.

        Return to that fork point and enter the branch.

        forkIndex = -1 stands for the start position (the Start position row at the top of the
        MoveList).
        """
        if self._varMode or self._playMode:
            return
        roots = self._branchRoots.get(forkIndex, [])
        if not 0 <= rootIndex < len(roots):
            return
        self._stopPlayback()
        self.boardWidget.finishAnimNow()
        if forkIndex >= 0:
            self.jumpToMove(forkIndex)
        else:
            self._showInitialBoard()
        self._enterSavedBranch(roots[rootIndex], forkIndex)

    def _enterSavedBranch(self, root, forkIndex):
        """Enter an existing branch from its fork point (root = the first move of the branch).

        Stay on the first move, then follow selectedChild downward.
        """
        if forkIndex >= 0:
            prevFen = self.boardStates[forkIndex].fen()
            forkSan = self.results[forkIndex]["moveSan"]
        else:
            prevFen = self._startBoard.fen()
            forkSan = ""
        self._varMode      = True
        self._varForkIndex = forkIndex
        self._setVarCurrent(root)
        self._updateCopyPgnEnabled()
        varPath = self._collectVarPath()
        self.moveListWidget.showVariation(varPath, forkSan, fenRoot=self._fenRootMode)
        self.inputTabWidget.setCurrentIndex(1)
        self._refreshVarBoard(animate=True)
        self.moveListWidget.selectVarMove(root)
        if root.result is None:    # The analysis from back then has not come back (or failed): run it again
            self.movePanel.showVarLoading(root.moveSan, opening=root.opening, node=root)
            self._refreshVarChart()
            self._startVarAnalysis(root.fen, prevFen, root)
        else:
            self._refreshVarAnalysis(updateBoard=False)

    def _clearBranches(self):
        """Clear all saved branches (including games) when a different game (another PGN / FEN) is loaded.

        Use clear() instead of reassigning: MoveListWidget holds a reference to the same dict.
        """
        self._branchRoots.clear()

    def _onBackToMainLineClicked(self):
        """Handle clicks on the breadcrumb row.

        During a game that has not ended the click is ignored (the UI already hides / locks the
        breadcrumb): going straight back to the main line would bypass the Exit game confirmation.
        After a game ended without Exit game, _exitPlayMode() runs first to restore the locked
        buttons, board interactivity and player info; then _exitVariation() returns to the main
        line. Outside game mode it is just _exitVariation().
        """
        if self._playMode and not self._playGameEnded:
            return
        if self._playMode:
            self._exitPlayMode()
        self._exitVariation()

    def _exitVariation(self, animateBackFrom=None):
        """Leave the variation and return to the main-line fork point.

        The branch itself is kept in self._branchRoots (not cleared), and a number badge is shown
        next to the main-line move so it can be entered again.
        animateBackFrom: a chess.Move = the board plays the animation of "this move being taken
        back"
                         (used when leaving the branch with the arrow key); None = jump directly
                         (ESC,
                         breadcrumb, new analysis finished, etc.).
        """
        if not self._varMode:
            return
        # When returning to the main line from the breadcrumb after a game ended, also reset the
        # start position view flag
        self._gameAtStart = False
        self._varMode    = False
        self._varCurrent = None
        forkIdx          = self._varForkIndex
        self._varForkIndex = -1

        # Background analyses still running do not need to be interrupted forcibly (quit() has no
        # effect on a QThread whose run() was overridden anyway): just let them finish by
        # themselves. When they finish, _onVarAnalysisFinished sees that self._varMode is already
        # False and does not touch any UI, and what is written back is only an old node nobody
        # references any more, which is harmless.

        self.movePanel.exitVarMode()
        self.moveListWidget.showMainLine(self.results)
        self.chartWidget.clearVariation()

        if forkIdx >= 0:
            self.jumpToMove(forkIdx, animateBackFrom=animateBackFrom)
        else:
            self._showInitialBoard(animateBackFrom=animateBackFrom)
        self.boardWidget.setInteractive(True)
        self._updateCopyPgnEnabled()

    ### Qt Event Overrides ###

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._gameOverModal.isVisible():
            self._gameOverModal.setGeometry(self.centralWidget().rect())

    def closeEvent(self, event):
        # Stop the game engine process safely when the application closes, to avoid orphaned
        # processes
        self._stopEngineWorker()
        if self._playEngine is not None:
            self._playEngine.stop()
            self._playEngine = None
        # Let background threads still running finish within a time limit, to avoid "QThread:
        # Destroyed while thread is still running" at shutdown
        waitAll(1500)
        super().closeEvent(event)


### Entry Point ###
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(app_info.APP_ICON))

    # Set a dark QPalette before any window is shown: the native window is created with Qt's default
    # light palette and only gets the dark stylesheet after the event loop starts, which shows as a
    # white flash at startup.
    from PyQt5.QtGui import QPalette, QColor
    darkPalette = QPalette()
    darkPalette.setColor(QPalette.Window,          QColor("#2b2b2b"))
    darkPalette.setColor(QPalette.WindowText,      QColor("#dddddd"))
    darkPalette.setColor(QPalette.Base,             QColor("#1e1e1e"))
    darkPalette.setColor(QPalette.AlternateBase,    QColor("#2b2b2b"))
    darkPalette.setColor(QPalette.Text,             QColor("#dddddd"))
    darkPalette.setColor(QPalette.Button,           QColor("#3a3a3a"))
    darkPalette.setColor(QPalette.ButtonText,       QColor("#dddddd"))
    darkPalette.setColor(QPalette.ToolTipBase,      QColor("#1e1e1e"))
    darkPalette.setColor(QPalette.ToolTipText,      QColor("#dddddd"))
    app.setPalette(darkPalette)
    # Global tooltip style (the settings window and the main window stay consistent)
    app.setStyleSheet(TOOLTIP_QSS)

    from PyQt5.QtGui import QFontDatabase, QFont
    fontPath = resourcePath("assets", "fonts", "UbuntuMono-Regular.ttf")
    fontId   = QFontDatabase.addApplicationFont(fontPath)
    if fontId != -1:
        fontFamily = QFontDatabase.applicationFontFamilies(fontId)[0]
        app.setFont(QFont(fontFamily, 10))
        ### Font Fallback for Missing Glyphs (Known Limitation) ###
        # Ubuntu Mono lacks ♙ ↩ ⎘ ▶ ♛ and similar symbols, so Qt picks whichever system font happens
        # to have them, which can look out of tune. insertSubstitution() prefers Segoe UI Symbol
        # (built into Windows) as a stopgap. Possible improvements: bundle a symbol font (for
        # example Noto Sans Symbols 2, OFL) and load it with addApplicationFont(), or use QIcon on
        # the buttons.
        # The stylesheet must not set font-family (including monospace): it overrides app.setFont()
        # and cascades into the Settings dialog, which once stopped the PGN/FEN box and the Settings
        # tab names from using the bundled font.
        QFont.insertSubstitution(fontFamily, "Segoe UI Symbol")
    
    import os
    if not os.path.exists(STOCKFISH_PATH):
        alertWarning(
            None, "Stockfish not found",
            "Stockfish wasn't found at the path below. Download it from "
            "https://stockfishchess.org/download/ and place it in the engines "
            "folder (see engines/README.md).",
            detail=STOCKFISH_PATH,
        )
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())