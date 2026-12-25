"""
quality_dialog.py — Fenêtre « Quelle version voulez-vous télécharger ? ».

Elle s'ouvre après l'analyse d'une URL YouTube et affiche :
    - la miniature, le titre, la chaîne et la durée de la vidéo ;
    - un tableau des versions disponibles (vidéo OU audio selon l'outil) ;
    - les options finales (format du fichier, ou pochette/métadonnées pour l'audio).

Un double-clic sur une ligne (ou le bouton « Télécharger ») valide le choix.
La dernière version choisie est mémorisée et présélectionnée la fois suivante.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from youtube_media_studio.core.youtube import FormatChoice, VideoAnalysis


def _size_text(size: float | None) -> str:
    """Taille lisible ; « ~ » rappelle qu'il s'agit d'une estimation."""
    if not size:
        return "?"
    mib = size / (1024 * 1024)
    return f"~{mib / 1024:.2f} Gio" if mib >= 1024 else f"~{mib:.1f} Mio"


def _duration_text(seconds: float | None) -> str:
    if not seconds:
        return "durée inconnue"
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


class QualityDialog(QDialog):
    """
    Fenêtre de choix de la version à télécharger.

    Args:
        analysis: résultat de l'analyse (voir ``AnalyzeWorker``).
        mode: ``"video"`` ou ``"audio"``.
    """

    def __init__(self, analysis: VideoAnalysis, mode: str, parent=None) -> None:
        super().__init__(parent)
        self.mode = mode
        self.choices: list[FormatChoice] = (
            analysis.audio_choices if mode == "audio" else analysis.video_choices
        )
        self.setWindowTitle("Choisir la version à télécharger")
        self.resize(900, 560)

        # --- En-tête : miniature + informations ----------------------------------
        thumb = QLabel()
        thumb.setFixedSize(192, 108)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap()
        if analysis.thumbnail and pixmap.loadFromData(analysis.thumbnail):
            thumb.setPixmap(pixmap.scaled(
                thumb.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))
        else:
            thumb.setText("(pas de miniature)")

        title = QLabel(analysis.title)
        title.setObjectName("pageTitle")
        title.setWordWrap(True)
        details = QLabel(f"{analysis.uploader}  •  {_duration_text(analysis.duration)}")
        details.setObjectName("pageSubtitle")
        question = QLabel(
            "Quelle version souhaitez-vous télécharger ?" if mode == "video"
            else "Quelle version audio souhaitez-vous télécharger ?"
        )

        info_layout = QVBoxLayout()
        info_layout.addWidget(title)
        info_layout.addWidget(details)
        info_layout.addStretch(1)
        info_layout.addWidget(question)

        header = QHBoxLayout()
        header.addWidget(thumb)
        header.addLayout(info_layout, 1)

        # --- Tableau des versions -------------------------------------------------
        self.table = QTableWidget()
        self._fill_table()
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(self.accept)  # double-clic = valider
        self.table.itemSelectionChanged.connect(self._on_selection_changed)

        # --- Options finales ------------------------------------------------------
        options = QFormLayout()
        self.container_combo = QComboBox()
        self.metadata_check = QCheckBox("Ajouter titre, artiste et pochette (miniature YouTube)")
        if mode == "video":
            self.container_combo.addItem("Automatique (MP4 si compatible, sinon MKV)", "auto")
            self.container_combo.addItem("MP4 (forcé)", "mp4")
            self.container_combo.addItem("MKV (forcé)", "mkv")
            saved = QSettings().value("quality/container", "auto", type=str)
            self.container_combo.setCurrentIndex(max(self.container_combo.findData(saved), 0))
            options.addRow("Format du fichier :", self.container_combo)
            self.metadata_check.hide()
        else:
            self.metadata_check.setChecked(QSettings().value("quality/audio_metadata", True, type=bool))
            options.addRow("", self.metadata_check)
            self.container_combo.hide()

        self.hint = QLabel()
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)

        # --- Boutons -------------------------------------------------------------
        buttons = QDialogButtonBox()
        self.ok_button = buttons.addButton("Télécharger", QDialogButtonBox.ButtonRole.AcceptRole)
        self.ok_button.setObjectName("primary")
        buttons.addButton("Annuler", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(header)
        layout.addWidget(self.table, 1)
        layout.addLayout(options)
        layout.addWidget(self.hint)
        layout.addWidget(buttons)

        self._select_default()

    # ------------------------------------------------------------- Tableau --

    def _fill_table(self) -> None:
        """Remplit le tableau selon le mode (colonnes différentes pour vidéo et audio)."""
        if self.mode == "video":
            headers = ["Qualité", "Vidéo", "Audio", "Débit", "Taille estimée", "Compatibilité", "Remarque"]
        else:
            headers = ["Version", "Codec", "Débit", "Taille estimée", "Compatibilité", "Remarque"]

        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(self.choices))

        for row, choice in enumerate(self.choices):
            bitrate = f"{choice.bitrate:.0f} kb/s" if choice.bitrate else "?"
            if self.mode == "video":
                values = [choice.label, choice.vcodec, choice.acodec, bitrate,
                          _size_text(choice.size), choice.compat, choice.note]
            else:
                values = [choice.label, choice.acodec, bitrate,
                          _size_text(choice.size), choice.compat, choice.note]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 0:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.table.setItem(row, column, item)

    def _select_default(self) -> None:
        """Présélectionne la dernière version choisie (même libellé), sinon la première."""
        last = QSettings().value(f"quality/last_{self.mode}", "", type=str)
        row = next((i for i, c in enumerate(self.choices) if c.label == last), 0)
        if self.choices:
            self.table.selectRow(row)
        else:
            self.ok_button.setEnabled(False)

    def _on_selection_changed(self) -> None:
        """Affiche une explication adaptée à la version sélectionnée."""
        choice = self.selected_choice()
        self.ok_button.setEnabled(choice is not None)
        if choice is None:
            return
        if self.mode == "video":
            if choice.vcodec == "H.264":
                text = "H.264 : lisible partout (TV, téléphones, logiciels de montage)."
            elif choice.vcodec == "AV1":
                text = "AV1 : meilleure qualité pour la taille, mais lecture parfois impossible sur les appareils anciens."
            else:
                text = f"{choice.vcodec} : très bonne qualité ; un fichier MKV est conseillé (choix automatique)."
            if choice.hdr:
                text += " Vidéo HDR : couleurs délavées sur un écran non HDR."
        else:
            text = (
                "Version d'origine : aucune perte de qualité."
                if choice.audio_convert in (None, "opus") else
                "Conversion par ffmpeg à partir de la meilleure piste d'origine."
            )
        self.hint.setText(text)

    # ------------------------------------------------------------- Résultat --

    def selected_choice(self) -> FormatChoice | None:
        rows = self.table.selectionModel().selectedRows()
        return self.choices[rows[0].row()] if rows else None

    def container(self) -> str:
        """Conteneur final : choix forcé, ou celui conseillé pour la version (« auto »)."""
        choice = self.selected_choice()
        value = self.container_combo.currentData()
        if value == "auto" or value is None:
            return choice.container if choice and choice.container in ("mp4", "mkv") else "mkv"
        return value

    def embed_metadata(self) -> bool:
        return self.mode == "audio" and self.metadata_check.isChecked()

    def accept(self) -> None:
        """Mémorise les choix avant de fermer la fenêtre."""
        choice = self.selected_choice()
        if choice is None:
            return
        settings = QSettings()
        settings.setValue(f"quality/last_{self.mode}", choice.label)
        if self.mode == "video":
            settings.setValue("quality/container", self.container_combo.currentData())
        else:
            settings.setValue("quality/audio_metadata", self.metadata_check.isChecked())
        super().accept()
