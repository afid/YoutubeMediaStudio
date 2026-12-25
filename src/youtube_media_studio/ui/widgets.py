"""
widgets.py — Composants graphiques réutilisés par les trois pages.

- :class:`PathSelector`  : champ texte + bouton « Parcourir… » (fichier ou dossier),
  qui accepte aussi le glisser-déposer depuis l'Explorateur Windows.
- :class:`ProgressPanel` : barre de progression + message d'état + journal détaillé.
- :class:`ToolPage`      : classe de base des pages, qui gère le cycle de vie
  d'un worker (démarrage, annulation, réception des résultats).
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from youtube_media_studio.core.workers import BaseWorker

# Dossier de sortie proposé par défaut : « Téléchargements\YoutubeMediaStudio ».
DEFAULT_OUTPUT_DIR = Path.home() / "Downloads" / "YoutubeMediaStudio"

# Filtres de la boîte de dialogue « Ouvrir » (syntaxe Qt : « Libellé (*.ext1 *.ext2) »).
VIDEO_FILTER = "Fichiers vidéo (*.mp4 *.mkv *.webm *.avi *.mov *.flv *.wmv *.m4v *.ts *.mpg *.mpeg)"
AUDIO_FILTER = "Fichiers audio (*.mp3 *.m4a *.aac *.wav *.flac *.ogg *.opus *.wma *.ac3 *.mka)"
ALL_FILTER = "Tous les fichiers (*.*)"


# =============================================================================
#  Sélecteur de chemin (fichier ou dossier)
# =============================================================================


class _DropLineEdit(QLineEdit):
    """``QLineEdit`` qui accepte qu'on y dépose un fichier depuis l'Explorateur."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 (nom imposé par Qt)
        # On n'accepte le dépôt que s'il s'agit d'un fichier local.
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        urls = event.mimeData().urls()
        if urls and urls[0].isLocalFile():
            # Conversion de « file:///C:/… » en chemin Windows natif « C:\… ».
            self.setText(os.path.normpath(urls[0].toLocalFile()))
            event.acceptProposedAction()
        else:
            super().dropEvent(event)


class PathSelector(QWidget):
    """
    Ligne « [ chemin ............ ] [Parcourir…] ».

    Args:
        mode: ``"file"`` pour choisir un fichier existant, ``"dir"`` pour un dossier.
        file_filter: filtre de la boîte de dialogue (mode ``"file"`` uniquement).
        placeholder: texte grisé affiché quand le champ est vide.
        settings_key: si fourni, le chemin est mémorisé entre deux lancements.
    """

    # Émis à chaque modification du chemin (saisie, parcours ou glisser-déposer).
    path_changed = Signal(str)

    def __init__(
        self,
        mode: str = "file",
        file_filter: str = ALL_FILTER,
        placeholder: str = "",
        settings_key: str | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.mode = mode
        self.file_filter = file_filter
        self.settings_key = settings_key

        self.edit = _DropLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.textChanged.connect(self.path_changed.emit)

        browse = QPushButton("Parcourir…")
        browse.clicked.connect(self._browse)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.edit, 1)  # le « 1 » : le champ prend toute la place disponible
        layout.addWidget(browse)

        # Restauration du dernier chemin utilisé (QSettings = registre sous Windows).
        if settings_key:
            saved = QSettings().value(settings_key, "", type=str)
            if saved:
                self.edit.setText(saved)

    # ---------------------------------------------------------------- API --

    def path(self) -> str:
        """Retourne le chemin saisi, sans espaces ni guillemets superflus."""
        return self.edit.text().strip().strip('"')

    def set_path(self, value: str) -> None:
        self.edit.setText(value)

    def remember(self) -> None:
        """Enregistre le chemin actuel pour le prochain lancement."""
        if self.settings_key:
            QSettings().setValue(self.settings_key, self.path())

    # ---------------------------------------------------------- Interne --

    def _start_dir(self) -> str:
        """Dossier dans lequel ouvrir la boîte de dialogue."""
        current = Path(self.path()) if self.path() else None
        if current and current.is_dir():
            return str(current)
        if current and current.parent.is_dir():
            return str(current.parent)
        return str(Path.home())

    def _browse(self) -> None:
        """Ouvre la boîte de dialogue native de Windows."""
        if self.mode == "dir":
            chosen = QFileDialog.getExistingDirectory(self, "Choisir un dossier", self._start_dir())
        else:
            chosen, _ = QFileDialog.getOpenFileName(
                self, "Choisir un fichier", self._start_dir(), self.file_filter
            )
        if chosen:
            self.edit.setText(os.path.normpath(chosen))


# =============================================================================
#  Panneau de progression
# =============================================================================


class ProgressPanel(QWidget):
    """
    Affiche l'état de l'opération en cours :

        [██████████░░░░░░░░░░  48.2 %]
        Flux 1/2 (vidéo) : 120 Mio / 250 Mio — 8 Mio/s — reste 00:16
        ┌ journal détaillé ───────────────────────┐
        │ …                                        │
        └──────────────────────────────────────────┘
    """

    # La QProgressBar travaille en entiers : on utilise 0..1000 pour avoir
    # une précision au dixième de pourcent.
    RESOLUTION = 1000

    def __init__(self, parent=None) -> None:
        super().__init__(parent)

        self.bar = QProgressBar()
        self.bar.setRange(0, self.RESOLUTION)
        self.bar.setValue(0)
        self.bar.setFormat("0 %")

        self.status_label = QLabel("Prêt.")
        self.status_label.setWordWrap(True)

        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("log")
        self.log_view.setReadOnly(True)
        # Limite le nombre de lignes conservées pour ne pas saturer la mémoire.
        self.log_view.setMaximumBlockCount(2000)
        self.log_view.setPlaceholderText("Le journal détaillé de l'opération s'affichera ici.")
        self.log_view.setMinimumHeight(140)  # le journal reste lisible même si la fenêtre est petite

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.bar)
        layout.addWidget(self.status_label)
        layout.addWidget(self.log_view, 1)

    # ---------------------------------------------------------------- API --

    def reset(self) -> None:
        """Remet la barre à zéro et vide le journal (début d'une nouvelle opération)."""
        self.bar.setRange(0, self.RESOLUTION)
        self.bar.setValue(0)
        self.bar.setFormat("0 %")
        self.status_label.setText("Démarrage…")
        self.log_view.clear()

    def set_progress(self, ratio: float) -> None:
        """
        Met à jour la barre.

        Args:
            ratio: valeur entre 0.0 et 1.0, ou une valeur négative pour le mode
                « indéterminé » (animation continue quand l'avancement est inconnu).
        """
        if ratio < 0:
            # Avec un intervalle [0, 0], Qt affiche automatiquement l'animation « occupé ».
            self.bar.setRange(0, 0)
            return
        if self.bar.maximum() == 0:
            self.bar.setRange(0, self.RESOLUTION)
        self.bar.setValue(int(ratio * self.RESOLUTION))
        self.bar.setFormat(f"{ratio * 100:.1f} %")

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def append_log(self, text: str) -> None:
        self.log_view.appendPlainText(text)

    def finish(self, text: str, success: bool) -> None:
        """Affiche l'état final (barre pleine si succès, figée sinon)."""
        if self.bar.maximum() == 0:
            self.bar.setRange(0, self.RESOLUTION)
        if success:
            self.bar.setValue(self.RESOLUTION)
            self.bar.setFormat("100 %")
        self.status_label.setText(text)


# =============================================================================
#  Classe de base des pages-outils
# =============================================================================


class ToolPage(QWidget):
    """
    Page générique : titre, contenu spécifique, bouton d'action, bouton
    « Annuler », bouton « Ouvrir le dossier » et panneau de progression.

    Les classes filles doivent :
        1. appeler ``super().__init__(titre, sous_titre, libellé_bouton)`` ;
        2. ajouter leurs champs dans ``self.form_layout`` ;
        3. implémenter :meth:`create_worker`, qui valide la saisie et renvoie
           le worker à lancer (ou ``None`` si la saisie est invalide).
    """

    def __init__(self, title: str, subtitle: str, action_label: str, parent=None) -> None:
        super().__init__(parent)
        self.worker: BaseWorker | None = None
        self.last_output: Path | None = None
        self._action_label = action_label

        # --- En-tête ---------------------------------------------------------
        title_label = QLabel(title)
        title_label.setObjectName("pageTitle")
        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("pageSubtitle")
        subtitle_label.setWordWrap(True)

        # --- Zone de formulaire (remplie par la classe fille) ----------------
        self.form_layout = QVBoxLayout()
        self.form_layout.setSpacing(10)

        # --- Boutons d'action ------------------------------------------------
        self.action_button = QPushButton(action_label)
        self.action_button.setObjectName("primary")  # style « bouton principal » (voir style.py)
        self.action_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action_button.clicked.connect(self.start)

        self.cancel_button = QPushButton("Annuler")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel)

        self.open_button = QPushButton("Ouvrir le dossier")
        self.open_button.setEnabled(False)
        self.open_button.clicked.connect(self.open_output_folder)

        buttons = QHBoxLayout()
        buttons.addWidget(self.action_button)
        buttons.addWidget(self.cancel_button)
        buttons.addStretch(1)  # pousse le bouton suivant à droite
        buttons.addWidget(self.open_button)

        # --- Progression -----------------------------------------------------
        self.progress_panel = ProgressPanel()

        # --- Assemblage vertical de la page ----------------------------------
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(title_label)
        layout.addWidget(subtitle_label)
        layout.addLayout(self.form_layout)
        layout.addLayout(buttons)
        layout.addWidget(self.progress_panel, 1)

    def add_section(self, widget: QWidget) -> None:
        """
        Ajoute un cadre au formulaire en lui garantissant sa hauteur naturelle.

        Sans cela, Qt « écrase » les cadres quand la fenêtre manque de hauteur et
        leurs champs se chevauchent ; c'est le journal (extensible) qui cède la place.
        """
        widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.form_layout.addWidget(widget)

    # ------------------------------------------------- À redéfinir --

    def create_worker(self) -> BaseWorker | None:  # pragma: no cover - abstraite
        raise NotImplementedError

    # ------------------------------------------------------- Actions --

    def is_busy(self) -> bool:
        """``True`` si une opération est en cours sur cette page."""
        return self.worker is not None and self.worker.isRunning()

    def start(self) -> None:
        """Valide la saisie, crée le worker, connecte ses signaux et le démarre."""
        if self.is_busy():
            return
        worker = self.create_worker()
        if worker is None:
            return  # saisie invalide : la classe fille a déjà affiché un message
        self.launch(worker)

    def launch(self, worker: BaseWorker, reset: bool = True) -> None:
        """
        Connecte les signaux d'un worker à l'interface et le démarre.

        Args:
            worker: tâche à exécuter.
            reset: vider le journal et remettre la barre à zéro (``False`` pour
                enchaîner une seconde tâche en gardant le journal de la première).
        """
        self.worker = worker
        if reset:
            self.progress_panel.reset()
        else:
            self.progress_panel.set_progress(0.0)
            self.progress_panel.append_log("")  # ligne vide de séparation dans le journal

        # Connexion des signaux du worker aux méthodes de l'interface.
        # Qt les exécutera dans le thread de l'interface : c'est sûr.
        worker.progress.connect(self.progress_panel.set_progress)
        worker.status.connect(self.progress_panel.set_status)
        worker.log.connect(self.progress_panel.append_log)
        worker.succeeded.connect(self._on_succeeded)
        worker.failed.connect(self._on_failed)
        worker.cancelled.connect(self._on_cancelled)
        worker.finished.connect(self._on_thread_finished)  # signal natif de QThread

        self._set_running(True)
        worker.start()  # lance worker.run() dans un nouveau thread

    def cancel(self) -> None:
        """Demande l'arrêt de l'opération en cours."""
        if self.is_busy() and self.worker is not None:
            self.cancel_button.setEnabled(False)
            self.worker.cancel()

    def open_output_folder(self) -> None:
        """Ouvre l'Explorateur Windows sur le dossier du dernier fichier produit."""
        if self.last_output is None:
            return
        folder = self.last_output if self.last_output.is_dir() else self.last_output.parent
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ------------------------------------------------ Retours du worker --

    def _on_succeeded(self, output: str) -> None:
        self.last_output = Path(output)
        self.open_button.setEnabled(True)
        self.progress_panel.finish(f"✔ Terminé : {self.last_output.name}", success=True)

    def _on_failed(self, message: str) -> None:
        self.progress_panel.finish("✖ Échec de l'opération.", success=False)
        self.progress_panel.append_log(f"✖ {message}")
        QMessageBox.critical(self, "Erreur", message)

    def _on_cancelled(self) -> None:
        self.progress_panel.finish("Opération annulée par l'utilisateur.", success=False)

    def _on_thread_finished(self) -> None:
        """Le thread est complètement terminé : on réactive les contrôles."""
        self._set_running(False)
        if self.worker is not None:
            # Libération de l'objet Qt (sera détruit au prochain passage de la boucle).
            self.worker.deleteLater()
            self.worker = None

    # ------------------------------------------------------ Utilitaires --

    def _set_running(self, running: bool) -> None:
        """Active/désactive les contrôles selon qu'une opération est en cours."""
        self.action_button.setEnabled(not running)
        self.action_button.setText("Traitement en cours…" if running else self._action_label)
        self.cancel_button.setEnabled(running)

    def warn(self, message: str) -> None:
        """Affiche un avertissement de saisie."""
        QMessageBox.warning(self, "Saisie incomplète", message)

    def ensure_output_dir(self, selector: PathSelector) -> Path | None:
        """
        Vérifie/crée le dossier de sortie indiqué dans ``selector``.

        Retourne le dossier sous forme de ``Path``, ou ``None`` en cas de problème.
        """
        text = selector.path()
        if not text:
            self.warn("Veuillez choisir un dossier de destination.")
            return None
        folder = Path(text)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.warn(f"Impossible de créer le dossier de destination :\n{exc}")
            return None
        selector.remember()
        return folder
