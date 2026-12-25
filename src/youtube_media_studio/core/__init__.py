"""
Paquet ``core`` : logique métier indépendante de l'interface.

- ``ffmpeg_utils`` : détection de ffmpeg/ffprobe, analyse des fichiers et exécution
  de commandes ffmpeg avec suivi de progression.
- ``workers`` : tâches longues (téléchargement, extraction, assemblage) exécutées
  dans des threads Qt (``QThread``) pour ne jamais figer l'interface.
"""
