"""
main_window.py — Fenêtre principale de l'application.

Organisation de la fenêtre :

    ┌ Fichier  Outils  Protections  Aide ──────────────────────────────┐  ← barre de menus
    │ ┌──────────────┐ ┌──────────────────────────────────────────────┐ │
    │ │ ⬇ YouTube HD │ │                                              │ │
    │ │ ♫ Audio YT   │ │      Page de l'outil sélectionné             │ │  ← QStackedWidget
    │ │ ♪ Extraire   │ │      (une seule page visible à la fois)      │ │
    │ │ ⧉ Assembler  │ │                                              │ │
    │ └──────────────┘ └──────────────────────────────────────────────┘ │
    │ ffmpeg : détecté                       PO Token : actif           │  ← barre d'état
    └───────────────────────────────────────────────────────────────────┘

Chaque outil est accessible de trois façons : le menu « Outils », la barre
latérale, et les raccourcis clavier Ctrl+1 à Ctrl+4.

La barre latérale se replie (icônes seules) ou se déplie (icônes et texte) avec
le bouton « ☰ », le menu « Outils » ou Ctrl+B. L'état est mémorisé.

Le menu « Protections » regroupe les outils d'entretien qui permettent de
continuer à télécharger malgré les évolutions de YouTube (diagnostic, mise à
jour de yt-dlp, serveur PO Token).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from youtube_media_studio import APP_NAME, __version__
from youtube_media_studio.core import ffmpeg_utils as ff
from youtube_media_studio.core import maintenance
from youtube_media_studio.ui.help_dialog import HelpDialog
from youtube_media_studio.ui.pages import AudioDownloadPage, DownloadPage, ExtractPage, MergePage
from youtube_media_studio.ui.pages.download_page import YouTubePage
from youtube_media_studio.ui.task_dialogs import DiagnosticDialog, TaskDialog
from youtube_media_studio.ui.widgets import DEFAULT_OUTPUT_DIR, ToolPage

# Clé QSettings : démarrer le serveur PO Token au lancement de l'application.
_KEY_POT_AUTOSTART = "protections/pot_autostart"
# Clé QSettings : barre latérale dépliée (icônes et texte) ou repliée (icônes seules).
_KEY_SIDEBAR_EXPANDED = "window/sidebar_expanded"

# Largeurs de la barre latérale, en pixels.
_SIDEBAR_EXPANDED_WIDTH = 250
_SIDEBAR_COLLAPSED_WIDTH = 56


class MainWindow(QMainWindow):
    """Fenêtre principale : menus, navigation latérale et pages des outils."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1000, 860)
        self.setMinimumSize(840, 700)

        # Gestionnaire du serveur PO Token (démarré/arrêté par l'application).
        self.pot_server = maintenance.PotServer()

        # --- Création des pages -------------------------------------------------
        # (« icône  texte » de la barre latérale et du menu, page, raccourci)
        # Les deux espaces séparent l'icône du texte : voir _set_sidebar_expanded().
        self.pages: list[tuple[str, ToolPage, str]] = [
            ("⬇  Télécharger YouTube HD", DownloadPage(), "Ctrl+1"),
            ("♫  Télécharger l'audio YouTube", AudioDownloadPage(), "Ctrl+2"),
            ("♪  Extraire l'audio d'un fichier", ExtractPage(), "Ctrl+3"),
            ("⧉  Assembler vidéo + audio", MergePage(), "Ctrl+4"),
        ]

        # QStackedWidget : empile les pages et n'en affiche qu'une à la fois.
        self.stack = QStackedWidget()

        # Barre latérale : une entrée par page.
        self.sidebar = QListWidget()
        self.sidebar.setObjectName("sidebar")  # ciblé par la feuille de style
        self.sidebar.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for label, page, _shortcut in self.pages:
            # Chaque page est placée dans une zone défilante : si la fenêtre est
            # trop petite, une barre de défilement apparaît au lieu d'écraser le contenu.
            scroll = QScrollArea()
            scroll.setWidget(page)
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.Shape.NoFrame)
            self.stack.addWidget(scroll)
            QListWidgetItem(label, self.sidebar)
        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)

        # Bouton « ☰ » placé au-dessus de la liste : replie ou déplie la barre.
        self.sidebar_button = QToolButton()
        self.sidebar_button.setObjectName("sidebarToggle")
        self.sidebar_button.setText("☰")

        self.sidebar_panel = QFrame()
        self.sidebar_panel.setObjectName("sidebarPanel")
        panel_layout = QVBoxLayout(self.sidebar_panel)
        panel_layout.setContentsMargins(0, 8, 0, 0)
        panel_layout.setSpacing(0)
        panel_layout.addWidget(self.sidebar_button)
        panel_layout.addWidget(self.sidebar, 1)

        # --- Mise en page centrale ------------------------------------------------
        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.sidebar_panel)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        # --- Menus et barre d'état --------------------------------------------------
        self._build_menus()
        self.sidebar_button.clicked.connect(self.sidebar_action.trigger)
        self._set_sidebar_expanded(self.sidebar_action.isChecked())
        # Texte initial : le vrai état est vérifié une demi-seconde après l'ouverture.
        self.pot_status_label = QLabel("PO Token : vérification…  ")
        self.statusBar().addPermanentWidget(self.pot_status_label)
        self._update_status_bar()

        # Rafraîchissement périodique de l'état du serveur PO Token (toutes les 15 s).
        self.pot_timer = QTimer(self)
        self.pot_timer.timeout.connect(self._refresh_pot_status)
        self.pot_timer.start(15_000)

        # Restauration de la dernière page utilisée et de la géométrie de la fenêtre.
        settings = QSettings()
        page_index = settings.value("window/page", 0, type=int)
        self.sidebar.setCurrentRow(page_index if 0 <= page_index < len(self.pages) else 0)
        geometry = settings.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

        # Démarrage automatique du serveur PO Token (s'il est installé nativement).
        QTimer.singleShot(500, self._autostart_pot_server)

    # =====================================================================
    #  Menus
    # =====================================================================

    def _build_menus(self) -> None:
        """Construit la barre de menus « Fichier », « Outils », « Protections » et « Aide »."""
        menu_bar = self.menuBar()

        # ------------------------------------------------------- Fichier --
        file_menu = menu_bar.addMenu("&Fichier")  # « & » : Alt+F ouvre le menu
        open_downloads = QAction("Ouvrir le dossier de téléchargement", self)
        open_downloads.triggered.connect(self._open_default_folder)
        file_menu.addAction(open_downloads)
        file_menu.addSeparator()
        quit_action = QAction("&Quitter", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)  # Ctrl+Q
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        # -------------------------------------------------------- Outils --
        tools_menu = menu_bar.addMenu("&Outils")
        for index, (label, _page, shortcut) in enumerate(self.pages):
            action = QAction(label.split("  ", 1)[-1], self)  # libellé sans le symbole
            action.setShortcut(QKeySequence(shortcut))
            # « i=index » fige la valeur de la boucle dans la fonction anonyme.
            action.triggered.connect(lambda _checked=False, i=index: self.sidebar.setCurrentRow(i))
            tools_menu.addAction(action)

        tools_menu.addSeparator()
        self.sidebar_action = QAction("Déplier la barre latérale", self)
        self.sidebar_action.setShortcut(QKeySequence("Ctrl+B"))
        self.sidebar_action.setCheckable(True)
        self.sidebar_action.setChecked(QSettings().value(_KEY_SIDEBAR_EXPANDED, True, type=bool))
        self.sidebar_action.toggled.connect(self._set_sidebar_expanded)
        tools_menu.addAction(self.sidebar_action)

        # --------------------------------------------------- Protections --
        protect_menu = menu_bar.addMenu("&Protections")

        diagnostic = QAction("Diagnostic…", self)
        diagnostic.triggered.connect(lambda: DiagnosticDialog(self).exec())
        protect_menu.addAction(diagnostic)

        help_blocked = QAction("Que faire si YouTube bloque ?", self)
        help_blocked.triggered.connect(self._show_blocked_help)
        protect_menu.addAction(help_blocked)

        protect_menu.addSeparator()

        update = QAction("Mettre à jour yt-dlp (version stable)", self)
        update.triggered.connect(lambda: self._update_ytdlp(nightly=False))
        protect_menu.addAction(update)

        nightly = QAction("Installer yt-dlp nightly (corrections les plus récentes)", self)
        nightly.triggered.connect(lambda: self._update_ytdlp(nightly=True))
        protect_menu.addAction(nightly)

        protect_menu.addSeparator()

        install_pot = QAction("Installer le serveur PO Token (Node.js)…", self)
        install_pot.triggered.connect(self._install_pot_server)
        protect_menu.addAction(install_pot)

        start_pot = QAction("Démarrer le serveur PO Token", self)
        start_pot.triggered.connect(self._start_pot_server)
        protect_menu.addAction(start_pot)

        stop_pot = QAction("Arrêter le serveur PO Token", self)
        stop_pot.triggered.connect(self._stop_pot_server)
        protect_menu.addAction(stop_pot)

        self.autostart_action = QAction("Démarrer le serveur PO Token au lancement", self)
        self.autostart_action.setCheckable(True)
        self.autostart_action.setChecked(QSettings().value(_KEY_POT_AUTOSTART, True, type=bool))
        self.autostart_action.toggled.connect(
            lambda checked: QSettings().setValue(_KEY_POT_AUTOSTART, checked)
        )
        protect_menu.addAction(self.autostart_action)

        # ---------------------------------------------------------- Aide --
        help_menu = menu_bar.addMenu("&Aide")
        # Guides pas à pas (fenêtre à onglets, voir help_dialog.py). F1 ouvre le premier.
        for text, tab, shortcut in (
            ("Guide : utiliser l'authentification", HelpDialog.TAB_AUTH, "F1"),
            ("Guide : récupérer le fichier cookies.txt", HelpDialog.TAB_COOKIES, None),
            ("Guide : utiliser le serveur PO Token", HelpDialog.TAB_POT, None),
        ):
            guide = QAction(text, self)
            if shortcut:
                guide.setShortcut(QKeySequence(shortcut))
            guide.triggered.connect(lambda _checked=False, t=tab: HelpDialog(self, t).exec())
            help_menu.addAction(guide)
        help_menu.addSeparator()

        check_ffmpeg = QAction("Vérifier ffmpeg", self)
        check_ffmpeg.triggered.connect(self._show_ffmpeg_info)
        help_menu.addAction(check_ffmpeg)
        about = QAction("À &propos", self)
        about.triggered.connect(self._show_about)
        help_menu.addAction(about)

    # =====================================================================
    #  Barre latérale
    # =====================================================================

    def _set_sidebar_expanded(self, expanded: bool) -> None:
        """Affiche les icônes et le texte (dépliée) ou les icônes seules (repliée)."""
        for index, (label, _page, shortcut) in enumerate(self.pages):
            icon, text = label.split("  ", 1)
            item = self.sidebar.item(index)
            item.setText(label if expanded else icon)
            item.setTextAlignment(
                Qt.AlignmentFlag.AlignVCenter
                | (Qt.AlignmentFlag.AlignLeft if expanded else Qt.AlignmentFlag.AlignHCenter)
            )
            # Repliée, l'info-bulle est le seul moyen de lire le nom de l'outil.
            item.setToolTip("" if expanded else f"{text} ({shortcut})")
            item.setData(Qt.ItemDataRole.AccessibleTextRole, text)  # lecteurs d'écran

        hint = "Replier la barre latérale" if expanded else "Déplier la barre latérale"
        self.sidebar_button.setToolTip(f"{hint} (Ctrl+B)")
        self.sidebar_button.setAccessibleName(hint)
        self.sidebar_panel.setFixedWidth(
            _SIDEBAR_EXPANDED_WIDTH if expanded else _SIDEBAR_COLLAPSED_WIDTH
        )

        # La feuille de style adapte les marges selon cette propriété ; Qt ne
        # réévalue les règles que si on lui demande de réappliquer le style.
        self.sidebar.setProperty("collapsed", not expanded)
        self.sidebar.style().unpolish(self.sidebar)
        self.sidebar.style().polish(self.sidebar)

        QSettings().setValue(_KEY_SIDEBAR_EXPANDED, expanded)

    # =====================================================================
    #  Actions : Fichier / Aide
    # =====================================================================

    def _open_default_folder(self) -> None:
        """Ouvre le dossier de téléchargement vidéo configuré (ou celui par défaut)."""
        folder = QSettings().value("video/output_dir", str(DEFAULT_OUTPUT_DIR), type=str)
        path = Path(folder or DEFAULT_OUTPUT_DIR)
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _show_ffmpeg_info(self) -> None:
        """Indique où se trouvent ffmpeg et ffprobe."""
        ffmpeg, ffprobe = ff.find_ffmpeg(), ff.find_ffprobe()
        if ffmpeg and ffprobe:
            QMessageBox.information(self, "ffmpeg", f"ffmpeg : {ffmpeg}\nffprobe : {ffprobe}")
        else:
            QMessageBox.warning(
                self,
                "ffmpeg introuvable",
                "ffmpeg et/ou ffprobe sont absents du PATH.\n\n"
                "Ils sont indispensables pour fusionner la HD, convertir, extraire et assembler.\n"
                "Installation conseillée : winget install Gyan.FFmpeg\n"
                "Puis redémarrez l'application.",
            )

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            f"À propos de {APP_NAME}",
            f"<h3>{APP_NAME} {__version__}</h3>"
            "<p>Téléchargement YouTube HD et audio, extraction audio et assemblage vidéo/audio.</p>"
            "<p>Construit avec Qt for Python (PySide6), yt-dlp et ffmpeg.</p>"
            "<p><i>Ne téléchargez que des contenus que vous avez le droit de copier.</i></p>",
        )

    def _show_blocked_help(self) -> None:
        """Marche à suivre quand YouTube refuse le téléchargement."""
        QMessageBox.information(
            self,
            "Que faire si YouTube bloque ?",
            "<p>Essayez ces solutions dans l'ordre :</p><ol>"
            "<li><b>Mettre à jour yt-dlp</b> (menu Protections). YouTube change souvent ; "
            "lancer.bat le fait aussi à chaque démarrage. Si la version stable ne suffit pas, "
            "essayez la version <b>nightly</b>.</li>"
            "<li>Laisser cochée l'option <b>« essayer automatiquement d'autres méthodes »</b> "
            "(cadre Protections YouTube).</li>"
            "<li><b>Installer puis démarrer le serveur PO Token</b> : il génère les jetons "
            "anti-robot exigés par YouTube.</li>"
            "<li>Installer <b>Deno</b> (<code>winget install DenoLand.Deno</code>), le moteur "
            "JavaScript recommandé par yt-dlp.</li>"
            "<li>Utiliser des <b>cookies</b> : fichier cookies.txt exporté depuis un navigateur "
            "connecté à YouTube (de préférence un compte secondaire), ou Firefox. Chrome/Edge "
            "chiffrent leurs cookies et sont souvent illisibles sous Windows.</li>"
            "<li>Si votre adresse IP est limitée (erreur 429) : patienter, changer de réseau ou "
            "utiliser un <b>proxy</b>.</li></ol>"
            "<p>Le menu <b>Protections › Diagnostic</b> indique ce qui manque.</p>",
        )

    # =====================================================================
    #  Actions : Protections
    # =====================================================================

    def _any_busy(self) -> bool:
        return any(page.is_busy() for _label, page, _shortcut in self.pages)

    def _update_ytdlp(self, nightly: bool) -> None:
        """Met à jour yt-dlp (stable ou nightly) dans l'environnement de l'application."""
        if self._any_busy():
            QMessageBox.warning(self, "Opération en cours", "Attendez la fin des téléchargements en cours.")
            return
        try:
            worker = maintenance.make_update_worker(nightly)
        except RuntimeError as exc:
            QMessageBox.critical(self, "Mise à jour impossible", str(exc))
            return
        channel = "nightly" if nightly else "stable"
        dialog = TaskDialog(
            f"Mise à jour de yt-dlp ({channel})",
            "Téléchargement de la dernière version de yt-dlp et de ses scripts JavaScript. "
            + ("La version nightly sera conservée aux prochains lancements." if nightly else
               "lancer.bat effectue aussi cette mise à jour à chaque démarrage."),
            worker,
            self,
        )
        dialog.exec()
        if dialog.success:
            QMessageBox.information(
                self, "Mise à jour terminée",
                "yt-dlp a été mis à jour.\nRedémarrez l'application pour utiliser la nouvelle version.",
            )

    def _install_pot_server(self) -> None:
        """Clone et compile le serveur PO Token dans le dossier tools/ du projet."""
        answer = QMessageBox.question(
            self,
            "Installer le serveur PO Token",
            "Le serveur « bgutil-ytdlp-pot-provider » va être téléchargé depuis GitHub "
            f"dans :\n{maintenance.pot_install_dir()}\n\n"
            "puis compilé avec Node.js (npm ci + tsc). Cela nécessite git et Node.js 22+ "
            "et prend une à deux minutes.\n\nContinuer ?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._stop_pot_server(quiet=True)  # libère les fichiers d'une installation précédente
        try:
            worker = maintenance.make_pot_install_worker()
        except RuntimeError as exc:
            QMessageBox.critical(self, "Installation impossible", str(exc))
            return
        dialog = TaskDialog("Installation du serveur PO Token",
                            "Récupération et compilation du serveur PO Token…", worker, self)
        dialog.exec()
        if dialog.success:
            self._start_pot_server()

    def _start_pot_server(self) -> None:
        try:
            message = self.pot_server.start()
        except RuntimeError as exc:
            QMessageBox.warning(self, "Serveur PO Token", str(exc))
            return
        self.statusBar().showMessage(message, 8000)
        # Le serveur met une à deux secondes à répondre : on vérifie un peu plus tard.
        QTimer.singleShot(2500, self._refresh_pot_status)

    def _stop_pot_server(self, quiet: bool = False) -> None:
        self.pot_server.stop()
        self.pot_server.stop_docker()
        if not quiet:
            self.statusBar().showMessage("Serveur PO Token arrêté.", 5000)
        QTimer.singleShot(1000, self._refresh_pot_status)

    def _autostart_pot_server(self) -> None:
        """Au lancement : démarre le serveur natif s'il est installé et que l'option est cochée."""
        if (
            self.autostart_action.isChecked()
            and maintenance.PotServer.is_installed()
            and not maintenance.PotServer.is_running()
        ):
            try:
                self.statusBar().showMessage(self.pot_server.start(), 8000)
            except RuntimeError:
                pass  # pas bloquant : yt-dlp fonctionne aussi sans PO Token
            QTimer.singleShot(3000, self._refresh_pot_status)
        else:
            self._refresh_pot_status()

    # =====================================================================
    #  Barre d'état
    # =====================================================================

    def _refresh_pot_status(self) -> None:
        """Met à jour l'indicateur « PO Token » et le cadre Protections des pages YouTube."""
        version = maintenance.pot_server_status(timeout=0.3)
        self.pot_status_label.setText(f"PO Token : {'actif' if version else 'inactif'}  ")
        for _label, page, _shortcut in self.pages:
            if isinstance(page, YouTubePage):
                page.protections.refresh_pot_status()

    def _update_status_bar(self) -> None:
        """Affiche à gauche l'état de ffmpeg et l'âge de yt-dlp."""
        messages = []
        if ff.find_ffmpeg() and ff.find_ffprobe():
            messages.append("ffmpeg détecté")
        else:
            messages.append("⚠ ffmpeg introuvable (winget install Gyan.FFmpeg)")
        version = maintenance.package_version("yt-dlp")
        age = maintenance.ytdlp_age_days()
        if version:
            text = f"yt-dlp {version}"
            if age is not None and age > 45:
                text += " ⚠ ancien : menu Protections › Mettre à jour"
            messages.append(text)
        self.statusBar().showMessage("  •  ".join(messages))

    # =====================================================================
    #  Fermeture de la fenêtre
    # =====================================================================

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (nom imposé par Qt)
        """
        Appelée par Qt quand l'utilisateur ferme la fenêtre.

        Si une opération est en cours, on demande confirmation, puis on annule
        proprement les workers et on attend la fin de leurs threads. Le serveur
        PO Token démarré par l'application est arrêté.
        """
        busy = [page for _label, page, _shortcut in self.pages if page.is_busy()]
        if busy:
            answer = QMessageBox.question(
                self,
                "Opération en cours",
                "Une opération est encore en cours.\nVoulez-vous l'annuler et quitter ?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()  # on reste ouvert
                return
            for page in busy:
                page.cancel()
            for page in busy:
                if page.worker is not None:
                    page.worker.wait(10_000)  # 10 s maximum par opération

        self.pot_timer.stop()
        self.pot_server.stop()  # n'arrête que le serveur natif lancé par nous

        settings = QSettings()
        settings.setValue("window/page", self.sidebar.currentRow())
        settings.setValue("window/geometry", self.saveGeometry())
        event.accept()
