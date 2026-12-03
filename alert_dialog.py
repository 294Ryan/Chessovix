# -*- coding: utf-8 -*-
"""alert_dialog.py — Alert dialogs with a unified look (replaces every QMessageBox).

Design: a dark card with a translucent overlay covering the whole parent window. The icon and title
share one row, the message text is indented to align with the title, technical details (exception
messages, etc.) go in a monospace box below, and the buttons are right-aligned.

Public API (all synchronous and blocking, called on the main thread, used like the static methods of
QMessageBox):

    alertWarning(parent, title, message, detail=None)
    alertError  (parent, title, message, detail=None)    # Adds a "Copy details" button when detail is given
    alertInfo   (parent, title, message, okText="Got it")
    alertConfirm(parent, title, message, confirmText="OK", cancelText="Cancel",
                 destructive=False)                      -> bool
    alertAction (parent, title, message, actionText, laterText="Not now")  -> bool
    showTextViewer(parent, title, filename, text, missing=False)   # Read-only long text, e.g. license files

Keys: Esc = cancel (confirm-style dialogs return False); clicking the overlay does not close the
dialog. The confirmation dialog for destructive actions focuses the Cancel button by default, so
mashing Enter cannot trigger it by accident. When parent is None (the main window is not built yet),
the dialog is centered on the screen without an overlay.
"""

import math

from PyQt5.QtCore import Qt, QTimer, QPointF, QRectF
from PyQt5.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)

_FONT = "'Segoe UI', 'Noto Sans', 'Source Sans 3', 'Helvetica Neue', Arial, sans-serif"
_MONO = "'Cascadia Mono', Consolas, 'Ubuntu Mono', monospace"

# kind → (symbol, icon color, icon background (r, g, b, a)). Symbols are drawn with QPainter, not
# fonts.
_KINDS = {
    "warning":  ("bang",     "#e0a43a", (224, 164, 58, 42)),
    "error":    ("cross",    "#e06c6c", (224, 108, 108, 42)),
    "info":     ("info",     "#5b9bd5", (91, 155, 213, 42)),
    "question": ("question", "#5b9bd5", (91, 155, 213, 42)),
    "danger":   ("bang",     "#e06c6c", (224, 108, 108, 42)),
}


class _KindIcon(QWidget):
    def __init__(self, shape, color, bg, parent=None):
        super().__init__(parent)
        self._shape = shape
        self._color = QColor(color)
        self._bg = QColor(*bg)
        self.setFixedSize(28, 28)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._bg)
        p.drawEllipse(QRectF(0, 0, 28, 28))

        pen = QPen(self._color, 2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        def dot(x, y):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._color)
            p.drawEllipse(QPointF(x, y), 1.4, 1.4)
            p.setBrush(Qt.BrushStyle.NoBrush)

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pen)
        if self._shape == "bang":
            p.drawLine(QPointF(14, 7.5), QPointF(14, 15.5))
            dot(14, 20)
        elif self._shape == "cross":
            p.drawLine(QPointF(9.5, 9.5), QPointF(18.5, 18.5))
            p.drawLine(QPointF(18.5, 9.5), QPointF(9.5, 18.5))
        elif self._shape == "info":
            dot(14, 8.5)
            p.drawLine(QPointF(14, 12.8), QPointF(14, 20.5))
        elif self._shape == "question":
            path = QPainterPath()
            path.moveTo(10.6, 11.0)
            path.arcTo(QRectF(10.6, 7.6, 6.8, 6.8), 180, -270)
            path.lineTo(14, 16.2)
            p.drawPath(path)
            dot(14, 20.2)
        p.end()


_CARD_WIDTH = 360
_BODY_INDENT = 38    # Icon 28 + gap 10: aligns the message text with the title text


class _AlertDialog(QDialog):
    def __init__(self, parent, kind, title, message, detail=None,
                 buttons=None, destructive=False):
        """Create the alert dialog.

        buttons: [(text, role, result)], ordered left to right. role is "primary", "danger",
        "outline" or "copy".
                 result: True = accept, False = reject, None = keep the dialog open (Copy details).
        """
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        # Override the style inherited from SettingsDialog ("QDialog, QWidget { background }"),
        # otherwise a square background shows outside the rounded card.
        self.setStyleSheet("QDialog { background: transparent; }")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        card = QFrame()
        card.setObjectName("alCard")
        card.setFixedWidth(_CARD_WIDTH)
        card.setStyleSheet(f"""
            #alCard {{ background-color: #252525; border: 1px solid #3a3a3a; border-radius: 12px; }}
            #alCard QLabel {{ background: transparent; border: none; font-family: {_FONT}; }}
            #alTitle {{ color: #f0f0f0; font-size: 15px; font-weight: 600; }}
            #alMsg   {{ color: #a8a8a8; font-size: 13px; }}
            #alDetail {{ background-color: #1a1a1a; border: 1px solid #333333; border-radius: 6px;
                         color: #c8c8c8; font-family: {_MONO}; font-size: 12px; padding: 4px 6px; }}
            QPushButton {{ font-family: {_FONT}; font-size: 13px; font-weight: 600; border-radius: 6px;
                           padding: 0px 14px; }}
            QPushButton#alOutline         {{ background-color: transparent; color: #d8d8d8; border: 1px solid #555555; }}
            QPushButton#alOutline:hover   {{ background-color: #333333; }}
            QPushButton#alOutline:pressed {{ background-color: #2c2c2c; }}
            QPushButton#alPrimary         {{ background-color: #2d5a8e; color: #ffffff; border: 1px solid #2d5a8e; }}
            QPushButton#alPrimary:hover   {{ background-color: #3a6ca6; border-color: #3a6ca6; }}
            QPushButton#alPrimary:pressed {{ background-color: #274e7d; }}
            QPushButton#alDanger          {{ background-color: #b8434a; color: #ffffff; border: 1px solid #b8434a; }}
            QPushButton#alDanger:hover    {{ background-color: #cc5058; border-color: #cc5058; }}
            QPushButton#alDanger:pressed  {{ background-color: #a33a41; }}
            QPushButton:focus {{ outline: none; }}
        """)
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(0)

        ### Title Row ###
        icon = _KindIcon(*_KINDS[kind])
        titleLabel = QLabel(title)
        titleLabel.setObjectName("alTitle")
        titleLabel.setWordWrap(True)
        titleLabel.setMinimumHeight(28)
        titleLabel.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        head.addWidget(titleLabel, 1)
        lay.addLayout(head)

        ### Message Text ###
        if message:
            msgLabel = QLabel(message)
            msgLabel.setObjectName("alMsg")
            msgLabel.setWordWrap(True)
            msgLabel.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            msgLabel.setContentsMargins(_BODY_INDENT, 0, 0, 0)
            lay.addSpacing(6)
            lay.addWidget(msgLabel)

        ### Technical Details Box ###
        self._detail = detail
        if detail:
            box = QPlainTextEdit()
            box.setObjectName("alDetail")
            box.setReadOnly(True)
            box.setPlainText(detail)
            box.setFrameShape(QFrame.Shape.NoFrame)
            box.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            box.setStyleSheet(f"""
                QPlainTextEdit {{ background-color: #1a1a1a; border: 1px solid #333333; border-radius: 6px;
                                  color: #c8c8c8; font-family: {_MONO}; font-size: 12px; padding: 4px 6px; }}
            """)
            box.viewport().setStyleSheet("background: transparent;")
            lineH   = box.fontMetrics().lineSpacing()
            # Approx. characters per line of the monospace box (360px card minus indent and padding)
            charsPL = 40
            lines   = sum(max(1, math.ceil(len(ln) / charsPL)) for ln in detail.splitlines() or [detail])
            box.setFixedHeight(min(lines, 6) * lineH + 16)
            wrap = QHBoxLayout()
            wrap.setContentsMargins(_BODY_INDENT, 0, 0, 0)
            wrap.addWidget(box)
            lay.addSpacing(10)
            lay.addLayout(wrap)

        ### Button Row ###
        lay.addSpacing(16)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch()
        self._btnCancel = None
        self._btnDefault = None
        for text, role, result in buttons or []:
            btn = QPushButton(text)
            btn.setFixedHeight(34)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setObjectName({"primary": "alPrimary", "danger": "alDanger"}.get(role, "alOutline"))
            btn.setAutoDefault(False)
            btn.setDefault(False)
            if role == "copy":
                btn.clicked.connect(lambda _=False, b=btn, t=text: self._copyDetails(b, t))
            elif result is True:
                btn.clicked.connect(self.accept)
            else:
                btn.clicked.connect(self.reject)
            if role in ("primary", "danger") and self._btnDefault is None:
                self._btnDefault = btn
            if role == "outline" and result is False:
                self._btnCancel = btn
            row.addWidget(btn)
        lay.addLayout(row)

        target = self._btnCancel if (destructive and self._btnCancel) else self._btnDefault
        if target is not None:
            target.setAutoDefault(True)
            target.setDefault(True)
            target.setFocus()

    def _copyDetails(self, btn, originalText):
        if self._detail:
            QApplication.clipboard().setText(self._detail)
            btn.setText("Copied!")
            QTimer.singleShot(1200, lambda: btn.setText(originalText))


def _run(dlg, parent):
    """Show the dialog modally and return the exec_() result.

    Draws a translucent overlay when there is a parent window, centers the dialog, blocks until it
    closes, then removes the overlay.
    """
    top = parent.window() if isinstance(parent, QWidget) else None
    overlay = None
    if top is not None and top.isVisible():
        overlay = QWidget(top)
        overlay.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        overlay.setStyleSheet("background-color: rgba(0, 0, 0, 150);")
        overlay.setGeometry(top.rect())
        overlay.show()
        overlay.raise_()
    dlg.adjustSize()
    if top is not None and top.isVisible():
        center = top.mapToGlobal(top.rect().center())
    else:
        center = QGuiApplication.primaryScreen().availableGeometry().center()
    dlg.move(center.x() - dlg.width() // 2, center.y() - dlg.height() // 2)
    try:
        return dlg.exec_()
    finally:
        if overlay is not None:
            overlay.hide()
            overlay.deleteLater()


def _simple(parent, kind, title, message, detail, okText, withCopy=False):
    buttons = []
    if withCopy and detail:
        buttons.append(("Copy details", "copy", None))
    buttons.append((okText, "primary", True))
    _run(_AlertDialog(parent, kind, title, message, detail, buttons), parent)


def alertWarning(parent, title, message, detail=None):
    _simple(parent, "warning", title, message, detail, "OK")


def alertError(parent, title, message, detail=None):
    _simple(parent, "error", title, message, detail, "OK", withCopy=True)


def alertInfo(parent, title, message, okText="Got it"):
    _simple(parent, "info", title, message, None, okText)


def alertConfirm(parent, title, message, confirmText="OK", cancelText="Cancel", destructive=False):
    dlg = _AlertDialog(
        parent, "danger" if destructive else "question", title, message, None,
        [(cancelText, "outline", False),
         (confirmText, "danger" if destructive else "primary", True)],
        destructive=destructive,
    )
    return _run(dlg, parent) == QDialog.DialogCode.Accepted


def alertAction(parent, title, message, actionText, laterText="Not now"):
    dlg = _AlertDialog(
        parent, "warning", title, message, None,
        [(laterText, "outline", False), (actionText, "primary", True)],
    )
    return _run(dlg, parent) == QDialog.DialogCode.Accepted


class _TextViewerDialog(QDialog):
    """Show read-only long text (full license text, notice files).

    Same card look as the alert dialogs, but larger.
    """
    def __init__(self, parent, title, filename, text, missing=False):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setStyleSheet("QDialog { background: transparent; }")
        self._text = text

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("alCard")
        card.setFixedSize(600, 440)
        card.setStyleSheet(f"""
            #alCard {{ background-color: #252525; border: 1px solid #3a3a3a; border-radius: 12px; }}
            #alCard QLabel {{ background: transparent; border: none; font-family: {_FONT}; }}
            #tvTitle {{ color: #f0f0f0; font-size: 15px; font-weight: 600; }}
            #tvFile  {{ color: #777777; font-family: {_MONO}; font-size: 11px; }}
            QPushButton {{ font-family: {_FONT}; font-size: 13px; font-weight: 600; border-radius: 6px; padding: 0px 14px; }}
            QPushButton#alOutline         {{ background-color: transparent; color: #d8d8d8; border: 1px solid #555555; }}
            QPushButton#alOutline:hover   {{ background-color: #333333; }}
            QPushButton#alPrimary         {{ background-color: #2d5a8e; color: #ffffff; border: 1px solid #2d5a8e; }}
            QPushButton#alPrimary:hover   {{ background-color: #3a6ca6; border-color: #3a6ca6; }}
            QPushButton#tvX         {{ background: transparent; color: #8c8c8c; border: none; border-radius: 12px; font-size: 13px; padding: 0px; }}
            QPushButton#tvX:hover   {{ background-color: #3d3d3d; color: #ffffff; }}
        """)
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(0)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        t = QLabel(title); t.setObjectName("tvTitle")
        titles.addWidget(t)
        if filename:
            f = QLabel(filename); f.setObjectName("tvFile")
            titles.addWidget(f)
        head.addLayout(titles, 1)
        btnX = QPushButton("\u2715")
        btnX.setObjectName("tvX")
        btnX.setFixedSize(24, 24)
        btnX.setCursor(Qt.CursorShape.PointingHandCursor)
        btnX.setAutoDefault(False)
        btnX.clicked.connect(self.accept)
        head.addWidget(btnX, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(head)
        lay.addSpacing(10)

        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setPlainText(text)
        box.setFrameShape(QFrame.Shape.NoFrame)
        color = "#e0a43a" if missing else "#bdbdbd"
        box.setStyleSheet(f"""
            QPlainTextEdit {{ background-color: #1a1a1a; border: 1px solid #333333; border-radius: 6px;
                              color: {color}; font-family: {_MONO}; font-size: 12px; padding: 8px 10px; }}
        """)
        box.viewport().setStyleSheet("background: transparent;")
        lay.addWidget(box, 1)
        lay.addSpacing(12)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch()
        if not missing:
            self._btnCopy = QPushButton("Copy text")
            self._btnCopy.setObjectName("alOutline")
            self._btnCopy.setFixedHeight(34)
            self._btnCopy.setAutoDefault(False)
            self._btnCopy.setCursor(Qt.CursorShape.PointingHandCursor)
            self._btnCopy.clicked.connect(self._copy)
            row.addWidget(self._btnCopy)
        btnClose = QPushButton("Close")
        btnClose.setObjectName("alPrimary")
        btnClose.setFixedHeight(34)
        btnClose.setDefault(True)
        btnClose.setCursor(Qt.CursorShape.PointingHandCursor)
        btnClose.clicked.connect(self.accept)
        row.addWidget(btnClose)
        lay.addLayout(row)

    def _copy(self):
        QApplication.clipboard().setText(self._text)
        self._btnCopy.setText("Copied!")
        QTimer.singleShot(1200, lambda: self._btnCopy.setText("Copy text"))


def showTextViewer(parent, title, filename, text, missing=False):
    _run(_TextViewerDialog(parent, title, filename, text, missing), parent)