import math
import os
import subprocess
import threading
import chess
import chess.pgn
import chess.engine
import chess.polyglot
import io

from paths import resourcePath


### Constants ###
STOCKFISH_PATH = resourcePath("engines", "stockfish-windows-x86-64-universal.exe")
BOOK_PATH      = resourcePath("engines", "Perfect2023.bin")
ECO_TSV_DIR    = resourcePath("assets", "eco")

# Without this flag Windows opens a flickering console window for every Stockfish child process when
# the app is packaged with console=False. The constant only exists on Windows (the only supported
# platform); getattr keeps other platforms from raising. Pass these kwargs to every popen_uci()
# call.
POPEN_KWARGS = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
MULTIPV        = 3
CP_GRADIENT    = 0.00368    # Constant of the sigmoid formula, the value commonly used by the community

### Analysis Modes ###
ANALYSIS_MODES = {
    "fast":     {"time": 0.2,  "depth": None},
    "standard": {"time": 0.5,  "depth": None},
    "deep":     {"time": 1.0,  "depth": None},
    # The real parameters come from Settings and are supplied dynamically at run time
    "custom":   {"time": None, "depth": None},
}
DEFAULT_MODE = "standard"

### WinP Thresholds (Chess.com Classification V2) ###
THRESHOLDS = {
    "best":       0.00,
    "excellent":  0.02,
    "good":       0.05,
    "inaccuracy": 0.10,
    "mistake":    0.20,
}

### Special Classification Thresholds ###
GREAT_SECOND_GAP  = 0.12    # WinP gap threshold between the second-best move and the best move
BRILLIANT_MIN_POST= 0.45    # Lower bound of the post-move Win% (keeps the position sound after the sacrifice)
# Minimum net sacrificed material (pawn 1, minor piece 3, rook 5, queen 9; 2 = a minor piece for a
# pawn, or an exchange sacrifice (rook for minor piece), and above; simply giving away one pawn does
# not count)
BRILLIANT_MIN_SACRIFICE = 2

### Piece Values (for sacrifice detection) ###
PIECE_VALUES = {
    chess.PAWN:   1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK:   5,
    chess.QUEEN:  9,
    chess.KING:   0,    # The king is not counted in material exchanges
}


def cpToWinP(cp):
    return 1 / (1 + math.exp(-CP_GRADIENT * cp))


def classifyMove(winpLoss):
    if winpLoss <= THRESHOLDS["best"]:
        return "Best"
    elif winpLoss <= THRESHOLDS["excellent"]:
        return "Excellent"
    elif winpLoss <= THRESHOLDS["good"]:
        return "Good"
    elif winpLoss <= THRESHOLDS["inaccuracy"]:
        return "Inaccuracy"
    elif winpLoss <= THRESHOLDS["mistake"]:
        return "Mistake"
    else:
        return "Blunder"


def parsePgn(pgnStr):
    game = chess.pgn.read_game(io.StringIO(pgnStr))
    if game is None:
        raise ValueError("Invalid PGN")
    return game


def parseFen(fenStr):
    return chess.Board(fenStr)


def _makeLimit(mode, customDepth=None, customMaxTime=None):
    """Build a chess.engine.Limit object for the given mode.

    customDepth / customMaxTime are only used when mode == "custom"; both may be given at the same
    time (the engine stops as soon as either condition is reached); customMaxTime is in
    milliseconds.
    """
    if mode == "custom":
        kwargs = {}
        if customDepth:
            kwargs["depth"] = customDepth
        if customMaxTime:
            kwargs["time"] = customMaxTime / 1000.0
        if not kwargs:
            raise ValueError("Custom mode requires depth or max time to be set in Settings")
        return chess.engine.Limit(**kwargs)
    t = ANALYSIS_MODES[mode]["time"]
    d = ANALYSIS_MODES[mode]["depth"]
    if d is not None:
        return chess.engine.Limit(depth=d)
    return chess.engine.Limit(time=t)


def _evalFromInfo(info, turn=chess.WHITE):
    score = info.get("score")
    if score is None:
        return 0, None
    povScore = score.white()
    if povScore.is_mate():
        mate = povScore.mate()
        if mate == 0:
            cp     = -10000 if turn == chess.WHITE else 10000
            mateIn = int(-1 if turn == chess.WHITE else 1)
            return cp, mateIn
        cp = 10000 if mate > 0 else -10000
        return cp, int(mate)
    cp = povScore.score()
    return (cp if cp is not None else 0), None


def _extractBestMoves(infoList, color="white"):
    """Build the bestMoves list from multipv analysis results (winp from the mover's point of view).

    Sorted by winp, highest first. With a time-limited search the MultiPV lines can stop at
    different depths, so the engine's rank does not always match win-rate order. Downstream code
    (suggestion rows, arrows, the Great check, Coach) assumes the first item is the best.
    """
    bestMoves = []
    for info in infoList:
        pv = info.get("pv")
        if not pv:
            continue
        cp, _ = _evalFromInfo(info)
        winp  = cpToWinP(cp)
        if color == "black":
            winp = 1 - winp
        bestMoves.append({
            "move": pv[0].uci(),
            "cp":   cp,
            "winp": round(winp, 4),
        })
    bestMoves.sort(key=lambda m: m["winp"], reverse=True)
    return bestMoves


def _cheapestLegalCapture(board, square):
    """Return the cheapest legal capture on square for the side to move, or None.

    The cheapest capturing piece is chosen, with the king last.

    It looks directly at legal moves, so being in check, pinned pieces, a king that cannot capture a
    protected piece, and similar cases are already handled. En passant captures the adjacent square
    rather than the destination square, so it is skipped.
    """
    best, bestKey = None, None
    for mv in board.legal_moves:
        if mv.to_square != square or not board.is_capture(mv) or board.is_en_passant(mv):
            continue
        # For capturing promotions keep only the queen promotion, to avoid duplicates from the same
        # origin square
        if mv.promotion not in (None, chess.QUEEN):
            continue
        pt  = board.piece_type_at(mv.from_square)
        key = (1 if pt == chess.KING else 0, PIECE_VALUES.get(pt, 0))
        if bestKey is None or key < bestKey:
            best, bestKey = mv, key
    return best


def _swapGain(board, square, pieceOnSquareValue):
    """Return the maximum net gain from the exchange sequence on square (at least 0).

    The side to move may always decline to capture, hence the minimum of 0.

    Both sides always capture with their cheapest legal capturer; pieceOnSquareValue is the value of
    the piece currently standing on that square, which would be captured.
    """
    mv = _cheapestLegalCapture(board, square)
    if mv is None:
        return 0
    capturerValue = PIECE_VALUES.get(board.piece_type_at(mv.from_square), 0)
    board.push(mv)
    try:
        score = pieceOnSquareValue - _swapGain(board, square, capturerValue)
    finally:
        board.pop()
    return max(0, score)


def _bestSwapGain(board):
    """Return the most material the side to move can net by an exchange sequence (SEE).

    The exchange can start on any opponent piece except the king, and the value is at least 0.

    In other words: does the side to move currently have a profitable capture to make?
    """
    best = 0
    for sq, piece in list(board.piece_map().items()):
        if piece.color == board.turn or piece.piece_type == chess.KING:
            continue
        best = max(best, _swapGain(board, sq, PIECE_VALUES.get(piece.piece_type, 0)))
    return best


def winningCaptures(board):
    """Return the legal captures that net material for the side to move after an exchange (SEE).

    Both sides capture with their cheapest pieces.

    The result is [(move, net material gain)] sorted from large to small, used by the AI Coach to
    assemble the "board facts". For capturing promotions only the queen promotion is kept, so the
    same capture does not appear twice.
    """
    result = []
    for mv in list(board.legal_moves):
        if not board.is_capture(mv) or mv.promotion not in (None, chess.QUEEN):
            continue
        if board.is_en_passant(mv):
            captured = PIECE_VALUES[chess.PAWN]
        else:
            victim   = board.piece_at(mv.to_square)
            captured = PIECE_VALUES.get(victim.piece_type, 0) if victim else 0
        board.push(mv)
        try:
            landed      = board.piece_at(mv.to_square)
            landedValue = PIECE_VALUES.get(landed.piece_type, 0) if landed else 0
            net         = captured - _swapGain(board, mv.to_square, landedValue)
        finally:
            board.pop()
        if net > 0:
            result.append((mv, net))
    result.sort(key=lambda it: -it[1])
    return result


def _offeredLoss(board, move):
    """Return the "offered sacrifice" of a move.

    After the move, this is the most material the opponent can net by legally capturing one of our
    pieces through an exchange sequence (SEE) with both sides' cheapest pieces, minus the material
    this move itself captured. It does not matter whether the opponent actually captures: if the
    capture is available and profitable enough, the move amounts to giving material away. It covers
    the piece on the destination square (direct sacrifice) and other hanging pieces of ours
    (poisoned pieces); for a capturing move the gain is deducted first, so an even trade such as
    Bxc6 dxc6 gives
    0. board is the position before the move.
    """
    mover = board.piece_at(move.from_square)
    if mover is None:
        return 0
    if board.is_en_passant(move):
        captured = PIECE_VALUES[chess.PAWN]
    else:
        victim   = board.piece_at(move.to_square)
        captured = PIECE_VALUES.get(victim.piece_type, 0) if victim else 0
    board.push(move)
    try:
        return _bestSwapGain(board) - captured
    finally:
        board.pop()


def _isExcludedFromBrilliant(board, move):
    """Return True if the move is absolutely excluded from Brilliant.

    board is the position before the move.

    Exclusion conditions:
    1. The side to move was in check before the move: the move answers the check (block, capture the
       checking piece, move the king), so it is not a free choice
    2. Only one legal move existed before the move (forced)
    3. The move delivers checkmate
    """
    if board.is_check() or board.legal_moves.count() <= 1:
        return True
    board.push(move)
    try:
        return board.is_checkmate()
    finally:
        board.pop()


def _lostForcedMate(color, mateBefore, mateAfter):
    """Return True if the move threw away a forced mate of the mover.

    The engine saw a forced mate before the move but not after it, so the move is not Brilliant.

    mateBefore / mateAfter are the mateIn values returned by _evalFromInfo (White's point of view:
    positive = White mates, negative = Black mates, None = no forced mate). A forced mate that still
    exists after the move (even if slower) does not count as thrown away.
    """
    sign = 1 if color == chess.WHITE else -1

    def mates(m):
        return m is not None and m * sign > 0

    return mates(mateBefore) and not mates(mateAfter)


def _classifySpecial(board, move, winpAfterFromSide, winpLoss, bestMoves,
                     mateBefore=None, mateAfter=None):
    """Return the special classification (priority: Brilliant > Great), or None.

    board        : Position before the move
    move         : The move actually played
    winpAfterFromSide: Own Win% after the move
    winpLoss     : Win% loss
    bestMoves    : Engine suggestion list before the move (already contains winp)
    mateBefore   : Forced-mate distance evaluated by the engine before the move (White's point of view, None if none)
    mateAfter    : Forced-mate distance evaluated by the engine after the move (White's point of view, None if none)
    """
    if (winpLoss <= THRESHOLDS["excellent"]
            and winpAfterFromSide >= BRILLIANT_MIN_POST
            and not _isExcludedFromBrilliant(board, move)
            and not _lostForcedMate(board.turn, mateBefore, mateAfter)
            and _offeredLoss(board, move) >= BRILLIANT_MIN_SACRIFICE):
        return "Brilliant"

    if (winpLoss <= THRESHOLDS["best"]
            and len(bestMoves) >= 2
            and (bestMoves[0]["winp"] - bestMoves[1]["winp"]) >= GREAT_SECOND_GAP):
        return "Great"

    return None


def _classifyBookMove(bookReader, board, move):
    """Classify the Book status of the move.

    - "Book"               : (current position + move) is in the database
    - "Book (Transposition)": the position after the move has further Book moves
    - None                 : completely out of book
    """
    bookMoves = {e.move for e in bookReader.find_all(board)}
    if move in bookMoves:
        return "Book"

    board.push(move)
    hasContinuation = any(True for _ in bookReader.find_all(board))
    board.pop()

    if hasContinuation:
        return "Book (Transposition)"

    return None


### ECO Opening Database ###
_ecoTable     = None
_ecoTableLock = threading.Lock()
                                     # Guards _ecoTable: the startup warm-up thread and the analysis
                                     # thread can call loadEcoTable() at almost the same time.

def loadEcoTable():
    """Load the ECO opening table (only once).

    Reads a~e.tsv under assets/, rebuilds each position from the pgn, and builds the fenKey → name
    lookup dict.
    """
    global _ecoTable
    if _ecoTable is not None:
        return _ecoTable

    with _ecoTableLock:
        # Check again after acquiring the lock: another thread may have built the table while this
        # one waited.
        if _ecoTable is not None:
            return _ecoTable

        table = {}
        for letter in "abcde":
            path = os.path.join(ECO_TSV_DIR, f"{letter}.tsv")
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8") as f:
                next(f)
                for line in f:
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) < 3:
                        continue
                    name     = parts[1]
                    pgnMoves = parts[2]
                    try:
                        game = chess.pgn.read_game(io.StringIO(pgnMoves))
                        if game is None:
                            continue
                        board = game.board()
                        for move in game.mainline_moves():
                            board.push(move)
                        fenKey = " ".join(board.fen().split()[:2])
                        table[fenKey] = name
                    except Exception:
                        continue

        _ecoTable = table
        return _ecoTable


def _fenKey(fen):
    return " ".join(fen.split()[:2])


def analyzeGame(pgnStr, mode=DEFAULT_MODE, threads=1, hashMb=128, multipv=MULTIPV,
                 onProgress=None, customDepth=None, customMaxTime=None):
    """Analyze a whole game and return a list of per-move analysis results.

    mode: "fast" | "standard" | "deep" | "custom"
    customDepth / customMaxTime: only used when mode == "custom", see _makeLimit
    onProgress(current, total): progress callback (optional)

    Return format:
    [
        {
            "moveNumber":     1,
            "color":          "white" | "black",
            "moveSan":        "e4",
            "moveUci":        "e2e4",
            "cpBefore":       43,
            "cpAfter":        -30,
            "mateIn":         None,
            "winpBefore":     0.516,
            "winpAfter":      0.489,
            "winpLoss":       0.027,
            "classification": "Good",
            "bestMoves":      [{"move": "e2e4", "cp": 45, "winp": 0.517}, ...],
            "opening":        "Sicilian Defense" | None,
            "fen":            "...",
        },
        ...
    ]
    """
    if mode not in ANALYSIS_MODES:
        raise ValueError(f"Invalid mode: {mode}. Choose from {list(ANALYSIS_MODES)}")

    game     = parsePgn(pgnStr)
    board    = game.board()
    moves    = list(game.mainline_moves())
    total    = len(moves)
    limit    = _makeLimit(mode, customDepth, customMaxTime)
    ecoTable = loadEcoTable()

    results      = []
    prevInfoList = None
    lastOpening  = None

    with chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH, **POPEN_KWARGS) as engine, \
         chess.polyglot.open_reader(BOOK_PATH) as bookReader:

        engine.configure({
            "Threads": threads,
            "Hash":    hashMb,
        })

        for i, move in enumerate(moves):
            color      = "white" if board.turn == chess.WHITE else "black"
            moveNumber = board.fullmove_number

            ### Book Detection ###
            bookClass = _classifyBookMove(bookReader, board, move)

            ### Evaluation Before the Move ###
            if prevInfoList is None:
                prevInfoList = engine.analyse(board, limit, multipv=multipv)
            infoListBefore = prevInfoList

            cpBefore, mateBefore = _evalFromInfo(infoListBefore[0])
            winpBefore  = cpToWinP(cpBefore)
            if color == "black":
                winpBefore = 1 - winpBefore

            ### Actual Move ###
            moveSan  = board.san(move)
            moveUci  = move.uci()
            boardSnap = board.copy()
            board.push(move)

            ### Evaluation After the Move ###
            infoListAfter = engine.analyse(board, limit, multipv=multipv)
            prevInfoList  = infoListAfter

            cpAfter, mateIn = _evalFromInfo(infoListAfter[0], board.turn)
            winpAfter       = cpToWinP(cpAfter)
            if color == "white":
                winpAfterFromSide = winpAfter
            else:
                winpAfterFromSide = 1 - winpAfter

            winpLoss  = max(0.0, winpBefore - winpAfterFromSide)
            bestMoves = _extractBestMoves(infoListBefore, color)

            ### Classification Priority: Book > Brilliant > Great > Regular ###
            if bookClass is not None:
                classification = bookClass
            else:
                specialClass = _classifySpecial(
                    boardSnap, move, winpAfterFromSide, winpLoss, bestMoves,
                    mateBefore, mateIn
                )
                if specialClass is not None:
                    classification = specialClass
                else:
                    classification = classifyMove(winpLoss)

            ### ECO Opening Recognition: Update When Found, Keep the Previous Name Otherwise ###
            matched = ecoTable.get(_fenKey(board.fen()))
            if matched:
                lastOpening = matched

            results.append({
                "moveNumber":     moveNumber,
                "color":          color,
                "moveSan":        moveSan,
                "moveUci":        moveUci,
                "cpBefore":       cpBefore,
                "cpAfter":        cpAfter,
                "mateIn":         mateIn,
                "winpBefore":     round(winpBefore, 4),
                "winpAfter":      round(winpAfterFromSide, 4),
                "winpLoss":       round(winpLoss, 4),
                "classification": classification,
                "bestMoves":      bestMoves,
                "opening":        lastOpening,
                "fen":            board.fen(),
            })

            if onProgress:
                onProgress(i + 1, total)

    return results


def summarizeResults(results):
    counts = {
        "Book": 0, "Book (Transposition)": 0,
        "Brilliant": 0, "Great": 0,
        "Best": 0, "Excellent": 0, "Good": 0,
        "Inaccuracy": 0, "Mistake": 0, "Blunder": 0,
    }
    for r in results:
        c = r["classification"]
        if c in counts:
            counts[c] += 1

    keyMoments = sorted(
        [r for r in results if not r["classification"].startswith("Book")],
        key=lambda r: r["winpLoss"],
        reverse=True
    )[:3]

    return {
        "counts":     counts,
        "keyMoments": keyMoments,
    }