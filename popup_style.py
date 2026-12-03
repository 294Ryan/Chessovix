# -*- coding: utf-8 -*-
"""popup_style.py — Shared look for combo boxes, context/branch menus and tooltips.

  - TOOLTIP_QSS         : Global tooltip style (installed on QApplication at startup in main.py;
                          the settings window's own stylesheet references the same text, so
                          both always match)
  - styleMenu(menu, ...): Turn a QMenu into a rounded dark card (frameless + transparent background)
  - COMBO_POPUP_QSS     : Style of the QComboBox popup list (referenced by the settings window stylesheet)
  - polishComboPopups() : Make the item style (rounded corners, padding) of QComboBox popup lists
    actually take effect

Rounded QMenu corners need a frameless window, a transparent background and the system shadow turned
off, so menus have no shadow, only a 1px border.
"""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QComboBox, QListView, QStyledItemDelegate

from paths import resourcePath

# Small corner radius: QToolTip is a separate top-level window, and a large radius would expose the
# window's background color at the corners.
TOOLTIP_QSS = """
QToolTip {
    background-color: #1e1e1e;
    color: #dddddd;
    border: 1px solid #444444;
    border-radius: 4px;
    font-size: 11px;
    margin: 0px;
    padding: 1px 3px;
}
"""

COMBO_POPUP_QSS = """
QComboBoxPrivateContainer {
    background: transparent;
    border: none;
}
QComboBox QAbstractItemView {
    background-color: #252525;
    border: 1px solid #3a3a3a;
    border-radius: 8px;
    padding: 4px;
    outline: 0;
    color: #d8d8d8;
    selection-background-color: #2d5a8e;
    selection-color: #ffffff;
}
QComboBox QAbstractItemView::item {
    min-height: 23px;
    padding: 1px 8px;
    border-radius: 5px;
}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {
    background-color: #2d5a8e;
    color: #ffffff;
}
"""

def _menuIconUrl(indicator, selected=False):
    """Return the URL of a menu ✓/● icon.

    The icons are static PNGs bundled with the app (assets/icons/menu_check and menu_dot; the
    _selected suffix is the white variant used on the selected row; 14×14, transparent background,
    blue #4a9eff / white #ffffff). The url() in a Qt stylesheet needs forward slashes.
    """
    name = f"menu_{indicator}{'_selected' if selected else ''}.png"
    return resourcePath("assets", "icons", name).replace("\\", "/")


def styleMenu(menu, indicator="check"):
    """Apply the unified menu look.

    indicator: "check" (✓, for mode selection) or "dot" (●, for branch selection); shown only for
    checkable, mutually exclusive actions. Disabled actions become small heading rows.
    """
    normal, hover = _menuIconUrl(indicator), _menuIconUrl(indicator, True)
    menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint
                        | Qt.WindowType.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    menu.setStyleSheet(f"""
        QMenu {{
            background-color: #252525;
            border: 1px solid #3a3a3a;
            border-radius: 8px;
            padding: 4px;
            color: #d8d8d8;
            font-size: 12px;
        }}
        QMenu::item {{
            padding: 6px 14px 6px 6px;
            border-radius: 5px;
        }}
        QMenu::item:selected {{ background-color: #2d5a8e; color: #ffffff; }}
        QMenu::item:disabled {{ color: #777777; font-size: 10px; }}
        QMenu::separator {{ height: 1px; background: #333333; margin: 4px 6px; }}
        QMenu::indicator {{ width: 14px; height: 14px; margin-left: 6px; }}
        QMenu::indicator:non-exclusive:unchecked, QMenu::indicator:exclusive:unchecked {{ image: none; }}
        QMenu::indicator:exclusive:checked          {{ image: url("{normal}"); }}
        QMenu::indicator:exclusive:checked:selected {{ image: url("{hover}"); }}
    """)


def polishComboPopups(root):
    """Make the item styles of QComboBox popups take effect.

    By default a QComboBox popup ignores the stylesheet's ::item rules (rounded corners, padding,
    hover color); a QStyledItemDelegate is needed for them to apply. Run once for every QComboBox
    under root.
    """
    for combo in root.findChildren(QComboBox):
        # Replace the view with a QListView: the default view ignores the ::item min-height/padding,
        # so the items get cramped. The spacing leaves a gap between adjacent items (especially the
        # selection highlight).
        view = QListView()
        view.setSpacing(1)
        combo.setView(view)
        combo.setItemDelegate(QStyledItemDelegate(combo))
        # Make the popup container frameless with a transparent background, so the view's own 8px
        # rounded corners do not expose a square background.
        container = view.window()
        if container is not view:
            container.setWindowFlags(container.windowFlags() | Qt.WindowType.FramelessWindowHint
                                     | Qt.WindowType.NoDropShadowWindowHint)
            container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)