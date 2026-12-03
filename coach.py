import json
import re
import chess
import chess.pgn
import io
from PyQt5.QtCore import QThread, pyqtSignal
from safe_thread import SafeThread

from paths import resourcePath
from analyzer import winningCaptures

def _loadPrompt(filename):
    path = resourcePath("assets", "prompts", filename)
    with open(path, encoding="utf-8") as f:
        return f.read()


def _withLanguage(systemPrompt, language):
    if not language or language.strip().lower() == "english":
        return systemPrompt
    return (f"{systemPrompt}\n\nRespond in {language}. "
            f"Keep chess move notation (e.g. Nf3, O-O) and classification names unchanged.")


def _terminationReason(termination):
    """Extract only the reason from a PGN Termination.

    A PGN Termination often carries player names (this app's "Player won by checkmate" and
    "Stockfish-Expert won by resignation", chess.com's "Hikaru won on time" and "Game drawn by
    repetition"). Only the reason ("by checkmate" / "on time") is taken, never the name: who won is
    always decided by Result and expressed by color (White / Black). Unrecognized formats (for
    example lichess's "Normal") are appended as is after "by ".
    """
    t = termination.strip()
    m = re.match(r"^.+?\s+(?:won|wins)\s+(by|on)\s+(.+)$", t, re.I)
    if m is None:
        m = re.match(r"^(?:game\s+)?(?:drawn|draw)\s+(by|on)\s+(.+)$", t, re.I)
    if m is not None:
        return f"{m.group(1).lower()} {m.group(2).strip().lower()}"
    return f"by {t.lower()}"


def _resolveResult(pgnStr, results):
    try:
        game = chess.pgn.read_game(io.StringIO(pgnStr))
        if game:
            termination = game.headers.get("Termination", "")
            result      = game.headers.get("Result", "")
            if termination:
                reason = _terminationReason(termination)
                if result == "1-0":
                    return f"White win {reason}"
                elif result == "0-1":
                    return f"Black win {reason}"
                elif result == "1/2-1/2":
                    return f"Draw {reason}"
    except Exception:
        pass

    if not results:
        return None
    lastResult = results[-1]
    if lastResult.get("mateIn") == 0:
        winner = "White" if lastResult.get("color") == "white" else "Black"
        return f"{winner} win by checkmate"
    return None


def _classLabel(classification):
    """Return the review's classification name (Book (Transposition) counts as Book, none as Good)."""
    c = classification or "Good"
    return "Book" if c.startswith("Book") else c


def _calcAccuracy(subResults):
    import math
    if not subResults:
        return None
    total = sum(
        max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * r["winpLoss"] * 100) - 3.1668))
        for r in subResults
    )
    return round(total / len(subResults), 1)


def _buildReviewPrompt(pgnStr, results):
    try:
        game    = chess.pgn.read_game(io.StringIO(pgnStr))
        headers = game.headers if game else {}
    except Exception:
        headers = {}

    white    = headers.get("White") or "White"
    black    = headers.get("Black") or "Black"
    gameMode = headers.get("TimeControl") or headers.get("GameMode") or None
    opening  = next((r["opening"] for r in reversed(results) if r.get("opening")), None)
    resultStr = _resolveResult(pgnStr, results)

    try:
        game     = chess.pgn.read_game(io.StringIO(pgnStr))
        exporter = chess.pgn.StringExporter(headers=False, variations=False, comments=False)
        purePgn  = game.accept(exporter).strip()
    except Exception:
        purePgn = pgnStr.strip()

    moveLines = []
    i = 0
    while i < len(results):
        w = results[i]
        b = results[i + 1] if i + 1 < len(results) else None
        def cell(r):
            # Same convention as the Δ in single-move comments: a win-rate loss is negative
            sign = "+" if r["winpLoss"] == 0 else "-"
            return f"{_classLabel(r['classification'])} {sign}{r['winpLoss']*100:.1f}%"
        wStr = f"White: {cell(w)}"
        if b:
            moveLines.append(f"{w['moveNumber']}. {wStr} | Black: {cell(b)}")
        else:
            moveLines.append(f"{w['moveNumber']}. {wStr}")
        i += 2

    bookEnd  = next((i for i, r in enumerate(results) if not r["classification"].startswith("Book")), len(results))
    bigCount = lambda r: sum(1 for p in chess.Board(r["fen"]).piece_map().values()
                             if p.piece_type in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT))
    endStart = next((i for i, r in enumerate(results) if bigCount(r) <= 6), len(results))

    openR  = results[bookEnd:min(bookEnd + 6, endStart)]
    midR   = results[max(bookEnd, bookEnd + 6):endStart]
    endR   = results[endStart:]

    def fmtAcc(w, b):
        return f"White {w if w is not None else 'N/A'} | Black {b if b is not None else 'N/A'}"

    lines = [f"[White] {white}", f"[Black] {black}"]
    if resultStr:
        lines.append(f"[Result] {resultStr}")
    if gameMode:
        lines.append(f"[Game Mode] {gameMode}")
    if opening:
        lines.append(f"[Opening] {opening}")
    lines += ["", "[PGN]", purePgn, "",
              "[Analysis]",
              "Format: moveNumber. White: Class winRateChange | Black: Class winRateChange",
              "Win-rate change: percentage-point change in that player's win probability (negative = win rate lost).", ""]
    lines += moveLines
    lines += ["", "[Summary]",
              f"Opening: {fmtAcc(_calcAccuracy([r for r in openR if r['color']=='white']), _calcAccuracy([r for r in openR if r['color']=='black']))}",
              f"Middlegame: {fmtAcc(_calcAccuracy([r for r in midR if r['color']=='white']), _calcAccuracy([r for r in midR if r['color']=='black']))}",
              f"Endgame: {fmtAcc(_calcAccuracy([r for r in endR if r['color']=='white']), _calcAccuracy([r for r in endR if r['color']=='black']))}"]

    return "\n".join(lines)


def _parseReviewJson(raw):
    """Parse the JSON returned by the model, with or without a markdown code fence.

    A parse failure raises JSONDecodeError; the worker's except clause routes it to _formatError.
    """
    text = raw.strip()

    # Strip the markdown code fence (```json ... ``` or ``` ... ```).
    if text.startswith("```"):
        lines = text.splitlines()
        inner = lines[1:-1] if lines[-1].strip() == "```" else lines[1:]
        text  = "\n".join(inner).strip()

    data = json.loads(text)

    _REQUIRED_KEYS = ("overall", "opening", "middlegame", "endgame")
    for key in _REQUIRED_KEYS:
        if key not in data or not isinstance(data[key], str):
            raise json.JSONDecodeError(
                f"Missing or invalid key: {key}", text, 0
            )

    return data


### Move Prompt (Single-Move Comment) ###

### Board Facts (Explain from the Board, Not from Engine Numbers) ###

_PIECE_LETTER = {
    chess.KING: "K", chess.QUEEN: "Q", chess.ROOK: "R",
    chess.BISHOP: "B", chess.KNIGHT: "N", chess.PAWN: "P",
}
_PIECE_NAME   = {
    chess.KING: "king", chess.QUEEN: "queen", chess.ROOK: "rook",
    chess.BISHOP: "bishop", chess.KNIGHT: "knight", chess.PAWN: "pawn",
}
_PIECE_POINTS = {chess.QUEEN: 9, chess.ROOK: 5, chess.BISHOP: 3, chess.KNIGHT: 3, chess.PAWN: 1}


def _pieceList(board, color):
    """Return the list of all pieces of one side, for example: Kg1 Qd1 Ra1 ..."""
    items = sorted(
        ((sq, pc) for sq, pc in board.piece_map().items() if pc.color == color),
        key=lambda it: (-it[1].piece_type, it[0]),
    )
    return " ".join(_PIECE_LETTER[pc.piece_type] + chess.square_name(sq) for sq, pc in items)


def _material(board, color):
    """Return the material points of one side (the king is not counted)."""
    return sum(_PIECE_POINTS.get(pc.piece_type, 0)
               for pc in board.piece_map().values() if pc.color == color)


def _describeMove(board, move):
    """Describe what the move does in one English sentence (board is the position before the move).

    Covers piece, from/to squares, capture, promotion, and check / checkmate. Arrow symbols are
    deliberately avoided, so they cannot be confused with the "→ = win rate before and after"
    notation used in the prompt.
    """
    if board.is_kingside_castling(move):
        text = "castles kingside"
    elif board.is_queenside_castling(move):
        text = "castles queenside"
    else:
        piece = board.piece_at(move.from_square)
        name  = _PIECE_NAME.get(piece.piece_type, "piece") if piece else "piece"
        text  = f"{name} from {chess.square_name(move.from_square)} to {chess.square_name(move.to_square)}"
        if board.is_en_passant(move):
            text += ", captures a pawn en passant"
        elif board.is_capture(move):
            victim = board.piece_at(move.to_square)
            text += f", captures a {_PIECE_NAME.get(victim.piece_type, 'piece')}" if victim else ", captures"
        if move.promotion:
            text += f", promotes to a {_PIECE_NAME.get(move.promotion, 'piece')}"
    san = board.san(move)
    if san.endswith("#"):
        text += ", delivers checkmate"
    elif san.endswith("+"):
        text += ", gives check"
    return text


def _matesInOne(board):
    return [s for s in (board.san(m) for m in list(board.legal_moves)) if s.endswith("#")]


def _boardBeforeMove(results, index, startFen):
    """Reconstruct the position before the move and the move itself.

    The position before the move is the fen of the previous move's result (the starting position for
    the first move); the move is found again among the legal moves by its SAN. If anything fails to
    match, return (None, None), and the caller falls back to the old format without board facts.
    """
    try:
        fen   = results[index - 1]["fen"] if index > 0 else (startFen or chess.STARTING_FEN)
        board = chess.Board(fen)
        san   = results[index]["moveSan"]
        for mv in board.legal_moves:
            if board.san(mv) == san:
                return board, mv
    except Exception:
        pass
    return None, None


def _buildMoveFacts(boardBefore, move):
    """Return the fact lines computed directly from the board (English, each line starting with "- ").

    They cover: what the move does; captures with which the opponent can net material after the move
    (marking whether this move newly created them or they already existed before it); a one-move
    mate for the opponent; and the material and one-move mates the mover could originally have had
    before the move. Everything is a deterministic computation that does not rely on the engine
    evaluation, giving the model a board-based reason it can actually state.
    """
    mover    = boardBefore.turn
    moverTxt = "White" if mover == chess.WHITE else "Black"
    oppTxt   = "Black" if mover == chess.WHITE else "White"

    lines = [f"- Played {boardBefore.san(move)}: {_describeMove(boardBefore, move)}."]
    found = False

    boardAfter = boardBefore.copy()
    boardAfter.push(move)

    after = winningCaptures(boardAfter)[:3]
    if after:
        # Captures that already existed before the move (assuming it is the opponent's turn); when
        # the mover was in check the position cannot be flipped, so nothing is marked
        beforeKeys = None
        if not boardBefore.is_check():
            flipped = boardBefore.copy()
            flipped.push(chess.Move.null())
            beforeKeys = {(m.from_square, m.to_square) for m, _ in winningCaptures(flipped)}
        parts = []
        for m, gain in after:
            tag = ""
            if beforeKeys is not None:
                tag = (" [already possible before the move]"
                       if (m.from_square, m.to_square) in beforeKeys else " [new: created by this move]")
            parts.append(f"{boardAfter.san(m)} (wins {gain} points net){tag}")
        lines.append(f"- After the move, {oppTxt} can win material with: " + "; ".join(parts) + ".")
        found = True

    if not boardAfter.is_game_over():
        mates = _matesInOne(boardAfter)
        if mates:
            lines.append(f"- After the move, {oppTxt} can checkmate in one: {', '.join(mates)}.")
            found = True

    missed = [(m, g) for m, g in winningCaptures(boardBefore) if m != move][:3]
    if missed:
        lines.append(f"- Before the move, {moverTxt} could win material with: "
                     + "; ".join(f"{boardBefore.san(m)} (wins {g} points net)" for m, g in missed) + ".")
        found = True
    if not boardBefore.san(move).endswith("#"):
        myMates = _matesInOne(boardBefore)
        if myMates:
            lines.append(f"- Before the move, {moverTxt} had checkmate in one: {', '.join(myMates)}.")
            found = True

    if not found:
        lines.append("- No capture, undefended piece or mate threat is involved in this move; "
                     "explain it from piece placement, development, the centre, king safety or pawn "
                     "structure, and do not invent a tactic.")
    return lines


def _buildMovePrompt(results, index, white, black, opening, startFen=None):
    """Build the user prompt of the single-move comment.

    The [Recent Moves] / [Moves After] lines list the win rate each move itself lost (Δ, an
    increment), while [Current Move] shows the win-rate state before and after the move (→, absolute
    values). The two metrics look alike, so models used to mix them into one fake win-rate curve and
    hallucinate. The two symbols Δ and →, a [White] / [Black] tag on every line and a one-line
    legend at the top tell them apart without repeating a long explanation in every section. This
    reduces, but cannot fully eliminate, hallucination.
    """
    r     = results[index]
    mover = "White" if r["color"] == "white" else "Black"

    def _fmtContextLine(cr):
        num    = cr["moveNumber"]
        prefix = f"{num}." if cr["color"] == "white" else f"{num}..."
        side   = "White" if cr["color"] == "white" else "Black"
        sign   = "+" if cr["winpLoss"] == 0 else "-"
        return (
            f"{prefix}{cr['moveSan']}  [{side}]  {cr['classification']}  "
            f"Δ{sign}{cr['winpLoss']*100:.1f}%"
        )

    contextBefore = [_fmtContextLine(results[ci]) for ci in range(max(0, index - 2), index)]
    contextAfter  = [_fmtContextLine(results[ci])
                      for ci in range(index + 1, min(len(results), index + 3))]

    ### Current Move ###
    num    = r["moveNumber"]
    prefix = f"{num}." if r["color"] == "white" else f"{num}..."
    winpBefore = round(r["winpBefore"] * 100, 1)
    winpAfter  = round(r["winpAfter"] * 100, 1)
    sign       = "+" if r["winpLoss"] == 0 else "-"

    ### Board Facts and Engine Suggestions (Suggestions Converted from UCI to SAN, with a Move Description) ###
    boardBefore, playedMove = _boardBeforeMove(results, index, startFen)
    positionLines, factLines = [], []
    if boardBefore is not None:
        try:
            sideBefore = "White" if boardBefore.turn == chess.WHITE else "Black"
            positionLines = [
                f"[Position Before The Move] ({sideBefore} to move)",
                f"White: {_pieceList(boardBefore, chess.WHITE)}",
                f"Black: {_pieceList(boardBefore, chess.BLACK)}",
                f"[Material] White {_material(boardBefore, chess.WHITE)} vs Black "
                f"{_material(boardBefore, chess.BLACK)} (pawn=1, minor=3, rook=5, queen=9)",
                "",
            ]
            factLines = ["[Move Facts] (computed from the board by Chessovix)"] \
                        + _buildMoveFacts(boardBefore, playedMove) + [""]
        except Exception:
            # Fall back to the old prompt format if the board facts cannot be computed
            positionLines, factLines = [], []

    suggestions = []
    for i, bm in enumerate(r.get("bestMoves", [])[:3], 1):
        shown, desc = bm["move"], ""
        if boardBefore is not None:
            try:
                mv    = chess.Move.from_uci(bm["move"])
                shown = boardBefore.san(mv)
                desc  = f"  [{_describeMove(boardBefore, mv)}]"
            except Exception:
                pass
        suggestions.append(f"{i}. {shown}  ({round(bm['winp']*100, 1)}%){desc}")

    lines = [
        f"[Game] White: {white} vs Black: {black}",
        "(Δ = that move's own win% change; → = one player's win rate before/after; never mix the two)",
    ]
    if startFen:
        lines.append(f"[Start] Custom start position (FEN): {startFen}")
    if opening:
        lines.append(f"[Opening] {opening}")
    lines.append("")

    if contextBefore:
        lines.append("[Recent Moves]")
        lines += contextBefore
        lines.append("")

    lines += [
        "[Current Move]",
        f"{prefix}{r['moveSan']}  [{mover}]  {r['classification']}  Δ{sign}{r['winpLoss']*100:.1f}%",
        "",
        f"[{mover} Win Rate] {winpBefore}% → {winpAfter}%",
        "",
    ]
    lines += positionLines
    lines += factLines
    lines.append("[Engine Suggestions]")
    lines += suggestions

    if contextAfter:
        lines.append("")
        lines.append("[Moves After]")
        lines += contextAfter

    return "\n".join(lines)


### Position Prompt (FEN Root Position Review: No Move Played Yet) ###


def _buildPositionPrompt(fen, result, white, black):
    """Build the user prompt of the position review (a position without moves).

    The full piece list and material points are included because a model reading only the FEN string
    easily miscounts pieces. Engine suggestions are converted from UCI to SAN.
    """
    board = chess.Board(fen)
    side  = "White" if board.turn == chess.WHITE else "Black"

    w  = result.get("winpWhite", 0.5)
    wp = w if board.turn == chess.WHITE else 1 - w
    mateIn = result.get("mateIn")
    if mateIn is not None:
        who  = "White" if mateIn > 0 else "Black"
        evalLine = f"Forced mate for {who} in {abs(mateIn)}"
    else:
        evalLine = f"{result.get('cpAfter', 0) / 100:+.2f} pawns (White's perspective)"

    suggestions = []
    for i, bm in enumerate(result.get("bestMoves", [])[:3], 1):
        try:
            shown = board.san(chess.Move.from_uci(bm["move"]))
        except Exception:
            shown = bm["move"]
        suggestions.append(f"{i}. {shown}  ({round(bm['winp'] * 100, 1)}%)")

    lines = [
        f"[Game] White: {white} vs Black: {black}",
        f"[Position] Custom position (FEN): {fen}",
        f"[Side To Move] {side}",
    ]
    if board.is_check():
        lines.append(f"[Check] The {side} king is in check")
    lines += [
        "",
        "[Pieces]",
        f"White: {_pieceList(board, chess.WHITE)}",
        f"Black: {_pieceList(board, chess.BLACK)}",
        f"[Material] White {_material(board, chess.WHITE)} vs Black {_material(board, chess.BLACK)} "
        f"(pawn=1, minor=3, rook=5, queen=9)",
        "",
        f"[Evaluation] {evalLine}",
        f"[{side} Win Rate] {round(wp * 100, 1)}%",
        "",
        f"[Engine Suggestions] (for {side}, win rate is {side}'s)",
    ]
    lines += suggestions
    return "\n".join(lines)


class CoachPositionWorker(SafeThread):
    """Background thread for the FEN root position review.

    userMessage None = initial review; with a userMessage = follow-up question (history is the
    earlier conversation, in the same format as single-move follow-ups).
    """
    finished = pyqtSignal(str)
    error    = pyqtSignal(str, bool)    # (errMsg, shouldRemoveModel)

    def __init__(self, fen, result, white, black, apiKey, model, language="English",
                 history=None, userMessage=None):
        super().__init__()
        self.fen         = fen
        self.result      = result
        self.white       = white
        self.black       = black
        self.apiKey      = apiKey
        self.model       = model
        self.language    = language
        self.history     = history or []
        self.userMessage = userMessage

    def run(self):
        try:
            from groq import Groq
            client        = Groq(api_key=self.apiKey)
            systemPrompt  = _withLanguage(_loadPrompt("ai-coach-position-prompt.txt"), self.language)
            contextPrompt = _buildPositionPrompt(self.fen, self.result, self.white, self.black)

            messages = [{"role": "system", "content": systemPrompt}]
            if self.userMessage is None:
                messages.append({"role": "user", "content": contextPrompt})
            else:
                if self.history:
                    firstContent = f"{contextPrompt}\n\n---\n{self.history[0]['content']}"
                    messages.append({"role": "assistant", "content": firstContent})
                    messages += self.history[1:]
                else:
                    messages.append({"role": "user", "content": contextPrompt})
                messages.append({"role": "user", "content": self.userMessage})

            response = client.chat.completions.create(
                model      = self.model,
                max_tokens = 256,
                messages   = messages,
            )
            text = response.choices[0].message.content.strip()
            if not text:    # Empty response (safeguard-type models)
                raise json.JSONDecodeError("Expecting value", "", 0)
            self.finished.emit(text)
        except Exception as e:
            errMsg, shouldRemove = _formatError(e)
            self.error.emit(errMsg, shouldRemove)


def _formatError(e):
    """Convert an exception into a user-friendly message.

    Also returns a (msg, shouldRemoveModel) tuple:
      shouldRemoveModel=True  → the model itself does not support conversation and should be removed
                                from the available list
      shouldRemoveModel=False → a user/environment problem; the model should not be removed
    """
    msg = str(e)

    ### JSON Parse Failure (Checked First) ###
    if isinstance(e, json.JSONDecodeError):
        if "column 1 (char 0)" in msg:
            # Empty string: a safeguard-type model.
            return (
                "This model returned an empty response and cannot be used for coaching.\n"
                "Please select a different model in Settings.",
                True
            )
        return (
            "The AI returned an unexpected format. Please try again.\n"
            "If this keeps happening, try switching to a different model in Settings.",
            False
        )

    ### Token Limit Too Small (Model Context Window Smaller Than the Requested max_tokens) ###
    if "max_tokens" in msg and "context_window" in msg:
        return (
            "This model's token limit is too small for coaching.\n"
            "Please select a different model in Settings.",
            True
        )

    ### Multi-Turn Chat Format Not Supported (Classification Models Such as Prompt Guard) ###
    if "failed to render text output" in msg or "single user message" in msg:
        return (
            "This model does not support chat format and cannot be used for coaching.\n"
            "Please select a different model in Settings.",
            True
        )

    ### Chat Completions Not Supported (Non-LLM Models Such as Whisper) ###
    if "does not support chat completions" in msg:
        return (
            "This model does not support chat completions.\n"
            "Please select a text generation model in Settings.",
            True
        )

    ### Terms Acceptance Required (Orpheus, etc.) ###
    if "model_terms_required" in msg or "requires terms acceptance" in msg:
        url = ""
        m = re.search(r"https://\S+", msg)
        if m:
            url = f"\n{m.group(0)}"
        return (
            f"This model requires terms acceptance on Groq Console.\n"
            f"Please visit the link below to accept, then try again:{url}\n"
            f"Or select a different model in Settings.",
            False    # Usable after accepting the terms, so the model is not removed
        )

    ### Authentication Failure ###
    if "401" in msg or "invalid_api_key" in msg or "AuthenticationError" in msg:
        return (
            "Invalid API Key.\n"
            "Please go to Settings → AI Coach and enter a valid Groq API key.\n"
            "You can get a free key at console.groq.com",
            False
        )

    ### Rate Limit ###
    if "429" in msg or "RateLimitError" in msg:
        retryAfter = None
        try:
            m = re.search(r"retry.after['\"]?\s*[:=]\s*['\"]?(\d+)", msg, re.IGNORECASE)
            if m:
                retryAfter = int(m.group(1))
        except Exception:
            pass
        wait = f"Please wait {retryAfter} seconds before retrying." if retryAfter else "Please wait a moment before retrying."
        return (
            f"Rate limit reached. {wait}\n"
            f"Tip: Groq free tier allows 30 requests per minute.",
            False
        )

    ### Network Error ###
    if "ConnectionError" in msg or "ConnectTimeout" in msg or "Network" in msg:
        return (
            "Network error. Please check your internet connection and try again.",
            False
        )

    ### Other Unknown Errors ###
    return (f"Coach unavailable: {msg[:160]}", False)


### Workers ###

class CoachReviewWorker(SafeThread):
    finished = pyqtSignal(dict)
    error    = pyqtSignal(str, bool)    # (errMsg, shouldRemoveModel)

    def __init__(self, pgnStr, results, apiKey, model, language="English"):
        super().__init__()
        self.pgnStr   = pgnStr
        self.results  = results
        self.apiKey   = apiKey
        self.model    = model
        self.language = language

    def run(self):
        try:
            from groq import Groq
            client       = Groq(api_key=self.apiKey)
            systemPrompt = _withLanguage(_loadPrompt("ai-coach-review-prompt.txt"), self.language)
            userPrompt   = _buildReviewPrompt(self.pgnStr, self.results)

            response = client.chat.completions.create(
                model      = self.model,
                max_tokens = 1024,
                messages   = [
                    {"role": "system", "content": systemPrompt},
                    {"role": "user",   "content": userPrompt},
                ],
            )
            raw = response.choices[0].message.content
            if not raw or not raw.strip():
                raise json.JSONDecodeError("Expecting value", "", 0)
            self.finished.emit(_parseReviewJson(raw))
        except Exception as e:
            errMsg, shouldRemove = _formatError(e)
            self.error.emit(errMsg, shouldRemove)


class CoachMoveWorker(SafeThread):
    finished = pyqtSignal(str)
    error    = pyqtSignal(str, bool)    # (errMsg, shouldRemoveModel)

    def __init__(self, results, index, white, black, opening, apiKey, model, language="English",
                 startFen=None):
        super().__init__()
        self.results  = results
        self.index    = index
        self.white    = white
        self.black    = black
        self.opening  = opening
        self.apiKey   = apiKey
        self.model    = model
        self.language = language
        # Passed in for a custom starting position (FEN start), so the prompt can say this is not a
        # standard opening
        self.startFen = startFen

    def run(self):
        try:
            from groq import Groq
            client       = Groq(api_key=self.apiKey)
            systemPrompt = _withLanguage(_loadPrompt("ai-coach-move-prompt.txt"), self.language)
            userPrompt   = _buildMovePrompt(self.results, self.index,
                                            self.white, self.black, self.opening,
                                            self.startFen)
            response = client.chat.completions.create(
                model      = self.model,
                max_tokens = 256,
                messages   = [
                    {"role": "system", "content": systemPrompt},
                    {"role": "user",   "content": userPrompt},
                ],
            )
            text = response.choices[0].message.content.strip()
            if not text:
                raise json.JSONDecodeError("Expecting value", "", 0)
            self.finished.emit(text)
        except Exception as e:
            errMsg, shouldRemove = _formatError(e)
            self.error.emit(errMsg, shouldRemove)


class CoachFollowUpWorker(SafeThread):
    finished = pyqtSignal(str)
    error    = pyqtSignal(str, bool)    # (errMsg, shouldRemoveModel)

    def __init__(self, results, index, white, black, opening,
                 history, userMessage, apiKey, model, language="English", startFen=None):
        super().__init__()
        self.startFen    = startFen
        self.results     = results
        self.index       = index
        self.white       = white
        self.black       = black
        self.opening     = opening
        self.history     = history        # List of {"role": ..., "content": ...}
        self.userMessage = userMessage
        self.apiKey      = apiKey
        self.model       = model
        self.language    = language

    def run(self):
        try:
            from groq import Groq
            client       = Groq(api_key=self.apiKey)
            systemPrompt = _withLanguage(_loadPrompt("ai-coach-move-prompt.txt"), self.language)
            contextPrompt = _buildMovePrompt(self.results, self.index,
                                             self.white, self.black, self.opening,
                                             self.startFen)

            messages = [{"role": "system", "content": systemPrompt}]

            if self.history:
                # The first message is the initial analysis; inject the context prompt into it.
                firstContent = f"{contextPrompt}\n\n---\n{self.history[0]['content']}"
                messages.append({"role": "assistant", "content": firstContent})
                messages += self.history[1:]
            else:
                messages.append({"role": "user", "content": contextPrompt})

            messages.append({"role": "user", "content": self.userMessage})

            response = client.chat.completions.create(
                model      = self.model,
                max_tokens = 256,
                messages   = messages,
            )
            text = response.choices[0].message.content.strip()
            if not text:
                raise json.JSONDecodeError("Expecting value", "", 0)
            self.finished.emit(text)
        except Exception as e:
            errMsg, shouldRemove = _formatError(e)
            self.error.emit(errMsg, shouldRemove)


class CoachGameQaWorker(SafeThread):
    """Background thread for the full-game Q&A.

    These are the open-ended questions below the Coach tab; the context reuses the Review prompt.
    """
    finished = pyqtSignal(str)
    error    = pyqtSignal(str, bool)    # (errMsg, shouldRemoveModel)

    def __init__(self, pgnStr, results, history, userMessage, apiKey, model, language="English"):
        super().__init__()
        self.pgnStr      = pgnStr
        self.results     = results
        self.history      = history        # List of {"role": ..., "content": ...}
        self.userMessage = userMessage
        self.apiKey      = apiKey
        self.model       = model
        self.language    = language

    def run(self):
        try:
            from groq import Groq
            client        = Groq(api_key=self.apiKey)
            systemPrompt  = _withLanguage(_loadPrompt("ai-coach-game-qa-prompt.txt"), self.language)
            contextPrompt = _buildReviewPrompt(self.pgnStr, self.results)

            messages = [{"role": "system", "content": systemPrompt}]

            if self.history:
                firstContent = f"{contextPrompt}\n\n---\n{self.history[0]['content']}"
                messages.append({"role": "assistant", "content": firstContent})
                messages += self.history[1:]
            else:
                messages.append({"role": "user", "content": contextPrompt})

            messages.append({"role": "user", "content": self.userMessage})

            response = client.chat.completions.create(
                model      = self.model,
                max_tokens = 400,
                messages   = messages,
            )
            text = response.choices[0].message.content.strip()
            if not text:
                raise json.JSONDecodeError("Expecting value", "", 0)
            self.finished.emit(text)
        except Exception as e:
            errMsg, shouldRemove = _formatError(e)
            self.error.emit(errMsg, shouldRemove)


# Kept for backward compatibility
CoachWorker = CoachReviewWorker