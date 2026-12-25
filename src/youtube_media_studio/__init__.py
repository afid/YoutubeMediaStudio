"""
YouTube Media Studio
====================

Application de bureau (Qt for Python / PySide6) qui regroupe quatre outils :

1. **Téléchargement YouTube HD** : analyse les qualités disponibles d'une vidéo
   (jusqu'à 4K / HDR), demande laquelle télécharger, puis la récupère avec ``yt-dlp``.
2. **Téléchargement de l'audio YouTube** : même principe, mais uniquement la piste
   audio (originale sans perte, ou convertie en MP3 / AAC / FLAC / WAV).
3. **Extraction audio** : décompose un fichier vidéo local pour en extraire la
   piste audio (MP3, AAC, FLAC, WAV ou copie brute) et, en option, la vidéo muette.
4. **Assemblage vidéo + audio** : fusionne une vidéo et une piste audio en un
   seul fichier (MP4 ou MKV) grâce à ``ffmpeg``.

Chaque outil affiche une barre de progression et un journal en temps réel.
Le menu « Protections » rassemble les parades aux blocages de YouTube.
"""

# Nom affiché de l'application (titre de fenêtre, boîte « À propos », QSettings…)
APP_NAME = "YouTube Media Studio"

# Organisation utilisée par QSettings pour ranger les préférences de l'utilisateur
ORG_NAME = "YoutubeMediaStudio"

# Version de l'application (doit rester cohérente avec pyproject.toml)
__version__ = "1.0.0"
