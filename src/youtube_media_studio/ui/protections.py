"""
protections.py — Cadre « Protections YouTube » partagé par les outils YouTube.

Il regroupe les réglages qui aident à passer les protections de YouTube :
    - l'authentification (fichier cookies.txt ou cookies d'un navigateur) ;
    - un proxy facultatif (vidéos bloquées dans votre pays, IP bannie…) ;
    - le repli automatique sur d'autres méthodes en cas de blocage ;
    - l'état du serveur PO Token.

Les réglages sont enregistrés dans QSettings et donc COMMUNS aux outils
« Vidéo » et « Audio » : ce qui est saisi dans l'un se retrouve dans l'autre.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QGroupBox, QLabel, QLineEdit

from youtube_media_studio.core import maintenance
from youtube_media_studio.core.youtube import NetworkSettings
from youtube_media_studio.ui.help_dialog import HelpDialog
from youtube_media_studio.ui.widgets import PathSelector

# Sources d'authentification : (libellé, valeur interne)
AUTH_SOURCES: list[tuple[str, str | None]] = [
    ("Aucune (vidéos publiques)", None),
    ("Fichier cookies.txt (recommandé)", "file"),
    ("Cookies de Firefox", "firefox"),
    ("Cookies de Chrome (souvent bloqué sous Windows)", "chrome"),
    ("Cookies d'Edge (souvent bloqué sous Windows)", "edge"),
    ("Cookies de Brave (souvent bloqué sous Windows)", "brave"),
]

# Clés QSettings partagées
_KEY_AUTH = "protections/auth"
_KEY_COOKIES = "protections/cookies_file"
_KEY_PROXY = "protections/proxy"
_KEY_FALLBACK = "protections/auto_fallback"


class ProtectionsBox(QGroupBox):
    """Cadre de réglages anti-blocage, avec sauvegarde automatique."""

    def __init__(self, parent=None) -> None:
        super().__init__("Protections YouTube", parent)
        self._loading = False  # évite d'enregistrer pendant le chargement

        self.auth_combo = QComboBox()
        for label, value in AUTH_SOURCES:
            self.auth_combo.addItem(label, value)

        self.cookies_selector = PathSelector(
            mode="file",
            file_filter="Fichier cookies (*.txt);;Tous les fichiers (*.*)",
            placeholder="Fichier cookies.txt au format Netscape",
        )

        self.proxy_edit = QLineEdit()
        self.proxy_edit.setPlaceholderText("Facultatif — ex. http://hote:port ou socks5://hote:port")

        self.fallback_check = QCheckBox(
            "En cas de blocage, essayer automatiquement d'autres méthodes d'accès"
        )
        self.fallback_check.setToolTip(
            "YouTube expose plusieurs « clients » (Web, TV, visionOS…). Si l'un est bloqué,\n"
            "l'application en essaie un autre, ce qui contourne la plupart des erreurs 403\n"
            "et « Sign in to confirm you're not a bot »."
        )

        self.pot_label = QLabel()
        self.pot_label.setObjectName("hint")
        self.pot_label.setWordWrap(True)

        # Liens vers le guide du menu Aide (ouvert directement sur le bon onglet).
        self.help_label = QLabel(
            '<a href="0">Comment s&#39;authentifier ?</a> &nbsp;•&nbsp; '
            '<a href="1">Obtenir le fichier cookies.txt</a> &nbsp;•&nbsp; '
            '<a href="2">Utiliser le serveur PO Token</a>'
        )
        self.help_label.linkActivated.connect(self._open_help)

        form = QFormLayout(self)
        form.addRow("Authentification :", self.auth_combo)
        form.addRow("Fichier :", self.cookies_selector)
        form.addRow("Proxy :", self.proxy_edit)
        form.addRow("", self.fallback_check)
        form.addRow("PO Token :", self.pot_label)
        form.addRow("Aide :", self.help_label)

        self.load()

        # Toute modification est enregistrée immédiatement.
        self.auth_combo.currentIndexChanged.connect(self._on_changed)
        self.cookies_selector.path_changed.connect(self._on_changed)
        self.proxy_edit.textChanged.connect(self._on_changed)
        self.fallback_check.toggled.connect(self._on_changed)

    def _open_help(self, tab: str) -> None:
        """Ouvre le guide sur l'onglet correspondant au lien cliqué (0, 1 ou 2)."""
        HelpDialog(self.window(), int(tab)).exec()

    # ---------------------------------------------------------- Persistance --

    def load(self) -> None:
        """Relit les réglages (appelé aussi quand la page redevient visible)."""
        self._loading = True
        settings = QSettings()
        auth = settings.value(_KEY_AUTH, "", type=str) or None
        index = self.auth_combo.findData(auth)
        self.auth_combo.setCurrentIndex(max(index, 0))
        self.cookies_selector.set_path(settings.value(_KEY_COOKIES, "", type=str))
        self.proxy_edit.setText(settings.value(_KEY_PROXY, "", type=str))
        self.fallback_check.setChecked(settings.value(_KEY_FALLBACK, True, type=bool))
        self._loading = False
        self._update_widgets()
        self.refresh_pot_status()

    def _on_changed(self) -> None:
        self._update_widgets()
        if self._loading:
            return
        settings = QSettings()
        settings.setValue(_KEY_AUTH, self.auth_combo.currentData() or "")
        settings.setValue(_KEY_COOKIES, self.cookies_selector.path())
        settings.setValue(_KEY_PROXY, self.proxy_edit.text().strip())
        settings.setValue(_KEY_FALLBACK, self.fallback_check.isChecked())

    def _update_widgets(self) -> None:
        """Le sélecteur de fichier n'est actif que pour la source « Fichier cookies.txt »."""
        self.cookies_selector.setEnabled(self.auth_combo.currentData() == "file")

    def refresh_pot_status(self) -> None:
        """Affiche si le serveur PO Token répond."""
        version = maintenance.pot_server_status()
        if version:
            self.pot_label.setText(f"✔ Serveur actif (version {version}) — jetons générés automatiquement.")
        else:
            self.pot_label.setText(
                "Serveur inactif — facultatif. En cas de blocage persistant : "
                "menu Protections › Installer / Démarrer le serveur PO Token."
            )

    # --------------------------------------------------------------- Lecture --

    def settings(self) -> NetworkSettings | None:
        """
        Retourne les réglages saisis, ou ``None`` s'ils sont incomplets
        (un message est alors affiché par l'appelant).
        """
        auth = self.auth_combo.currentData()
        cookies_file = None
        browser = None
        if auth == "file":
            cookies_file = self.cookies_selector.path() or None
            if not cookies_file:
                return None
        elif auth:
            browser = auth
        return NetworkSettings(
            cookies_file=cookies_file,
            browser=browser,
            proxy=self.proxy_edit.text().strip() or None,
            auto_fallback=self.fallback_check.isChecked(),
        )
