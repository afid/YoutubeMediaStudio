"""
task_dialogs.py — Fenêtres du menu « Protections ».

- :class:`TaskDialog`        : exécute une tâche d'entretien (mise à jour de yt-dlp,
  installation du serveur PO Token…) avec barre de progression et journal.
- :class:`DiagnosticDialog`  : tableau de l'état de tous les composants.
"""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from youtube_media_studio.core import maintenance
from youtube_media_studio.core.workers import BaseWorker
from youtube_media_studio.ui.widgets import ProgressPanel


class TaskDialog(QDialog):
    """
    Fenêtre modale qui lance un worker et affiche sa progression.

    Après ``exec()``, l'attribut :attr:`success` indique si la tâche a réussi.
    """

    def __init__(self, title: str, description: str, worker: BaseWorker, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(720, 460)
        self.worker = worker
        self.success = False

        label = QLabel(description)
        label.setWordWrap(True)

        self.panel = ProgressPanel()

        self.cancel_button = QPushButton("Annuler")
        self.cancel_button.clicked.connect(self.worker.cancel)
        self.close_button = QPushButton("Fermer")
        self.close_button.setEnabled(False)  # activé à la fin de la tâche
        self.close_button.clicked.connect(self.accept)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.addWidget(label)
        layout.addWidget(self.panel, 1)
        layout.addLayout(buttons)

        # Connexion des signaux du worker (exécutés dans le thread de l'interface).
        worker.progress.connect(self.panel.set_progress)
        worker.status.connect(self.panel.set_status)
        worker.log.connect(self.panel.append_log)
        worker.succeeded.connect(self._on_succeeded)
        worker.failed.connect(self._on_failed)
        worker.cancelled.connect(lambda: self.panel.finish("Annulé.", success=False))
        worker.finished.connect(self._on_finished)

        self.panel.reset()
        worker.start()

    def _on_succeeded(self, _output: str) -> None:
        self.success = True
        self.panel.finish("✔ Terminé avec succès.", success=True)

    def _on_failed(self, message: str) -> None:
        self.panel.finish("✖ Échec.", success=False)
        self.panel.append_log(f"✖ {message}")

    def _on_finished(self) -> None:
        self.cancel_button.setEnabled(False)
        self.close_button.setEnabled(True)

    def reject(self) -> None:
        """Échap / croix : interdit tant que la tâche tourne (sinon thread orphelin)."""
        if self.worker.isRunning():
            self.worker.cancel()
            return
        super().reject()


class DiagnosticDialog(QDialog):
    """Tableau « Composant / État / Détail » avec bouton Actualiser."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Diagnostic des protections YouTube")
        self.resize(860, 440)

        intro = QLabel(
            "État des composants qui permettent de passer les protections de YouTube. "
            "✔ = opérationnel, ✖ = à corriger, • = facultatif / information."
        )
        intro.setWordWrap(True)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Composant", "État", "Détail"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)

        refresh = QPushButton("Actualiser")
        refresh.clicked.connect(self.refresh)
        close = QPushButton("Fermer")
        close.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(refresh)
        buttons.addWidget(close)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self) -> None:
        rows = maintenance.collect_diagnostics()
        self.table.setRowCount(len(rows))
        symbols = {True: ("✔", "#66bb6a"), False: ("✖", "#ef5350"), None: ("•", "#9aa0a6")}
        for row, (name, state, detail) in enumerate(rows):
            symbol, color = symbols[state]
            state_item = QTableWidgetItem(symbol)
            state_item.setForeground(QColor(color))
            self.table.setItem(row, 0, QTableWidgetItem(name))
            self.table.setItem(row, 1, state_item)
            self.table.setItem(row, 2, QTableWidgetItem(detail))
