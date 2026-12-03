import os
import re
import chess
import chess.svg
import math
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QStackedWidget, QScrollArea,
    QLabel, QPushButton, QSizePolicy,
    QFrame, QTextEdit, QLineEdit, QDialog, QMenu, QGraphicsOpacityEffect, QActionGroup, QWidgetAction
)
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtCore import (Qt, QByteArray, QRect, QRectF, QPointF, QTimer, QElapsedTimer,
                          QPropertyAnimation, QVariantAnimation, QEasingCurve, QEvent, QSize,
                          QObject, pyqtSignal)
from PyQt5.QtGui import (QColor, QPainter, QPen, QBrush, QFont, QPixmap, QPainterPath, QPolygonF,
                         QRadialGradient)
from analyzer import cpToWinP
from popup_style import styleMenu
from paths import resourcePath


### Right Panel Font Scaling ###
# The right-hand panels hard-code px font sizes in stylesheets, and Qt stylesheets have no relative
# units, so _rf() rescales font-size in every finished stylesheet string.
# _rf() appends a /*rf:N*/ marker, where N points to the original string in _rfIdToBase.
# refreshRightPanelFonts() re-applies every marked widget from the original string, so rounding
# errors never accumulate, and widgets created later automatically use the new scale.
_rightFontScale = 1.0
# {original style string: id} (deduplicated, so dynamically created labels do not make the table
# grow without bound)
_rfBaseToId = {}
_rfIdToBase = {}     # {id: original style string}
_RF_MARK_RE = re.compile(r"/\*rf:(\d+)\*/\s*$")


def setRightFontScale(scale):
    global _rightFontScale
    _rightFontScale = scale


def _rf(stylesheet):
    """Convert every font-size: Npx in a stylesheet string by the current scale.

    Everything else (colors, padding, the braces of CSS selectors, ...) is left untouched.
    """
    baseId = _rfBaseToId.get(stylesheet)
    if baseId is None:
        baseId = len(_rfIdToBase)
        _rfBaseToId[stylesheet] = baseId
        _rfIdToBase[baseId] = stylesheet

    scaled = stylesheet
    if _rightFontScale != 1.0:
        def _scaleOne(m):
            return f"font-size: {round(int(m.group(1)) * _rightFontScale)}px"
        scaled = re.sub(r"font-size:\s*(\d+)px", _scaleOne, stylesheet)
    return f"{scaled}/*rf:{baseId}*/"


def refreshRightPanelFonts(*roots):
    """Re-apply the styles of all widgets carrying an _rf marker under roots.

    It uses the current _rightFontScale.
    """
    for root in roots:
        for w in [root] + root.findChildren(QWidget):
            m = _RF_MARK_RE.search(w.styleSheet())
            if not m:
                continue
            base = _rfIdToBase.get(int(m.group(1)))
            if base is None:
                continue
            newSheet = _rf(base)
            if newSheet != w.styleSheet():
                w.setStyleSheet(newSheet)


### Classification Colors ###
CLASSIFICATION_COLORS = {
    "Book":                 "#a26030",
    "Book (Transposition)": "#a26030",
    "Brilliant":            "#ff3bad",
    "Great":                "#2852cf",
    "Best":                 "#35c2cb",
    "Excellent":            "#14a686",
    "Good":                 "#96bc4b",
    "Inaccuracy":           "#f0c040",
    "Mistake":              "#d82c2c",
    "Blunder":              "#9f0000",
}

### Move Notation Display Mode ("san" | "unicode") ###
# Global flag set by main.py through setMoveNotationMode(); it only affects how moves are displayed,
# never the Coach prompt (always SAN).
_MOVE_NOTATION = "san"

_UNICODE_PIECES = {
    "white": {"K": "♔", "Q": "♕", "R": "♖", "B": "♗", "N": "♘", "P": "♙"},
    # The black pawn U+265F is drawn as an emoji on some platforms, so U+FE0E is appended to force
    # text style
    "black": {"K": "♚", "Q": "♛", "R": "♜", "B": "♝", "N": "♞", "P": "♟\ufe0e"},
}


def setMoveNotationMode(mode):
    global _MOVE_NOTATION
    _MOVE_NOTATION = mode if mode in ("san", "unicode") else "san"


# Classifications that show the win-rate change next to main-line moves (applied through
# setWinpLossClasses)
DEFAULT_WINP_LOSS_CLASSES = ("Inaccuracy", "Mistake", "Blunder", "Great", "Brilliant")
_WINP_LOSS_CLASSES = set(DEFAULT_WINP_LOSS_CLASSES)


def setWinpLossClasses(classes):
    """Set the classifications that show a win-rate change.

    None uses the default; an empty list means none are shown.
    """
    global _WINP_LOSS_CLASSES
    _WINP_LOSS_CLASSES = set(DEFAULT_WINP_LOSS_CLASSES if classes is None else classes)


def _fmtMoveSan(moveSan, color):
    """Convert SAN to Unicode piece symbols according to the current setting.

    The leading piece letter, the pawn symbol for pawn moves and the =N of a promotion are all
    converted.
    """
    if _MOVE_NOTATION != "unicode" or not moveSan:
        return moveSan
    table = _UNICODE_PIECES.get(color, _UNICODE_PIECES["white"])
    first = moveSan[0]
    if first in "KQRBN":
        out = table[first] + moveSan[1:]
    elif first in "abcdefgh":
        out = table["P"] + moveSan
    else:
        return moveSan
    eq = out.find("=")
    if eq >= 0 and eq + 1 < len(out) and out[eq + 1] in "QRBN":
        out = out[:eq + 1] + table[out[eq + 1]] + out[eq + 2:]
    return out


def _colorFromFen(fen):
    """Infer who made the move from the FEN after the move.

    The side to move after the move is the opponent of the one who just moved.
    """
    try:
        return "black" if chess.Board(fen).turn == chess.WHITE else "white"
    except Exception:
        return "white"


### Icon Paths ###
ICON_DIR = resourcePath("assets", "icons")
CLASSIFICATION_ICONS = {
    "Brilliant":            "brilliant.png",
    "Great":                "great.png",
    "Best":                 "best.png",
    "Excellent":            "excellent.png",
    "Good":                 "good.png",
    "Inaccuracy":           "inaccuracy.png",
    "Mistake":              "mistake.png",
    "Blunder":              "blunder.png",
    "Book":                 "book.png",
    "Book (Transposition)": "book_transposition.png",
}


### Board Colors ###
BOARD_LIGHT       = QColor("#f0d9b5")
BOARD_DARK        = QColor("#b58863")
HIGHLIGHT_LIGHT   = QColor("#cdd16a")
HIGHLIGHT_DARK    = QColor("#aaa23a")
ARROW_COLOR       = QColor("#2196F3")    # Blue: the mover's "better move" (also used for game hints)
# Amber: the opponent's "best next move" after the move (softer than pure red, and
# colorblind-friendly against blue)
NEXT_ARROW_COLOR  = QColor("#E8A23A")
ARROW_ALPHA       = 180

### Animation ###
ANIM_DURATION_MS  = 210
ANIM_INTERVAL_MS  = 12

### Check / Checkmate Effects ###
CHECK_RED         = (200, 45, 45)
CHECK_PEAK_ALPHA  = 205                  # Check: opacity at the center / middle (0~255, larger = darker)
CHECK_MID_ALPHA   = 135
MATE_RED          = (190, 38, 38)
MATE_BASE_ALPHA   = 110
MATE_PEAK_ALPHA   = 225
MATE_MID_ALPHA    = 175
MATE_FALL_MS      = 220
MATE_FALL_DEGREES = 90.0

COORD_MARGIN      = 18


### Piece Order of the Promotion Chooser (Counted from the Promotion Square) ###
_PROMO_PIECES = [chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT]


class BoardWidget(QWidget):
    """Board drawn by QPainter, with flipped view, move highlights, arrow overlays and move animation."""
    # Emits the x coordinate of the board's left edge inside the widget
    boardOffsetChanged = pyqtSignal(float)
    moveMade           = pyqtSignal(str)      # The user made a move on the board; emits the UCI string

    # Cache of piece SVG renderers (class level, shared by all instances)
    _pieceRenderers: dict = {}
    _iconPixmaps: dict = {}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.board          = chess.Board()
        self.flipped        = False
        self.lastMove       = None
        self.arrows         = []
        self.classification = None

        # Whether the user's last move was completed by dragging. A dragged piece is already on the
        # target square, so playing the slide animation again would look like the piece going home
        # and starting over; the main window reads this flag to skip the animation.
        self.lastMoveByDrag = False

        self._animating    = False
        self._animProgress = 0.0
        self._animFromSq   = None
        self._animToSq     = None
        self._animPiece    = None
        self._animFromSq2  = None     # Origin square of the castling rook (None = not castling)
        self._animToSq2    = None
        self._animPiece2   = None
        self._animClock    = QElapsedTimer()
        self._animReverse       = False
        self._animFinalLastMove = None
        self._animMoveSq        = None     # Visual start square of the main piece (skipped by _drawPieces)
        self._animMoveSq2       = None
        self._animTimer    = QTimer(self)
        self._animTimer.setInterval(ANIM_INTERVAL_MS)
        self._animTimer.timeout.connect(self._onAnimStep)

        # Check / checkmate effects: _fxKind is None / "check" / "mate", _fxSq is the square of that
        # king, and _fxProgress 0→1 is the progress of the king falling (only checkmate moves; check
        # stays fixed at 1).
        self._fxKey      = None
        self._fxKind     = None
        self._fxSq       = None
        self._fxProgress = 0.0
        self._fxAnim     = QVariantAnimation(self)
        self._fxAnim.setStartValue(0.0)
        self._fxAnim.setEndValue(1.0)
        self._fxAnim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fxAnim.valueChanged.connect(self._onFxStep)

        self.setMinimumSize(300, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._interactive  = False
        self._selectedSq   = None
        self._legalTargets = set()
        self._dragPiece    = None
        self._dragPos      = None
        self._isDragging   = False
        self._pressPos     = None
        self._pressSq      = None
        # Promotion choice: when a pawn reaches the last rank no dialog pops up; instead a chooser
        # column with 4 pieces is overlaid on the promotion square.
        # dict: {"moves": all promotion moves of that move, "dragged": whether it was completed by
        # dragging, "hover": which entry the mouse is on (None = none)}
        self._promo        = None
        self.setMouseTracking(True)

    ### Public Interface ###

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return width

    def setPosition(self, board, lastMove=None, arrows=None,
                    classification=None, animate=False, reverse=False, finalLastMove=None):
        """Update the position.

        classification  : Classification string of this move (shows the icon at the top right of the
                          destination square).
        animate         : True plays the move animation; False jumps straight to the final state.
        reverse         : True plays the take-back animation (the piece slides from lastMove.to back
                          to lastMove.from).
        finalLastMove   : The lastMove to switch to after the take-back animation ends (so the previous
                          move is highlighted correctly). Calling this method while an animation is
                          playing first forces the current animation to end.
        """
        # Cancel the promotion choice as soon as the position changes (for example an arrow key was
        # pressed halfway through the choice)
        self._promo = None
        if self._animating:
            self._finishAnim()

        if animate and lastMove is not None:
            if reverse:
                piece = board.piece_at(lastMove.from_square)
            else:
                piece = board.piece_at(lastMove.to_square)
            if piece is not None:
                self._startAnim(board, lastMove, arrows or [], classification, piece, reverse, finalLastMove)
                return

        self.board          = board
        self.lastMove       = lastMove
        self.arrows         = arrows or []
        self.classification = classification
        self._refreshCheckState()
        self.update()

    def finishAnimNow(self):
        """Called externally: end the animation immediately and jump to the final state.

        Used when an arrow key is pressed.
        """
        if self._animating:
            self._finishAnim()

    def isAnimating(self):
        """Return whether a move animation or a king-falling effect is still playing.

        The game-over panel has to wait until they finish before popping up.
        """
        return self._animating or self._fxAnim.state() == QVariantAnimation.Running

    def flip(self):
        self.flipped = not self.flipped
        self._promo = None
        self.update()

    def setInteractive(self, interactive):
        self._interactive = interactive
        if not interactive:
            self._clearInteraction()

    def _clearInteraction(self):
        self._promo        = None
        self._selectedSq   = None
        self._legalTargets = set()
        self._dragPiece    = None
        self._dragPos      = None
        self._isDragging   = False
        self._pressPos     = None
        self._pressSq      = None
        self.update()


    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        m        = COORD_MARGIN
        size     = min(self.width() - m, self.height() - m)
        cellSize = size / 8
        offsetX  = m + (self.width()  - m - size) / 2
        offsetY  = (self.height() - m - size) / 2

        self.boardOffsetChanged.emit(offsetX)    # Notify PlayerInfoWidget to align with the board's left edge
        self._drawSquares(painter, cellSize, offsetX, offsetY)
        self._drawHighlight(painter, cellSize, offsetX, offsetY)
        self._drawSelectHighlight(painter, cellSize, offsetX, offsetY)
        self._drawCheckFx(painter, cellSize, offsetX, offsetY)
        self._drawPieces(painter, cellSize, offsetX, offsetY)
        self._drawArrows(painter, cellSize, offsetX, offsetY)
        self._drawAnimPiece(painter, cellSize, offsetX, offsetY)
        self._drawLegalDots(painter, cellSize, offsetX, offsetY)
        self._drawDragPiece(painter, cellSize, offsetX, offsetY)
        self._drawIcon(painter, cellSize, offsetX, offsetY)
        self._drawCoords(painter, cellSize, offsetX, offsetY)
        self._drawPromotionPicker(painter, cellSize, offsetX, offsetY)


    def _drawSquares(self, painter, cellSize, offsetX, offsetY):
        for sq in chess.SQUARES:
            col, row = self._squareToColRow(sq)
            rect = QRectF(
                offsetX + col * cellSize,
                offsetY + row * cellSize,
                cellSize, cellSize
            )
            isLight = (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 1
            painter.fillRect(rect, BOARD_LIGHT if isLight else BOARD_DARK)


    def _drawHighlight(self, painter, cellSize, offsetX, offsetY):
        if self.lastMove is None:
            return
        hexColor = CLASSIFICATION_COLORS.get(self.classification, "#ffffff")
        color = QColor(hexColor)
        color.setAlpha(95)    # 0 ~ 255
        for sq in (self.lastMove.from_square, self.lastMove.to_square):
            col, row = self._squareToColRow(sq)
            rect = QRectF(
                offsetX + col * cellSize,
                offsetY + row * cellSize,
                cellSize, cellSize
            )
            painter.fillRect(rect, color)

    ### Check / Checkmate Effects ###

    def _refreshCheckState(self):
        """Update the check / checkmate state from the current position.

        The fade-in is not replayed if the position has not changed.
        """
        board = self.board
        key = board.fen()
        if key == self._fxKey:
            return
        self._fxKey = key
        kind = None
        if board.is_checkmate():
            kind = "mate"
        elif board.is_check():
            kind = "check"
        self._fxKind = kind
        self._fxSq   = board.king(board.turn) if kind else None
        self._fxAnim.stop()
        self._fxProgress = 0.0 if kind == "mate" else 1.0
        if kind == "mate":
            self._fxAnim.setDuration(MATE_FALL_MS)
            self._fxAnim.start()
        self.update()

    def _onFxStep(self, value):
        self._fxProgress = float(value)
        self.update()

    def _drawCheckFx(self, painter, cellSize, offsetX, offsetY):
        """Draw the red highlight under the king (no fade-in).

        Check = radial red glow; checkmate = a deeper, fuller red (the king itself falls in
        _drawPieces).
        """
        if self._fxKind is None or self._fxSq is None:
            return
        col, row = self._squareToColRow(self._fxSq)
        rect = QRectF(offsetX + col * cellSize, offsetY + row * cellSize, cellSize, cellSize)
        painter.save()
        painter.setClipRect(rect)
        painter.setPen(Qt.PenStyle.NoPen)
        if self._fxKind == "mate":
            r, g, b = MATE_RED
            painter.fillRect(rect, QColor(r, g, b, MATE_BASE_ALPHA))
            peak, mid = MATE_PEAK_ALPHA, MATE_MID_ALPHA
            radius = cellSize * 0.80
        else:
            r, g, b = CHECK_RED
            peak, mid = CHECK_PEAK_ALPHA, CHECK_MID_ALPHA
            radius = cellSize * 0.68
        grad = QRadialGradient(rect.center(), radius)
        grad.setColorAt(0.0,  QColor(r, g, b, peak))
        grad.setColorAt(0.55, QColor(r, g, b, mid))
        grad.setColorAt(1.0,  QColor(r, g, b, 0))
        painter.setBrush(QBrush(grad))
        painter.drawRect(rect)
        painter.restore()


    def _drawPieces(self, painter, cellSize, offsetX, offsetY):
        mateSq = self._fxSq if self._fxKind == "mate" else None
        for sq in chess.SQUARES:
            piece = self.board.piece_at(sq)
            if piece is None:
                continue
            if self._animating and sq in (self._animMoveSq, self._animMoveSq2):
                continue
            if self._isDragging and sq == self._selectedSq:
                continue
            # During a promotion choice: the pawn has already "moved" to the promotion square
            # (represented by the chooser), so the origin square no longer draws it
            if self._promo is not None and sq == self._promo["from"]:
                continue
            renderer = self._getPieceRenderer(piece)
            if renderer is None:
                continue
            col, row = self._squareToColRow(sq)
            pad  = cellSize * 0.05
            rect = QRectF(
                offsetX + col * cellSize + pad,
                offsetY + row * cellSize + pad,
                cellSize - pad * 2,
                cellSize - pad * 2,
            )
            if sq == mateSq:
                painter.save()
                c = rect.center()
                painter.translate(c)
                painter.rotate(MATE_FALL_DEGREES * self._fxProgress)
                painter.translate(-c.x(), -c.y())
                renderer.render(painter, rect)
                painter.restore()
                continue
            renderer.render(painter, rect)

    ### Drawing: Arrows ###

    def _drawArrows(self, painter, cellSize, offsetX, offsetY):
        if not self.arrows:
            return

        # Each item of arrows is (fromSq, toSq) or (fromSq, toSq, kind); kind = "best" (blue,
        # default) / "next" (amber)
        for arrow in self.arrows:
            fromSq, toSq = arrow[0], arrow[1]
            kind  = arrow[2] if len(arrow) > 2 else "best"
            color = QColor(NEXT_ARROW_COLOR if kind == "next" else ARROW_COLOR)
            color.setAlpha(ARROW_ALPHA)
            fCol, fRow = self._squareToColRow(fromSq)
            tCol, tRow = self._squareToColRow(toSq)

            fx = offsetX + (fCol + 0.5) * cellSize
            fy = offsetY + (fRow + 0.5) * cellSize
            tx = offsetX + (tCol + 0.5) * cellSize
            ty = offsetY + (tRow + 0.5) * cellSize

            self._drawArrow(painter, QPointF(fx, fy), QPointF(tx, ty),
                            cellSize * 0.18, color)

    def _drawArrow(self, painter, p1, p2, width, color):
        dx = p2.x() - p1.x()
        dy = p2.y() - p1.y()
        length = math.hypot(dx, dy)
        if length < 1:
            return

        ux, uy = dx / length, dy / length
        nx, ny = -uy, ux

        headLen   = width * 2.0
        headWidth = width * 1.5
        # End of the arrow shaft (shortened to leave room for the arrowhead)
        bodyEnd = QPointF(p2.x() - ux * headLen, p2.y() - uy * headLen)

        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(color))

        from PyQt5.QtGui import QPolygonF
        body = QPolygonF([
            QPointF(p1.x() + nx * width * 0.5, p1.y() + ny * width * 0.5),
            QPointF(p1.x() - nx * width * 0.5, p1.y() - ny * width * 0.5),
            QPointF(bodyEnd.x() - nx * width * 0.5, bodyEnd.y() - ny * width * 0.5),
            QPointF(bodyEnd.x() + nx * width * 0.5, bodyEnd.y() + ny * width * 0.5),
        ])
        painter.drawPolygon(body)

        head = QPolygonF([
            p2,
            QPointF(bodyEnd.x() + nx * headWidth, bodyEnd.y() + ny * headWidth),
            QPointF(bodyEnd.x() - nx * headWidth, bodyEnd.y() - ny * headWidth),
        ])
        painter.drawPolygon(head)
        painter.restore()

    ### Drawing: Classification Icon ###

    def _drawIcon(self, painter, cellSize, offsetX, offsetY):
        if self.lastMove is None or self.classification is None:
            return

        pixmap = self._getIconPixmap(self.classification)
        if pixmap is None:
            return

        toSq       = self.lastMove.to_square
        col, row   = self._squareToColRow(toSq)
        iconSize   = cellSize * 0.40
        margin     = cellSize * 0.01
        x = offsetX + col * cellSize + cellSize - iconSize - margin
        y = offsetY + row * cellSize + margin

        scaled = pixmap.scaled(
            int(iconSize), int(iconSize),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter.drawPixmap(int(x), int(y), scaled)

    @classmethod
    def _getIconPixmap(cls, classification):
        """Load and cache the icon QPixmap; return None if the file is not found."""
        if classification in cls._iconPixmaps:
            return cls._iconPixmaps[classification]

        import os
        filename = CLASSIFICATION_ICONS.get(classification)
        if filename is None:
            cls._iconPixmaps[classification] = None
            return None

        path = os.path.join(ICON_DIR, filename)
        if not os.path.exists(path):
            cls._iconPixmaps[classification] = None
            return None

        pixmap = QPixmap(path)
        cls._iconPixmaps[classification] = pixmap if not pixmap.isNull() else None
        return cls._iconPixmaps[classification]


    def _drawCoords(self, painter, cellSize, offsetX, offsetY):
        font = QFont()
        font.setPointSizeF(max(7.0, cellSize * 0.18))
        painter.setFont(font)

        files = "abcdefgh"
        m     = COORD_MARGIN

        for i in range(8):
            rank     = 7 - i if not self.flipped else i
            rankText = str(rank + 1)
            rx = 0
            ry = offsetY + i * cellSize
            painter.setPen(QColor("#aaaaaa"))
            painter.drawText(
                int(rx), int(ry), int(m - 2), int(cellSize),
                Qt.AlignmentFlag.AlignCenter,
                rankText
            )

            fileIdx  = i if not self.flipped else 7 - i
            fileText = files[fileIdx]
            fx = offsetX + i * cellSize
            fy = offsetY + 8 * cellSize
            painter.drawText(
                int(fx), int(fy), int(cellSize), int(m),
                Qt.AlignmentFlag.AlignCenter,
                fileText
            )


    def _squareToColRow(self, sq):
        """Convert a chess.Square into the (col, row) of a board cell.

        col=0 is on the left, row=0 is at the top. From White's point of view a1 is at the bottom
        left (col=0, row=7); after flipping, a1 is at the top right.
        """
        file = chess.square_file(sq)   # 0=a … 7=h
        rank = chess.square_rank(sq)   # 0 = rank 1 … 7 = rank 8
        if not self.flipped:
            col = file
            row = 7 - rank
        else:
            col = 7 - file
            row = rank
        return col, row


    def _posToSquare(self, pos):
        """Convert a pixel position (QPointF) to a chess.Square; return None outside the board."""
        m        = COORD_MARGIN
        size     = min(self.width() - m, self.height() - m)
        cellSize = size / 8
        offsetX  = m + (self.width()  - m - size) / 2
        offsetY  = (self.height() - m - size) / 2
        col = int((pos.x() - offsetX) / cellSize)
        row = int((pos.y() - offsetY) / cellSize)
        if not (0 <= col < 8 and 0 <= row < 8):
            return None
        file = col if not self.flipped else 7 - col
        rank = (7 - row) if not self.flipped else row
        return chess.square(file, rank)


    def mousePressEvent(self, event):
        if not self._interactive or event.button() != Qt.MouseButton.LeftButton:
            return
        if self._animating:
            self._finishAnim()
        if self._promo is not None:
            # During a promotion choice: clicking a piece in the chooser promotes to it, and
            # clicking anywhere else (including empty board space) cancels this move
            idx = self._promoIndexAt(QPointF(event.pos()))
            if idx is not None:
                self._finishPromotion(_PROMO_PIECES[idx])
            else:
                self._promo = None
                self._clearInteraction()
                self.unsetCursor()
            return
        pos = QPointF(event.pos())
        sq  = self._posToSquare(pos)
        if sq is None:
            self._clearInteraction()
            return
        self._pressPos = pos
        self._pressSq  = sq
        if self._selectedSq is not None:
            if sq in self._legalTargets:
                fromSq = self._selectedSq
                self._clearInteraction()
                self._tryMove(fromSq, sq)
                return
            piece = self.board.piece_at(sq)
            if piece is not None and piece.color == self.board.turn:
                self._selectSquare(sq)
            else:
                self._clearInteraction()
            return
        piece = self.board.piece_at(sq)
        if piece is not None and piece.color == self.board.turn:
            self._selectSquare(sq)

    def mouseMoveEvent(self, event):
        if self._promo is not None:
            idx = self._promoIndexAt(QPointF(event.pos()))
            if idx != self._promo["hover"]:
                self._promo["hover"] = idx
                self.setCursor(Qt.CursorShape.PointingHandCursor if idx is not None
                               else Qt.CursorShape.ArrowCursor)
                self.update()
            return
        if not self._interactive or self._pressSq is None:
            return
        pos = QPointF(event.pos())
        if not self._isDragging and self._pressPos is not None:
            dx = pos.x() - self._pressPos.x()
            dy = pos.y() - self._pressPos.y()
            if (dx * dx + dy * dy) > 25:
                piece = self.board.piece_at(self._pressSq)
                if piece is not None and piece.color == self.board.turn:
                    self._isDragging   = True
                    self._dragPiece    = piece
                    self._selectedSq   = self._pressSq
                    self._legalTargets = self._getLegalTargets(self._pressSq)
        if self._isDragging:
            self._dragPos = pos
            self.update()

    def mouseReleaseEvent(self, event):
        if not self._interactive or event.button() != Qt.MouseButton.LeftButton:
            return
        if self._promo is not None:
            return
        if self._isDragging:
            pos    = QPointF(event.pos())
            toSq   = self._posToSquare(pos)
            fromSq = self._selectedSq
            self._isDragging = False
            self._dragPiece  = None
            self._dragPos    = None
            self._pressPos   = None
            self._pressSq    = None
            if toSq is not None and toSq in self._legalTargets:
                self._clearInteraction()
                self._tryMove(fromSq, toSq, dragged=True)
            else:
                self.update()
        else:
            # Click released: clear the press state, keep selectedSq/legalTargets waiting for the
            # next click
            self._pressPos = None
            self._pressSq  = None

    ### Interaction Helpers ###

    def _selectSquare(self, sq):
        self._selectedSq   = sq
        self._legalTargets = self._getLegalTargets(sq)
        self.update()

    def _getLegalTargets(self, fromSq):
        return {m.to_square for m in self.board.legal_moves if m.from_square == fromSq}

    def _tryMove(self, fromSq, toSq, dragged=False):
        """Emit moveMade(uci) after confirming the move is legal.

        For a promotion, the chooser is first shown on the board, and moveMade is only emitted after
        a choice is made.
        """
        legalMoves = [m for m in self.board.legal_moves
                      if m.from_square == fromSq and m.to_square == toSq]
        if not legalMoves:
            return
        if any(m.promotion for m in legalMoves):
            # Do not move yet: first overlay the chooser on the promotion square; whether to emit is
            # decided by _finishPromotion after a choice is made (or cancelled)
            self._promo = {"moves": legalMoves, "dragged": dragged, "hover": None,
                           "from": fromSq, "to": toSq}
            self.update()
            return
        # Must be set before emit: the main window reads it while handling moveMade
        self.lastMoveByDrag = dragged
        self.moveMade.emit(legalMoves[0].uci())

    ### Promotion Chooser ###

    def _boardGeometry(self):
        m        = COORD_MARGIN
        size     = min(self.width() - m, self.height() - m)
        cellSize = size / 8
        offsetX  = m + (self.width()  - m - size) / 2
        offsetY  = (self.height() - m - size) / 2
        return cellSize, offsetX, offsetY

    def _promoCells(self):
        """Return the (col, row) of the 4 cells of the chooser.

        The first cell (queen) sits on the promotion square, and the column grows downward when it
        is at the top edge and upward when it is at the bottom edge.
        """
        col, row = self._squareToColRow(self._promo["to"])
        step = 1 if row < 4 else -1
        return [(col, row + step * i) for i in range(4)]

    def _promoIndexAt(self, pos):
        cellSize, offsetX, offsetY = self._boardGeometry()
        col = int((pos.x() - offsetX) // cellSize)
        row = int((pos.y() - offsetY) // cellSize)
        for i, cell in enumerate(self._promoCells()):
            if cell == (col, row):
                return i
        return None

    def _finishPromotion(self, pieceType):
        promo = self._promo
        self._promo = None
        self.unsetCursor()
        move = next((m for m in promo["moves"] if m.promotion == pieceType), promo["moves"][0])
        self._clearInteraction()
        self.lastMoveByDrag = promo["dragged"]
        self.moveMade.emit(move.uci())

    def _drawPromotionPicker(self, painter, cellSize, offsetX, offsetY):
        if self._promo is None:
            return
        painter.save()
        # Dim the rest of the board, hinting that "clicking elsewhere = cancel"
        painter.fillRect(QRectF(offsetX, offsetY, cellSize * 8, cellSize * 8), QColor(0, 0, 0, 80))
        cells = self._promoCells()
        xs = [c for c, _ in cells]; ys = [r for _, r in cells]
        box = QRectF(offsetX + min(xs) * cellSize, offsetY + min(ys) * cellSize,
                     cellSize, cellSize * 4)
        radius = cellSize * 0.12
        for i in range(5):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 22))
            painter.drawRoundedRect(box.adjusted(-i, -i + 3, i, i + 3), radius + i, radius + i)
        painter.setBrush(QColor("#f2f2f2"))
        painter.drawRoundedRect(box, radius, radius)
        color = self.board.turn
        for i, (col, row) in enumerate(cells):
            cell = QRectF(offsetX + col * cellSize, offsetY + row * cellSize, cellSize, cellSize)
            if self._promo["hover"] == i:
                painter.setBrush(QColor("#4a9eff"))
                painter.drawRoundedRect(cell, radius, radius)
            renderer = self._getPieceRenderer(chess.Piece(_PROMO_PIECES[i], color))
            if renderer is not None:
                pad = cellSize * 0.04
                renderer.render(painter, cell.adjusted(pad, pad, -pad, -pad))
        painter.restore()


    def _drawSelectHighlight(self, painter, cellSize, offsetX, offsetY):
        if self._selectedSq is None:
            return
        col, row = self._squareToColRow(self._selectedSq)
        rect = QRectF(offsetX + col * cellSize, offsetY + row * cellSize, cellSize, cellSize)
        color = QColor("#f6f669")
        color.setAlpha(160)
        painter.fillRect(rect, color)


    def _drawLegalDots(self, painter, cellSize, offsetX, offsetY):
        if not self._legalTargets:
            return
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        dotColor = QColor(0, 0, 0, 80)
        for sq in self._legalTargets:
            col, row = self._squareToColRow(sq)
            cx = offsetX + (col + 0.5) * cellSize
            cy = offsetY + (row + 0.5) * cellSize
            if self.board.piece_at(sq) is not None:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                pen = QPen(dotColor)
                pen.setWidthF(cellSize * 0.1)
                painter.setPen(pen)
                painter.drawEllipse(QPointF(cx, cy), cellSize * 0.46, cellSize * 0.46)
                painter.setPen(Qt.PenStyle.NoPen)
            else:
                painter.setBrush(QBrush(dotColor))
                painter.drawEllipse(QPointF(cx, cy), cellSize * 0.16, cellSize * 0.16)
        painter.restore()


    def _drawDragPiece(self, painter, cellSize, offsetX, offsetY):
        if not self._isDragging or self._dragPiece is None or self._dragPos is None:
            return
        renderer = self._getPieceRenderer(self._dragPiece)
        if renderer is None:
            return
        pad  = cellSize * 0.05
        half = cellSize * 0.5 - pad
        rect = QRectF(self._dragPos.x() - half, self._dragPos.y() - half,
                      cellSize - pad * 2, cellSize - pad * 2)
        renderer.render(painter, rect)


    @classmethod
    def _getPieceRenderer(cls, piece):
        """Get the piece SVG from chess.svg, build a QSvgRenderer and cache it.

        key = (piece_type, color)
        """
        key = (piece.piece_type, piece.color)
        if key not in cls._pieceRenderers:
            svgStr = chess.svg.piece(piece, size=45)
            renderer = QSvgRenderer(QByteArray(svgStr.encode()))
            cls._pieceRenderers[key] = renderer
        return cls._pieceRenderers[key]

    ### Drawing: Animated Piece ###

    def _drawAnimPiece(self, painter, cellSize, offsetX, offsetY):
        if not self._animating:
            return
        t = self._easeInOut(self._animProgress)
        self._renderAnimPiece(painter, cellSize, offsetX, offsetY,
                              self._animPiece, self._animFromSq, self._animToSq, t)
        if self._animPiece2 is not None:
            self._renderAnimPiece(painter, cellSize, offsetX, offsetY,
                                  self._animPiece2, self._animFromSq2, self._animToSq2, t)

    def _renderAnimPiece(self, painter, cellSize, offsetX, offsetY, piece, fromSq, toSq, t):
        """Draw a single animated piece at the interpolated position.

        Coordinates are recomputed every frame, consistent with the coordinate system of paintEvent.
        """
        if piece is None or fromSq is None or toSq is None:
            return
        fCol, fRow = self._squareToColRow(fromSq)
        tCol, tRow = self._squareToColRow(toSq)
        fx = (fCol + 0.5) * cellSize
        fy = (fRow + 0.5) * cellSize
        tx = (tCol + 0.5) * cellSize
        ty = (tRow + 0.5) * cellSize
        px = fx + (tx - fx) * t
        py = fy + (ty - fy) * t
        pad  = cellSize * 0.05
        rect = QRectF(
            offsetX + px - cellSize * 0.5 + pad,
            offsetY + py - cellSize * 0.5 + pad,
            cellSize - pad * 2,
            cellSize - pad * 2,
        )
        renderer = self._getPieceRenderer(piece)
        if renderer:
            renderer.render(painter, rect)

    ### Animation Control ###

    ### Castling: Table from the King Move to the Rook's Origin and Destination ###
    _CASTLING_ROOK = {
        chess.Move.from_uci("e1g1"): (chess.H1, chess.F1),    # White short castling
        chess.Move.from_uci("e1c1"): (chess.A1, chess.D1),    # White long castling
        chess.Move.from_uci("e8g8"): (chess.H8, chess.F8),    # Black short castling
        chess.Move.from_uci("e8c8"): (chess.A8, chess.D8),    # Black long castling
    }

    def _startAnim(self, board, lastMove, arrows, classification, piece, reverse=False, finalLastMove=None):
        self.board          = board
        self._refreshCheckState()
        self.arrows         = arrows
        self.classification = classification
        self._animPiece     = piece
        self._animProgress  = 0.0
        self._animating     = True
        self._animReverse   = reverse

        if reverse:
            # Take-back animation: the highlight immediately switches to "the previous move after
            # the take-back"; when finalLastMove is None (taking back to the initial position /
            # branch root), no move is highlighted any more
            self.lastMove           = finalLastMove
            self._animFinalLastMove = None
        else:
            self.lastMove           = lastMove
            self._animFinalLastMove = finalLastMove

        animMove = lastMove
        if reverse:
            self._animFromSq = animMove.to_square
            self._animToSq   = animMove.from_square
        else:
            self._animFromSq = animMove.from_square
            self._animToSq   = animMove.to_square

        self._animMoveSq = animMove.from_square if reverse else animMove.to_square

        rookSqs = self._CASTLING_ROOK.get(animMove) if piece.piece_type == chess.KING else None
        if rookSqs is not None:
            rookFrom, rookTo = rookSqs
            if reverse:
                self._animFromSq2 = rookTo
                self._animToSq2   = rookFrom
                self._animMoveSq2 = rookFrom
                self._animPiece2  = board.piece_at(rookFrom)
            else:
                self._animFromSq2 = rookFrom
                self._animToSq2   = rookTo
                self._animMoveSq2 = rookTo
                self._animPiece2  = board.piece_at(rookTo)
            if self._animPiece2 is None:
                self._animPiece2 = chess.Piece(chess.ROOK, piece.color)
        else:
            self._animFromSq2 = None
            self._animToSq2   = None
            self._animMoveSq2 = None
            self._animPiece2  = None

        self._animClock.start()
        self._animTimer.start()
        self.update()

    def _onAnimStep(self):
        self._animProgress = min(self._animClock.elapsed() / ANIM_DURATION_MS, 1.0)
        self.update()
        if self._animProgress >= 1.0:
            self._finishAnim()

    def _finishAnim(self):
        self._animTimer.stop()
        self._animating   = False
        self._animProgress = 0.0
        self._animPiece    = None
        self._animFromSq   = None
        self._animToSq     = None
        self._animPiece2   = None
        self._animFromSq2  = None
        self._animToSq2    = None
        self._animReverse  = False
        self._animMoveSq   = None
        self._animMoveSq2  = None
        if self._animFinalLastMove is not None:
            self.lastMove           = self._animFinalLastMove
            self._animFinalLastMove = None
        # Usually already updated when the animation started (it is skipped directly if the position
        # has not changed)
        self._refreshCheckState()
        self.update()

    @staticmethod
    def _easeInOut(t):
        return t * t * (3 - 2 * t)


class EvalBarWidget(QWidget):
    """Vertical evaluation bar showing the advantage ratio and value of White / Black.

    It has a 300ms transition animation.
    """

    _ANIM_DURATION = 260
    _ANIM_FPS      = 60

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cp      = 0        # White-perspective CP value (target)
        self.isMate  = False
        self.mateIn  = 0        # Positive = White mates Black, negative = Black mates White
        self.flipped = False    # True = Black's point of view (Black at the bottom)

        # White's share currently displayed on screen (used for animation interpolation)
        self._displayRatio = 0.5
        self._targetRatio  = 0.5
        self._animStep     = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(1000 // self._ANIM_FPS)
        self._timer.timeout.connect(self._onAnimTick)

        self.setFixedWidth(24)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

    def _startAnim(self, targetRatio):
        frames = max(1, self._ANIM_DURATION * self._ANIM_FPS // 1000)
        self._targetRatio = targetRatio
        self._animStep    = (targetRatio - self._displayRatio) / frames
        self._timer.start()

    def _onAnimTick(self):
        remaining = self._targetRatio - self._displayRatio
        if abs(remaining) <= abs(self._animStep):
            self._displayRatio = self._targetRatio
            self._timer.stop()
        else:
            self._displayRatio += self._animStep
        self.update()

    def setCp(self, cp):
        self.cp     = cp
        self.isMate = False
        self._startAnim(self._calcRatio())

    def setMate(self, mateIn):
        self.isMate = True
        self.mateIn = mateIn
        self._startAnim(self._calcRatio())

    def setFlipped(self, flipped):
        self.flipped = flipped
        self.update()

    def clear(self):
        self.cp            = 0
        self.isMate        = False
        self._displayRatio = 0.5
        self._targetRatio  = 0.5
        self._timer.stop()
        self.update()

    def _calcRatio(self):
        """Compute the target White share (0.0 ~ 1.0), compressed with a sigmoid."""
        if self.isMate:
            return 1.0 if self.mateIn > 0 else 0.0
        return 1 / (1 + math.exp(-0.005 * self.cp))

    def _whiteRatio(self):
        return self._displayRatio

    def paintEvent(self, event):
        from PyQt5.QtGui import QPainter, QFont
        from PyQt5.QtCore import QRect

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w          = self.width()
        h          = self.height()
        whiteRatio = self._whiteRatio()
        whiteH     = int(h * whiteRatio)
        blackH     = h - whiteH

        if not self.flipped:
            # White's point of view: Black on top, White at the bottom
            painter.fillRect(0, 0, w, blackH, QColor("#1e1e1e"))
            painter.fillRect(0, blackH, w, whiteH, QColor("#f0f0f0"))
        else:
            # Black's point of view: White on top, Black at the bottom
            painter.fillRect(0, 0, w, whiteH, QColor("#f0f0f0"))
            painter.fillRect(0, whiteH, w, blackH, QColor("#1e1e1e"))

        if self.isMate:
            label = f"M{abs(self.mateIn)}"
        else:
            pawn = abs(self.cp) / 100
            label = f"{pawn:.1f}" if pawn < 10 else "10+"

        font = QFont()
        font.setPixelSize(10)
        font.setBold(True)
        painter.setFont(font)

        whiteAhead = self.cp >= 0 and not (self.isMate and self.mateIn < 0)

        if not self.flipped:
            if whiteAhead:
                painter.setPen(QColor("#1e1e1e"))
                textRect = QRect(0, h - 20, w, 16)
            else:
                painter.setPen(QColor("#ffffff"))
                textRect = QRect(0, 4, w, 16)
        else:
            if whiteAhead:
                painter.setPen(QColor("#1e1e1e"))
                textRect = QRect(0, 4, w, 16)
            else:
                painter.setPen(QColor("#ffffff"))
                textRect = QRect(0, h - 20, w, 16)

        painter.drawText(textRect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, label)


### Phase Map Helper ###
# How many extra moves each side takes after leaving the book to count as Opening
_OPENING_POST_BOOK_STEPS = 3
# How many first moves each side counts as Opening when there is no Book at all
_OPENING_NO_BOOK_STEPS   = 10

def _getPhaseMap(results):
    """Return the phase string for every result index: 'Opening' | 'Middlegame' | 'Endgame'.

    Opening definition (new version):
      - The Book moves themselves + the first 3 moves of each side after leaving the book
      - If there are no Book moves at all: the first 10 moves of each side
    Endgame: total number of pieces (Q/R/B/N) ≤ 6
    Middlegame: everything else
    """
    if not results:
        return []

    hasBook = any(r["classification"] in ("Book", "Book (Transposition)") for r in results)

    if hasBook:
        lastBookIdx = max(
            i for i, r in enumerate(results)
            if r["classification"] in ("Book", "Book (Transposition)")
        )
        wPostBook = 0
        bPostBook = 0
        openingEnd = lastBookIdx
        for i in range(lastBookIdx + 1, len(results)):
            r = results[i]
            if r["color"] == "white":
                wPostBook += 1
            else:
                bPostBook += 1
            openingEnd = i
            if wPostBook >= _OPENING_POST_BOOK_STEPS and bPostBook >= _OPENING_POST_BOOK_STEPS:
                break
    else:
        wCount = 0
        bCount = 0
        openingEnd = -1
        for i, r in enumerate(results):
            if r["color"] == "white":
                wCount += 1
            else:
                bCount += 1
            openingEnd = i
            if wCount >= _OPENING_NO_BOOK_STEPS and bCount >= _OPENING_NO_BOOK_STEPS:
                break

    def _majorMinorCount(fen):
        board = chess.Board(fen)
        return sum(
            len(board.pieces(pt, c))
            for pt in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT)
            for c in (chess.WHITE, chess.BLACK)
        )

    phaseMap = []
    for i, r in enumerate(results):
        if i <= openingEnd:
            phaseMap.append("Opening")
        elif _majorMinorCount(r["fen"]) <= 6:
            phaseMap.append("Endgame")
        else:
            phaseMap.append("Middlegame")

    return phaseMap


### Shared Block Style (Shared by the Summary and Analysis Tabs) ###
def _makeBlock(bg="#252525", margins=(0, 6, 0, 8)):
    """Create a light-background block and return (frame, innerLayout)."""
    frame = QFrame()
    frame.setStyleSheet(_rf(
        f"QFrame {{ background-color: {bg}; border-radius: 4px; }}"
    ))
    inner = QVBoxLayout(frame)
    inner.setContentsMargins(*margins)
    inner.setSpacing(0)
    return frame, inner


def _makeSectionTitle(text, align=Qt.AlignmentFlag.AlignCenter):
    """Create a block subtitle (gray bold).

    When centered it is identical to the original Summary; when left-aligned an extra 4px of left
    padding is added.
    """
    lbl = QLabel(text)
    lbl.setAlignment(align)
    left = "0" if align == Qt.AlignmentFlag.AlignCenter else "4px"
    lbl.setStyleSheet(_rf(
        "color: #888888; font-size: 14px; font-weight: bold;"
        f"padding: 0 0 4px {left}; background: transparent;"
    ))
    return lbl


class SummaryWidget(QWidget):
    """Content of the Summary tab.

    Accuracy/ELO + classification counts (White/Black) + per-phase weighted scores.
    """

    _CLS_ORDER = [
        "Brilliant", "Great", "Book", "Best", "Excellent",
        "Good", "Inaccuracy", "Mistake", "Blunder",
    ]

    _ACC_A = 103.1668
    _ACC_B = 0.073

    # Classification weight table (0~10, used for the phase weighted score)
    _PHASE_WEIGHTS = {
        "Brilliant":            10,
        "Great":                10,
        "Best":                 10,
        "Book":                 10,
        "Book (Transposition)": 10,
        "Excellent":            8,
        "Good":                 6,
        "Inaccuracy":           5,
        "Mistake":              2,
        "Blunder":              0,
    }

    # accuracy → ELO table (accuracy percentage lower bound, ELO lower bound, ELO upper bound)
    _ELO_TABLE = [
        (98,  3300, 3500),
        (96,  3000, 3300),
        (93,  2500, 3000),
        (88,  2000, 2500),
        (82,  1500, 2000),
        (72,  1000, 1500),
        (60,   700, 1000),
        (50,   400,  700),
        (35,   100,  400),
    ]

    _iconCache = {}

    _W_LABEL = 110
    _W_COL   = 60
    _BLOCK_BG = "#252525"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._results = []
        self.setStyleSheet(_rf("background-color: #1e1e1e;"))

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(_rf("background: transparent; border: none;"))

        inner = QWidget()
        inner.setStyleSheet(_rf("background-color: #1e1e1e;"))
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(10)

        outerLayout = QVBoxLayout(self)
        outerLayout.setContentsMargins(0, 0, 0, 0)
        outerLayout.addWidget(scroll)
        scroll.setWidget(inner)

        ### Top Header (WHITE / BLACK Badges) ###
        headerRow = QHBoxLayout()
        headerRow.setContentsMargins(0, 0, 0, 2)
        headerRow.setSpacing(4)
        headerSpacer = QLabel("")
        headerSpacer.setFixedWidth(self._W_LABEL + 16 + 4)
        headerRow.addWidget(headerSpacer)
        for text, bg, fg in [("WHITE", "#ffffff", "#111111"), ("BLACK", "#333333", "#dddddd")]:
            lbl = QLabel(text)
            lbl.setFixedWidth(self._W_COL)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(_rf(
                f"background-color: {bg}; color: {fg};"
                "font-size: 14px; font-weight: bold; padding: 3px 0;"
            ))
            headerRow.addWidget(lbl)
        layout.addLayout(headerRow)

        ### Accuracy Row ###
        self._accLabels = self._makeStatRow(layout, "Accuracy")

        ### Est. ELO Row ###
        self._eloLabels = self._makeStatRow(layout, "Est. ELO")

        ### Move Classification Block ###
        clsBlock, clsInner = self._makeBlock()
        clsInner.addWidget(self._makeSectionTitle("Move Classification"))

        self._countLabels = {}
        self._countRows   = {}
        for cls in self._CLS_ORDER:
            color     = CLASSIFICATION_COLORS.get(cls, "#ffffff")
            rowWidget = QWidget()
            rowWidget.setStyleSheet(_rf("background: transparent;"))
            row = QHBoxLayout(rowWidget)
            row.setContentsMargins(8, 2, 8, 2)
            row.setSpacing(4)

            iconLbl = QLabel()
            iconLbl.setFixedSize(16, 16)
            px = self._loadIcon(cls)
            if px:
                iconLbl.setPixmap(px.scaled(16, 16,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation))
            row.addWidget(iconLbl)

            nameLbl = QLabel("Book" if cls == "Book" else cls)
            nameLbl.setFixedWidth(self._W_LABEL)
            nameLbl.setStyleSheet(_rf(f"color: {color}; font-size: 15px;"))
            row.addWidget(nameLbl)

            wLbl = QLabel("—")
            bLbl = QLabel("—")
            for lbl in (wLbl, bLbl):
                lbl.setFixedWidth(self._W_COL)
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl.setStyleSheet(_rf(f"color: {color}; font-size: 15px;"))
            row.addWidget(wLbl)
            row.addWidget(bLbl)

            self._countLabels[cls] = (wLbl, bLbl)
            self._countRows[cls]   = rowWidget
            clsInner.addWidget(rowWidget)

        layout.addWidget(clsBlock)

        ### Performance Rating Block ###
        perfBlock, perfInner = self._makeBlock()
        perfInner.addWidget(self._makeSectionTitle("Performance Rating"))

        self._phaseRows = {}
        for phase in ("Overall", "Opening", "Middlegame", "Endgame"):
            phWidget = QWidget()
            phWidget.setStyleSheet(_rf("background: transparent;"))
            phRow = QHBoxLayout(phWidget)
            phRow.setContentsMargins(8, 2, 8, 2)
            phRow.setSpacing(4)

            phIconSpacer = QLabel()
            phIconSpacer.setFixedSize(16, 16)
            phRow.addWidget(phIconSpacer)

            phNameLbl = QLabel(phase)
            phNameLbl.setFixedWidth(self._W_LABEL)
            bold = "font-weight: bold;" if phase == "Overall" else ""
            phNameLbl.setStyleSheet(_rf(f"color: #aaaaaa; font-size: 15px; {bold}"))
            phRow.addWidget(phNameLbl)

            wCell, wIconLbl, wScoreLbl = self._makePhaseCell()
            bCell, bIconLbl, bScoreLbl = self._makePhaseCell()
            phRow.addWidget(wCell)
            phRow.addWidget(bCell)
            perfInner.addWidget(phWidget)

            self._phaseRows[phase] = {
                "wIcon": wIconLbl, "wScore": wScoreLbl,
                "bIcon": bIconLbl, "bScore": bScoreLbl,
            }

        layout.addWidget(perfBlock)
        layout.addStretch()

    def _makeBlock(self):
        return _makeBlock(self._BLOCK_BG)

    def _makeSectionTitle(self, text):
        return _makeSectionTitle(text)

    def _makeStatRow(self, layout, labelText):
        """Create a plain-text two-column row such as Accuracy / Est. ELO and return (wLbl, bLbl)."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 1, 0, 1)
        row.setSpacing(4)

        nameLbl = QLabel(labelText)
        nameLbl.setFixedWidth(self._W_LABEL + 16 + 4)
        nameLbl.setStyleSheet(_rf("color: #888888; font-size: 15px;"))
        row.addWidget(nameLbl)

        wLbl = QLabel("—")
        bLbl = QLabel("—")
        for lbl in (wLbl, bLbl):
            lbl.setFixedWidth(self._W_COL)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(_rf("color: #dddddd; font-size: 15px;"))
        row.addWidget(wLbl)
        row.addWidget(bLbl)
        layout.addLayout(row)
        return wLbl, bLbl

    def _makePhaseCell(self):
        """Create a phase cell (icon + score) and return (cell, iconLbl, scoreLbl)."""
        cell = QWidget()
        cell.setFixedWidth(self._W_COL)
        cell.setStyleSheet(_rf("background: transparent;"))
        cellLayout = QHBoxLayout(cell)
        cellLayout.setContentsMargins(0, 0, 0, 0)
        cellLayout.setSpacing(2)
        iconLbl  = QLabel()
        iconLbl.setFixedSize(14, 14)
        scoreLbl = QLabel("—")
        scoreLbl.setStyleSheet(_rf("color: #dddddd; font-size: 14px;"))
        cellLayout.addStretch()
        cellLayout.addWidget(iconLbl)
        cellLayout.addWidget(scoreLbl)
        cellLayout.addStretch()
        return cell, iconLbl, scoreLbl

    @classmethod
    def _loadIcon(cls, classification):
        if classification in cls._iconCache:
            return cls._iconCache[classification]
        fname = CLASSIFICATION_ICONS.get(classification)
        if not fname:
            cls._iconCache[classification] = None
            return None
        path = os.path.join(ICON_DIR, fname)
        px   = QPixmap(path) if os.path.exists(path) else None
        cls._iconCache[classification] = px
        return px

    def _calcAccuracy(self, moveList):
        """Compute the overall accuracy of a set of moves (Book moves excluded)."""
        moves = [r for r in moveList if not r["classification"].startswith("Book")]
        if not moves:
            return None
        avgLossPct = (sum(r["winpLoss"] for r in moves) / len(moves)) * 100
        acc = self._ACC_A * math.exp(-self._ACC_B * avgLossPct) - (self._ACC_A - 100)
        return max(0.0, min(100.0, acc))

    def _calcElo(self, accuracy):
        """Convert accuracy (0~100) to ELO (100~3500, multiples of 50)."""
        if accuracy is None:
            return None
        for accMin, eloLow, eloHigh in self._ELO_TABLE:
            if accuracy >= accMin:
                accMax = 100.0
                for prevAccMin, _, _ in self._ELO_TABLE:
                    if prevAccMin > accMin:
                        accMax = prevAccMin
                        break
                t   = (accuracy - accMin) / max(accMax - accMin, 1e-9)
                elo = eloLow + t * (eloHigh - eloLow)
                elo = round(elo / 50) * 50
                return max(100, min(3500, elo))
        return 100    # accuracy < 35%

    def _setPhaseCell(self, iconLbl, scoreLbl, score):
        if score is None:
            iconLbl.clear()
            scoreLbl.setText("—")
            scoreLbl.setStyleSheet(_rf("color: #dddddd; font-size: 14px;"))
            return
        cls   = self._phaseScoreToClass(score)
        color = CLASSIFICATION_COLORS.get(cls, "#dddddd")
        px    = self._loadIcon(cls)
        if px:
            iconLbl.setPixmap(px.scaled(14, 14,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        else:
            iconLbl.clear()
        scoreLbl.setText(f"{score:.1f}")
        scoreLbl.setStyleSheet(_rf(f"color: {color}; font-size: 14px;"))

    def _phaseScoreToClass(self, score):
        """Convert a weighted score to a classification string (used to pick the icon and color)."""
        if score >= 95:   return "Brilliant"
        if score >= 90:   return "Great"
        if score >= 80:   return "Excellent"
        if score >= 55:   return "Good"
        if score >= 45:   return "Inaccuracy"
        if score >= 30:   return "Mistake"
        return "Blunder"

    def _calcPhaseScore(self, moveList):
        """Compute the phase weighted score (0~100) of a set of moves.

        moveList: list of result dicts
        """
        if not moveList:
            return None
        total = 0
        for r in moveList:
            w = self._PHASE_WEIGHTS.get(r["classification"], 5)
            total += w
        return total / (10 * len(moveList)) * 100

    def loadResults(self, results):
        self._results = results
        if not results:
            self._clearAll()
            return

        wCounts = {cls: 0 for cls in self._CLS_ORDER}
        bCounts = {cls: 0 for cls in self._CLS_ORDER}
        for r in results:
            cls  = r["classification"]
            side = r["color"]
            key  = "Book" if cls in ("Book", "Book (Transposition)") else cls
            if key in wCounts:
                if side == "white":
                    wCounts[key] += 1
                else:
                    bCounts[key] += 1
        for cls, (wLbl, bLbl) in self._countLabels.items():
            wLbl.setText(str(wCounts[cls]))
            bLbl.setText(str(bCounts[cls]))

        for cls, rowWidget in self._countRows.items():
            rowWidget.setVisible(wCounts[cls] > 0 or bCounts[cls] > 0)

        wMoves = [r for r in results if r["color"] == "white"]
        bMoves = [r for r in results if r["color"] == "black"]
        wAcc   = self._calcAccuracy(wMoves)
        bAcc   = self._calcAccuracy(bMoves)
        wElo   = self._calcElo(wAcc)
        bElo   = self._calcElo(bAcc)

        self._accLabels[0].setText(f"{wAcc:.1f}%" if wAcc is not None else "—")
        self._accLabels[1].setText(f"{bAcc:.1f}%" if bAcc is not None else "—")
        self._eloLabels[0].setText(str(wElo) if wElo is not None else "—")
        self._eloLabels[1].setText(str(bElo) if bElo is not None else "—")

        overallMoves = {"white": [], "black": []}
        for r in results:
            if r["classification"] not in ("Book", "Book (Transposition)"):
                overallMoves[r["color"]].append(r)
        overallRow = self._phaseRows["Overall"]
        self._setPhaseCell(overallRow["wIcon"], overallRow["wScore"],
                           self._calcPhaseScore(overallMoves["white"]))
        self._setPhaseCell(overallRow["bIcon"], overallRow["bScore"],
                           self._calcPhaseScore(overallMoves["black"]))

        phaseMap = _getPhaseMap(results)
        phaseMoves = {
            "white": {"Opening": [], "Middlegame": [], "Endgame": []},
            "black": {"Opening": [], "Middlegame": [], "Endgame": []},
        }
        for i, r in enumerate(results):
            phase = phaseMap[i]
            phaseMoves[r["color"]][phase].append(r)

        for phase in ("Opening", "Middlegame", "Endgame"):
            row    = self._phaseRows[phase]
            wScore = self._calcPhaseScore(phaseMoves["white"][phase])
            bScore = self._calcPhaseScore(phaseMoves["black"][phase])
            self._setPhaseCell(row["wIcon"], row["wScore"], wScore)
            self._setPhaseCell(row["bIcon"], row["bScore"], bScore)

    def _clearAll(self):
        for rowWidget in self._countRows.values():
            rowWidget.setVisible(True)
        for wLbl, bLbl in self._countLabels.values():
            wLbl.setText("—")
            bLbl.setText("—")
        for lbl in (*self._accLabels, *self._eloLabels):
            lbl.setText("—")
        for row in self._phaseRows.values():
            row["wIcon"].clear()
            row["wScore"].setText("—")
            row["wScore"].setStyleSheet(_rf("color: #dddddd; font-size: 14px;"))
            row["bIcon"].clear()
            row["bScore"].setText("—")
            row["bScore"].setStyleSheet(_rf("color: #dddddd; font-size: 14px;"))


### Coach Review Widget (Coach Tab) ###
# Expand / collapse animation time of collapsible blocks (shared by the arrow rotation and the
# content height)
COLLAPSE_ANIM_MS = 160
_QWIDGETSIZE_MAX = 16777215     # Qt's "no height limit"


class _ArrowIcon(QWidget):
    """Draw the arrow of a collapsible header as a solid triangle with QPainter.

    No text symbol is used, so the rotation animation does not depend on fonts.
    angle 0° = ▶ (collapsed), 90° = ▼ (expanded).
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(16, 16)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._angle = 90.0
        self._color = QColor("#888888")

    def angle(self):
        return self._angle

    def setAngle(self, angle):
        self._angle = float(angle)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(self.width() / 2.0, self.height() / 2.0)
        p.rotate(self._angle)    # Positive = clockwise: a triangle pointing right turns 90° to point down
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._color)
        p.drawPolygon(QPolygonF([QPointF(-3.0, -4.5), QPointF(-3.0, 4.5), QPointF(4.0, 0.0)]))
        p.end()


class _CollapsibleHeader(QWidget):
    """Clickable header row: text + an arrow on the right.

    The arrow shows expanded ▼ / collapsed ▶ and rotates when toggled.
    """

    clicked = pyqtSignal()

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._titleLabel = QLabel(title)
        self._titleLabel.setStyleSheet(_rf("font-size: 15px; font-weight: bold; color: #888888;"))
        self._arrow = _ArrowIcon()

        layout.addWidget(self._titleLabel)
        layout.addStretch()
        layout.addWidget(self._arrow)

        self._arrowAnim = QVariantAnimation(self)
        self._arrowAnim.setDuration(COLLAPSE_ANIM_MS)
        self._arrowAnim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._arrowAnim.valueChanged.connect(self._arrow.setAngle)

    def setExpanded(self, expanded, animate=True):
        """Rotate the arrow, optionally with animation.

        With animate=True the arrow rotates from the current angle to the target angle (calling
        again during the animation reverses from the current angle).
        """
        target = 90.0 if expanded else 0.0
        self._arrowAnim.stop()
        if not animate or not self.isVisible():
            self._arrow.setAngle(target)
            return
        self._arrowAnim.setStartValue(self._arrow.angle())
        self._arrowAnim.setEndValue(target)
        self._arrowAnim.start()

    def mousePressEvent(self, event):
        self.clicked.emit()
        super().mousePressEvent(event)


def _contentHeightForWidth(widget, width):
    """Return the height the content needs at the given width.

    Use this for word-wrapping QLabels and layouts containing wrapping labels, for which
    sizeHint().height() is not accurate.
    """
    lay = widget.layout()
    if lay is not None:
        if lay.hasHeightForWidth():
            return lay.totalHeightForWidth(width)
    elif widget.sizePolicy().hasHeightForWidth():
        return widget.heightForWidth(width)
    return widget.sizeHint().height()


class _CollapsibleBody(QWidget):
    """Container wrapping collapsible content, with a height-tween expand / collapse animation.

    - At rest (no animation): the content fills the container, and sizeHint / minimumSizeHint /
      heightForWidth are all delegated to the content, so behavior is the same as "putting the
      content directly into the layout"; size changes caused by dynamic content (win-rate chart,
      Coach conversation, text changes) are forwarded to the outer layout through LayoutRequest.
    - During animation: the container grows / shrinks step by step with a fixed height and clips,
      while the content keeps the full height measured when the animation started, pinned to the top
      edge and not moving, so the text does not re-wrap and the layout does not jump.
    - The gap between the title and the content (topGap) is carried by the container itself, and
      when collapsed to height 0 the gap goes to zero too, so there is no "gap suddenly disappears"
      jump at the end of collapsing; use setSpacing(0) in the outer layout for these two widgets.
    - Toggling again during the animation: reverses from the current height without waiting for the
      animation to finish.
    - Only use it for content "whose height does not depend on the width" (full-game Q&A, AI Coach).
      A word-wrapping QLabel relies on Qt's heightForWidth to compute its height, and that mechanism
      breaks when passing through the container (it gets squeezed to the minimum height after
      expanding); for such text use _LabelCollapser to animate the label itself.
    - fill=True is for content that "takes the remaining space" (AI Coach): the target height when
      expanding is the actual height before collapsing, and after the animation the stretch settings
      of the outer layout take over.
    - settled(expanded) is emitted when the animation ends naturally or after a direct toggle; it is
      not emitted when the animation is interrupted by a reversal.
    """

    settled = pyqtSignal(bool)

    def __init__(self, content, topGap=4, fill=False, parent=None):
        super().__init__(parent)
        self._content = content
        self._gap = topGap
        self._fill = fill
        self._expanded = True
        self._animating = False
        self._fullH = 0       # Fixed height of the content during the animation (excluding topGap)
        # Actual height of the container before collapsing (used when expanding in fill mode)
        self._lastH = 0
        content.setParent(self)
        content.move(0, topGap)
        self.setSizePolicy(content.sizePolicy())

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(COLLAPSE_ANIM_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._onTick)
        self._anim.finished.connect(self._onDone)

    def isExpanded(self):
        return self._expanded

    ### Layout Delegation ###
    def sizeHint(self):
        s = self._content.sizeHint()
        return QSize(s.width(), s.height() + self._gap)

    def minimumSizeHint(self):
        hint = self._content.minimumSizeHint()
        fixed = self._content.minimumSize()
        return QSize(max(hint.width(), fixed.width()),
                     max(hint.height(), fixed.height()) + self._gap)

    def heightForWidth(self, width):
        if self._animating or not self._expanded:
            return self.height()
        return _contentHeightForWidth(self._content, width) + self._gap

    def event(self, e):
        if e.type() == QEvent.Type.LayoutRequest:
            self.updateGeometry()
        return super().event(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._placeContent()

    def _placeContent(self):
        h = self._fullH if self._animating else max(0, self.height() - self._gap)
        self._content.setGeometry(0, self._gap, self.width(), h)

    ### Expand / Collapse ###
    def setExpanded(self, expanded, animate=True):
        expanded = bool(expanded)
        if expanded == self._expanded and not self._animating:
            return
        wasAnimating = self._animating
        # An interrupted animation must not trigger finished, otherwise it would be mistaken for a
        # natural end
        self._anim.blockSignals(True)
        self._anim.stop()
        self._anim.blockSignals(False)
        if self._expanded and not wasAnimating and not expanded:
            # Starting to collapse from a stable expanded state: record the actual height
            self._lastH = self.height()
        if not animate or not self.isVisible():
            self._finish(expanded)
            return

        cur = self.height()
        if not wasAnimating:
            self._fullH = self._measureFullHeight() if expanded else max(0, cur - self._gap)
        self._expanded = expanded
        self._animating = True
        self._content.setVisible(True)
        # Fix the height at the current value first, so no displacement occurs at the start
        self.setFixedHeight(cur)
        self._placeContent()
        self._anim.setStartValue(float(cur))
        self._anim.setEndValue(float(self._gap + self._fullH) if expanded else 0.0)
        self._anim.start()

    def _measureFullHeight(self):
        if self._fill and self._lastH > 0:
            return max(0, self._lastH - self._gap)
        h = _contentHeightForWidth(self._content, self.width())
        return max(h, self._content.minimumSize().height())

    def _onTick(self, value):
        if self._animating:
            self.setFixedHeight(int(round(value)))

    def _onDone(self):
        if self._animating:
            self._finish(self._expanded)

    def _finish(self, expanded):
        """Go straight to the final state.

        Expanded = remove the height limit and hand control back to the layout; collapsed = height 0
        and the content hidden.
        """
        self._animating = False
        self._expanded = expanded
        if expanded:
            self._content.setVisible(True)
            self.setMinimumHeight(0)
            self.setMaximumHeight(_QWIDGETSIZE_MAX)
        else:
            self._content.setVisible(False)
            self.setFixedHeight(0)
        self._placeContent()
        self.updateGeometry()
        self.settled.emit(expanded)


class _LabelCollapser(QObject):
    """Expand / collapse animation for word-wrapping text (QLabel).

    The height of the label itself is tweened: the label always stays at its original layout
    position and keeps the heightForWidth behavior (height computed from the width), and after
    expanding it is identical to the no-animation case.

    - During the animation the label uses a fixed height and grows / shrinks step by step; the text
      is pinned to the top edge and the width does not change, so it does not re-wrap, and the
      overflowing part is clipped by the label's own bounds.
    - After collapsing to height 0 the label is still visible (just 0 high), so the width still
      exists when expanding and the full height can be measured.
    - For the gap between the title and the text use the label's own top margin
      (setContentsMargins(0, 4, 0, 0)), and setSpacing(0) in the outer layout: when collapsed to
      height 0 the gap goes to zero together, so the last step does not suddenly disappear.
    - Toggling again during the animation: reverses from the current height.
    """

    def __init__(self, label):
        super().__init__(label)
        self._label = label
        self._expanded = True
        self._animating = False
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(COLLAPSE_ANIM_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._onTick)
        self._anim.finished.connect(self._onDone)

    def isExpanded(self):
        return self._expanded

    def setExpanded(self, expanded, animate=True):
        expanded = bool(expanded)
        if expanded == self._expanded and not self._animating:
            return
        # An interrupted animation must not trigger finished, otherwise it would be mistaken for a
        # natural end
        self._anim.blockSignals(True)
        self._anim.stop()
        self._anim.blockSignals(False)
        lbl = self._label
        if not animate or not lbl.isVisible():
            self._finish(expanded)
            return

        cur = lbl.height()
        target = max(0, lbl.heightForWidth(lbl.width())) if expanded else 0
        self._expanded = expanded
        self._animating = True
        # Fix the height at the current value first, so no displacement occurs at the start
        lbl.setFixedHeight(cur)
        self._anim.setStartValue(float(cur))
        self._anim.setEndValue(float(target))
        self._anim.start()

    def _onTick(self, value):
        if self._animating:
            self._label.setFixedHeight(int(round(value)))

    def _onDone(self):
        if self._animating:
            self._finish(self._expanded)

    def _finish(self, expanded):
        """Go straight to the final state.

        Expanded = remove the height limit and hand control back to the layout (heightForWidth
        decides everything afterwards); collapsed = fixed height 0.
        """
        self._animating = False
        self._expanded = expanded
        if expanded:
            self._label.setMinimumHeight(0)
            self._label.setMaximumHeight(_QWIDGETSIZE_MAX)
        else:
            self._label.setFixedHeight(0)
        self._label.updateGeometry()


### Full-Game Q&A Block (Below the Coach Tab, Separate from the Four-Section Review) ###
class _GameQaWidget(QWidget):
    """Conversation block for questions about the whole game.

    Input needs an API key and an existing analysis result.
    """

    sendMessageClicked = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hasApiKey = False
        self._hasData   = False
        self._isAsking  = False
        self._thinkingLabel = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(4)

        self._scrollArea = QScrollArea()
        self._scrollArea.setWidgetResizable(True)
        self._scrollArea.setStyleSheet(_rf("QScrollArea { border: none; background: transparent; }"))
        self._scrollArea.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scrollArea.setMinimumHeight(260)
        self._scrollArea.setMaximumHeight(420)

        self._chatContainer = QWidget()
        self._chatLayout    = QVBoxLayout(self._chatContainer)
        self._chatLayout.setContentsMargins(0, 0, 4, 0)
        self._chatLayout.setSpacing(8)
        self._chatLayout.addStretch()

        self._scrollArea.setWidget(self._chatContainer)
        layout.addWidget(self._scrollArea)

        inputRow = QHBoxLayout()
        inputRow.setSpacing(4)

        self._inputBox = QLineEdit()
        self._inputBox.setPlaceholderText("Ask about this game...")
        self._inputBox.setFixedHeight(28)
        self._inputBox.setObjectName("coachInput")
        self._inputBox.returnPressed.connect(self._onSend)

        self._btnSend = QPushButton("Send")
        self._btnSend.setObjectName("askCoachBtn")
        self._btnSend.setFixedWidth(52)
        self._btnSend.setFixedHeight(28)
        self._btnSend.clicked.connect(self._onSend)

        inputRow.addWidget(self._inputBox)
        inputRow.addWidget(self._btnSend)
        layout.addLayout(inputRow)

        self._hintLabel = QLabel("Run analysis (and enter an API key in Settings) to ask questions about this game.")
        self._hintLabel.setWordWrap(True)
        self._hintLabel.setStyleSheet(_rf("font-size: 14px; color: #555555; font-style: italic;"))
        layout.addWidget(self._hintLabel)

        self._refresh()

    def _onSend(self):
        if self._isAsking or not (self._hasApiKey and self._hasData):
            return
        text = self._inputBox.text().strip()
        if not text:
            return
        self._inputBox.clear()
        self.sendMessageClicked.emit(text)

    def _addMessage(self, text, role):
        """Add a chat message.

        role: 'coach' | 'user' | 'error' | 'thinking'
        """
        label = QLabel(text)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        if role == "coach":
            label.setStyleSheet(_rf("font-size: 15px; color: #cccccc; padding: 2px 0;"))
        elif role == "user":
            label.setStyleSheet(_rf(
                "font-size: 15px; color: #7eb8e8; padding: 2px 0;"
                "border-left: 2px solid #2d5a8e; padding-left: 6px;"
            ))
        elif role == "error":
            label.setStyleSheet(_rf("font-size: 14px; color: #c06060; padding: 2px 0;"))
        elif role == "thinking":
            label.setStyleSheet(_rf("font-size: 15px; color: #555555; font-style: italic; padding: 2px 0;"))

        self._chatLayout.insertWidget(self._chatLayout.count() - 1, label)
        QTimer.singleShot(50, lambda: self._scrollArea.verticalScrollBar().setValue(
            self._scrollArea.verticalScrollBar().maximum()
        ))
        return label

    def _setInputEnabled(self, enabled):
        self._inputBox.setEnabled(enabled)
        self._btnSend.setEnabled(enabled)

    def _refresh(self):
        ready = self._hasApiKey and self._hasData
        self._scrollArea.setVisible(ready)
        self._inputBox.setVisible(ready)
        self._btnSend.setVisible(ready)
        self._hintLabel.setVisible(not ready)
        # When the API key is already set and only the analysis result is missing, do not tell the
        # user to go to Settings to enter a key again
        if self._hasApiKey:
            self._hintLabel.setText("Run analysis to ask questions about this game.")
        else:
            self._hintLabel.setText("Run analysis (and enter an API key in Settings) to ask questions about this game.")
        if ready:
            self._setInputEnabled(not self._isAsking)

    def setApiKeyPresent(self, hasKey):
        self._hasApiKey = hasKey
        self._refresh()

    def setDataAvailable(self, hasData):
        self._hasData = hasData
        self._refresh()

    def appendUserMessage(self, text):
        self._addMessage(text, "user")
        self._thinkingLabel = self._addMessage("Thinking...", "thinking")
        self._setInputEnabled(False)
        self._isAsking = True

    def appendCoachReply(self, text):
        self._isAsking = False
        if self._thinkingLabel:
            self._thinkingLabel.deleteLater()
            self._thinkingLabel = None
        self._addMessage(text, "coach")
        self._setInputEnabled(True)

    def setError(self, errMsg):
        self._isAsking = False
        if self._thinkingLabel:
            self._thinkingLabel.deleteLater()
            self._thinkingLabel = None
        self._addMessage(errMsg, "error")
        self._setInputEnabled(True)

    def clear(self):
        self._isAsking = False
        self._thinkingLabel = None
        while self._chatLayout.count() > 1:
            item = self._chatLayout.takeAt(0)
            if item.widget():
                # Same as _clearGrid: hide explicitly first, so a queued show cannot display it
                # right before deletion
                item.widget().hide()
                item.widget().deleteLater()


class CoachReviewWidget(QWidget):
    """Coach tab: shows the four-section review of Opening / Middlegame / Endgame / Overall."""

    retryClicked      = pyqtSignal()
    sendGameQuestion  = pyqtSignal(str)

    _SECTIONS = [
        ("Overall",     "overall"),
        ("Opening",     "opening"),
        ("Middlegame",  "middlegame"),
        ("Endgame",     "endgame"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._moveComments = []

        outerLayout = QVBoxLayout(self)
        outerLayout.setContentsMargins(0, 0, 0, 0)
        outerLayout.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(_rf("QScrollArea { border: none; background: #1e1e1e; }"))
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._inner = QWidget()
        self._innerLayout = QVBoxLayout(self._inner)
        self._innerLayout.setContentsMargins(10, 10, 10, 10)
        self._innerLayout.setSpacing(14)

        self._statusLabel = QLabel("")
        self._statusLabel.setWordWrap(True)
        self._statusLabel.setStyleSheet(_rf("font-size: 15px; color: #666666; font-style: italic;"))
        self._statusLabel.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._innerLayout.addWidget(self._statusLabel)

        self._retryBtn = QPushButton("↺  Retry")
        self._retryBtn.setFixedWidth(90)
        self._retryBtn.setVisible(False)
        self._retryBtn.setStyleSheet(_rf("""
            QPushButton {
                background: #2d5a8e; color: #ffffff;
                border: none; border-radius: 3px;
                padding: 4px 10px; font-size: 14px;
            }
            QPushButton:hover { background: #3a6fa8; }
        """))
        self._retryBtn.clicked.connect(self._onRetryClicked)
        self._innerLayout.addWidget(self._retryBtn)

        self._sectionWidgets = {}
        for title, key in self._SECTIONS:
            block = self._makeSection(title)
            self._sectionWidgets[key] = block
            self._innerLayout.addWidget(block["frame"])

        qaFrame = QFrame()
        qaFrame.setStyleSheet(_rf("QFrame { background: #252525; border-radius: 4px; }"))
        qaLayout = QVBoxLayout(qaFrame)
        qaLayout.setContentsMargins(10, 8, 10, 8)
        # The gap between the title and the content is handled by the topGap of _CollapsibleBody
        qaLayout.setSpacing(0)

        qaHeader   = _CollapsibleHeader("Ask about this game")
        self.gameQa = _GameQaWidget()
        self.gameQa.sendMessageClicked.connect(self.sendGameQuestion)
        qaBody = _CollapsibleBody(self.gameQa)

        qaLayout.addWidget(qaHeader)
        qaLayout.addWidget(qaBody)

        self._gameQaBlock = {"content": self.gameQa, "body": qaBody, "header": qaHeader, "expanded": True}
        qaHeader.clicked.connect(self._toggleGameQa)
        self._innerLayout.addWidget(qaFrame)

        self._innerLayout.addStretch()
        scroll.setWidget(self._inner)
        outerLayout.addWidget(scroll)

        self._showStatus("Coach's review will appear here after analysis.")
        self._hideSections()

    def _makeSection(self, title):
        frame = QFrame()
        frame.setStyleSheet(_rf(
            "QFrame { background: #252525; border-radius: 4px; }"
        ))
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(0)

        header = _CollapsibleHeader(title)

        textLabel = QLabel("")
        textLabel.setWordWrap(True)
        textLabel.setContentsMargins(0, 4, 0, 0)
        textLabel.setStyleSheet(_rf("font-size: 15px; color: #cccccc; line-height: 150%;"))
        textLabel.setAlignment(Qt.AlignmentFlag.AlignTop)

        collapser = _LabelCollapser(textLabel)

        layout.addWidget(header)
        layout.addWidget(textLabel)

        block = {"frame": frame, "text": textLabel, "body": collapser, "header": header, "expanded": True}
        header.clicked.connect(lambda: self._toggleSection(block))
        return block

    def _toggleSection(self, block):
        block["expanded"] = not block["expanded"]
        block["header"].setExpanded(block["expanded"])
        block["body"].setExpanded(block["expanded"])

    def _toggleGameQa(self):
        block = self._gameQaBlock
        block["expanded"] = not block["expanded"]
        block["header"].setExpanded(block["expanded"])
        block["body"].setExpanded(block["expanded"])

    def _showStatus(self, msg, color="#666666"):
        self._statusLabel.setText(msg)
        self._statusLabel.setStyleSheet(_rf(f"font-size: 15px; color: {color}; font-style: italic;"))
        self._statusLabel.setVisible(True)

    def _hideSections(self):
        for block in self._sectionWidgets.values():
            block["frame"].setVisible(False)

    def _onRetryClicked(self):
        self._retryBtn.setVisible(False)
        self.setWaiting()
        self.retryClicked.emit()

    def setWaiting(self):
        self._hideSections()
        self._retryBtn.setVisible(False)
        self._showStatus("Chess Coach is reviewing the game...", "#666666")

    def reset(self):
        """Return to the initial not-yet-analyzed screen.

        When loading a FEN, this clears the previous game's full-game review that was left over.
        """
        self._hideSections()
        self._retryBtn.setVisible(False)
        self._showStatus("Coach's review will appear here after analysis.")

    def setError(self, errMsg, canRetry=False):
        self._hideSections()
        self._showStatus(errMsg, "#c06060")
        self._retryBtn.setVisible(canRetry)

    def loadData(self, coachData):
        self._statusLabel.setVisible(False)
        self._retryBtn.setVisible(False)
        for key, block in self._sectionWidgets.items():
            text = coachData.get(key, "")
            block["text"].setText(text)
            block["frame"].setVisible(bool(text))
            block["expanded"] = True    # A new review always comes in expanded (no animation)
            block["body"].setExpanded(True, animate=False)
            block["header"].setExpanded(True, animate=False)

    ### Full-Game Q&A Public Interface ###

    def setGameQaApiKey(self, hasKey):
        self.gameQa.setApiKeyPresent(hasKey)

    def setGameQaDataAvailable(self, hasData):
        self.gameQa.setDataAvailable(hasData)

    def appendGameQaUserMessage(self, text):
        self.gameQa.appendUserMessage(text)

    def appendGameQaCoachReply(self, text):
        self.gameQa.appendCoachReply(text)

    def setGameQaError(self, errMsg):
        self.gameQa.setError(errMsg)

    def clearGameQa(self):
        self.gameQa.clear()


class AiCoachWidget(QWidget):
    """AI coach conversation block of the Analysis tab.

    - Top: (none)
    - Middle: automatic comment + conversation record (scrollable)
    - Bottom: input box + Send button
    """

    askCoachClicked  = pyqtSignal()
    sendMessageClicked = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hasApiKey    = False
        self._isAsking     = False
        self._locked       = False    # Ask Coach is disabled during a game
        self._varModeActive = False
        # False = FEN start mode: the whole game is the user's own exploration, so the "hypothetical
        # line" hint is meaningless and not shown
        self._hintAllowed   = True
        # Whether currently on a "real move" (the initial position, move 0, = False)
        self._moveAvailable = False
        # The Ask Coach button should be shown for this move (regardless of whether a key exists
        # right now)
        self._askPending    = False
        # This move already has a comment / conversation, so the input row should be shown
        self._hasConversation = False

        layout = QVBoxLayout(self)
        # The padding of the outer frame (block) is handled by the AI Coach block of MoveListPanel
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(4)

        ### Variation Mode Hint (the Comment Is About a Hypothetical Line, Not the Real Game) ###
        self._varHint = QLabel("Ask about this variation")
        self._varHint.setStyleSheet(_rf(
            "font-size: 12px; color: #ff7223; font-style: italic; background: transparent;"
        ))
        self._varHint.setVisible(False)
        layout.addWidget(self._varHint)

        ### Conversation Area (Scrollable) ###
        self._scrollArea = QScrollArea()
        self._scrollArea.setWidgetResizable(True)
        self._scrollArea.setStyleSheet(_rf("QScrollArea { border: none; background: transparent; }"))
        self._scrollArea.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._chatContainer = QWidget()
        self._chatContainer.setObjectName("coachChat")
        self._chatContainer.setStyleSheet("QWidget#coachChat { background: transparent; }")
        self._chatLayout    = QVBoxLayout(self._chatContainer)
        self._chatLayout.setContentsMargins(0, 0, 4, 0)
        self._chatLayout.setSpacing(8)
        self._chatLayout.addStretch()

        self._scrollArea.setWidget(self._chatContainer)
        self._scrollArea.viewport().setStyleSheet("background: transparent;")
        layout.addWidget(self._scrollArea, stretch=1)

        ### Initial Ask Coach Button (Shown When There Is No Comment Yet) ###
        self._btnAsk = QPushButton("Ask Coach")
        self._btnAsk.setObjectName("askCoachBtn")
        self._btnAsk.setFixedHeight(28)
        self._btnAsk.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btnAsk.clicked.connect(self.askCoachClicked)
        self._btnAsk.setVisible(False)
        layout.addWidget(self._btnAsk)

        ### Input Row (Shown Only After a Comment Exists) ###
        inputRow = QHBoxLayout()
        inputRow.setSpacing(4)

        self._inputBox = QLineEdit()
        self._inputBox.setPlaceholderText("Ask about this move...")
        self._inputBox.setFixedHeight(28)
        self._inputBox.setObjectName("coachInput")
        self._inputBox.returnPressed.connect(self._onSend)

        self._btnSend = QPushButton("Send")
        self._btnSend.setObjectName("askCoachBtn")
        self._btnSend.setFixedWidth(52)
        self._btnSend.setFixedHeight(28)
        self._btnSend.clicked.connect(self._onSend)

        inputRow.addWidget(self._inputBox)
        inputRow.addWidget(self._btnSend)

        self._inputWidget = QWidget()
        self._inputWidget.setObjectName("coachInputRow")
        self._inputWidget.setStyleSheet("QWidget#coachInputRow { background: transparent; }")
        self._inputWidget.setLayout(inputRow)
        self._inputWidget.setVisible(False)
        layout.addWidget(self._inputWidget)

        ### No API Key Hint ###
        self._noKeyLabel = QLabel(
            "Go to Settings and enter your API key to enable the AI Coach."
        )
        self._noKeyLabel.setWordWrap(True)
        self._noKeyLabel.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._noKeyLabel.setStyleSheet(_rf(
            "font-size: 14px; color: #777777; font-style: italic; background: transparent;"
        ))
        layout.addWidget(self._noKeyLabel)

        self._refresh()

    ### Internal Methods ###

    def _onSend(self):
        if self._isAsking:
            return
        text = self._inputBox.text().strip()
        if not text:
            return
        self._inputBox.clear()
        self.sendMessageClicked.emit(text)

    def _addMessage(self, text, role):
        """Add a chat message.

        role: 'coach' | 'user' | 'error' | 'thinking'
        """
        label = QLabel(text)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        if role == "coach":
            label.setStyleSheet(_rf("font-size: 15px; color: #cccccc; padding: 2px 0;"))
        elif role == "user":
            label.setStyleSheet(_rf(
                "font-size: 15px; color: #7eb8e8; padding: 2px 0;"
                "border-left: 2px solid #2d5a8e; padding-left: 6px;"
            ))
        elif role == "error":
            label.setStyleSheet(_rf("font-size: 14px; color: #c06060; padding: 2px 0;"))
        elif role == "thinking":
            label.setStyleSheet(_rf("font-size: 15px; color: #555555; font-style: italic; padding: 2px 0;"))

        self._chatLayout.insertWidget(self._chatLayout.count() - 1, label)
        from PyQt5.QtCore import QTimer
        QTimer.singleShot(50, lambda: self._scrollArea.verticalScrollBar().setValue(
            self._scrollArea.verticalScrollBar().maximum()
        ))
        return label

    def _clearChat(self):
        while self._chatLayout.count() > 1:
            item = self._chatLayout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()

    ### Public Interface ###

    def setApiKeyPresent(self, hasKey):
        self._hasApiKey = hasKey
        self._refresh()

    def _refresh(self):
        hasKey = self._hasApiKey
        self._scrollArea.setVisible(hasKey)
        self._noKeyLabel.setVisible(not hasKey)
        if not hasKey:
            self._btnAsk.setVisible(False)
            self._inputWidget.setVisible(False)
        elif not self._locked and self._moveAvailable:
            # Restore the state this move should have (_askPending / _hasConversation) immediately
            # when the key appears, instead of waiting for the next move change.
            if self._hasConversation:
                self._btnAsk.setVisible(False)
                self._inputWidget.setVisible(True)
            elif self._askPending and not self._isAsking:
                self._btnAsk.setEnabled(True)
                self._btnAsk.setVisible(True)
                self._inputWidget.setVisible(False)
        # An API key may appear or disappear halfway through variation mode (the user changes
        # Settings), so it is re-applied here too, without waiting for the next move change to sync
        self._varHint.setVisible(self._varModeActive and hasKey and self._hintAllowed)

    def setLocked(self, locked):
        """Disable Ask Coach during a game.

        During a game neither the Ask Coach button nor the input row is shown, whatever state it was
        in.
        After leaving game mode and unlocking, the next clear() / showAskButton() restores the
        normal display as usual.
        """
        self._locked = locked
        if locked:
            self._btnAsk.setVisible(False)
            self._inputWidget.setVisible(False)

    def setMoveAvailable(self, available):
        """Set whether the panel is currently on a real move.

        The initial position (move 0, no move played yet) has no move to comment on, so Ask Coach is
        always hidden on that screen.
        """
        self._moveAvailable = available
        if not available:
            self._askPending      = False
            self._hasConversation = False
            self._btnAsk.setVisible(False)
            self._inputWidget.setVisible(False)

    def showAskButton(self):
        if not self._moveAvailable:
            self._askPending = False
            return
        # Record first that "this move should have a button", even if there is currently no key or
        # it is locked; _refresh() fills it in once the key is set / unlocked
        self._askPending = True
        if not self._hasApiKey or self._locked:
            return
        self._btnAsk.setEnabled(True)
        self._btnAsk.setVisible(True)
        self._inputWidget.setVisible(False)

    def loadCache(self, cacheEntry, classification=None):
        """Restore the conversation record from the cache when the move changes.

        cacheEntry: {"autoComment": str, "history": [...], "classification": str}
        """
        self._clearChat()
        # Changed move while waiting for a reply: the new move must not inherit the "asking" state
        # and lock the input row
        self._isAsking        = False
        self._hasConversation = False
        self._askPending      = False
        if not cacheEntry:
            self.showAskButton()
            return

        self._hasConversation = True
        self._btnAsk.setVisible(False)
        self._inputWidget.setVisible(True)
        self._setInputEnabled(True)

        autoComment = cacheEntry.get("autoComment", "")
        if autoComment:
            self._addMessage(autoComment, "coach")

        for msg in cacheEntry.get("history", []):
            role = "coach" if msg["role"] == "assistant" else "user"
            self._addMessage(msg["content"], role)

    def setInitialComment(self, text, classification=None):
        self._isAsking = False
        self._clearChat()
        self._hasConversation = True
        self._askPending      = False
        self._addMessage(text, "coach")
        self._btnAsk.setVisible(False)
        self._inputWidget.setVisible(True)
        self._setInputEnabled(True)

    def appendUserMessage(self, text):
        self._addMessage(text, "user")
        self._thinkingLabel = self._addMessage("Thinking...", "thinking")
        self._setInputEnabled(False)
        self._isAsking = True

    def appendCoachReply(self, text):
        self._isAsking = False
        if hasattr(self, "_thinkingLabel") and self._thinkingLabel:
            self._thinkingLabel.deleteLater()
            self._thinkingLabel = None
        self._addMessage(text, "coach")
        self._setInputEnabled(True)

    def setAsking(self):
        self._isAsking = True
        self._btnAsk.setText("Asking...")
        self._btnAsk.setEnabled(False)

    def setError(self, errMsg):
        self._isAsking = False
        self._addMessage(errMsg, "error")
        self._setInputEnabled(True)
        if self._btnAsk.isVisible():
            self._btnAsk.setText("Ask Coach")
            self._btnAsk.setEnabled(True)

    def _setInputEnabled(self, enabled):
        self._inputBox.setEnabled(enabled)
        self._btnSend.setEnabled(enabled)

    def clear(self):
        """Reset completely when the move changes (keep nothing on screen)."""
        self._isAsking = False
        self._clearChat()
        self._askPending      = False
        self._hasConversation = False
        self._btnAsk.setVisible(False)
        self._inputWidget.setVisible(False)
        if self._hasApiKey:
            self._btnAsk.setText("Ask Coach")
            self._btnAsk.setEnabled(True)

    def setVariationMode(self, active):
        """Set variation mode for the Coach hint.

        In branch mode the Coach is usable and follows the same Ask / conversation flow as the main
        line, with just one extra small hint line on top reminding that the comment is about a
        hypothetical line, not a comment on the real game. When no API key is set, the whole Coach
        block already shows the "not configured" screen of _noKeyLabel (see _refresh()); this hint
        belongs to the situation where the Coach is usable, and must not be shown without a key,
        otherwise people would think the feature is available.
        """
        self._varModeActive = active
        self._varHint.setVisible(active and self._hasApiKey and self._hintAllowed)

    def setHintAllowed(self, allowed):
        self._hintAllowed = allowed
        self._varHint.setVisible(self._varModeActive and self._hasApiKey and allowed)


class MoveListPanel(QWidget):
    """Integrated block for the lower half of the right side.

    The tab bar switches between Analysis / Coach / Summary.
    The Analysis tab holds the move details + the AI Coach per-move comment.
    The Coach tab shows the Opening / Middlegame / Endgame / Overall review.
    """

    def __init__(self, onMoveSelected=None, parent=None):
        super().__init__(parent)
        self._activeTab      = "analysis"
        self._onMoveSelected = onMoveSelected

        outerLayout = QVBoxLayout(self)
        outerLayout.setContentsMargins(0, 0, 0, 0)
        outerLayout.setSpacing(0)

        ### Tab Bar ###
        tabBar = QWidget()
        tabBar.setFixedHeight(32)
        tabBar.setStyleSheet(_rf("background-color: #1a1a1a;"))
        tabBarLayout = QHBoxLayout(tabBar)
        tabBarLayout.setContentsMargins(4, 0, 4, 0)
        tabBarLayout.setSpacing(0)

        self._btnAnalysis = self._makeTabBtn("Analysis")
        self._btnCoach    = self._makeTabBtn("Coach")
        self._btnSummary  = self._makeTabBtn("Summary")
        self._btnAnalysis.clicked.connect(lambda: self._switchTab("analysis"))
        self._btnCoach.clicked.connect(lambda:    self._switchTab("coach"))
        self._btnSummary.clicked.connect(lambda:  self._switchTab("summary"))

        tabBarLayout.addWidget(self._btnAnalysis)
        tabBarLayout.addWidget(self._btnCoach)
        tabBarLayout.addWidget(self._btnSummary)
        tabBarLayout.addStretch()

        ### Content Stack ###
        self._stack = QStackedWidget()
        self._stack.setStyleSheet(_rf("background-color: #1e1e1e;"))

        ### Page 0: Analysis ###
        analysisPage       = QWidget()
        analysisPageLayout = QVBoxLayout(analysisPage)
        analysisPageLayout.setContentsMargins(0, 0, 0, 0)
        analysisPageLayout.setSpacing(0)

        self.moveDetail = MoveDetailWidget()

        self.labelOpening = QLabel("")
        self.labelOpening.setStyleSheet(_rf(
            "font-size: 16px; color: #aaaaaa; font-style: italic; padding: 2px 4px;"
        ))
        self.labelOpening.setWordWrap(True)

        self.aiCoach = AiCoachWidget()
        self.aiCoach.setMinimumHeight(80)

        # AI Coach area: the same #252525 block as the Coach page (the title row is inside the
        # block, and it is collapsible), with left and right margins aligned with the engine
        # suggestion block above. It is only shown when on a "real move" (main line / branch
        # analysis finished / FEN root position finished) and the whole area is hidden otherwise.
        # The collapsed state is kept during the same run; when collapsed the block shrinks to just
        # the title row, and the extra space stays at the very bottom instead of leaving a big blank
        # area inside the block.
        self._coachExpanded = True
        self._coachHeader = _CollapsibleHeader("AI Coach")
        self._coachHeader.clicked.connect(self._toggleCoachSection)

        coachBlock, coachInner = _makeBlock(margins=(10, 8, 10, 8))
        coachInner.setSpacing(0)
        self._coachBody = _CollapsibleBody(self.aiCoach, fill=True)
        self._coachBody.settled.connect(self._onCoachBodySettled)
        coachInner.addWidget(self._coachHeader)
        coachInner.addWidget(self._coachBody, stretch=1)

        self._coachSection = QWidget()
        coachSectionLayout = QVBoxLayout(self._coachSection)
        coachSectionLayout.setContentsMargins(6, 6, 6, 6)
        coachSectionLayout.setSpacing(0)
        coachSectionLayout.addWidget(coachBlock)
        self._coachSection.setVisible(False)

        analysisPageLayout.addWidget(self.labelOpening)
        analysisPageLayout.addWidget(self.moveDetail)
        analysisPageLayout.addWidget(self._coachSection, stretch=1)
        analysisPageLayout.addStretch(0)
        self._analysisLayout = analysisPageLayout
        self._idxCoachSection = analysisPageLayout.count() - 2
        self._idxSpacer       = analysisPageLayout.count() - 1

        ### Page 1: Coach ###
        self.coachReviewWidget = CoachReviewWidget()

        ### Page 2: Summary ###
        self.summaryWidget = SummaryWidget()

        self._stack.addWidget(analysisPage)
        self._stack.addWidget(self.coachReviewWidget)
        self._stack.addWidget(self.summaryWidget)

        outerLayout.addWidget(tabBar)
        outerLayout.addWidget(self._stack)

        self._switchTab("analysis")

    def _toggleCoachSection(self):
        self._coachExpanded = not self._coachExpanded
        self._coachHeader.setExpanded(self._coachExpanded)
        if not self._coachExpanded:
            # Collapsing: hand the remaining space to the blank at the bottom from the start, so the
            # block's height follows the content as it shrinks. Switching only after the animation
            # would leave the block at its old size until the end and then jerk to the title row.
            # The block's sizeHint at this moment equals its previous height, so nothing jumps.
            self._setCoachStretch(False)
        self._coachBody.setExpanded(self._coachExpanded)

    def _setCoachStretch(self, fillSpace):
        # Expanded (stable): the block takes the remaining space; collapsed or animating: the block
        # only takes the content height, and the remaining space goes to the blank at the very
        # bottom
        self._analysisLayout.setStretch(self._idxCoachSection, 1 if fillSpace else 0)
        self._analysisLayout.setStretch(self._idxSpacer,       0 if fillSpace else 1)

    def _onCoachBodySettled(self, expanded):
        # During the expand animation keep "follow the content height", and only let the block take
        # the remaining space again once it has finished (the content height at that moment = the
        # height before collapsing, so switching causes no jump)
        self._setCoachStretch(expanded)

    def _setCoachSectionVisible(self, visible):
        self._coachSection.setVisible(bool(visible))

    def _makeTabBtn(self, text):
        btn = QPushButton(text)
        btn.setFlat(True)
        btn.setFixedHeight(32)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        return btn

    def _switchTab(self, tab):
        self._activeTab = tab
        idx = {"analysis": 0, "coach": 1, "summary": 2}.get(tab, 0)
        self._stack.setCurrentIndex(idx)
        self._updateTabStyle()

    def _updateTabStyle(self):
        activeStyle = (
            "QPushButton {"
            "  color: #dddddd; font-size: 16px; border: none;"
            "  border-bottom: 2px solid #2196F3;"
            "  background: transparent; padding: 0 12px;"
            "}"
        )
        inactiveStyle = (
            "QPushButton {"
            "  color: #666666; font-size: 16px; border: none;"
            "  border-bottom: 2px solid transparent;"
            "  background: transparent; padding: 0 12px;"
            "}"
            "QPushButton:hover { color: #aaaaaa; }"
        )
        for btn, name in (
            (self._btnAnalysis, "analysis"),
            (self._btnCoach,    "coach"),
            (self._btnSummary,  "summary"),
        ):
            btn.setStyleSheet(_rf(activeStyle if self._activeTab == name else inactiveStyle))

    ### Public Interface ###

    def loadResults(self, results):
        self.summaryWidget.loadResults(results)
        self.coachReviewWidget.clearGameQa()
        self.coachReviewWidget.setGameQaDataAvailable(bool(results))

    def loadMove(self, result, cacheEntry=None, preFen=None):
        """Show the details of a move.

        preFen: FEN of the position before this move, used to convert the engine suggestions from
        UCI to SAN (UCI is shown if it is not given).
        """
        self.moveDetail.loadMove(result, preFen=preFen)
        self.labelOpening.setText(result.get("opening") or "")
        self._setCoachSectionVisible(True)
        # Main line: not a hypothetical line, so "Ask about this variation" is not shown
        self.aiCoach.setVariationMode(False)
        self.aiCoach.setMoveAvailable(True)
        if cacheEntry:
            self.aiCoach.loadCache(cacheEntry, result.get("classification"))
        else:
            self.aiCoach.clear()
            self.aiCoach.showAskButton()

    def clearDetail(self):
        self.moveDetail.clear()
        self.labelOpening.setText("")
        self._setCoachSectionVisible(False)
        self.aiCoach.clear()
        self.aiCoach.setVariationMode(False)
        self.aiCoach.setMoveAvailable(False)    # The initial position (move 0) never shows Ask Coach

    def setApiKeyPresent(self, hasKey):
        self.aiCoach.setApiKeyPresent(hasKey)
        self.coachReviewWidget.setGameQaApiKey(hasKey)

    def showAskButton(self):
        self.aiCoach.showAskButton()

    def setCoachWaiting(self):
        self.coachReviewWidget.setWaiting()

    def setCoachReviewResult(self, coachData):
        self.coachReviewWidget.loadData(coachData)

    def setCoachReviewError(self, errMsg, canRetry=False):
        self.coachReviewWidget.setError(errMsg, canRetry)

    def connectCoachRetry(self, slot):
        self.coachReviewWidget.retryClicked.connect(slot)

    def connectSendGameQuestion(self, slot):
        self.coachReviewWidget.sendGameQuestion.connect(slot)

    def appendGameQaUserMessage(self, text):
        self.coachReviewWidget.appendGameQaUserMessage(text)

    def appendGameQaCoachReply(self, text):
        self.coachReviewWidget.appendGameQaCoachReply(text)

    def setGameQaError(self, errMsg):
        self.coachReviewWidget.setGameQaError(errMsg)

    def setMoveAsking(self):
        self.aiCoach.setAsking()

    def setInitialComment(self, text, classification=None):
        self.aiCoach.setInitialComment(text, classification)

    def appendUserMessage(self, text):
        self.aiCoach.appendUserMessage(text)

    def appendCoachReply(self, text):
        self.aiCoach.appendCoachReply(text)

    def setMoveError(self, errMsg):
        self.aiCoach.setError(errMsg)

    def connectAskCoach(self, slot):
        self.aiCoach.askCoachClicked.connect(slot)

    def connectSendMessage(self, slot):
        self.aiCoach.sendMessageClicked.connect(slot)

    def switchToAnalysis(self):
        self._switchTab("analysis")

    ### Variation Mode Interface ###

    def _loadVarCoach(self, node):
        self._setCoachSectionVisible(node is not None)
        self.aiCoach.setVariationMode(True)
        self.aiCoach.setMoveAvailable(node is not None)
        cacheEntry = node.coachCache if node is not None else None
        if cacheEntry:
            classification = cacheEntry.get("classification")
            self.aiCoach.loadCache(cacheEntry, classification)
        else:
            self.aiCoach.clear()
            self.aiCoach.showAskButton()

    def showVarLoading(self, moveSan="", opening=None, node=None):
        self._switchTab("analysis")
        self.labelOpening.setText(opening or "")
        self.moveDetail.loadVarMove(None, moveSan, loading=True, node=node)
        self._setCoachSectionVisible(False)
        # showVarLoading only happens for a "newly created node" (there is no engine result yet, and
        # it cannot have a coachCache either), so the Ask button is not shown for now, to avoid
        # clicking it before the analysis finishes with no reaction
        self.aiCoach.setVariationMode(True)
        self.aiCoach.clear()

    def showVarMove(self, result, moveSan, opening=None, node=None):
        self.labelOpening.setText(opening or "")
        self.moveDetail.loadVarMove(result, moveSan, loading=False, node=node)
        self._loadVarCoach(node)

    def showVarError(self, msg):
        self.moveDetail.loadVarError(msg)
        self._setCoachSectionVisible(False)

    def showPlayHidden(self, moveSan, node=None):
        """Replace the showVarLoading / showVarMove calls when "live analysis" is off during a game."""
        self.moveDetail.loadPlayHiddenMove(moveSan, node)
        self._setCoachSectionVisible(False)
        self.aiCoach.clear()

    def setAiCoachLocked(self, locked):
        self.aiCoach.setLocked(locked)

    def exitVarMode(self):
        self.moveDetail.clear()
        self._setCoachSectionVisible(False)
        self.aiCoach.clear()
        self.aiCoach.setVariationMode(False)

    ### FEN Start (Custom Start Position) Interface ###

    def setFenRootMode(self, active):
        self.aiCoach.setHintAllowed(not active)

    def clearCoachReview(self):
        self.coachReviewWidget.reset()

    def showRootPosition(self, result, whiteToMove, status="done", message="", node=None):
        """Show the panel for the FEN root position (no move played yet).

        It shows the side-to-move win rate and the engine suggestions.

        status: loading / done / error / over / skipped.
        Ask Coach is only enabled when the analysis is finished (done) and a node is given (the node
        only needs the .coachCache field).
        """
        self._switchTab("analysis")
        self.labelOpening.setText("")
        self.moveDetail.loadRootPosition(result, whiteToMove, status, message)
        if status == "done" and node is not None:
            self._loadVarCoach(node)
        else:
            self._setCoachSectionVisible(False)
            self.aiCoach.clear()
            self.aiCoach.setMoveAvailable(False)

    def connectVarMovePicked(self, slot):
        # Q1: the varMovePicked signal was removed; this method is kept empty so callers do not
        # raise errors
        pass


class _MainMoveButton(QPushButton):
    """Cell of the main-line Moves list.

    The move is on the left (classification color) and the win-rate loss is light gray in a fixed
    column, right-aligned to its right edge. The column edge = left padding + widest possible move +
    gap + loss text width, so all numbers line up while staying close to the move.
    """
    LOSS_COLOR = QColor("#8a8a8a")
    LEFT_PAD   = 4      # Must match the left padding of MoveListWidget._cellStyle
    GAP        = 10     # Gap between the longest move and the loss column
    RIGHT_PAD  = 4
    # The longest SAN cases: full-square disambiguation + capture + mate, capture promotion + mate,
    # long castling + check
    _SAN_SAMPLES = ("Qa1xb2#", "exd8=Q#", "Nb1xd2+", "O-O-O+")
    _LOSS_SAMPLE = "-88.8%"
    _colCache    = {}
    BADGE_W      = 22    # Width of the branch badge zone (same as _VarMoveButton)

    branchClicked = pyqtSignal()

    def __init__(self, san, lossText="", branchCount=0, parent=None):
        super().__init__(san, parent)
        self._lossText    = lossText
        # Number of saved branches forking after this move (0 = no badge drawn)
        self._branchCount = branchCount

    def mousePressEvent(self, event):
        if self._branchCount and event.x() >= self.width() - self.BADGE_W:
            self.branchClicked.emit()
            return
        super().mousePressEvent(event)

    def _lossRightX(self):
        key = (self.font().key(), _MOVE_NOTATION)
        x = self._colCache.get(key)
        if x is None:
            fm   = self.fontMetrics()
            sanW = max(fm.horizontalAdvance(_fmtMoveSan(t, "white")) for t in self._SAN_SAMPLES)
            x = self.LEFT_PAD + sanW + self.GAP + fm.horizontalAdvance(self._LOSS_SAMPLE)
            self._colCache[key] = x
        return x

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._lossText and not self._branchCount:
            return
        badgeW  = self.BADGE_W if self._branchCount else 0
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._lossText:
            right = min(self._lossRightX(), self.width() - badgeW - self.RIGHT_PAD)
            painter.setPen(self.LOSS_COLOR)
            painter.drawText(QRect(0, 0, right, self.height()),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                             self._lossText)
        if self._branchCount:
            # The badge is drawn like in _VarMoveButton: a thin line separates a small block on the
            # right, with an orange number
            zoneX = self.width() - badgeW
            pen = QPen(QColor("#4a4a4a"))
            pen.setWidth(1)
            painter.setPen(pen)
            painter.drawLine(zoneX, 5, zoneX, self.height() - 5)
            painter.setPen(QPen(QColor("#ff7223")))
            f = painter.font()
            f.setPointSize(max(f.pointSize() - 1, 7))
            f.setBold(True)
            painter.setFont(f)
            painter.drawText(QRect(zoneX, 0, badgeW, self.height()),
                             Qt.AlignmentFlag.AlignCenter, str(self._branchCount))
        painter.end()


class _VarMoveButton(QPushButton):
    """Move button used by the variation list. A normal click jumps to this move.

    When several continuation lines follow this move, the branch count is drawn in a small fixed
    zone at the button's right end (separated by a thin line) instead of a separate badge widget,
    which would read as a separate element. Only a click inside that zone opens the branch menu.
    """
    BADGE_W = 22

    branchClicked = pyqtSignal()

    def __init__(self, mainText, branchCount=0, parent=None):
        super().__init__(mainText, parent)
        self._branchCount = branchCount

    def mousePressEvent(self, event):
        if self._branchCount and event.x() >= self.width() - self.BADGE_W:
            self.branchClicked.emit()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._branchCount:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        zoneX = self.width() - self.BADGE_W
        pen = QPen(QColor("#4a4a4a"))
        pen.setWidth(1)
        painter.setPen(pen)
        painter.drawLine(zoneX, 5, zoneX, self.height() - 5)
        painter.setPen(QPen(QColor("#ff7223")))
        f = painter.font()
        f.setPointSize(max(f.pointSize() - 1, 7))
        f.setBold(True)
        painter.setFont(f)
        painter.drawText(
            QRect(zoneX, 0, self.BADGE_W, self.height()),
            Qt.AlignmentFlag.AlignCenter, str(self._branchCount),
        )


class MoveListWidget(QWidget):
    """Move list shown in two columns (White left, Black right), every cell clickable to select."""

    backToMainLine  = pyqtSignal()        # Triggered by clicking the breadcrumb bar
    varMoveJump     = pyqtSignal(int)     # Click a variation move; emits the node path index
    # Clicking Start position at the top during a game (the list in variation mode)
    varStartClicked = pyqtSignal()
    # A different line was chosen in the branch badge popover: (node, childIndex)
    varBranchSwitch = pyqtSignal(object, int)
    # A saved branch was chosen in the main-line badge popover: (fork index (-1 = start position),
    # which one)
    mainBranchSelected = pyqtSignal(int, int)

    _CELL_H = 22
    _NUM_W  = 28

    def __init__(self, onMoveSelected=None, parent=None):
        super().__init__(parent)
        self.onMoveSelected    = onMoveSelected
        self.results           = []
        self._buttons          = []
        self._selectedIndex    = -1
        self._varMode          = False
        self._currentVarNodes  = []
        self._playModeActive   = False # True while a game is in progress (not ended)
        # Saved branches {fork index: [root VarNode, ...]}: a reference to the same dict that
        # MainWindow holds (read-only). Number badges are drawn next to main-line moves from it;
        # index = -1 is the start position, which has no corresponding move, so an extra row is
        # added at the top of the list
        self._mainBranches     = {}
        self._startBtn         = None
        # Start position row in variation mode: only present for games started from the start
        # position (not for ordinary branches)
        # Whether to draw this row (set by MainWindow when entering / leaving a game)
        self._varStartRow      = False
        self._varStartBtn      = None
        self._varAtStart       = False

        outerLayout = QVBoxLayout(self)
        outerLayout.setContentsMargins(0, 0, 0, 0)
        outerLayout.setSpacing(0)

        self._breadcrumbBar = QWidget()
        self._breadcrumbBar.setFixedHeight(46)
        self._breadcrumbBar.setVisible(False)
        self._breadcrumbBar.setCursor(Qt.CursorShape.PointingHandCursor)
        self._breadcrumbBar.setStyleSheet(_rf(
            "QWidget { background-color: #1e1e1e; border-left: 3px solid #ff7223; }"
        ))
        self._breadcrumbBar.mousePressEvent = self._onBreadcrumbClicked
        bcLayout = QVBoxLayout(self._breadcrumbBar)
        bcLayout.setContentsMargins(10, 6, 8, 6)
        bcLayout.setSpacing(2)
        self._bcMainLine = QLabel("◀ [ESC] Back to Main Line")
        self._bcMainLine.setStyleSheet(_rf(
            "color: #ff7223; font-size: 15px; font-weight: bold; background: transparent; border: none;"
        ))
        self._bcForkLabel = QLabel("")
        self._bcForkLabel.setStyleSheet(_rf(
            "color: #666666; font-size: 14px; background: transparent; border: none;"
        ))
        bcLayout.addWidget(self._bcMainLine)
        bcLayout.addWidget(self._bcForkLabel)
        outerLayout.addWidget(self._breadcrumbBar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(_rf("background: #1e1e1e; border: none;"))
        self._inner = QWidget()
        self._inner.setStyleSheet(_rf("background: #1e1e1e;"))
        self._grid = QGridLayout(self._inner)
        self._grid.setContentsMargins(2, 2, 2, 2)
        self._grid.setSpacing(1)
        self._grid.setColumnStretch(1, 1)
        self._grid.setColumnStretch(2, 1)
        scroll.setWidget(self._inner)
        outerLayout.addWidget(scroll)
        self._scroll = scroll

    ### Main-Line Mode ###

    def setBranchStore(self, store):
        """Attach the saved-branches dict of MainWindow.

        It is a reference to the same object, whose content is maintained by MainWindow.
        """
        self._mainBranches = store

    def loadResults(self, results):
        self.results        = results
        self._selectedIndex = -1
        self._varMode       = False
        self._breadcrumbBar.setVisible(False)
        self._clearGrid()
        self._buttons = [None] * len(results)

        rows = []
        i = 0
        while i < len(results):
            r = results[i]
            if r["color"] == "white":
                bIdx = i + 1 if (i + 1 < len(results) and results[i+1]["color"] == "black") else None
                rows.append((r["moveNumber"], i, bIdx))
                i += 2 if bIdx is not None else 1
            else:
                rows.append((r["moveNumber"], None, i))
                i += 1

        # A fixed "Start position" row at the top: clicking it returns to the initial start board
        # (empty board or FEN position); it exists even when no game is loaded. Saved branches
        # forking from the start position have no main-line move to carry a badge, so the badge goes
        # on this row. loadResults() resets _selectedIndex to -1, so it starts highlighted.
        rowOffset  = 1
        startRoots = self._mainBranches.get(-1, [])
        startBtn = _VarMoveButton("Start position", branchCount=len(startRoots))
        startBtn.setFixedHeight(self._CELL_H)
        startBtn.setFlat(True)
        startBtn.setCursor(Qt.CursorShape.PointingHandCursor)
        startBtn.setStyleSheet(_rf(self._varCellStyle(None, True, len(startRoots))))
        startBtn.clicked.connect(lambda _=False: self._onCellClicked(-1))
        startBtn.branchClicked.connect(lambda b=startBtn: self._showMainBranchMenu(-1, b))
        self._grid.addWidget(startBtn, 0, 0, 1, 3)
        self._startBtn = startBtn

        for row, (moveNum, wIdx, bIdx) in enumerate(rows):
            row += rowOffset
            numLbl = QLabel(f"{moveNum}.")
            numLbl.setFixedWidth(self._NUM_W)
            numLbl.setFixedHeight(self._CELL_H)
            numLbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            numLbl.setStyleSheet(_rf("color: #555555; font-size: 14px;"))
            self._grid.addWidget(numLbl, row, 0)
            for col, idx in ((1, wIdx), (2, bIdx)):
                if idx is None:
                    ph = QLabel("")
                    ph.setFixedHeight(self._CELL_H)
                    self._grid.addWidget(ph, row, col)
                    continue
                r   = results[idx]
                branchCount = len(self._mainBranches.get(idx, []))
                btn = _MainMoveButton(*self._splitLabel(r), branchCount=branchCount)
                btn.setFixedHeight(self._CELL_H)
                btn.setFlat(True)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setStyleSheet(_rf(self._mainCellStyle(r["classification"], False, branchCount)))
                btn.clicked.connect(lambda _, ix=idx: self._onCellClicked(ix))
                btn.branchClicked.connect(lambda ix=idx, b=btn: self._showMainBranchMenu(ix, b))
                self._buttons[idx] = btn
                self._grid.addWidget(btn, row, col)

        self._grid.setRowStretch(len(rows) + rowOffset, 1)

    def selectMove(self, index):
        if index == self._selectedIndex:
            return
        self._setHighlight(self._selectedIndex, False)
        self._selectedIndex = index
        self._setHighlight(index, True)
        self._scrollToIndex(index)

    ### Variation Mode ###

    def showVariation(self, varNodes, forkMoveSan, fenRoot=False):
        """Switch to variation display mode.

        While a game is in progress (not ended) the breadcrumb row stays hidden, see
        setPlayModeActive(). With fenRoot=True the text becomes "back to the FEN start position".
        """
        self._varMode = True
        self._varAtStart = False
        self._breadcrumbBar.setVisible(not self._playModeActive)
        if fenRoot:
            self._bcMainLine.setText("◀ [ESC] Back to FEN position")
            self._bcForkLabel.setText("Custom start position")
        else:
            self._bcMainLine.setText("◀ [ESC] Back to Main Line")
            self._bcForkLabel.setText(f"Branching from {forkMoveSan}" if forkMoveSan else "")
        self._renderVarNodes(varNodes)

    def setPlayModeActive(self, active):
        """Set whether a game is in progress (not ended).

        While True, the "◄ [ESC] Back to Main Line" breadcrumb is hidden and clicking it no longer
        emits backToMainLine: ESC during a game is redirected to Exit game (with confirmation), so
        the UI must not offer a way around that confirmation.
        """
        self._playModeActive = active
        if self._varMode:
            self._breadcrumbBar.setVisible(not active)

    def setVarStartRow(self, show):
        """Set whether the variation-mode list has a Start position row at the top.

        Only games started from the start position use it. It only sets the flag, which takes effect
        on the next render (showVariation / updateVarNodes).
        """
        self._varStartRow = bool(show)
        if not show:
            self._varAtStart = False

    def _styleVarStart(self):
        if self._varStartBtn is not None:
            self._varStartBtn.setStyleSheet(_rf(self._varCellStyle(None, self._varAtStart, 0)))

    def selectVarStart(self):
        """Show the start position as selected.

        Start position is highlighted, all moves are un-highlighted, and the list scrolls to the
        top.
        """
        if not self._varMode:
            return
        self._varAtStart = True
        self._styleVarStart()
        for i, node in enumerate(self._currentVarNodes):
            btn = self._buttons[i] if i < len(self._buttons) else None
            if btn is None:
                continue
            c = node.result["classification"] if node.result else None
            btn.setStyleSheet(_rf(self._varCellStyle(c, False, getattr(btn, "_branchCount", 0))))
        self._scroll.verticalScrollBar().setValue(0)

    def _onBreadcrumbClicked(self, event):
        if not self._playModeActive:
            self.backToMainLine.emit()

    def updateVarNodes(self, varNodes):
        if self._varMode:
            self._renderVarNodes(varNodes)

    def selectVarMove(self, varNode):
        if not self._varMode:
            return
        self._varAtStart = False
        self._styleVarStart()
        for i, node in enumerate(self._currentVarNodes):
            if i >= len(self._buttons) or self._buttons[i] is None:
                continue
            btn      = self._buttons[i]
            selected = (node is varNode)
            c        = node.result["classification"] if node.result else None
            btn.setText(_fmtMoveSan(node.moveSan, _colorFromFen(node.fen)))
            branchCount = getattr(btn, "_branchCount", 0)
            btn.setStyleSheet(_rf(self._varCellStyle(c, selected, branchCount)))
            if selected:
                self._scroll.ensureWidgetVisible(btn)

    def showMainLine(self, results=None):
        self._varMode = False
        self._currentVarNodes = []
        self._breadcrumbBar.setVisible(False)
        if results is not None:
            self.loadResults(results)
        else:
            self.loadResults(self.results)

    def _renderVarNodes(self, varNodes):
        self._currentVarNodes = varNodes
        self._clearGrid()

        # Derive the move number from the position after the move: the turn has switched, so the
        # mover is not board.turn, and fullmove_number only increases after Black moves (for Black's
        # move subtract 1 to get the pre-move number).
        nodeInfos = []
        for node in varNodes:
            board    = chess.Board(node.fen)
            movedBy  = not board.turn
            moveNum  = board.fullmove_number
            if movedBy == chess.BLACK:
                moveNum -= 1
            nodeInfos.append((moveNum, movedBy))

        # Pair the moves into rows (White move + Black move); a branch may start with Black to move
        rows = []
        i    = 0
        while i < len(nodeInfos):
            moveNum, color = nodeInfos[i]
            if color == chess.WHITE:
                j    = i + 1
                bIdx = j if (j < len(nodeInfos) and nodeInfos[j][1] == chess.BLACK) else None
                rows.append((moveNum, i, bIdx))
                i += 2 if bIdx is not None else 1
            else:
                rows.append((moveNum, None, i))
                i += 1

        self._buttons = [None] * len(varNodes)

        rowOffset = 0
        self._varStartBtn = None
        if self._varStartRow:
            rowOffset = 1
            startBtn = _VarMoveButton("Start position")
            startBtn.setFixedHeight(self._CELL_H)
            startBtn.setFlat(True)
            startBtn.setCursor(Qt.CursorShape.PointingHandCursor)
            startBtn.setStyleSheet(_rf(self._varCellStyle(None, self._varAtStart, 0)))
            startBtn.clicked.connect(lambda _=False: self.varStartClicked.emit())
            self._grid.addWidget(startBtn, 0, 0, 1, 3)
            self._varStartBtn = startBtn

        for row, (moveNum, wIdx, bIdx) in enumerate(rows):
            row += rowOffset
            numLbl = QLabel(f"{moveNum}.")
            numLbl.setFixedWidth(self._NUM_W)
            numLbl.setFixedHeight(self._CELL_H)
            numLbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            numLbl.setStyleSheet(_rf("color: #555555; font-size: 14px;"))
            self._grid.addWidget(numLbl, row, 0)
            for col, idx in ((1, wIdx), (2, bIdx)):
                if idx is None:
                    ph = QLabel("")
                    ph.setFixedHeight(self._CELL_H)
                    self._grid.addWidget(ph, row, col)
                    continue
                node = varNodes[idx]
                # While result has not come back (a regular branch being analyzed, or live analysis
                # off in a game), do not apply the green of "Good" by default: CLASSIFICATION_COLORS
                # already has a safe white default for None, so it shows as neutral plain text and
                # cannot mislead into "analyzed as Good"
                c    = node.result["classification"] if node.result else None
                branchCount = len(node.children) if len(node.children) > 1 else 0
                shownSan    = _fmtMoveSan(node.moveSan, _colorFromFen(node.fen))
                btn  = _VarMoveButton(shownSan, branchCount=branchCount)
                btn.setFixedHeight(self._CELL_H)
                btn.setFlat(True)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setStyleSheet(_rf(self._varCellStyle(c, False, branchCount)))
                btn.clicked.connect(lambda _, ix=idx: self.varMoveJump.emit(ix))
                btn.branchClicked.connect(lambda n=node, b=btn: self._showBranchMenu(n, b))
                self._buttons[idx] = btn
                self._grid.addWidget(btn, row, col)

        self._grid.setRowStretch(len(rows) + rowOffset, 1)

    ### Branch Switch Popover ###

    def _showBranchMenu(self, node, anchorBtn):
        """Show the popover for the branch badge.

        It lists all continuation lines under node, and choosing one switches to it.

        No numbering is used (it has no real purpose, since the list order itself carries no
        ranking); the currently selected line gets a ● placed first instead, which is harder to
        overlook than putting it at the end of the sentence.
        """
        menu = QMenu(self)
        styleMenu(menu, "dot")
        # The title row is a QLabel in a QWidgetAction: it is not a regular menu item, so it is not
        # highlighted on mouse hover; the label has its own opaque background, which also covers the
        # highlight when keyboard navigation selects it
        headerLabel = QLabel("CONTINUE WITH")
        headerLabel.setStyleSheet(
            "background-color: #252525; color: #777777; font-size: 10px; padding: 6px 14px 4px 12px;"
        )
        headerLabel.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        header = QWidgetAction(menu)
        header.setDefaultWidget(headerLabel)
        menu.addAction(header)
        group = QActionGroup(menu)
        group.setExclusive(True)
        for i, child in enumerate(node.children):
            san = _fmtMoveSan(child.moveSan, _colorFromFen(child.fen))
            winp = child.result.get("winpAfter") if child.result else None
            # Qt automatically right-aligns the text after "\t" (it used to be a parenthesis
            # appended after the move)
            tail = f"Win {winp*100:.1f}%" if winp is not None else "analyzing…"
            action = menu.addAction(f"{san}\t{tail}")
            action.setCheckable(True)
            action.setChecked(i == node.selectedChild)    # Currently selected line: blue ●
            group.addAction(action)
            action.triggered.connect(lambda checked=False, ci=i: self.varBranchSwitch.emit(node, ci))
        menu.exec_(anchorBtn.mapToGlobal(anchorBtn.rect().bottomLeft()))

    def _showMainBranchMenu(self, forkIndex, anchorBtn):
        """Show the badge popover next to a main-line move (or on the Start position row).

        It lists all saved branches forking from this position (explored by the user and from
        games), and choosing one returns to the fork point and enters that branch.
        """
        roots = self._mainBranches.get(forkIndex, [])
        if not roots:
            return
        menu = QMenu(self)
        styleMenu(menu, "dot")
        headerLabel = QLabel("BRANCHES")
        headerLabel.setStyleSheet(
            "background-color: #252525; color: #777777; font-size: 10px; padding: 6px 14px 4px 12px;"
        )
        headerLabel.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        header = QWidgetAction(menu)
        header.setDefaultWidget(headerLabel)
        menu.addAction(header)
        for i, root in enumerate(roots):
            san = _fmtMoveSan(root.moveSan, _colorFromFen(root.fen))
            if root.gameHeaders is not None:
                # A game line: the win rate of the first move cannot represent the whole game, so it
                # is not shown
                tail = "game"
            else:
                winp = root.result.get("winpAfter") if root.result else None
                tail = f"Win {winp*100:.1f}%" if winp is not None else "analyzing…"
            action = menu.addAction(f"{san}\t{tail}")
            action.triggered.connect(
                lambda checked=False, ri=i: self.mainBranchSelected.emit(forkIndex, ri))
        menu.exec_(anchorBtn.mapToGlobal(anchorBtn.rect().bottomLeft()))

    ### Internal Methods ###

    def _clearGrid(self):
        """Synchronously clear all widgets in the grid (no deleteLater, to avoid leftovers)."""
        # Removed together below; the Start position row of every mode is rebuilt on render
        self._startBtn = None
        self._varStartBtn = None
        while self._grid.count():
            item = self._grid.takeAt(0)
            w    = item.widget()
            if w:
                # hide() first: a widget just added to a layout has a pending "show on the next
                # event-loop round"; if the set is redrawn before that (in a game a move and its
                # analysis result often arrive back to back), setParent(None) turns the old widget
                # into a parentless window and the pending show displays it as a flashing stray
                # window. hide() marks it explicitly hidden.
                w.hide()
                w.setParent(None)

    def _onCellClicked(self, index):
        self._setHighlight(self._selectedIndex, False)
        self._selectedIndex = index
        self._setHighlight(index, True)
        if self.onMoveSelected:
            self.onMoveSelected(index)

    def _setHighlight(self, index, selected):
        if self._varMode:
            return    # In variation mode selectVarMove manages this centrally
        if index == -1:
            if self._startBtn is not None:
                self._startBtn.setStyleSheet(_rf(self._varCellStyle(
                    None, selected, len(self._mainBranches.get(-1, [])))))
            return
        if index < 0 or index >= len(self._buttons):
            return
        btn = self._buttons[index]
        if btn is None:
            return
        r = self.results[index]
        btn.setStyleSheet(_rf(self._mainCellStyle(
            r["classification"], selected, len(self._mainBranches.get(index, [])))))

    def _scrollToIndex(self, index):
        if index == -1:
            self._scroll.verticalScrollBar().setValue(0)
            return
        if index < 0 or index >= len(self._buttons):
            return
        btn = self._buttons[index]
        if btn:
            self._scroll.ensureWidgetVisible(btn)

    def _splitLabel(self, r):
        """Return (move text, win-rate loss text).

        The loss text is empty for Book moves and moves without a loss.
        """
        shownSan = _fmtMoveSan(r["moveSan"], r["color"])
        if r["classification"] not in _WINP_LOSS_CLASSES or r["winpLoss"] <= 0:
            return shownSan, ""
        return shownSan, f"-{r['winpLoss']*100:.1f}%"

    def _cellStyle(self, classification, selected):
        color = CLASSIFICATION_COLORS.get(classification, "#ffffff")
        bg    = "#2a3a4a" if selected else "transparent"
        return (
            f"QPushButton {{"
            f"  color: {color}; font-size: 11px;"
            f"  background: {bg}; border: none;"
            f"  text-align: left; padding: 0 4px;"
            f"}}"
            f"QPushButton:hover {{ background: #252525; }}"
        )

    def _mainCellStyle(self, classification, selected, branchCount):
        """Return the style of a main-line cell.

        When the move has saved branches next to it, an extra block is left on the right for the
        badge, so it does not overlap the win-rate loss text.
        """
        style = self._cellStyle(classification, selected)
        if branchCount:
            style = style.replace(
                "padding: 0 4px;",
                f"padding: 0 {_MainMoveButton.BADGE_W + 2}px 0 4px;",
            )
        return style

    def _varCellStyle(self, classification, selected, branchCount):
        """Return the style of a variation cell.

        Same as _cellStyle, but if there are several branches after this move, an extra block is
        left on the right for the space where _VarMoveButton draws the branch badge itself, so the
        move text does not overlap the badge.
        """
        style = self._cellStyle(classification, selected)
        if branchCount:
            style = style.replace(
                "padding: 0 4px;",
                f"padding: 0 {_VarMoveButton.BADGE_W + 2}px 0 4px;",
            )
        return style


### Win Probability Chart Widget ###
def _sideFillPoly(pts, midY, above):
    """Build the filled polygon between the polyline and the midline.

    above=True is the side above the midline; False is the side below.

    Where the polyline crosses the midline, it is cut at the intersection. Simply clamping the y of
    every point onto the midline is not enough: when two points sit on opposite sides of the
    midline, the fill edge would be drawn straight from "this point" to "the next point" instead of
    through the place where the polyline really crosses, and with big swings the fill would visibly
    extend beyond the polyline.
    """
    def clamp(p):
        return QPointF(p.x(), min(p.y(), midY) if above else max(p.y(), midY))

    poly = QPolygonF()
    poly.append(QPointF(pts[0].x(), midY))
    poly.append(clamp(pts[0]))
    for a, b in zip(pts, pts[1:]):
        da, db = a.y() - midY, b.y() - midY
        if da * db < 0:
            t = da / (da - db)
            poly.append(QPointF(a.x() + t * (b.x() - a.x()), midY))
        poly.append(clamp(b))
    poly.append(QPointF(pts[-1].x(), midY))
    return poly


class WinPChartWidget(QWidget):

    # Emits the corresponding result index when the main-line segment of the chart is clicked
    moveSelected    = pyqtSignal(int)
    # Emits the corresponding varPath index when a branch extension segment of the chart is clicked
    varPointSelected = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.winpData     = []
        self.results      = []
        self.currentIndex = -1
        self.flipped      = False   # True = Black's point of view (Black on top)
        self._hoverIndex  = -1      # winpData index under the mouse hover (-1 = none)
        self._varActive       = False
        # Main-line result index of the fork point (-1 = forked from the opening)
        self._varForkIndex    = -1
        # White-perspective winp of every variation node (None = analysis not finished yet)
        self._varWinpData     = []
        # Classification of every variation node (one-to-one with _varWinpData)
        self._varClassifications = []
        self._varCurrentSlot  = -1    # Slot index of the current position (including the fork point itself)
        # Which classifications get a key turning-point dot; adjustable in Settings
        self._keyClasses = {"Brilliant", "Great", "Mistake", "Blunder"}
        self._playHidden = False    # True when "live analysis" is off during a game
        # True = the start is not the standard opening (FEN start / SetUp of a PGN); a green
        # vertical line is drawn at the far left
        self._startMarker      = False
        self._startMarkerLabel = ""
        self.setMinimumHeight(80)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def loadResults(self, results):
        self.winpData  = [0.5]
        self.results   = results    # Kept for drawing the key turning points
        for r in results:
            self.winpData.append(cpToWinP(r["cpAfter"]))
        self.currentIndex = -1
        self._hoverIndex  = -1
        self.update()

    def setCurrentIndex(self, index):
        self.currentIndex = index + 1
        self.update()

    def setStartMarker(self, enabled, label=""):
        """Set the custom start position marker.

        It draws a green vertical line at the x-axis start (slot 0), and also puts the label beside
        it when the label is not empty.
        """
        self._startMarker      = bool(enabled)
        self._startMarkerLabel = label if enabled else ""
        self.update()

    def setRootWinp(self, winp):
        """Replace the curve start with the real evaluation after the FEN root position analysis finishes.

        Slot 0 (White's point of view) changes from the default 50% to the real value.
        """
        if self.winpData:
            self.winpData[0] = winp
            self.update()

    def setKeyClasses(self, classes):
        """Set the classifications to mark with dots on the chart.

        This is the Chart Key Classification Dots setting in Settings.
        """
        self._keyClasses = set(classes)
        self.update()

    def setFlipped(self, flipped):
        self.flipped = flipped
        self.update()

    ### Variation Extension Line ###

    def setVariation(self, forkIndex, varNodes, currentVarIndex):
        """Attach the current variation path after the fork point.

        forkIndex       : Main-line result index of the fork point (-1 means forked from the opening)
        varNodes        : Current variation path (VarNode list); result["cpAfter"] is converted to
                          White-perspective winp, and it is None while that node has not finished
                          analysis (the line stops there for the time being)
        currentVarIndex : Index of the current position in varNodes (-1 = still at the fork point
        itself)
        """
        self._varActive      = True
        self._varForkIndex   = forkIndex
        self._varWinpData    = [
            (cpToWinP(n.result["cpAfter"]) if n.result else None) for n in varNodes
        ]
        self._varClassifications = [
            (n.result.get("classification") if n.result else None) for n in varNodes
        ]
        baseLen = min(forkIndex + 2, len(self.winpData))
        self._varCurrentSlot = baseLen - 1 if currentVarIndex < 0 else baseLen + currentVarIndex
        # In branch mode the main-line cursor is turned off, so two cursor lines never appear on
        # screen at once
        self.currentIndex    = -1
        self.update()

    def clearVariation(self):
        self._varActive      = False
        self._varForkIndex   = -1
        self._varWinpData    = []
        self._varClassifications = []
        self._varCurrentSlot = -1
        self.update()

    def setPlayHidden(self, hidden):
        """Hide the chart data while "live analysis" is off during a game.

        The chart stops adding data and shows a hint text instead, so it does not look like the UI
        is stuck and not updating.
        """
        self._playHidden = hidden
        self.update()

    def _basePoints(self):
        return self.winpData[: self._varForkIndex + 2]

    def _xToIndex(self, mouseX):
        """Convert the mouse x coordinate to the nearest slot index.

        In main-line mode it is the winpData index; in branch mode it is the slot index of "main
        line up to the fork point" joined with "the variation path".
        """
        n = len(self._basePoints()) + len(self._varWinpData) if self._varActive else len(self.winpData)
        if n < 2:
            return -1
        padX   = 8
        chartW = self.width() - padX * 2
        ratio  = (mouseX - padX) / chartW
        idx    = round(ratio * (n - 1))
        return max(0, min(n - 1, idx))

    def mouseMoveEvent(self, event):
        # Same problem as paintEvent: right after startup, before any game is analyzed, winpData is
        # empty, but when already in branch mode (_varActive) the mouse hover must still map to the
        # variation points
        if self.winpData or self._varActive:
            self._hoverIndex = self._xToIndex(event.x())
        self.update()

    def leaveEvent(self, event):
        self._hoverIndex = -1
        self.update()

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if not self.winpData and not self._varActive:
            return
        idx = self._xToIndex(event.x())
        if idx <= 0:
            return    # index 0 = initial position, skip
        if self._varActive:
            baseLen = len(self._basePoints())
            if idx < baseLen:
                # Before the fork point: not handled for now (to avoid leaving the branch by
                # accident)
                return
            varIdx = idx - baseLen
            if varIdx < len(self._varWinpData):
                self.varPointSelected.emit(varIdx)
        else:
            self.moveSelected.emit(idx - 1)

    def paintEvent(self, event):
        from PyQt5.QtGui import QPainter, QPen, QBrush, QPolygonF
        from PyQt5.QtCore import QPointF

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w          = self.width()
        h          = self.height()
        padX, padY = 8, 8
        chartW     = w - padX * 2
        chartH     = h - padY * 2

        # Always draw the dark panel background, even with no analysis result, so the area does not
        # look hidden.
        painter.fillRect(self.rect(), QColor("#1e1e1e"))

        midY = padY + chartH * 0.5
        pen  = QPen(QColor("#444444"))
        pen.setWidth(1)
        painter.setPen(pen)
        painter.drawLine(int(padX), int(midY), int(padX + chartW), int(midY))

        if self._playHidden:
            painter.setPen(QColor("#666666"))
            font = painter.font()
            font.setPixelSize(11)
            font.setItalic(True)
            painter.setFont(font)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Analysis hidden during game")
            return

        if not self.winpData and not self._varActive:
            # No main-line data and not in branch mode: only show the empty panel (background +
            # midline)
            return
        # After startup winpData is empty, but dragging a piece straight into a branch makes
        # _varActive True with _varWinpData as the real data; returning early on winpData alone
        # would never draw the branch line.

        ### Branch Mode: Main Line Up to the Fork Point + Known Variation winp ###
        # The part after a node that has not finished analysis (None) is not drawn for now, and
        # extends naturally once the data arrives.
        if self._varActive:
            renderData = list(self._basePoints())
            baseLen    = len(renderData)
            for v in self._varWinpData:
                if v is None:
                    break
                renderData.append(v)
        else:
            renderData = self.winpData
            baseLen    = len(renderData)

        n = len(renderData)

        def toPoint(i, val):
            # When Black's point of view flips the y axis: the larger val (White's advantage), the
            # larger y (lower on screen)
            yVal = val if not self.flipped else (1 - val)
            if n > 1:
                x = padX + (i / (n - 1)) * chartW
            elif self._startMarker:
                # With only the start point, align it to the left (FEN root position) instead of
                # centering
                x = padX
            else:
                x = padX + chartW / 2
            y    = padY + (1 - yVal) * chartH
            return QPointF(x, y)

        if n >= 2:
            midVal = padY + chartH * 0.5

            # White's point of view: White's advantage area on top (smaller y), Black's below;
            # Black's point of view is the opposite
            whiteColor = QColor(255, 255, 255, 120)
            blackColor = QColor(0, 0, 0, 180)
            pts        = [toPoint(i, val) for i, val in enumerate(renderData)]
            polyWhite  = _sideFillPoly(pts, midVal, above=not self.flipped)
            polyBlack  = _sideFillPoly(pts, midVal, above=self.flipped)

            painter.setBrush(QBrush(whiteColor))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(polyWhite)

            painter.setBrush(QBrush(blackColor))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(polyBlack)

        bluePen = QPen(QColor("#2196F3"))
        bluePen.setWidth(2)
        for i in range(1, min(baseLen, n)):
            painter.setPen(bluePen)
            p1 = toPoint(i - 1, renderData[i - 1])
            p2 = toPoint(i,     renderData[i])
            painter.drawLine(p1, p2)

        if self._varActive and n > baseLen:
            orangePen = QPen(QColor("#ff7223"))
            orangePen.setWidth(2)
            painter.setPen(orangePen)
            # Join from the fork point (baseLen-1), so the line stays continuous without a break
            for i in range(baseLen, n):
                p1 = toPoint(i - 1, renderData[i - 1])
                p2 = toPoint(i,     renderData[i])
                painter.drawLine(p1, p2)

        markIndex = self._varCurrentSlot if self._varActive else self.currentIndex
        if 0 <= markIndex < n:
            p   = toPoint(markIndex, renderData[markIndex])
            pen = QPen(QColor("#ff9800"))
            pen.setWidth(2)
            painter.setPen(pen)
            painter.drawLine(int(p.x()), padY, int(p.x()), padY + chartH)

        if 0 <= self._hoverIndex < n and self._hoverIndex != markIndex:
            hp  = toPoint(self._hoverIndex, renderData[self._hoverIndex])
            pen = QPen(QColor(255, 152, 0, 90))
            pen.setWidth(1)
            painter.setPen(pen)
            painter.drawLine(int(hp.x()), padY, int(hp.x()), padY + chartH)

        ### Phase Divider Lines (Opening / Middlegame / Endgame, Same Definition as Summary) ###
        # In branch mode the x-axis coordinates no longer mean the same as on the main line, so this
        # part and the key turning-point dots below are both skipped.
        if not self._varActive and self.results and n >= 2:
            phaseMap = _getPhaseMap(self.results)

            # Find the start result index of each phase (corresponding winpData index = result index
            # + 1)
            midStart = next((i for i, ph in enumerate(phaseMap) if ph == "Middlegame"), None)
            endStart = next((i for i, ph in enumerate(phaseMap) if ph == "Endgame"),    None)

            boundaries = []
            if midStart is not None and midStart > 0:
                bx = int(toPoint(midStart + 1, 0.5).x())    # +1 because winpData[0] is the initial position
                boundaries.append((bx, "Opening", "Middlegame"))
            if endStart is not None and endStart > 0:
                bx = int(toPoint(endStart + 1, 0.5).x())
                leftLabel = "Middlegame" if midStart is not None else "Opening"
                boundaries.append((bx, leftLabel, "Endgame"))

            seen = set()
            boundaries = [b for b in boundaries if b[0] not in seen and not seen.add(b[0])]

            linePen = QPen(QColor(180, 180, 180, 60))
            linePen.setWidth(1)
            painter.setPen(linePen)
            for bx, _, _ in boundaries:
                painter.drawLine(bx, padY, bx, padY + chartH)

            labelFont = QFont()
            labelFont.setPointSize(8)
            painter.setFont(labelFont)
            painter.setPen(QColor(170, 170, 170, 90))

            fm     = painter.fontMetrics()
            labelY = padY + fm.ascent() + 2
            OFFSET = 4

            blockBounds = [padX] + [b[0] for b in boundaries] + [padX + chartW]
            if not boundaries:
                blockLabels = [phaseMap[0] if phaseMap else ""]
            elif len(boundaries) == 1:
                blockLabels = [boundaries[0][1], boundaries[0][2]]
            else:
                blockLabels = [boundaries[0][1], boundaries[1][1], boundaries[1][2]]

            for i, label in enumerate(blockLabels):
                x0    = blockBounds[i]
                x1    = blockBounds[i + 1]
                tw    = fm.horizontalAdvance(label)
                avail = x1 - x0 - OFFSET * 2
                if tw <= avail:
                    painter.drawText(int(x0 + OFFSET), int(labelY), label)

        ### Key Turning-Point Dots ###
        # Before the fork point the dots use the classifications of self.results; after it they use
        # the branch's own classifications (_varClassifications).
        RADIUS = 5

        def drawKeyDot(idx, cls):
            if idx >= n or cls not in self._keyClasses:
                return
            color  = QColor(CLASSIFICATION_COLORS.get(cls, "#ffffff"))
            p      = toPoint(idx, renderData[idx])
            px, py = int(p.x()), int(p.y())
            painter.setPen(QPen(color.darker(150), 1))
            painter.setBrush(QBrush(color))
            painter.drawEllipse(px - RADIUS, py - RADIUS, RADIUS * 2, RADIUS * 2)

        if self._varActive:
            for i in range(min(baseLen - 1, len(self.results))):
                drawKeyDot(i + 1, self.results[i].get("classification", ""))
            for j, cls in enumerate(self._varClassifications):
                drawKeyDot(baseLen + j, cls)
        else:
            for i, r in enumerate(self.results):
                drawKeyDot(i + 1, r.get("classification", ""))

        ### Custom Start Position Marker (Green Vertical Line): Drawn on Top, Not Covered by the Curve / Cursor Lines ###
        if self._startMarker:
            greenPen = QPen(QColor("#4caf50"))
            greenPen.setWidth(2)
            painter.setPen(greenPen)
            painter.drawLine(int(padX), padY, int(padX), padY + chartH)
            if self._startMarkerLabel:
                labelFont = QFont()
                labelFont.setPointSize(8)
                labelFont.setBold(True)
                painter.setFont(labelFont)
                fm = painter.fontMetrics()
                painter.drawText(int(padX + 5), int(padY + fm.ascent() + 2), self._startMarkerLabel)


### Move Detail Widget ###
_ENG_BAR_BASE = "#4a6a8a"
# Engine suggestions: color of the win-rate bar of the first row (same as the Best classification
# color)
_ENG_BAR_TOP  = "#35c2cb"


def _rgba(color, alpha):
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


def _shownMoveFromFen(uci, fen):
    """Convert an engine suggestion move from UCI (e2e4) to display text.

    The FEN of the position before the move is used to convert it to SAN, and then to Unicode pieces
    according to the notation setting. When there is no FEN or the conversion fails, the original
    UCI string is used, so the panel does not break.
    """
    if not fen:
        return uci
    try:
        board = chess.Board(fen)
        san   = board.san(chess.Move.from_uci(uci))
        return _fmtMoveSan(san, "white" if board.turn == chess.WHITE else "black")
    except Exception:
        return uci


class _MiniBar(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(11)
        self.setMinimumWidth(24)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._value = 0.0
        self._color = QColor(_ENG_BAR_BASE)

    def setValue(self, value, color):
        self._value = max(0.0, min(1.0, value))
        self._color = QColor(color)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        trackH = 5
        y = (self.height() - trackH) / 2
        p.setBrush(QColor("#333333"))
        p.drawRoundedRect(QRectF(0, y, self.width(), trackH), 2, 2)
        p.setBrush(self._color)
        p.drawRoundedRect(QRectF(0, y, self._value * self.width(), trackH), 2, 2)
        p.end()


class _EngineRow(QFrame):
    """One row of the engine suggestions.

    It shows rank (or ▸), move, [classification label], win-rate bar and win rate.

    highlight is a color code = this is "the move actually played": the whole row gets a light
    background and the classification label (tag) follows the move.
    """

    hovered = pyqtSignal(bool)
    clicked = pyqtSignal()

    def __init__(self, rank, san, winp, barColor, highlight=None, tag="", interactive=False,
                 trackHover=False, parent=None):
        """Set up an engine suggestion row.

        interactive = clickable (hand cursor + hover background); trackHover = only report hover
        (used by the row of the move actually played).
        """
        super().__init__(parent)
        self.setObjectName("engRow")
        self._interactive = interactive
        self._trackHover  = interactive or trackHover
        bg = _rgba(highlight, 0.14) if highlight else "transparent"
        hoverRule = "QFrame#engRow:hover { background: rgba(255, 255, 255, 0.08); }" if interactive else ""
        self.setStyleSheet(f"QFrame#engRow {{ background: {bg}; border-radius: 3px; }} {hoverRule}")
        if interactive:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 3, 4, 3)
        lay.setSpacing(8)

        accent = highlight or "#777777"
        rankLbl = QLabel("▸" if rank is None or highlight else str(rank))
        rankLbl.setMinimumWidth(14)
        rankLbl.setStyleSheet(_rf(f"font-size: 12px; color: {accent}; background: transparent;"))

        sanLbl = QLabel(san)
        sanLbl.setMinimumWidth(52)
        sanLbl.setStyleSheet(_rf(
            f"font-size: 15px; font-weight: bold; color: {highlight or '#dddddd'}; background: transparent;"
        ))

        self.bar = _MiniBar()
        self.bar.setValue(winp, barColor)

        pctLbl = QLabel(f"{winp * 100:.1f}%")
        pctLbl.setMinimumWidth(48)
        pctLbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        pctLbl.setStyleSheet(_rf(f"font-size: 13px; color: {highlight or '#cccccc'}; background: transparent;"))

        lay.addWidget(rankLbl)
        lay.addWidget(sanLbl)
        if tag:
            tagLbl = QLabel(tag)
            tagLbl.setStyleSheet(_rf(
                f"font-size: 13px; font-weight: bold; color: {highlight or '#dddddd'}; background: transparent;"
            ))
            lay.addWidget(tagLbl)
        lay.addWidget(self.bar, stretch=1)
        lay.addWidget(pctLbl)

    def enterEvent(self, event):
        super().enterEvent(event)
        if self._trackHover:
            self.hovered.emit(True)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        if self._trackHover:
            self.hovered.emit(False)

    def mousePressEvent(self, event):
        if self._interactive and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)


# Special value of the hovered signal: hovering the row of "the move actually played" temporarily
# hides the blue arrow on the board
ENGINE_HOVER_NONE = "none"


class MoveDetailWidget(QWidget):
    """Move detail panel (the upper half of the Analysis tab).

    When there is an analysis result only one block, "engine suggestions", is shown: the move
    actually played is marked with a light background in the classification color, and the row
    directly carries the move classification (symbol + name), so classification and suggestions
    merge into one piece of information. The status block at the top (title + description text) is
    only shown in states with nothing to list (loading / hidden in a game / FEN root position note /
    error / blank). All states converge into _setState().
    """

    # Hide the win-rate bars of the engine suggestions when the width is below (this value × font
    # scale)
    _NARROW_BASE_PX = 280

    # Hovering an engine suggestion: its UCI; moving away (or the rows being rebuilt): empty string
    engineMoveHovered = pyqtSignal(str)
    engineMoveClicked = pyqtSignal(str)    # Clicking an engine suggestion: its UCI

    def __init__(self, parent=None):
        super().__init__(parent)
        self._engineInteractive = True    # Turned off by main.py during a game
        self._hoverUci          = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 0)
        outer.setSpacing(6)
        self._rows = []

        self._headBlock, head = _makeBlock(margins=(10, 8, 10, 8))
        head.setSpacing(4)
        self.labelTitle = QLabel("—")
        head.addWidget(self.labelTitle)
        self.labelNote = QLabel("")
        self.labelNote.setWordWrap(True)
        head.addWidget(self.labelNote)

        self._engBlock, eng = _makeBlock(margins=(6, 8, 6, 6))
        eng.addWidget(_makeSectionTitle("Engine suggestions", Qt.AlignmentFlag.AlignLeft))
        self._rowsHost = QVBoxLayout()
        self._rowsHost.setSpacing(0)
        eng.addLayout(self._rowsHost)

        outer.addWidget(self._headBlock)
        outer.addWidget(self._engBlock)
        outer.addStretch()

        self._setState()

    ### Unified State Rendering ###

    def _setState(self, title="—", titleColor="#888888", titleSize=20,
                  note="", noteColor="#aaaaaa", noteItalic=False, engine=None):
        """Hide the whole status block when title=None (only the engine suggestions are shown)."""
        self._headBlock.setVisible(title is not None)
        if title is not None:
            self.labelTitle.setText(title)
            self.labelTitle.setStyleSheet(_rf(
                f"font-size: {titleSize}px; font-weight: bold; color: {titleColor}; background: transparent;"
            ))
            self.labelNote.setVisible(bool(note))
            self.labelNote.setText(note)
            italic = " font-style: italic;" if noteItalic else ""
            self.labelNote.setStyleSheet(_rf(
                f"font-size: 14px; color: {noteColor}; background: transparent;{italic}"
            ))
        self._setEngineRows(engine or [])

    def setEngineInteractive(self, flag):
        self._engineInteractive = bool(flag)

    def _onRowHover(self, uci, entered):
        if entered:
            self._hoverUci = uci
            self.engineMoveHovered.emit(uci)
        elif self._hoverUci == uci:
            self._hoverUci = None
            self.engineMoveHovered.emit("")

    def _setEngineRows(self, rows):
        # The rows are about to be rebuilt: if the mouse is resting on a row, that row will not
        # receive leaveEvent when it is destroyed, so the hover must be cleared here explicitly
        if self._hoverUci:
            self._hoverUci = None
            self.engineMoveHovered.emit("")
        while self._rowsHost.count():
            item = self._rowsHost.takeAt(0)
            wdg = item.widget()
            if wdg is not None:
                # hide() first, same as _clearGrid: a widget just added to a layout has a pending
                # delayed show, and rebuilding the rows before it fires (a game move and its
                # analysis result arrive back to back) would show the orphaned row as a flashing
                # stray window.
                wdg.hide()
                wdg.setParent(None)
                wdg.deleteLater()
        self._rows = []
        self._engBlock.setVisible(bool(rows))
        for r in rows:
            if r["rank"] is None:
                # Separate "the move actually played" a little from the top ranks when it is not
                # among them
                self._rowsHost.addSpacing(4)
            barColor = r["hl"] or (_ENG_BAR_TOP if r["top"] else _ENG_BAR_BASE)
            # Clickable: only the "engine suggestion" rows.
            # The row of the move actually played (hl): only reports hover (temporarily hides the
            # blue arrow) and is not clickable
            uci = r.get("uci") if (self._engineInteractive and not r["hl"]) else None
            playedRow = bool(self._engineInteractive and r["hl"])
            row = _EngineRow(r["rank"], r["san"], r["winp"], barColor, r["hl"], r.get("tag", ""),
                             interactive=bool(uci), trackHover=playedRow)
            if uci:
                row.hovered.connect(lambda entered, u=uci: self._onRowHover(u, entered))
                row.clicked.connect(lambda u=uci: self.engineMoveClicked.emit(u))
            elif playedRow:
                row.hovered.connect(lambda entered: self._onRowHover(ENGINE_HOVER_NONE, entered))
            self._rowsHost.addWidget(row)
            self._rows.append(row)
        self._applyNarrow()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._applyNarrow()

    def _applyNarrow(self):
        """Adapt the engine suggestion rows to the panel width.

        When the panel is too narrow, only rank, move, classification label and win rate are kept,
        and the win-rate bar is hidden.
        """
        narrow = self.width() < self._NARROW_BASE_PX * _rightFontScale
        for row in self._rows:
            row.bar.setVisible(not narrow)

    @staticmethod
    def _buildEngine(result, preFen, playedUci=None, playedShown="", hlColor="#f0c040", tag=""):
        """Assemble the engine suggestion rows.

        If the move actually played is among the suggestions, that row is marked and carries the
        classification label; if not, it is appended as the last row (using the win rate after the
        move);
        even when the engine gave no suggestions (for example already checkmated) there is at least
        this one row. preFen is the position before the move, used to convert UCI to SAN.
        """
        best = result.get("bestMoves") or []
        rows, hit = [], False
        for i, m in enumerate(best, 1):
            isPlayed = playedUci is not None and m["move"] == playedUci
            hit = hit or isPlayed
            rows.append({
                "rank": i, "san": _shownMoveFromFen(m["move"], preFen), "winp": m["winp"],
                "uci": m["move"],
                "hl": hlColor if isPlayed else None, "top": i == 1,
                "tag": tag if isPlayed else "",
            })
        if playedUci and not hit and playedShown:
            rows.append({
                "rank": None, "san": playedShown, "winp": result.get("winpAfter", 0.5),
                "hl": hlColor, "top": False, "tag": tag,
            })
        return rows

    ### Entry Points of Each State (the External Interface Stays as It Was) ###

    def _showMoveResult(self, result, c, shownSan, playedUci, preFen):
        color  = CLASSIFICATION_COLORS.get(c, "#ffffff")
        self._setState(
            title=None,
            engine=self._buildEngine(result, preFen, playedUci, shownSan, color,
                                     tag=c or ""),
        )

    def loadMove(self, result, preFen=None):
        """Main-line mode: show the complete analysis result.

        preFen = FEN of the position before this move (used to convert the engine suggestions to
        SAN).
        """
        mover = result.get("color", "white")
        self._showMoveResult(
            result, result["classification"],
            _fmtMoveSan(result.get("moveSan", ""), mover),
            result.get("moveUci"), preFen,
        )

    def loadVarMove(self, result, moveSan, loading=False, node=None):
        """Variation mode: show the analysis result of a branch move.

        Q1: the engine suggestions are plain text and not clickable.
        """
        mover    = _colorFromFen(node.fen) if node is not None else "white"
        shownSan = _fmtMoveSan(moveSan, mover)
        if loading:
            self._setState(title=shownSan, note="Analyzing...", noteColor="#666666", noteItalic=True)
            return
        parent = getattr(node, "parent", None)
        preFen = result.get("prevFen") or (parent.fen if parent is not None else None)
        self._showMoveResult(
            result, result.get("classification", "Good"), shownSan,
            node.moveUci if node is not None else None, preFen,
        )

    def loadRootPosition(self, result, whiteToMove, status="done", message=""):
        """Show the FEN root position.

        There is no move to classify, so the title block shows the side-to-move win-rate text and
        the engine suggestions are listed below.
        """
        green = "#4caf50"
        title = "◆  FEN position"
        if status == "loading":
            self._setState(title=title, titleColor=green, note="Analyzing...",
                           noteColor="#666666", noteItalic=True)
            return
        if status != "done" or not result:
            self._setState(title=title, titleColor=green, note=message or "",
                           noteColor="#c06060" if status == "error" else "#888888")
            return
        side = "White" if whiteToMove else "Black"
        w    = result.get("winpWhite", 0.5)
        wp   = w if whiteToMove else 1 - w
        rows = self._buildEngine(result, result.get("fen"))
        for r in rows:
            # The FEN root position has no "move actually played" to replace, so the suggestion rows
            # cannot be hovered / clicked
            r["uci"] = None
        self._setState(
            title=title, titleColor=green, note=f"{side} to move · win rate {wp * 100:.1f}%",
            engine=rows,
        )

    def loadPlayHiddenMove(self, moveSan, node=None):
        """Show only which move was played, used when "live analysis" is off during a game.

        No classification color / icon, winp or engine suggestions are shown, so it does not look as
        if analysis is still in progress.
        """
        shownSan = _fmtMoveSan(moveSan, _colorFromFen(node.fen)) if node is not None else moveSan
        self._setState(title=shownSan, note="In game…", noteColor="#666666", noteItalic=True)

    def loadVarError(self, msg):
        self._setState(title="Analysis failed", titleColor="#c06060", titleSize=18,
                       note=msg, noteColor="#888888")

    def clear(self):
        self._setState()


### Player Info Widget ###
# Captured pieces are shown in the color of the captured piece itself, not of this side's column:
# the White column captures Black pieces, so it needs the black symbols, and vice versa.
_CAPTURE_PIECE_SYMBOLS = {
    "white": {
        chess.PAWN:   "♙",
        chess.KNIGHT: "♘",
        chess.BISHOP: "♗",
        chess.ROOK:   "♖",
        chess.QUEEN:  "♕",
    },
    "black": {
        chess.PAWN:   "♟",
        chess.KNIGHT: "♞",
        chess.BISHOP: "♝",
        chess.ROOK:   "♜",
        chess.QUEEN:  "♛",
    },
}
_PIECE_VALUES = {
    chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3,
    chess.ROOK: 5, chess.QUEEN: 9,
}
_PIECE_ORDER = [chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN]


def _loadAvatar(filename):
    """Load a square avatar QPixmap; return None if the file is not found."""
    path = os.path.join(ICON_DIR, filename)
    if not os.path.exists(path):
        return None
    src = QPixmap(path)
    if src.isNull():
        return None
    return src.scaled(44, 44,
                      Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                      Qt.TransformationMode.SmoothTransformation)


class PlayerInfoWidget(QWidget):
    """Player info row (two lines).

      Line 1: avatar | name  ELO
      Line 2: avatar placeholder | captured piece symbols (small to large, no spaces)  +n (shown
      only when ahead)

    Alignment is handled by the outer layout (topRow / botRow in main.py); the widget itself does no
    offset calculation.
    """
    _AVATAR_SIZE = 44
    _ROW_H       = 22

    def __init__(self, color, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self._AVATAR_SIZE + 4)
        # Remember which side this column currently represents; setColor() updates it after a flip
        self._color = color

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 2, 4, 2)
        outer.setSpacing(0)

        self._avatarLabel = QLabel()
        self._avatarLabel.setFixedSize(self._AVATAR_SIZE, self._AVATAR_SIZE)
        self._avatarLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._setAvatarPixmap(color)
        outer.addWidget(self._avatarLabel)
        outer.addSpacing(8)

        textLayout = QVBoxLayout()
        textLayout.setContentsMargins(0, 0, 0, 0)
        textLayout.setSpacing(2)

        row1 = QHBoxLayout()
        row1.setContentsMargins(0, 0, 0, 0)
        row1.setSpacing(8)
        self._nameLabel = QLabel("—")
        self._nameLabel.setStyleSheet(
            "color: #dddddd; font-size: 13px; font-weight: bold;"
        )
        self._eloLabel = QLabel("")
        self._eloLabel.setStyleSheet("color: #888888; font-size: 12px;")
        row1.addWidget(self._nameLabel)
        row1.addWidget(self._eloLabel)
        row1.addStretch()

        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(6)
        self._captureLabel = QLabel("")
        self._captureLabel.setStyleSheet(
            "color: #aaaaaa; font-size: 13px;"
        )
        self._scoreLabel = QLabel("")
        self._scoreLabel.setStyleSheet(
            "color: #dddddd; font-size: 12px; font-weight: bold;"
        )
        row2.addWidget(self._captureLabel)
        row2.addWidget(self._scoreLabel)
        row2.addStretch()

        textLayout.addLayout(row1)
        textLayout.addLayout(row2)
        outer.addLayout(textLayout)
        outer.addStretch()

    def _setAvatarPixmap(self, color):
        px = _loadAvatar(f"{color}_icon.png")
        if px:
            self._avatarLabel.setStyleSheet("")
            self._avatarLabel.setText("")
            self._avatarLabel.setPixmap(px)
        else:
            self._avatarLabel.setPixmap(QPixmap())
            self._avatarLabel.setStyleSheet("background: #444; color: #888; font-size: 10px;")
            self._avatarLabel.setText("?")

    def setColor(self, color):
        """Switch the color on a flip and update the avatar accordingly.

        The color of the captured piece symbols is synced here too, see setCaptured.
        """
        self._color = color
        self._setAvatarPixmap(color)

    def setPlayerInfo(self, name, elo):
        self._nameLabel.setText(name or "—")
        if elo:
            self._eloLabel.setText(f"ELO {elo}")
            self._eloLabel.setVisible(True)
        else:
            self._eloLabel.setText("")
            self._eloLabel.setVisible(False)

    def setCaptured(self, captured, scoreDiff):
        """Show the captured pieces and the score lead.

        captured  : dict {piece_type: count}
        scoreDiff : int, the lead in points of this side (shown only when positive)
        """
        # The pieces captured by this side are always of the opponent's color, so the symbols must
        # use "the color opposite to this side"; self._color is maintained by setColor() and changes
        # on a flip, so this follows automatically and main.py does not need to pass a color
        # parameter separately
        capturedColor = "black" if self._color == "white" else "white"
        symbols = _CAPTURE_PIECE_SYMBOLS[capturedColor]
        parts = []
        for pt in _PIECE_ORDER:
            cnt = captured.get(pt, 0)
            if cnt > 0:
                parts.append(symbols[pt] * cnt)
        self._captureLabel.setText("".join(parts))
        self._scoreLabel.setText(f"+{scoreDiff}" if scoreDiff > 0 else "")


### Game-Over Panel (No QMessageBox) ###
class _ResultIcon(QWidget):
    """Round icon at the top of the result card.

    A light background circle + an outlined figure (win = trophy, loss = flag, draw = equals sign),
    all drawn with QPainter, independent of image files or fonts.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(52, 52)
        self._kind  = "draw"
        self._color = QColor("#ffffff")

    def setResult(self, kind, color):
        self._kind  = kind
        self._color = QColor(color)
        self.update()

    def _glyphPath(self):
        p = QPainterPath()
        if self._kind == "win":        # Trophy (24x24 coordinate system)
            p.moveTo(8, 4); p.lineTo(16, 4); p.lineTo(16, 9)
            # Bottom half circle of the cup: clockwise from the right side through the bottom to the
            # left side
            p.arcTo(QRectF(8, 5, 8, 8), 0, -180)
            p.closeSubpath()
            p.moveTo(8, 6);  p.lineTo(5, 6);  p.lineTo(5, 8.5);  p.lineTo(8, 10.5)
            p.moveTo(16, 6); p.lineTo(19, 6); p.lineTo(19, 8.5); p.lineTo(16, 10.5)
            p.moveTo(12, 13); p.lineTo(12, 18)
            p.moveTo(8.5, 19.5); p.lineTo(15.5, 19.5)
        elif self._kind == "loss":     # Flag
            p.moveTo(7, 4); p.lineTo(7, 20)
            p.moveTo(7, 5); p.lineTo(18, 5); p.lineTo(15, 9); p.lineTo(18, 13); p.lineTo(7, 13)
        else:                          # Draw: equals sign
            p.moveTo(7, 9.5);  p.lineTo(17, 9.5)
            p.moveTo(7, 14.5); p.lineTo(17, 14.5)
        return p

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        bg = QColor(self._color)
        bg.setAlpha(40)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(bg))
        painter.drawEllipse(self.rect())
        pen = QPen(self._color)
        pen.setWidthF(1.7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        scale = 1.25
        painter.translate((self.width() - 24 * scale) / 2, (self.height() - 24 * scale) / 2)
        painter.scale(scale, scale)
        painter.drawPath(self._glyphPath())


class GameOverModal(QWidget):
    """Custom game-over modal: a translucent overlay + a centered card.

    The parent is the centralWidget of MainWindow, and the caller sets its geometry to cover the
    whole parent before show().

    Layout (top to bottom): result icon / result text (YOU WON, YOU LOST, DRAW) / "by" reason /
    matchup row (You vs opponent, with colors and total move count) / [Analyze game main button] /
    [Copy PGN][Close]
    """
    copyPgnClicked = pyqtSignal()
    analyzeClicked = pyqtSignal()
    closeClicked   = pyqtSignal()    # Top-right X: only closes the game-over panel
    exitClicked    = pyqtSignal()    # Exit game: close the panel and leave game mode

    _FONT = "'Segoe UI', 'Noto Sans', 'Source Sans 3', 'Helvetica Neue', Arial, sans-serif"
    _RESULT_STYLE = {
        "win":  ("YOU WON",  "#5fd16b"),
        "loss": ("YOU LOST", "#e5625e"),
        "draw": ("DRAW",     "#ffffff"),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("goOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # Only an id selector is used: do not let the translucent black background of the overlay
        # paint down onto the labels / buttons inside the card
        self.setStyleSheet("#goOverlay { background-color: rgba(0, 0, 0, 150); }")
        self._fadeAnim = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._card = QFrame()
        self._card.setObjectName("goCard")
        self._card.setFixedWidth(360)
        f = self._FONT
        self._card.setStyleSheet(f"""
            #goCard {{ background-color: #2b2b2b; border: 1px solid #4a4a4a; border-radius: 16px; }}
            #goCard QLabel {{ background: transparent; border: none; font-family: {f}; }}
            #goResult   {{ font-size: 40px; font-weight: 600; }}
            #goReason   {{ color: #b8b8b8; font-size: 15px; }}
            #goPlayers  {{ background-color: #353535; border: none; border-radius: 10px; }}
            #goPlayers QLabel {{ background: transparent; }}
            #goSub      {{ color: #8c8c8c; font-size: 12px; }}
            #goVs       {{ color: #777777; font-size: 12px; }}
            #goMoves    {{ color: #8c8c8c; font-size: 12px; }}
            QPushButton {{ font-family: {f}; border-radius: 10px; padding: 0px; }}
            QPushButton#goPrimary        {{ background-color: #2d5a8e; color: #ffffff; border: none; font-size: 14px; font-weight: 600; }}
            QPushButton#goPrimary:hover  {{ background-color: #3a6ca6; }}
            QPushButton#goPrimary:pressed{{ background-color: #274e7d; }}
            QPushButton#goOutline        {{ background-color: transparent; color: #e0e0e0; border: 1px solid #5a5a5a; font-size: 13px; }}
            QPushButton#goOutline:hover  {{ background-color: #353535; border-color: #7a7a7a; }}
            QPushButton#goOutline:pressed{{ background-color: #2f2f2f; }}
            QPushButton#goGhost          {{ background-color: transparent; color: #a8a8a8; border: none; font-size: 13px; }}
            QPushButton#goGhost:hover    {{ background-color: #353535; color: #ffffff; }}
            QPushButton#goGhost:pressed  {{ background-color: #2f2f2f; }}
            QPushButton#goX              {{ background-color: transparent; color: #8c8c8c; border: none; border-radius: 14px; font-size: 14px; }}
            QPushButton#goX:hover        {{ background-color: #3d3d3d; color: #ffffff; }}
            QPushButton#goX:pressed      {{ background-color: #2f2f2f; }}
        """)
        cardLayout = QVBoxLayout(self._card)
        cardLayout.setContentsMargins(28, 28, 28, 22)
        cardLayout.setSpacing(0)

        self._icon = _ResultIcon()
        cardLayout.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignHCenter)
        cardLayout.addSpacing(12)

        self._resultLabel = QLabel("")
        self._resultLabel.setObjectName("goResult")
        self._resultLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        resultFont = self._resultLabel.font()
        # QSS has no letter-spacing, so QFont has to be used
        resultFont.setLetterSpacing(QFont.AbsoluteSpacing, 2.4)
        self._resultLabel.setFont(resultFont)
        cardLayout.addWidget(self._resultLabel)

        self._reasonLabel = QLabel("")
        self._reasonLabel.setObjectName("goReason")
        self._reasonLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cardLayout.addWidget(self._reasonLabel)
        cardLayout.addSpacing(18)

        self._players = QFrame()
        self._players.setObjectName("goPlayers")
        playersLayout = QHBoxLayout(self._players)
        playersLayout.setContentsMargins(14, 10, 14, 10)

        leftCol = QVBoxLayout()
        leftCol.setSpacing(0)
        self._userName = QLabel("")
        self._userName.setObjectName("goName")
        self._userName.setStyleSheet("color: #f0f0f0; font-size: 14px;")
        self._userColor = QLabel("")
        self._userColor.setObjectName("goSub")
        leftCol.addWidget(self._userName)
        leftCol.addWidget(self._userColor)

        vs = QLabel("vs")
        vs.setObjectName("goVs")

        rightCol = QVBoxLayout()
        rightCol.setSpacing(0)
        self._oppName = QLabel("")
        self._oppName.setObjectName("goName")
        self._oppName.setStyleSheet("color: #f0f0f0; font-size: 14px;")
        self._oppName.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._oppColor = QLabel("")
        self._oppColor.setObjectName("goSub")
        self._oppColor.setAlignment(Qt.AlignmentFlag.AlignRight)
        rightCol.addWidget(self._oppName)
        rightCol.addWidget(self._oppColor)

        playersLayout.addLayout(leftCol)
        playersLayout.addStretch()
        playersLayout.addWidget(vs)
        playersLayout.addStretch()
        playersLayout.addLayout(rightCol)
        cardLayout.addWidget(self._players)

        self._movesLabel = QLabel("")
        self._movesLabel.setObjectName("goMoves")
        self._movesLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cardLayout.addSpacing(8)
        cardLayout.addWidget(self._movesLabel)
        cardLayout.addSpacing(14)

        self.btnAnalyze = QPushButton("Analyze game")
        self.btnAnalyze.setObjectName("goPrimary")
        self.btnAnalyze.setFixedHeight(42)
        self.btnAnalyze.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btnAnalyze.clicked.connect(self.analyzeClicked)
        cardLayout.addWidget(self.btnAnalyze)
        cardLayout.addSpacing(10)

        secondRow = QHBoxLayout()
        secondRow.setSpacing(10)
        self.btnCopyPgn = QPushButton("Copy PGN")
        self.btnCopyPgn.setObjectName("goOutline")
        self.btnCopyPgn.setFixedHeight(38)
        self.btnCopyPgn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btnCopyPgn.clicked.connect(self.copyPgnClicked)
        self.btnExit = QPushButton("Exit game")
        self.btnExit.setObjectName("goOutline")
        self.btnExit.setFixedHeight(38)
        self.btnExit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btnExit.clicked.connect(self.exitClicked)
        secondRow.addWidget(self.btnCopyPgn, 1)
        secondRow.addWidget(self.btnExit, 1)
        cardLayout.addLayout(secondRow)

        # Top-right X: absolutely positioned on the card (the card width is fixed at 360), taking no
        # layout space
        self.btnClose = QPushButton("✕", self._card)
        self.btnClose.setObjectName("goX")
        self.btnClose.setFixedSize(28, 28)
        self.btnClose.move(360 - 28 - 10, 10)
        self.btnClose.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btnClose.setToolTip("Close")
        self.btnClose.clicked.connect(self.closeClicked)
        self.btnClose.raise_()

        outer.addWidget(self._card)
        self.hide()

    def showResult(self, outcome, opponentName, reasonText,
                   userName="You", userColor="White", moveCount=None):
        """Fill in the result of the game.

        outcome: "win" | "loss" | "draw"
        opponentName: String produced by the same opponentDisplayName() as the one above the board
        reasonText: Lowercase phrase appended after "by ", for example "checkmate", "resignation"
        userName / userColor: Name the player shows in the matchup row and the color of their pieces
            ("White" / "Black")
        moveCount: Total number of moves (turns) of this game; not shown when None or 0
        """
        title, color = self._RESULT_STYLE.get(outcome, ("GAME OVER", "#ffffff"))
        self._icon.setResult(outcome if outcome in ("win", "loss") else "draw", color)
        self._resultLabel.setStyleSheet(f"color: {color};")
        self._resultLabel.setText(title)
        self._reasonLabel.setText(f"by {reasonText}")
        self._userName.setText(userName)
        self._userColor.setText(userColor)
        self._oppName.setText(opponentName)
        self._oppColor.setText("Black" if userColor == "White" else "White")
        if moveCount:
            self._movesLabel.setText(f"{moveCount} move" + ("" if moveCount == 1 else "s"))
            self._movesLabel.setVisible(True)
        else:
            self._movesLabel.setVisible(False)
        self.btnCopyPgn.setText("Copy PGN")
        if self.parent() is not None:
            self.setGeometry(self.parent().rect())
        self.show()
        self.raise_()
        self._fadeIn()

    def _fadeIn(self):
        """Fade the card in (160ms).

        The effect is removed right afterwards, so later redraws such as button hover do not go
        through extra off-screen rendering.
        """
        if self._fadeAnim is not None:
            self._fadeAnim.stop()
        effect = QGraphicsOpacityEffect(self._card)
        effect.setOpacity(0.0)
        self._card.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(160)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.finished.connect(lambda: self._card.setGraphicsEffect(None))
        self._fadeAnim = anim
        anim.start()


def calcCaptured(board):
    """Compute the captures of both sides from the current position.

    Return (whiteCaptured, blackCaptured, whiteScore, blackScore).
    """
    startCount = {pt: 2 for pt in _PIECE_ORDER}
    startCount[chess.PAWN]  = 8
    startCount[chess.QUEEN] = 1

    whiteCaptured = {}
    blackCaptured = {}
    for pt in _PIECE_ORDER:
        onBoardW = len(board.pieces(pt, chess.WHITE))
        onBoardB = len(board.pieces(pt, chess.BLACK))
        # A Black piece disappearing = captured by White
        whiteCaptured[pt] = max(0, startCount[pt] - onBoardB)
        blackCaptured[pt] = max(0, startCount[pt] - onBoardW)

    rawW = sum(_PIECE_VALUES[pt] * cnt for pt, cnt in whiteCaptured.items())
    rawB = sum(_PIECE_VALUES[pt] * cnt for pt, cnt in blackCaptured.items())
    diff = rawW - rawB
    return whiteCaptured, blackCaptured, max(0, diff), max(0, -diff)