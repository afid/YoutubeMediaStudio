"""
main.py — Démarrage de l'application Qt.

Rôle :
    - créer l'objet ``QApplication`` (obligatoire avant tout widget Qt) ;
    - appliquer le thème visuel ;
    - afficher la fenêtre principale ;
    - lancer la boucle d'événements Qt (qui tourne jusqu'à la fermeture).
"""

import sys

from PySide6.QtWidgets import QApplication

from youtube_media_studio import APP_NAME, ORG_NAME, __version__
from youtube_media_studio.ui.main_window import MainWindow
from youtube_media_studio.ui.style import apply_theme


def main() -> int:
    """Lance l'application et retourne le code de sortie du processus."""
    # QApplication gère la boucle d'événements et les ressources globales de Qt.
    app = QApplication(sys.argv)

    # Ces informations servent notamment à QSettings (sauvegarde des préférences
    # dans le registre Windows sous HKCU\Software\YoutubeMediaStudio).
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setApplicationVersion(__version__)

    # Thème sombre homogène sur toutes les plateformes.
    apply_theme(app)

    # Création et affichage de la fenêtre principale.
    window = MainWindow()
    window.show()

    # app.exec() bloque jusqu'à la fermeture de la dernière fenêtre.
    exit_code = app.exec()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
