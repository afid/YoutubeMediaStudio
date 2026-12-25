"""
merge_page.py — Page « Assembler une vidéo et un audio ».

L'utilisateur choisit un fichier vidéo et un fichier audio ; l'application
produit un fichier unique (MP4 ou MKV) dans lequel la piste audio choisie
remplace celle de la vidéo. Le travail est délégué à
:class:`~youtube_media_studio.core.workers.MergeWorker`.
"""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QGroupBox, QLabel, QLineEdit

from youtube_media_studio.core.workers import BaseWorker, MergeWorker
from youtube_media_studio.ui.widgets import (
    ALL_FILTER,
    AUDIO_FILTER,
    VIDEO_FILTER,
    PathSelector,
    ToolPage,
)

# Caractères interdits dans un nom de fichier Windows.
_FORBIDDEN_CHARS = re.compile(r'[<>:"/\\|?*]')


class MergePage(ToolPage):
    """Page d'assemblage d'une vidéo et d'une piste audio."""

    def __init__(self, parent=None) -> None:
        super().__init__(
            title="Assembler une vidéo et un audio",
            subtitle=(
                "Combinez une vidéo (avec ou sans son) et une piste audio en un seul "
                "fichier. La vidéo est copiée sans perte ; l'audio d'origine éventuel "
                "est remplacé par celui que vous choisissez."
            ),
            action_label="Assembler",
            parent=parent,
        )

        # -------------------------------------------------- Fichiers sources --
        self.video_selector = PathSelector(
            mode="file",
            file_filter=f"{VIDEO_FILTER};;{ALL_FILTER}",
            placeholder="Fichier vidéo (glisser-déposer accepté)",
        )
        self.audio_selector = PathSelector(
            mode="file",
            # L'audio peut aussi provenir d'une autre vidéo : on autorise les deux filtres.
            file_filter=f"{AUDIO_FILTER};;{VIDEO_FILTER};;{ALL_FILTER}",
            placeholder="Fichier audio (glisser-déposer accepté)",
        )
        # Dès qu'une vidéo est choisie, on pré-remplit le nom et le dossier de sortie.
        self.video_selector.path_changed.connect(self._suggest_output)

        sources_box = QGroupBox("Fichiers à assembler")
        sources_form = QFormLayout(sources_box)
        sources_form.addRow("Vidéo :", self.video_selector)
        sources_form.addRow("Audio :", self.audio_selector)

        # --------------------------------------------------------- Options --
        self.container_combo = QComboBox()
        self.container_combo.addItem("MP4", "mp4")
        self.container_combo.addItem("MKV", "mkv")
        self.container_combo.currentIndexChanged.connect(self._update_reencode_default)

        self.reencode_check = QCheckBox("Réencoder l'audio en AAC 192 kb/s (recommandé pour le MP4)")
        self.reencode_check.setChecked(True)
        self.reencode_check.setToolTip(
            "Décoché : l'audio est copié tel quel (aucune perte, plus rapide), "
            "mais certains codecs (Opus, Vorbis, FLAC…) sont mal lus dans un MP4."
        )

        self.shortest_check = QCheckBox("Couper à la durée du flux le plus court")
        self.shortest_check.setChecked(True)
        self.shortest_check.setToolTip(
            "Évite une image figée ou un silence à la fin si la vidéo et l'audio "
            "n'ont pas exactement la même durée."
        )

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Nom du fichier final (sans extension)")

        self.output_selector = PathSelector(
            mode="dir",
            placeholder="Dossier de destination (par défaut : celui de la vidéo)",
            settings_key="merge/output_dir",
        )

        hint = QLabel("Si un fichier du même nom existe déjà, un suffixe « (1) », « (2) »… est ajouté.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)

        options_box = QGroupBox("Fichier de sortie")
        form = QFormLayout(options_box)
        form.addRow("Format :", self.container_combo)
        form.addRow("", self.reencode_check)
        form.addRow("", self.shortest_check)
        form.addRow("Nom :", self.name_edit)
        form.addRow("Enregistrer dans :", self.output_selector)
        form.addRow(hint)

        self.add_section(sources_box)
        self.add_section(options_box)

    # ------------------------------------------------------------ Interne --

    def _suggest_output(self, path: str) -> None:
        """Pré-remplit le nom (« <vidéo> (assemblé) ») et le dossier de sortie."""
        video = Path(path.strip().strip('"'))
        if not video.is_file():
            return
        self.name_edit.setText(f"{video.stem} (assemblé)")
        if not self.output_selector.path():
            self.output_selector.set_path(str(video.parent))

    def _update_reencode_default(self) -> None:
        """Le MKV accepte tous les codecs : la copie de l'audio y est sans risque."""
        self.reencode_check.setChecked(self.container_combo.currentData() == "mp4")

    # ------------------------------------------------- Création du worker --

    def create_worker(self) -> BaseWorker | None:
        """Valide la saisie et prépare l'assemblage."""
        video_text = self.video_selector.path()
        audio_text = self.audio_selector.path()
        if not video_text or not audio_text:
            self.warn("Veuillez choisir un fichier vidéo ET un fichier audio.")
            return None

        video, audio = Path(video_text), Path(audio_text)
        for file in (video, audio):
            if not file.is_file():
                self.warn(f"Le fichier est introuvable :\n{file}")
                return None

        # Nom de sortie : saisi par l'utilisateur ou déduit de la vidéo,
        # nettoyé des caractères interdits par Windows.
        name = _FORBIDDEN_CHARS.sub("_", self.name_edit.text().strip()) or f"{video.stem} (assemblé)"

        if not self.output_selector.path():
            self.output_selector.set_path(str(video.parent))
        output_dir = self.ensure_output_dir(self.output_selector)
        if output_dir is None:
            return None

        output_file = output_dir / f"{name}.{self.container_combo.currentData()}"

        # Sécurité : ne jamais écrire par-dessus l'un des fichiers sources.
        if output_file.resolve() in (video.resolve(), audio.resolve()):
            self.warn("Le fichier de sortie ne peut pas porter le même nom qu'un fichier source.")
            return None

        return MergeWorker(
            video_file=video,
            audio_file=audio,
            output_file=output_file,
            reencode_audio=self.reencode_check.isChecked(),
            shortest=self.shortest_check.isChecked(),
        )
