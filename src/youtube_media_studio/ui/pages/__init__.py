"""
Paquet ``pages`` : une page par outil de l'application.

- :class:`DownloadPage`      : téléchargement d'une vidéo YouTube en HD.
- :class:`AudioDownloadPage` : téléchargement de l'audio seul d'une vidéo YouTube.
- :class:`ExtractPage`       : décomposition d'une vidéo locale (extraction de l'audio).
- :class:`MergePage`         : assemblage d'une vidéo et d'une piste audio.
"""

from youtube_media_studio.ui.pages.download_page import AudioDownloadPage, DownloadPage
from youtube_media_studio.ui.pages.extract_page import ExtractPage
from youtube_media_studio.ui.pages.merge_page import MergePage

__all__ = ["AudioDownloadPage", "DownloadPage", "ExtractPage", "MergePage"]
