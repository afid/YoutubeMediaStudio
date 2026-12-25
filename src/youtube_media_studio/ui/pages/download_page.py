"""
download_page.py — Pages « Télécharger YouTube HD » et « Télécharger l'audio YouTube ».

Les deux outils fonctionnent en DEUX temps :

    1. **Analyse** (``AnalyzeWorker``) : on interroge YouTube sans rien télécharger
       pour connaître les versions disponibles. Plusieurs méthodes d'accès sont
       essayées si YouTube bloque la première.
    2. **Choix puis téléchargement** : la fenêtre ``QualityDialog`` affiche les
       versions ; une fois la version choisie, ``DownloadWorker`` la télécharge
       (avec, là aussi, repli automatique sur d'autres méthodes en cas d'échec).

La classe commune :class:`YouTubePage` contient toute la logique ; les classes
:class:`DownloadPage` (vidéo) et :class:`AudioDownloadPage` (audio) ne font que
la paramétrer.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFormLayout, QGroupBox, QHBoxLayout, QLineEdit, QPushButton

from youtube_media_studio.core.workers import AnalyzeWorker, BaseWorker, DownloadWorker
from youtube_media_studio.core.youtube import VideoAnalysis
from youtube_media_studio.ui.protections import ProtectionsBox
from youtube_media_studio.ui.quality_dialog import QualityDialog
from youtube_media_studio.ui.widgets import DEFAULT_OUTPUT_DIR, PathSelector, ToolPage


class YouTubePage(ToolPage):
    """
    Logique commune aux outils YouTube.

    Args:
        mode: ``"video"`` ou ``"audio"``.
        title / subtitle: textes de l'en-tête.
    """

    def __init__(self, mode: str, title: str, subtitle: str, parent=None) -> None:
        super().__init__(
            title=title,
            subtitle=subtitle,
            action_label="Analyser les qualités",
            parent=parent,
        )
        self.mode = mode
        # Résultat de l'analyse en attente d'affichage (voir _on_thread_finished).
        self._pending_analysis: VideoAnalysis | None = None
        # Réglages utilisés pour l'analyse, réutilisés pour le téléchargement.
        self._settings = None
        self._analyzing = False

        # ------------------------------------------------------------ URL --
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("https://www.youtube.com/watch?v=…")
        # Entrée dans le champ = lancer l'analyse.
        self.url_edit.returnPressed.connect(self.start)

        paste_button = QPushButton("Coller")
        paste_button.setToolTip("Coller l'URL contenue dans le presse-papiers")
        paste_button.clicked.connect(self._paste_url)

        url_box = QGroupBox("Adresse de la vidéo YouTube")
        url_layout = QHBoxLayout(url_box)
        url_layout.addWidget(self.url_edit, 1)
        url_layout.addWidget(paste_button)

        # --------------------------------------------------- Destination --
        self.output_selector = PathSelector(
            mode="dir",
            placeholder="Dossier de destination",
            settings_key=f"{mode}/output_dir",
        )
        if not self.output_selector.path():
            # Reprise du dossier choisi avec la version précédente de l'application.
            previous = QSettings().value("download/output_dir", "", type=str) if mode == "video" else ""
            self.output_selector.set_path(previous or str(DEFAULT_OUTPUT_DIR))

        output_box = QGroupBox("Destination")
        output_form = QFormLayout(output_box)
        output_form.addRow("Enregistrer dans :", self.output_selector)

        # ---------------------------------------------------- Protections --
        self.protections = ProtectionsBox()

        self.add_section(url_box)
        self.add_section(output_box)
        self.add_section(self.protections)

    # ------------------------------------------------------------- Qt --

    def showEvent(self, event) -> None:  # noqa: N802 (nom imposé par Qt)
        """À chaque affichage, on relit les réglages partagés (modifiés ailleurs ?)."""
        super().showEvent(event)
        if not self.is_busy():
            self.protections.load()

    # --------------------------------------------------------- Interne --

    def _paste_url(self) -> None:
        self.url_edit.setText(QGuiApplication.clipboard().text().strip())

    # ------------------------------------------- Étape 1 : l'analyse --

    def create_worker(self) -> BaseWorker | None:
        """Valide la saisie et prépare l'ANALYSE de l'URL."""
        url = self.url_edit.text().strip()
        if not url.startswith(("http://", "https://")):
            self.warn("Veuillez saisir une adresse valide (commençant par https://).")
            return None

        settings = self.protections.settings()
        if settings is None:
            self.warn("Veuillez choisir le fichier cookies.txt (cadre « Protections YouTube »).")
            return None
        if self.ensure_output_dir(self.output_selector) is None:
            return None

        self._settings = settings
        self._pending_analysis = None
        self._analyzing = True
        worker = AnalyzeWorker(url, settings, mode=self.mode)
        # Le résultat est conservé ; la fenêtre de choix s'ouvrira quand le thread
        # sera complètement terminé (voir _on_thread_finished).
        worker.analyzed.connect(self._store_analysis)
        return worker

    def _store_analysis(self, analysis: VideoAnalysis) -> None:
        self._pending_analysis = analysis

    def _on_succeeded(self, output: str) -> None:
        """Fin d'une tâche : l'analyse ne produit pas de fichier, contrairement au téléchargement."""
        if self._analyzing:
            self.progress_panel.finish("Analyse terminée : choisissez la version à télécharger.", success=True)
        else:
            super()._on_succeeded(output)

    # ------------------------------ Étape 2 : choix puis téléchargement --

    def _on_thread_finished(self) -> None:
        super()._on_thread_finished()
        was_analyzing, self._analyzing = self._analyzing, False
        analysis, self._pending_analysis = self._pending_analysis, None
        if not was_analyzing or analysis is None:
            return

        # Fenêtre « Quelle version voulez-vous ? »
        dialog = QualityDialog(analysis, self.mode, self)
        if dialog.exec() != QualityDialog.DialogCode.Accepted:
            self.progress_panel.set_status("Téléchargement abandonné.")
            return
        choice = dialog.selected_choice()
        if choice is None:
            return

        output_dir = self.ensure_output_dir(self.output_selector)
        if output_dir is None:
            return

        self.progress_panel.append_log(f"Version choisie : {choice.label}")
        self.launch(
            DownloadWorker(
                url=analysis.url,
                choice=choice,
                container=dialog.container(),
                output_dir=output_dir,
                settings=self._settings,
                strategy=analysis.strategy,
                embed_metadata=dialog.embed_metadata(),
            ),
            reset=False,  # on garde le journal de l'analyse
        )


class DownloadPage(YouTubePage):
    """Outil 1 : télécharger une vidéo YouTube en HD."""

    def __init__(self, parent=None) -> None:
        super().__init__(
            mode="video",
            title="Télécharger une vidéo YouTube en HD",
            subtitle=(
                "Collez l'adresse d'une vidéo puis cliquez sur « Analyser les qualités » : "
                "l'application liste toutes les versions disponibles (jusqu'à 4K / HDR) "
                "et vous demande laquelle télécharger."
            ),
            parent=parent,
        )


class AudioDownloadPage(YouTubePage):
    """Outil 2 : télécharger uniquement l'audio d'une vidéo YouTube."""

    def __init__(self, parent=None) -> None:
        super().__init__(
            mode="audio",
            title="Télécharger l'audio d'une vidéo YouTube",
            subtitle=(
                "Collez l'adresse d'une vidéo puis cliquez sur « Analyser les qualités » : "
                "choisissez ensuite la piste d'origine (sans perte) ou une conversion "
                "MP3 / AAC / FLAC / WAV. La vidéo n'est pas téléchargée."
            ),
            parent=parent,
        )
