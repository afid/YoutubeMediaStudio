"""
ffmpeg_utils.py — Fonctions utilitaires autour de ffmpeg et ffprobe.

ffmpeg est le « couteau suisse » de la vidéo : il sait découper, convertir et
fusionner des flux audio/vidéo. ffprobe (livré avec ffmpeg) sert à analyser un
fichier : durée, pistes présentes, codecs…

Ce module ne dépend PAS de Qt : il peut être réutilisé dans un script en ligne
de commande. La communication avec l'interface se fait via des fonctions de
rappel (« callbacks ») passées en paramètre.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from collections import deque
from collections.abc import Callable
from pathlib import Path

# -----------------------------------------------------------------------------
# Constantes
# -----------------------------------------------------------------------------

# Sous Windows, ce drapeau empêche l'ouverture d'une fenêtre console noire
# à chaque lancement de ffmpeg/ffprobe. Sur les autres systèmes il vaut 0.
CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


class FFmpegNotFoundError(RuntimeError):
    """Levée lorsque ffmpeg ou ffprobe est introuvable sur le poste."""


class OperationCancelled(Exception):
    """Levée lorsque l'utilisateur a cliqué sur « Annuler »."""


# -----------------------------------------------------------------------------
# Détection des exécutables
# -----------------------------------------------------------------------------

def find_ffmpeg() -> str | None:
    """Retourne le chemin complet de ffmpeg, ou ``None`` s'il n'est pas dans le PATH."""
    return shutil.which("ffmpeg")


def find_ffprobe() -> str | None:
    """Retourne le chemin complet de ffprobe, ou ``None`` s'il n'est pas dans le PATH."""
    return shutil.which("ffprobe")


def require_ffmpeg() -> tuple[str, str]:
    """
    Vérifie la présence de ffmpeg ET de ffprobe.

    Returns:
        Un tuple ``(chemin_ffmpeg, chemin_ffprobe)``.

    Raises:
        FFmpegNotFoundError: si l'un des deux est absent.
    """
    ffmpeg = find_ffmpeg()
    ffprobe = find_ffprobe()
    if not ffmpeg or not ffprobe:
        raise FFmpegNotFoundError(
            "ffmpeg et/ou ffprobe sont introuvables.\n"
            "Installez-les (par exemple : « winget install Gyan.FFmpeg ») "
            "puis redémarrez l'application."
        )
    return ffmpeg, ffprobe


# -----------------------------------------------------------------------------
# Analyse d'un fichier multimédia avec ffprobe
# -----------------------------------------------------------------------------

def probe(file_path: str | Path) -> dict:
    """
    Analyse un fichier avec ffprobe et retourne le résultat JSON sous forme de dict.

    Le dict contient deux clés principales :
        - ``format``  : informations globales (durée, taille, débit…)
        - ``streams`` : liste des pistes (vidéo, audio, sous-titres…)

    Raises:
        FFmpegNotFoundError: si ffprobe est absent.
        RuntimeError: si le fichier ne peut pas être analysé.
    """
    _, ffprobe = require_ffmpeg()
    result = subprocess.run(
        [
            ffprobe,
            "-v", "error",              # n'affiche que les erreurs
            "-print_format", "json",    # sortie au format JSON (facile à lire en Python)
            "-show_format",             # informations globales
            "-show_streams",            # informations sur chaque piste
            str(file_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Impossible d'analyser le fichier :\n{result.stderr.strip() or 'erreur inconnue'}"
        )
    return json.loads(result.stdout or "{}")


def get_duration(info: dict) -> float | None:
    """
    Extrait la durée (en secondes) d'un résultat de :func:`probe`.

    On regarde d'abord la durée globale du conteneur, puis, à défaut, la plus
    longue durée parmi les pistes. Retourne ``None`` si aucune durée n'est connue
    (la barre de progression passera alors en mode « indéterminé »).
    """
    try:
        duration = float(info.get("format", {}).get("duration", 0) or 0)
    except (TypeError, ValueError):
        duration = 0.0

    if duration <= 0:
        # Repli : on cherche la durée dans les pistes individuelles.
        for stream in info.get("streams", []):
            try:
                duration = max(duration, float(stream.get("duration", 0) or 0))
            except (TypeError, ValueError):
                continue

    return duration if duration > 0 else None


def get_streams(info: dict, codec_type: str) -> list[dict]:
    """
    Retourne les pistes d'un type donné.

    Args:
        info: résultat de :func:`probe`.
        codec_type: ``"video"``, ``"audio"`` ou ``"subtitle"``.
    """
    streams = [s for s in info.get("streams", []) if s.get("codec_type") == codec_type]
    if codec_type == "video":
        # Les pochettes d'album (image fixe) sont vues comme des pistes vidéo :
        # on les ignore, elles ne nous intéressent pas.
        streams = [s for s in streams if not s.get("disposition", {}).get("attached_pic")]
    return streams


# -----------------------------------------------------------------------------
# Gestion des noms de fichiers
# -----------------------------------------------------------------------------

def unique_path(path: Path) -> Path:
    """
    Évite d'écraser un fichier existant.

    Si ``film.mp3`` existe déjà, retourne ``film (1).mp3``, puis ``film (2).mp3``…
    """
    if not path.exists():
        return path
    counter = 1
    while True:
        candidate = path.with_name(f"{path.stem} ({counter}){path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


# -----------------------------------------------------------------------------
# Exécution de ffmpeg avec suivi de la progression
# -----------------------------------------------------------------------------

def run_ffmpeg(
    args: list[str],
    duration: float | None,
    on_progress: Callable[[float], None],
    is_cancelled: Callable[[], bool],
    on_log: Callable[[str], None] | None = None,
    output_file: Path | None = None,
) -> None:
    """
    Exécute ffmpeg et remonte la progression en temps réel.

    Principe :
        L'option ``-progress pipe:1`` demande à ffmpeg d'écrire, sur sa sortie
        standard, des lignes ``clé=valeur`` décrivant son avancement, par exemple
        ``out_time_us=12345678`` (temps déjà traité, en microsecondes).
        En divisant ce temps par la durée totale du fichier, on obtient un
        pourcentage d'avancement.

    Args:
        args: arguments ffmpeg (sans le nom de l'exécutable), ex. ``["-i", "in.mp4", "out.mp3"]``.
        duration: durée totale en secondes (``None`` si inconnue).
        on_progress: appelée avec une valeur entre 0.0 et 1.0.
        is_cancelled: appelée régulièrement ; si elle renvoie ``True``, ffmpeg est stoppé.
        on_log: (optionnel) reçoit les messages d'erreur/avertissement de ffmpeg.
        output_file: (optionnel) fichier produit ; il est supprimé en cas
            d'annulation ou d'échec pour ne pas laisser de fichier incomplet.

    Raises:
        OperationCancelled: si l'utilisateur a annulé.
        RuntimeError: si ffmpeg a échoué.
    """
    ffmpeg, _ = require_ffmpeg()

    cmd = [
        ffmpeg,
        "-hide_banner",        # supprime l'en-tête de version (bruit inutile)
        "-nostdin",            # ffmpeg ne doit jamais attendre une saisie clavier
        "-y",                  # écrase la sortie sans demander (on gère nous-mêmes les doublons)
        "-loglevel", "warning",
        "-progress", "pipe:1", # envoie la progression sur stdout
        "-nostats",            # désactive l'affichage classique « frame=… time=… » sur stderr
        *args,
    ]

    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )

    # --- Lecture de stderr dans un thread séparé --------------------------------
    # Si on ne lisait pas stderr en parallèle, son tampon pourrait se remplir et
    # bloquer ffmpeg (interblocage). On garde les 30 dernières lignes pour pouvoir
    # afficher un message d'erreur pertinent en cas d'échec.
    stderr_tail: deque[str] = deque(maxlen=30)

    def _read_stderr() -> None:
        assert process.stderr is not None
        for line in process.stderr:
            line = line.rstrip()
            if line:
                stderr_tail.append(line)
                if on_log:
                    on_log(line)

    stderr_thread = threading.Thread(target=_read_stderr, daemon=True)
    stderr_thread.start()

    # --- Lecture de la progression sur stdout -----------------------------------
    assert process.stdout is not None
    try:
        for line in process.stdout:
            # Vérification de l'annulation à chaque ligne reçue (plusieurs fois par seconde).
            if is_cancelled():
                process.kill()
                process.wait()
                stderr_thread.join(timeout=2)
                _remove_quietly(output_file)
                raise OperationCancelled()

            key, _, value = line.strip().partition("=")

            # Selon la version de ffmpeg, la clé est out_time_us ou out_time_ms
            # (les deux sont exprimées en MICROsecondes, malgré le nom de la seconde).
            if key in ("out_time_us", "out_time_ms") and duration:
                try:
                    seconds = int(value) / 1_000_000
                except ValueError:
                    continue  # valeur « N/A » au tout début du traitement
                on_progress(max(0.0, min(seconds / duration, 1.0)))

            elif key == "progress" and value == "end":
                # ffmpeg signale explicitement la fin du traitement.
                on_progress(1.0)
    finally:
        # Quoi qu'il arrive, on attend la fin du processus et du thread de lecture.
        process.wait()
        stderr_thread.join(timeout=2)

    if is_cancelled() or process.returncode != 0:
        _remove_quietly(output_file)

    if is_cancelled():
        raise OperationCancelled()

    if process.returncode != 0:
        details = "\n".join(stderr_tail) or "aucun détail fourni par ffmpeg"
        raise RuntimeError(f"ffmpeg a échoué (code {process.returncode}) :\n{details}")


def _remove_quietly(path: Path | None) -> None:
    """Supprime un fichier s'il existe, sans jamais lever d'erreur."""
    if path is None:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass  # fichier encore verrouillé : tant pis, ce n'est pas bloquant
