"""
style.py — Thème visuel de l'application.

Qt permet d'habiller les widgets avec une feuille de style proche du CSS,
appelée **QSS**. On utilise ici le style « Fusion » (identique sur Windows,
macOS et Linux) auquel on applique une palette sombre et quelques règles QSS.
"""

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

# Couleurs principales (réutilisées dans la palette et la feuille QSS).
BACKGROUND = "#1e1f24"   # fond de la fenêtre
SURFACE = "#2a2c33"      # fond des cadres / champs
BORDER = "#3c3f48"       # bordures discrètes
TEXT = "#e6e6e6"         # texte principal
TEXT_MUTED = "#9aa0a6"   # texte secondaire
ACCENT = "#e53935"       # rouge « YouTube » pour les actions principales
ACCENT_HOVER = "#ff5a52"

# Feuille de style QSS. Les sélecteurs du type « QPushButton#primary » ciblent
# les widgets dont on a défini le nom d'objet avec setObjectName("primary").
STYLESHEET = f"""
QWidget {{
    font-size: 10pt;
}}

/* --- Barre latérale de navigation --- */
QFrame#sidebarPanel {{
    background: {SURFACE};
    border: none;
    border-right: 1px solid {BORDER};
}}
QToolButton#sidebarToggle {{
    background: transparent;
    border: none;
    border-radius: 6px;
    margin-left: 8px;
    padding: 8px 12px;
    color: {TEXT_MUTED};
}}
QToolButton#sidebarToggle:hover {{
    background: #30323a;
    color: {TEXT};
}}
QListWidget#sidebar {{
    background: {SURFACE};
    border: none;
    padding-top: 8px;
    outline: none;
}}
QListWidget#sidebar::item {{
    padding: 14px 16px;
    border-left: 3px solid transparent;
    color: {TEXT_MUTED};
}}
/* Barre repliée : icônes seules, centrées (3 px compensent la bordure gauche). */
QListWidget#sidebar[collapsed="true"]::item {{
    padding: 14px 3px 14px 0;
}}
QListWidget#sidebar::item:selected {{
    background: {BACKGROUND};
    border-left: 3px solid {ACCENT};
    color: {TEXT};
}}
QListWidget#sidebar::item:hover:!selected {{
    background: #30323a;
}}

/* --- Titres et textes d'aide --- */
QLabel#pageTitle {{
    font-size: 18pt;
    font-weight: 600;
}}
QLabel#pageSubtitle, QLabel#hint {{
    color: {TEXT_MUTED};
}}

/* --- Cadres de regroupement --- */
QGroupBox {{
    border: 1px solid {BORDER};
    border-radius: 8px;
    margin-top: 14px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 4px;
}}

/* --- Champs de saisie --- */
QLineEdit, QComboBox, QPlainTextEdit {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 8px;
}}
QLineEdit:focus, QComboBox:focus {{
    border: 1px solid {ACCENT};
}}

/* --- Boutons --- */
QPushButton {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 7px 14px;
}}
QPushButton:hover {{
    background: #353842;
}}
QPushButton:disabled {{
    color: #6b6f76;
}}
QPushButton#primary {{
    background: {ACCENT};
    border: none;
    color: white;
    font-weight: 600;
    padding: 10px 22px;
}}
QPushButton#primary:hover {{
    background: {ACCENT_HOVER};
}}
QPushButton#primary:disabled {{
    background: #5a2a2a;
    color: #b0b0b0;
}}

/* --- Barre de progression --- */
QProgressBar {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 6px;
    text-align: center;
    height: 24px;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #c62828, stop:1 {ACCENT_HOVER});
    border-radius: 5px;
}}

/* --- Journal --- */
QPlainTextEdit#log {{
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 9pt;
    color: #c8c8c8;
}}
"""


def apply_theme(app: QApplication) -> None:
    """Applique le style Fusion, une palette sombre et la feuille QSS à toute l'application."""
    app.setStyle("Fusion")

    # La palette définit les couleurs « système » utilisées par les widgets
    # qui ne sont pas couverts par la feuille QSS (menus, info-bulles, dialogues…).
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BACKGROUND))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(BACKGROUND))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("white"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(TEXT_MUTED))
    palette.setColor(QPalette.ColorRole.Link, QColor(ACCENT_HOVER))
    app.setPalette(palette)

    app.setStyleSheet(STYLESHEET)
