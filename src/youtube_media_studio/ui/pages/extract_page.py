"""
extract_page.py — Page « Décomposer une vidéo / extraire l'audio ».

L'utilisateur choisit un fichier vidéo présent sur son poste ; l'application
en extrait la piste audio dans le format voulu et peut aussi exporter la
vidéo sans le son. Le travail est délégué à
:class:`~youtube_media_studio.core.workers.ExtractWorker`.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QGroupBox, QLabel

from youtube_media_studio.core.workers import AUDIO_FORMATS, BaseWorker, ExtractWorker
from youtube_media_studio.ui.widgets import (
    ALL_FILTER,
    VIDEO_FILTER,
    PathSelector,
    ToolPage,
)


class ExtractPage(ToolPage):
    """Page d'extraction de l'audio d'un fichier vidéo local."""

    def __init__(self, parent=None) -> None:
        super().__init__(
            title="Décomposer une vidéo — extraire l'audio",
            subtitle=(
                "Sélectionnez (ou glissez-déposez) un fichier vidéo de votre poste. "
                "La piste audio est extraite dans le format choisi ; vous pouvez aussi "
                "récupérer la vidéo sans le son."
            ),
            action_label="Extraire",
            parent=parent,
        )

        # ------------------------------------------------- Fichier source --
        self.input_selector = PathSelector(
            mode="file",
            file_filter=f"{VIDEO_FILTER};;{ALL_FILTER}",
            placeholder="Fichier vidéo à décomposer (glisser-déposer accepté)",
        )
        # Quand on choisit une vidéo, on propose son dossier comme destination
        # si l'utilisateur n'en a pas encore choisi.
        self.input_selector.path_changed.connect(self._suggest_output_dir)

        source_box = QGroupBox("Fichier vidéo source")
        source_form = QFormLayout(source_box)
        source_form.addRow("Vidéo :", self.input_selector)

        # -------------------------------------------------------- Options --
        self.format_combo = QComboBox()
        for key, (label, _ext, _args) in AUDIO_FORMATS.items():
            self.format_combo.addItem(label, key)

        self.silent_video_check = QCheckBox("Exporter aussi la vidéo sans le son (copie sans perte)")

        self.output_selector = PathSelector(
            mode="dir",
            placeholder="Dossier de destination (par défaut : celui de la vidéo)",
            settings_key="extract/output_dir",
        )

        hint = QLabel(
            "Astuce : « Copie du flux d'origine » est instantané et sans aucune perte ; "
            "choisissez MP3 pour une compatibilité maximale."
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)

        options_box = QGroupBox("Options")
        form = QFormLayout(options_box)
        form.addRow("Format audio :", self.format_combo)
        form.addRow("", self.silent_video_check)
        form.addRow("Enregistrer dans :", self.output_selector)
        form.addRow(hint)

        self.add_section(source_box)
        self.add_section(options_box)

    # ------------------------------------------------------------ Interne --

    def _suggest_output_dir(self, path: str) -> None:
        """Propose le dossier de la vidéo comme destination si aucun n'est défini."""
        source = Path(path.strip().strip('"'))
        if not self.output_selector.path() and source.is_file():
            self.output_selector.set_path(str(source.parent))

    # ------------------------------------------------- Création du worker --

    def create_worker(self) -> BaseWorker | None:
        """Valide la saisie et prépare l'extraction."""
        source_text = self.input_selector.path()
        if not source_text:
            self.warn("Veuillez choisir le fichier vidéo à décomposer.")
            return None
        source = Path(source_text)
        if not source.is_file():
            self.warn(f"Le fichier est introuvable :\n{source}")
            return None

        # Dossier de destination : celui de la vidéo s'il n'est pas renseigné.
        if not self.output_selector.path():
            self.output_selector.set_path(str(source.parent))
        output_dir = self.ensure_output_dir(self.output_selector)
        if output_dir is None:
            return None

        return ExtractWorker(
            input_file=source,
            output_dir=output_dir,
            audio_format=self.format_combo.currentData(),
            export_silent_video=self.silent_video_check.isChecked(),
        )
