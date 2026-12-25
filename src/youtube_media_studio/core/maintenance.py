"""
maintenance.py — Outils d'entretien pour rester capable de télécharger
malgré les évolutions de YouTube.

Contenu :
    - :func:`collect_diagnostics` : état de tous les composants (versions, moteurs JS,
      ffmpeg, plugin et serveur PO Token…) ;
    - :class:`CommandWorker`      : exécute une suite de commandes (uv, git, npm…)
      en arrière-plan avec journal et progression ;
    - fabriques de workers : mise à jour de yt-dlp (stable ou nightly),
      installation du serveur PO Token ;
    - :class:`PotServer`          : démarrage / arrêt du serveur PO Token local.

Le serveur PO Token (projet « bgutil-ytdlp-pot-provider »)
-----------------------------------------------------------
YouTube exige de plus en plus un « PO Token » (Proof of Origin) : un jeton
prouvant que la requête vient d'un vrai navigateur. Le plugin Python
``bgutil-ytdlp-pot-provider`` (installé avec l'application) demande ces jetons
à un petit serveur HTTP local, sur http://127.0.0.1:4416. Ce serveur peut tourner :
    - **nativement avec Node.js** : le code est récupéré avec git dans
      ``tools/bgutil-pot`` puis compilé (``npm ci`` + ``npx tsc``) ;
    - **avec Docker** : image officielle ``brainicism/bgutil-ytdlp-pot-provider``.
Si le serveur n'est pas démarré, yt-dlp fonctionne quand même, sans PO Token.
"""

from __future__ import annotations

import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from collections.abc import Callable
from datetime import date
from pathlib import Path

from youtube_media_studio.core import ffmpeg_utils as ff
from youtube_media_studio.core.ffmpeg_utils import CREATE_NO_WINDOW, OperationCancelled
from youtube_media_studio.core.workers import BaseWorker
from youtube_media_studio.core.youtube import available_js_runtimes

# =============================================================================
#  Emplacements
# =============================================================================

POT_URL = "http://127.0.0.1:4416"
POT_REPOSITORY = "https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git"
POT_DOCKER_IMAGE = "brainicism/bgutil-ytdlp-pot-provider"
POT_DOCKER_CONTAINER = "bgutil-provider"


def project_root() -> Path:
    """
    Dossier racine du projet (celui qui contient pyproject.toml).

    Le paquet est installé en mode « éditable » par UV : ce fichier se trouve donc
    dans ``<racine>/src/youtube_media_studio/core/``. Si ce n'est pas le cas
    (installation classique), on se replie sur ``%LOCALAPPDATA%\\YoutubeMediaStudio``.
    """
    candidate = Path(__file__).resolve().parents[3]
    if (candidate / "pyproject.toml").is_file():
        return candidate
    fallback = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "YoutubeMediaStudio"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def pot_install_dir() -> Path:
    """Dossier où est cloné le serveur PO Token."""
    return project_root() / "tools" / "bgutil-pot"


def pot_server_dir() -> Path:
    return pot_install_dir() / "server"


def nightly_marker() -> Path:
    """Fichier témoin : s'il existe, lancer.bat réinstalle la version nightly de yt-dlp."""
    return project_root() / ".ytdlp-nightly"


def _clean_env() -> dict:
    """
    Environnement pour les commandes externes.

    On retire VIRTUAL_ENV : si un autre environnement virtuel est actif dans le
    terminal (par exemple celui de l'ancien projet), « uv pip » risquerait
    d'installer dans le MAUVAIS environnement.
    """
    env = dict(os.environ)
    env.pop("VIRTUAL_ENV", None)
    return env


# =============================================================================
#  Versions et diagnostic
# =============================================================================


def package_version(name: str) -> str | None:
    """Version d'un paquet Python installé, ou ``None`` s'il est absent."""
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def ytdlp_age_days() -> int | None:
    """Âge (en jours) de la version de yt-dlp installée, déduit de son numéro (AAAA.MM.JJ)."""
    version = package_version("yt-dlp") or ""
    try:
        year, month, day = (int(part) for part in version.split(".")[:3])
        return (date.today() - date(year, month, day)).days
    except (ValueError, TypeError):
        return None


def pot_server_status(timeout: float = 0.5) -> str | None:
    """
    Interroge le serveur PO Token (route ``/ping``).

    Returns:
        La version du serveur s'il répond, sinon ``None``.
    """
    try:
        # Aucun proxy pour joindre un serveur local.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"{POT_URL}/ping", timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8") or "{}")
            return str(data.get("version") or "inconnue")
    except Exception:  # noqa: BLE001 - serveur absent = None
        return None


def docker_available() -> bool:
    """``True`` si la commande docker existe ET que le moteur Docker est démarré."""
    docker = shutil.which("docker")
    if not docker:
        return False
    result = subprocess.run(
        [docker, "info", "--format", "{{.ServerVersion}}"],
        capture_output=True, text=True, creationflags=CREATE_NO_WINDOW, timeout=15,
    )
    return result.returncode == 0


def collect_diagnostics() -> list[tuple[str, bool | None, str]]:
    """
    Vérifie tous les composants utiles au téléchargement.

    Returns:
        Liste de ``(composant, état, détail)`` où état vaut ``True`` (OK),
        ``False`` (problème) ou ``None`` (facultatif / information).
    """
    rows: list[tuple[str, bool | None, str]] = []

    # --- yt-dlp ---------------------------------------------------------------
    version = package_version("yt-dlp")
    age = ytdlp_age_days()
    nightly = ".dev" in (version or "")
    if version is None:
        rows.append(("yt-dlp", False, "non installé"))
    else:
        detail = f"version {version}{' (nightly)' if nightly else ''}"
        if age is not None:
            detail += f" — publiée il y a {age} jour(s)"
        ok = age is None or age <= 45
        if not ok:
            detail += " → mise à jour conseillée"
        rows.append(("yt-dlp", ok, detail))

    ejs = package_version("yt-dlp-ejs")
    rows.append(("yt-dlp-ejs (défis JavaScript)", ejs is not None, ejs or "absent → mettez à jour yt-dlp"))

    # --- Moteurs JavaScript ------------------------------------------------------
    runtimes = list(available_js_runtimes())
    if runtimes:
        detail = ", ".join(runtimes)
        if "deno" not in runtimes:
            detail += " (Deno, recommandé par yt-dlp : winget install DenoLand.Deno)"
        rows.append(("Moteur JavaScript", True, detail))
    else:
        rows.append(("Moteur JavaScript", False,
                     "aucun → winget install DenoLand.Deno (ou Node.js)"))

    # --- ffmpeg -----------------------------------------------------------------
    rows.append(("ffmpeg / ffprobe", bool(ff.find_ffmpeg() and ff.find_ffprobe()),
                 ff.find_ffmpeg() or "absent → winget install Gyan.FFmpeg"))

    # --- Imitation de navigateur -------------------------------------------------
    curl = package_version("curl-cffi")
    rows.append(("curl-cffi (imitation navigateur)", None if curl is None else True,
                 curl or "absent (facultatif)"))

    # --- PO Token ------------------------------------------------------------------
    plugin = package_version("bgutil-ytdlp-pot-provider")
    rows.append(("Plugin PO Token", plugin is not None, plugin or "absent"))
    server = pot_server_status()
    if server:
        rows.append(("Serveur PO Token", True, f"actif sur {POT_URL} (version {server})"))
    elif (pot_server_dir() / "build" / "main.js").is_file():
        rows.append(("Serveur PO Token", None, "installé mais arrêté → menu Protections › Démarrer"))
    else:
        rows.append(("Serveur PO Token", None,
                     "non installé (facultatif, conseillé si YouTube vous bloque)"))

    rows.append(("Node.js (serveur natif)", None, shutil.which("node") or "absent"))
    rows.append(("git (installation du serveur)", None, shutil.which("git") or "absent"))
    rows.append(("Docker (serveur en conteneur)", None, shutil.which("docker") or "absent"))
    return rows


# =============================================================================
#  Worker générique d'exécution de commandes
# =============================================================================

# Une étape : (libellé affiché, commande, dossier de travail) ou une fonction Python.
Step = tuple[str, list[str] | Callable[[], None], Path | None]


class CommandWorker(BaseWorker):
    """
    Exécute une suite d'étapes en arrière-plan.

    Chaque étape est soit une commande externe (sa sortie est recopiée ligne par
    ligne dans le journal), soit une fonction Python. La barre de progression
    avance d'un cran à la fin de chaque étape.
    """

    def __init__(self, steps: list[Step], result: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self.steps = steps
        self.result = result or project_root()

    def execute(self) -> Path:
        total = len(self.steps)
        for index, (label, action, cwd) in enumerate(self.steps):
            if self.is_cancelled():
                raise OperationCancelled()
            self.status.emit(f"Étape {index + 1}/{total} : {label}…")
            self.log.emit(f"▶ {label}")
            self.progress.emit(index / total)

            if callable(action):
                action()
            else:
                self._run(action, cwd)
        self.status.emit("Terminé.")
        return self.result

    def _run(self, command: list[str], cwd: Path | None) -> None:
        """Lance une commande et recopie sa sortie dans le journal."""
        executable = shutil.which(command[0]) or command[0]
        self.log.emit("$ " + " ".join(command))
        process = subprocess.Popen(
            [executable, *command[1:]],
            cwd=str(cwd) if cwd else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,  # erreurs et sortie standard mélangées dans le journal
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_clean_env(),
            creationflags=CREATE_NO_WINDOW,
        )
        assert process.stdout is not None
        for line in process.stdout:
            if self.is_cancelled():
                process.kill()
                process.wait()
                raise OperationCancelled()
            if line.strip():
                self.log.emit(line.rstrip())
        process.wait()
        if process.returncode != 0:
            raise RuntimeError(f"La commande a échoué (code {process.returncode}) :\n{' '.join(command)}")


# =============================================================================
#  Mises à jour de yt-dlp
# =============================================================================


def _require(tool: str, hint: str) -> None:
    if not shutil.which(tool):
        raise RuntimeError(f"« {tool} » est introuvable. {hint}")


def make_update_worker(nightly: bool) -> CommandWorker:
    """
    Prépare la mise à jour de yt-dlp.

    - **stable** : met à jour yt-dlp et yt-dlp-ejs dans uv.lock puis synchronise
      l'environnement (le fichier témoin nightly est supprimé) ;
    - **nightly** : installe la dernière version de développement (publiée chaque
      nuit, corrige les blocages YouTube plus vite) et crée le fichier témoin pour
      que lancer.bat la conserve.

    ``--no-install-project`` : l'exécutable de l'application est verrouillé tant
    qu'elle tourne, on ne réinstalle donc que les dépendances.
    """
    _require("uv", "Installez UV puis réessayez.")
    root = project_root()
    python = sys.executable  # Python de l'environnement .venv de l'application

    if nightly:
        steps: list[Step] = [
            ("Installation de yt-dlp nightly",
             ["uv", "pip", "install", "--python", python, "--upgrade", "--pre",
              "yt-dlp[default,curl-cffi]"], root),
            ("Mémorisation du choix « nightly »", lambda: nightly_marker().touch(), None),
        ]
    else:
        steps = [
            ("Retour au canal stable", lambda: nightly_marker().unlink(missing_ok=True), None),
            ("Recherche des nouvelles versions",
             ["uv", "lock", "--upgrade-package", "yt-dlp", "--upgrade-package", "yt-dlp-ejs"], root),
            ("Installation", ["uv", "sync", "--no-install-project", "--inexact"], root),
        ]
    return CommandWorker(steps)


# =============================================================================
#  Serveur PO Token
# =============================================================================


def make_pot_install_worker() -> CommandWorker:
    """
    Prépare l'installation native (Node.js) du serveur PO Token.

    La version du serveur DOIT correspondre à celle du plugin Python installé :
    on clone donc la branche portant exactement ce numéro de version.
    """
    _require("git", "Installez-le avec : winget install Git.Git")
    _require("node", "Installez Node.js 22 ou plus récent : winget install OpenJS.NodeJS.LTS")
    _require("npm", "npm est normalement livré avec Node.js.")

    version = package_version("bgutil-ytdlp-pot-provider")
    if not version:
        raise RuntimeError("Le plugin bgutil-ytdlp-pot-provider n'est pas installé (relancez lancer.bat).")

    target = pot_install_dir()
    target.parent.mkdir(parents=True, exist_ok=True)

    def _remove_previous() -> None:
        """Supprime une installation précédente (autre version)."""
        if target.exists():
            # Les fichiers git sont en lecture seule sous Windows : on lève ce flag avant suppression.
            def _force(func, path, _exc):
                os.chmod(path, 0o666)
                func(path)
            if sys.version_info >= (3, 12):
                shutil.rmtree(target, onexc=_force)
            else:  # anciennes versions de Python : paramètre « onerror »
                shutil.rmtree(target, onerror=_force)

    steps: list[Step] = [
        ("Suppression de l'ancienne installation", _remove_previous, None),
        (f"Téléchargement du serveur (version {version})",
         ["git", "clone", "--depth", "1", "--single-branch", "--branch", version, POT_REPOSITORY, str(target)],
         None),
        ("Installation des dépendances Node.js", ["npm", "ci"], target / "server"),
        ("Compilation", ["npx", "tsc"], target / "server"),
    ]
    return CommandWorker(steps, result=target)


class PotServer:
    """
    Démarre / arrête le serveur PO Token.

    Deux modes :
        - natif : ``node build/main.js`` (le serveur écoute uniquement en local) ;
        - Docker : conteneur publié UNIQUEMENT sur 127.0.0.1 (jamais sur le réseau).
    Le serveur natif démarré par l'application est arrêté à sa fermeture.
    """

    def __init__(self) -> None:
        self._process: subprocess.Popen | None = None

    @staticmethod
    def is_installed() -> bool:
        return (pot_server_dir() / "build" / "main.js").is_file()

    @staticmethod
    def is_running() -> bool:
        return pot_server_status() is not None

    def start(self) -> str:
        """
        Démarre le serveur (natif de préférence, sinon Docker).

        Returns:
            Message décrivant ce qui a été fait.

        Raises:
            RuntimeError: si aucun mode n'est disponible.
        """
        if self.is_running():
            return "Le serveur PO Token est déjà actif."

        if self.is_installed() and shutil.which("node"):
            log_file = open(pot_install_dir() / "server.log", "a", encoding="utf-8")  # noqa: SIM115
            self._process = subprocess.Popen(
                [shutil.which("node"), "build/main.js"],
                cwd=str(pot_server_dir()),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
            )
            return "Serveur PO Token natif démarré (Node.js)."

        if docker_available():
            docker = shutil.which("docker")
            version = package_version("bgutil-ytdlp-pot-provider") or "latest"
            # Conteneur déjà créé ? On le redémarre simplement.
            restart = subprocess.run([docker, "start", POT_DOCKER_CONTAINER],
                                     capture_output=True, creationflags=CREATE_NO_WINDOW)
            if restart.returncode != 0:
                result = subprocess.run(
                    [docker, "run", "--name", POT_DOCKER_CONTAINER, "-d", "--init",
                     "-p", "127.0.0.1:4416:4416",  # 127.0.0.1 : jamais exposé au réseau
                     f"{POT_DOCKER_IMAGE}:{version}"],
                    capture_output=True, text=True, creationflags=CREATE_NO_WINDOW,
                )
                if result.returncode != 0:
                    raise RuntimeError(f"Docker n'a pas pu démarrer le serveur :\n{result.stderr.strip()}")
            return "Serveur PO Token démarré dans Docker."

        raise RuntimeError(
            "Le serveur PO Token n'est pas installé.\n\n"
            "Utilisez « Protections › Installer le serveur PO Token (Node.js) », "
            "ou démarrez Docker Desktop puis réessayez."
        )

    def stop(self) -> None:
        """Arrête le serveur natif lancé par l'application (et le conteneur Docker s'il existe)."""
        if self._process and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._process = None

    def stop_docker(self) -> None:
        docker = shutil.which("docker")
        if docker:
            subprocess.run([docker, "stop", POT_DOCKER_CONTAINER],
                           capture_output=True, creationflags=CREATE_NO_WINDOW)

    @property
    def started_by_us(self) -> bool:
        return self._process is not None and self._process.poll() is None
