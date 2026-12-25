"""
workers.py — Tâches longues exécutées en arrière-plan.

Pourquoi des threads ?
    Une interface Qt ne se redessine que lorsque sa boucle d'événements est libre.
    Si l'on lançait un téléchargement directement depuis un clic de bouton, la
    fenêtre resterait figée (« Ne répond pas ») jusqu'à la fin. On exécute donc
    chaque tâche dans un ``QThread``.

Comment le thread parle-t-il à l'interface ?
    Par des **signaux Qt**. Un signal émis depuis un thread secondaire est
    automatiquement transmis au thread de l'interface (connexion « en file »),
    ce qui est sûr : on ne touche JAMAIS directement à un widget depuis le worker.

Signaux communs à tous les workers (voir :class:`BaseWorker`) :
    - ``progress(float)``  : avancement entre 0.0 et 1.0 (ou -1.0 = indéterminé)
    - ``status(str)``      : message court affiché sous la barre de progression
    - ``log(str)``         : ligne ajoutée au journal détaillé
    - ``succeeded(str)``   : fin réussie, avec le chemin du fichier produit
    - ``failed(str)``      : échec, avec le message d'erreur
    - ``cancelled()``      : l'utilisateur a annulé
"""

from __future__ import annotations

import time
import traceback
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from youtube_media_studio.core import ffmpeg_utils as ff
from youtube_media_studio.core import youtube as yt
from youtube_media_studio.core.ffmpeg_utils import OperationCancelled

# =============================================================================
#  Classe de base
# =============================================================================


class BaseWorker(QThread):
    """
    Squelette commun : gestion des signaux, de l'annulation et des erreurs.

    Les classes filles n'ont qu'à implémenter :meth:`execute`, qui doit
    retourner le chemin du fichier produit.
    """

    # Déclaration des signaux (attributs de classe obligatoires avec PySide6).
    progress = Signal(float)
    status = Signal(str)
    log = Signal(str)
    succeeded = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        # Drapeau lu régulièrement par la tâche pour savoir si elle doit s'arrêter.
        # Une simple affectation de booléen est atomique en Python : pas besoin de verrou.
        self._cancel_requested = False

    # ------------------------------------------------------------------ API --

    def cancel(self) -> None:
        """Demande l'arrêt de la tâche (appelé depuis l'interface)."""
        self._cancel_requested = True
        self.status.emit("Annulation en cours…")

    def is_cancelled(self) -> bool:
        """Indique si l'utilisateur a demandé l'annulation."""
        return self._cancel_requested

    # ------------------------------------------------------- Cycle de vie --

    def run(self) -> None:
        """
        Méthode appelée automatiquement par Qt dans le thread secondaire
        (après ``worker.start()``). Elle encadre :meth:`execute` pour
        transformer toute exception en signal compréhensible par l'interface.
        """
        try:
            output = self.execute()
        except OperationCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001 - on veut tout capturer pour l'afficher
            # La trace complète va dans le journal (utile pour le débogage),
            # seul le message principal est affiché dans la boîte d'erreur.
            self.log.emit(traceback.format_exc())
            if self._cancel_requested:
                self.cancelled.emit()
            else:
                self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.progress.emit(1.0)
            self.succeeded.emit(str(output))

    def execute(self) -> Path:  # pragma: no cover - méthode abstraite
        """Travail réel, à redéfinir dans chaque classe fille."""
        raise NotImplementedError


# =============================================================================
#  1) YouTube : analyse des qualités puis téléchargement (yt-dlp)
# =============================================================================


def _human_size(num_bytes: float | None) -> str:
    """Convertit un nombre d'octets en texte lisible : 1536 -> « 1.5 Kio »."""
    if not num_bytes:
        return "?"
    size = float(num_bytes)
    for unit in ("o", "Kio", "Mio", "Gio"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} Tio"


def _human_time(seconds: float | None) -> str:
    """Convertit des secondes en ``mm:ss`` ou ``h:mm:ss``."""
    if seconds is None:
        return "--:--"
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


class _YtDlpLogger:
    """
    Redirige les messages de yt-dlp vers le journal de l'interface.

    yt-dlp accepte n'importe quel objet possédant les méthodes debug/info/
    warning/error. On filtre les messages de progression « [download] … »
    (déjà représentés par la barre) et les messages de débogage.
    """

    def __init__(self, worker: BaseWorker) -> None:
        self.worker = worker

    def debug(self, msg: str) -> None:
        # yt-dlp envoie aussi les messages « info » via debug() quand quiet=False.
        if not msg.startswith(("[download]", "[debug]")):
            self.worker.log.emit(msg)

    def info(self, msg: str) -> None:
        self.worker.log.emit(msg)

    def warning(self, msg: str) -> None:
        self.worker.log.emit(f"⚠ {msg}")

    def error(self, msg: str) -> None:
        self.worker.log.emit(f"✖ {msg}")


def _clean_ytdlp_error(exc: Exception) -> str:
    """Retire le préfixe « ERROR: » et les codes couleur des messages yt-dlp."""
    import re

    message = re.sub(r"\x1b\[[0-9;]*m", "", str(exc))
    return message.removeprefix("ERROR: ").strip()


class AnalyzeWorker(BaseWorker):
    """
    Interroge YouTube SANS rien télécharger pour lister les qualités disponibles.

    Plusieurs méthodes (« stratégies », voir ``youtube.STRATEGIES``) sont essayées
    si la première échoue ou ne renvoie qu'une qualité dégradée (YouTube limite
    parfois un client bloqué à 360p). On conserve le meilleur résultat.

    Deux modes :
        - ``"video"`` : on cherche la meilleure résolution (outil YouTube HD) ;
        - ``"audio"`` : il suffit d'obtenir des pistes audio (outil Audio YouTube).

    Signal supplémentaire :
        ``analyzed(VideoAnalysis)`` : émis avec le résultat juste avant ``succeeded``.
    """

    analyzed = Signal(object)

    # En dessous de cette hauteur, on soupçonne un blocage et on essaie une autre méthode.
    GOOD_ENOUGH_HEIGHT = 720

    def __init__(self, url: str, settings: yt.NetworkSettings, mode: str = "video", parent=None) -> None:
        super().__init__(parent)
        self.url = url
        self.settings = settings
        self.mode = mode

    def execute(self) -> Path:
        import yt_dlp  # import tardif : yt-dlp est long à charger

        strategies = yt.STRATEGIES if self.settings.auto_fallback else yt.STRATEGIES[:1]
        best: yt.VideoAnalysis | None = None
        last_error: str | None = None
        last_diagnosis: yt.ErrorDiagnosis | None = None

        self.progress.emit(-1.0)  # durée inconnue : barre animée
        self.log.emit(f"URL : {self.url}")

        for index, strategy in enumerate(strategies, start=1):
            if self.is_cancelled():
                raise OperationCancelled()

            self.status.emit(f"Analyse des qualités — méthode {index}/{len(strategies)} : {strategy.label}…")
            self.log.emit(f"— Méthode {index} : {strategy.label}")

            options = yt.base_options(self.settings, strategy, _YtDlpLogger(self))
            options["skip_download"] = True

            try:
                with yt_dlp.YoutubeDL(options) as ydl:
                    info = ydl.extract_info(self.url, download=False)
                    if info and info.get("_type") in ("playlist", "multi_video"):
                        raise RuntimeError(
                            "Cette adresse désigne une playlist. Collez l'adresse d'une vidéo précise."
                        )
                    if info and info.get("is_live"):
                        raise RuntimeError("Les diffusions en direct ne sont pas prises en charge.")
                    video_choices = yt.build_video_choices(info or {})
                    audio_choices = yt.build_audio_choices(info or {})
                    found = audio_choices if self.mode == "audio" else video_choices
                    thumbnail = self._fetch_thumbnail(ydl, info or {}) if found else None
            except yt_dlp.utils.DownloadError as exc:
                last_error = _clean_ytdlp_error(exc)
                last_diagnosis = yt.diagnose_error(last_error)
                self.log.emit(f"✖ Échec : {last_error}")
                self.log.emit(f"ℹ {last_diagnosis.advice}")
                if not last_diagnosis.retryable:
                    break  # inutile d'essayer d'autres méthodes (vidéo privée, âge…)
                continue

            if not found:
                last_error = "Aucun flux exploitable n'a été renvoyé par YouTube."
                last_diagnosis = yt.diagnose_error("requested format is not available")
                self.log.emit(f"⚠ {last_error}")
                continue

            analysis = yt.VideoAnalysis(
                url=self.url,
                title=info.get("title") or "Vidéo",
                uploader=info.get("uploader") or info.get("channel") or "",
                duration=info.get("duration"),
                thumbnail=thumbnail,
                strategy=strategy.key,
                video_choices=video_choices,
                audio_choices=audio_choices,
            )

            if self.mode == "audio":
                # Pour l'audio, la première méthode qui renvoie des pistes suffit.
                self.log.emit(f"✔ {len(audio_choices)} versions audio trouvées.")
                best = analysis
                break

            self.log.emit(f"✔ {len(video_choices)} versions trouvées, jusqu'à {analysis.max_height}p.")

            # Deux méthodes donnent la même qualité maximale : inutile de continuer.
            same_as_before = best is not None and analysis.max_height == best.max_height
            if best is None or analysis.max_height > best.max_height:
                best = analysis
            if best.max_height >= self.GOOD_ENOUGH_HEIGHT or same_as_before:
                break
            self.log.emit("⚠ Qualité limitée : essai d'une autre méthode pour obtenir mieux…")

        if best is None:
            message = last_error or "Analyse impossible."
            if last_diagnosis:
                message += f"\n\n💡 {last_diagnosis.advice}"
            raise RuntimeError(message)

        self.status.emit(f"Analyse terminée : {best.title}")
        self.analyzed.emit(best)
        return Path()

    @staticmethod
    def _fetch_thumbnail(ydl, info: dict) -> bytes | None:
        """Télécharge la miniature (affichée dans la fenêtre de choix). Facultatif."""
        url = info.get("thumbnail")
        if not url:
            return None
        try:
            # ydl.urlopen respecte le proxy et les cookies configurés.
            with ydl.urlopen(url) as response:
                return response.read()
        except Exception:  # noqa: BLE001 - une miniature manquante n'est pas grave
            return None


class DownloadWorker(BaseWorker):
    """
    Télécharge la version choisie par l'utilisateur.

    YouTube sert la HD sous forme de DEUX flux séparés (vidéo muette + audio).
    yt-dlp télécharge les deux puis les fusionne avec ffmpeg. La barre reflète :
        - 0 %  → 95 % : téléchargement des flux (répartis équitablement) ;
        - 95 % → 100 % : fusion / conversion par ffmpeg.

    Résistance aux blocages :
        1. essai avec la méthode qui a réussi l'analyse et le format EXACT choisi ;
        2. en cas d'erreur « réessayable » (403, robot, format…), essai des autres
           méthodes avec un sélecteur souple équivalent (même résolution max).
    """

    DOWNLOAD_SHARE = 0.95  # part de la barre réservée au téléchargement

    def __init__(
        self,
        url: str,
        choice: yt.FormatChoice,
        container: str,
        output_dir: Path,
        settings: yt.NetworkSettings,
        strategy: str | None,
        embed_metadata: bool = False,
        parent=None,
    ) -> None:
        """
        Args:
            url: adresse de la vidéo.
            choice: version choisie dans la fenêtre des qualités.
            container: « mp4 » ou « mkv » (ignoré pour l'audio seul).
            output_dir: dossier de destination.
            settings: authentification / proxy / repli automatique.
            strategy: clé de la méthode qui a fonctionné pendant l'analyse.
            embed_metadata: ajouter titre, artiste… et la miniature comme pochette
                (utile pour l'audio : la pochette s'affiche dans les lecteurs).
        """
        super().__init__(parent)
        self.url = url
        self.choice = choice
        self.container = container
        self.output_dir = output_dir
        self.settings = settings
        self.strategy = strategy
        self.embed_metadata = embed_metadata
        # Fichiers temporaires (.part) vus pendant le téléchargement : supprimés si on annule.
        self._partial_files: set[str] = set()

    # ------------------------------------------------------------- Hooks --

    def _on_download_progress(self, d: dict) -> None:
        """
        Appelée par yt-dlp plusieurs fois par seconde pendant le téléchargement.

        ``d`` contient : ``status`` (downloading/finished), ``downloaded_bytes``,
        ``total_bytes`` (ou ``total_bytes_estimate``), ``speed``, ``eta``, ``info_dict``…
        """
        # Seul moyen d'interrompre yt-dlp proprement : lever une exception ici.
        if self.is_cancelled():
            raise OperationCancelled()

        for key in ("tmpfilename", "filename"):
            if d.get(key):
                self._partial_files.add(d[key])

        info = d.get("info_dict", {})
        # Vidéo + audio séparés : « requested_formats » liste les flux ; on retrouve
        # le rang du flux en cours pour calculer une progression globale.
        requested = info.get("requested_formats") or [info]
        format_ids = [f.get("format_id") for f in requested]
        total_parts = max(len(requested), 1)
        try:
            part_index = format_ids.index(info.get("format_id"))
        except ValueError:
            part_index = 0

        current = requested[part_index] if part_index < len(requested) else info
        kind = "audio" if current.get("vcodec") == "none" else "vidéo"

        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            downloaded = d.get("downloaded_bytes") or 0
            part_ratio = (downloaded / total) if total else 0.0
            overall = (part_index + part_ratio) / total_parts * self.DOWNLOAD_SHARE
            self.progress.emit(min(overall, self.DOWNLOAD_SHARE))
            self.status.emit(
                f"Flux {part_index + 1}/{total_parts} ({kind}) : "
                f"{_human_size(downloaded)} / {_human_size(total)} — "
                f"{_human_size(d.get('speed'))}/s — reste {_human_time(d.get('eta'))}"
            )
        elif d.get("status") == "finished":
            self.progress.emit((part_index + 1) / total_parts * self.DOWNLOAD_SHARE)
            self.log.emit(f"✔ Flux {kind} téléchargé : {Path(d.get('filename', '')).name}")

    def _on_postprocess(self, d: dict) -> None:
        """Appelée par yt-dlp pendant les post-traitements (fusion, conversion MP3…)."""
        if d.get("status") == "started":
            self.progress.emit(-1.0)  # avancement inconnu : barre animée
            name = d.get("postprocessor", "")
            messages = {
                "Merger": "Fusion de la vidéo et de l'audio avec ffmpeg…",
                "ExtractAudio": "Conversion de l'audio avec ffmpeg…",
                "Metadata": "Écriture des métadonnées…",
                "EmbedThumbnail": "Ajout de la pochette…",
            }
            self.status.emit(messages.get(name, f"Post-traitement : {name}…"))

    # ----------------------------------------------------------- Travail --

    def _options(self, strategy: yt.Strategy, format_spec: str) -> dict:
        """Options yt-dlp pour UNE tentative."""
        options = yt.base_options(self.settings, strategy, _YtDlpLogger(self))
        options.update({
            "format": format_spec,
            # Modèle de nom : « Titre [identifiant].ext » dans le dossier choisi.
            "outtmpl": str(self.output_dir / "%(title)s [%(id)s].%(ext)s"),
            "progress_hooks": [self._on_download_progress],
            "postprocessor_hooks": [self._on_postprocess],
            "concurrent_fragment_downloads": 4,  # accélère les flux fragmentés (DASH/HLS)
        })
        if self.choice.kind == "video":
            options["merge_output_format"] = self.container
        postprocessors: list[dict] = []
        if self.choice.audio_convert:
            # Conversion (ou simple copie si le codec est identique) par ffmpeg.
            postprocessors.append({
                "key": "FFmpegExtractAudio",
                "preferredcodec": self.choice.audio_convert,
                "preferredquality": self.choice.audio_quality,
            })
        if self.embed_metadata:
            # Titre, artiste (= chaîne), date, description… écrits dans le fichier.
            postprocessors.append({"key": "FFmpegMetadata", "add_metadata": True})
            # Pochette : la miniature YouTube (le WAV ne sait pas stocker d'image).
            if self.choice.container != "wav":
                options["writethumbnail"] = True
                postprocessors.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})
        if postprocessors:
            options["postprocessors"] = postprocessors
        return options

    def _attempts(self) -> list[tuple[yt.Strategy, str]]:
        """Liste ordonnée des tentatives (méthode, sélecteur de format)."""
        ordered = yt.strategy_order(self.strategy)
        attempts = [(ordered[0], self.choice.format_spec)]
        if self.settings.auto_fallback:
            # Les identifiants de format peuvent changer d'une méthode à l'autre :
            # on utilise alors le sélecteur souple (même résolution maximale).
            attempts += [(s, self.choice.fallback_spec) for s in ordered[1:]]
        return attempts

    def execute(self) -> Path:
        import yt_dlp

        self.output_dir.mkdir(parents=True, exist_ok=True)
        if self.choice.kind == "video" and not ff.find_ffmpeg():
            self.log.emit("⚠ ffmpeg introuvable : la fusion vidéo + audio HD sera impossible.")

        attempts = self._attempts()
        last_error = ""
        last_diagnosis: yt.ErrorDiagnosis | None = None

        try:
            for number, (strategy, spec) in enumerate(attempts, start=1):
                if self.is_cancelled():
                    raise OperationCancelled()
                if number > 1:
                    self.log.emit(f"↻ Nouvelle tentative {number}/{len(attempts)} : {strategy.label}")
                    time.sleep(1.5)  # courte pause : éviter d'enchaîner les requêtes
                else:
                    self.log.emit(f"Méthode : {strategy.label}")
                self.log.emit(f"Version : {self.choice.label} — sélecteur « {spec} »")
                self.progress.emit(-1.0)
                self.status.emit("Connexion à YouTube…")

                try:
                    with yt_dlp.YoutubeDL(self._options(strategy, spec)) as ydl:
                        info = ydl.extract_info(self.url, download=True)
                except yt_dlp.utils.DownloadError as exc:
                    if self.is_cancelled():
                        raise OperationCancelled() from exc
                    last_error = _clean_ytdlp_error(exc)
                    last_diagnosis = yt.diagnose_error(last_error)
                    self.log.emit(f"✖ {last_error}")
                    self.log.emit(f"ℹ {last_diagnosis.advice}")
                    if not last_diagnosis.retryable:
                        break
                    continue

                if info is None:
                    last_error = "yt-dlp n'a renvoyé aucune information."
                    continue

                # Chemin réel du fichier final (après fusion / conversion).
                downloads = info.get("requested_downloads") or [{}]
                final_path = downloads[-1].get("filepath") or info.get("filepath") or ""
                details = (
                    f"{info.get('width')}x{info.get('height')}" if info.get("height") else self.choice.label
                )
                self.log.emit(f"✔ Terminé : {info.get('title', 'vidéo')} ({details})")
                self.status.emit(f"Terminé — {details}")
                return Path(final_path) if final_path else self.output_dir
        except OperationCancelled:
            self._remove_partial_files()
            raise

        message = last_error or "Téléchargement impossible."
        if last_diagnosis:
            message += f"\n\n💡 {last_diagnosis.advice}"
        raise RuntimeError(message)

    def _remove_partial_files(self) -> None:
        """
        Supprime les fichiers laissés par une annulation : flux partiels (.part),
        fichiers d'état (.ytdl) et flux intermédiaires pas encore fusionnés
        (ex. « Titre [id].f137.mp4 »). Le téléchargement n'étant pas terminé,
        aucun de ces fichiers n'est exploitable.
        """
        for name in self._partial_files:
            for candidate in (Path(name), Path(f"{name}.part"), Path(f"{name}.ytdl")):
                try:
                    candidate.unlink(missing_ok=True)
                except OSError:
                    pass  # fichier encore verrouillé : non bloquant

# =============================================================================
#  2) Décomposition : extraction de l'audio (et de la vidéo muette)
# =============================================================================

# Formats audio proposés à l'utilisateur.
# clé -> (libellé affiché, extension, arguments ffmpeg d'encodage)
# Une extension ``None`` signifie « déterminée d'après le codec d'origine ».
AUDIO_FORMATS: dict[str, tuple[str, str | None, list[str]]] = {
    "mp3_192": ("MP3 — 192 kb/s (standard)", "mp3", ["-c:a", "libmp3lame", "-b:a", "192k"]),
    "mp3_320": ("MP3 — 320 kb/s (haute qualité)", "mp3", ["-c:a", "libmp3lame", "-b:a", "320k"]),
    "m4a": ("AAC / M4A — 256 kb/s", "m4a", ["-c:a", "aac", "-b:a", "256k"]),
    "flac": ("FLAC — sans perte", "flac", ["-c:a", "flac", "-sample_fmt", "s16"]),
    "wav": ("WAV — non compressé", "wav", ["-c:a", "pcm_s16le"]),
    "copy": ("Copie du flux d'origine (aucune perte, très rapide)", None, ["-c:a", "copy"]),
}

# Pour la copie brute : extension adaptée au codec audio d'origine.
_COPY_EXTENSIONS = {
    "aac": "m4a",
    "mp3": "mp3",
    "opus": "opus",
    "vorbis": "ogg",
    "flac": "flac",
    "ac3": "ac3",
    "eac3": "eac3",
    "alac": "m4a",
}


class ExtractWorker(BaseWorker):
    """
    Décompose un fichier vidéo local :
        - extrait la piste audio dans le format choisi ;
        - (optionnel) produit aussi une copie de la vidéo SANS le son.

    Si les deux sorties sont demandées, la barre est partagée en deux moitiés.
    """

    def __init__(
        self,
        input_file: Path,
        output_dir: Path,
        audio_format: str,
        export_silent_video: bool,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.input_file = input_file
        self.output_dir = output_dir
        self.audio_format = audio_format
        self.export_silent_video = export_silent_video

    def _audio_extension(self, audio_stream: dict) -> str:
        """Détermine l'extension du fichier audio de sortie."""
        _, extension, _ = AUDIO_FORMATS[self.audio_format]
        if extension:
            return extension
        codec = audio_stream.get("codec_name", "")
        if codec.startswith("pcm_"):
            return "wav"
        # « mka » (Matroska audio) accepte n'importe quel codec : repli universel.
        return _COPY_EXTENSIONS.get(codec, "mka")

    def execute(self) -> Path:
        ff.require_ffmpeg()
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # --- 1. Analyse du fichier source --------------------------------------
        self.progress.emit(-1.0)
        self.status.emit("Analyse du fichier…")
        info = ff.probe(self.input_file)
        duration = ff.get_duration(info)
        audio_streams = ff.get_streams(info, "audio")
        video_streams = ff.get_streams(info, "video")

        if not audio_streams:
            raise RuntimeError("Ce fichier ne contient aucune piste audio.")
        if self.export_silent_video and not video_streams:
            raise RuntimeError("Ce fichier ne contient aucune piste vidéo à exporter.")

        audio = audio_streams[0]
        self.log.emit(
            f"Source : {self.input_file.name} — durée {_human_time(duration)} — "
            f"audio {audio.get('codec_name')} {audio.get('sample_rate', '?')} Hz, "
            f"{audio.get('channels', '?')} canal(aux)"
        )
        if len(audio_streams) > 1:
            self.log.emit(f"ℹ {len(audio_streams)} pistes audio trouvées : seule la première est extraite.")

        # Nombre d'étapes pour répartir la barre de progression.
        steps = 2 if self.export_silent_video else 1

        # --- 2. Extraction de l'audio -----------------------------------------
        label, _, codec_args = AUDIO_FORMATS[self.audio_format]
        audio_out = ff.unique_path(
            self.output_dir / f"{self.input_file.stem}.{self._audio_extension(audio)}"
        )
        self.status.emit(f"Extraction de l'audio ({label})…")
        self.log.emit(f"→ {audio_out.name}")

        ff.run_ffmpeg(
            [
                "-i", str(self.input_file),
                "-map", "0:a:0",   # première piste audio uniquement
                "-vn",             # aucune vidéo dans la sortie
                "-sn",             # aucun sous-titre
                *codec_args,
                str(audio_out),
            ],
            duration=duration,
            # Étape 1 : occupe [0 ; 1/steps] de la barre.
            on_progress=lambda p: self._emit_step(p, 0, steps),
            is_cancelled=self.is_cancelled,
            on_log=self.log.emit,
            output_file=audio_out,
        )
        self.log.emit(f"✔ Audio extrait : {audio_out}")

        # --- 3. (optionnel) Vidéo sans le son ---------------------------------
        if self.export_silent_video:
            video_out = ff.unique_path(
                self.output_dir / f"{self.input_file.stem} (sans son){self.input_file.suffix}"
            )
            self.status.emit("Export de la vidéo sans le son…")
            self.log.emit(f"→ {video_out.name}")
            ff.run_ffmpeg(
                [
                    "-i", str(self.input_file),
                    "-map", "0:v:0",
                    "-an",            # aucun audio
                    "-c:v", "copy",   # copie de la vidéo : aucune perte de qualité, très rapide
                    str(video_out),
                ],
                duration=duration,
                on_progress=lambda p: self._emit_step(p, 1, steps),
                is_cancelled=self.is_cancelled,
                on_log=self.log.emit,
                output_file=video_out,
            )
            self.log.emit(f"✔ Vidéo muette exportée : {video_out}")

        self.status.emit("Décomposition terminée")
        return audio_out

    def _emit_step(self, ratio: float, step: int, steps: int) -> None:
        """Convertit l'avancement d'une étape en avancement global."""
        self.progress.emit((step + ratio) / steps)


# =============================================================================
#  3) Assemblage : vidéo + audio → un seul fichier
# =============================================================================


class MergeWorker(BaseWorker):
    """
    Assemble une piste vidéo et une piste audio en un seul fichier.

    - La vidéo est **copiée** telle quelle (aucune perte, traitement rapide).
    - L'audio est soit copié, soit réencodé en AAC (recommandé pour le MP4,
      car certains lecteurs ne lisent pas l'Opus/Vorbis dans un MP4).
    - Si la vidéo contient déjà une piste audio, elle est REMPLACÉE par la nouvelle.
    """

    def __init__(
        self,
        video_file: Path,
        audio_file: Path,
        output_file: Path,
        reencode_audio: bool,
        shortest: bool,
        parent=None,
    ) -> None:
        """
        Args:
            video_file: fichier contenant la vidéo.
            audio_file: fichier contenant l'audio (MP3, M4A, WAV… ou même une vidéo).
            output_file: chemin du fichier final (.mp4 ou .mkv).
            reencode_audio: ``True`` = réencoder l'audio en AAC 192 kb/s.
            shortest: ``True`` = couper le résultat à la durée du flux le plus court.
        """
        super().__init__(parent)
        self.video_file = video_file
        self.audio_file = audio_file
        self.output_file = output_file
        self.reencode_audio = reencode_audio
        self.shortest = shortest

    def execute(self) -> Path:
        ff.require_ffmpeg()

        # --- 1. Vérification des deux fichiers ---------------------------------
        self.progress.emit(-1.0)
        self.status.emit("Analyse des fichiers…")
        video_info = ff.probe(self.video_file)
        audio_info = ff.probe(self.audio_file)

        if not ff.get_streams(video_info, "video"):
            raise RuntimeError(f"« {self.video_file.name} » ne contient aucune piste vidéo.")
        if not ff.get_streams(audio_info, "audio"):
            raise RuntimeError(f"« {self.audio_file.name} » ne contient aucune piste audio.")

        video_duration = ff.get_duration(video_info)
        audio_duration = ff.get_duration(audio_info)
        self.log.emit(f"Vidéo : {self.video_file.name} — {_human_time(video_duration)}")
        self.log.emit(f"Audio : {self.audio_file.name} — {_human_time(audio_duration)}")

        # Durée de référence pour la progression : la plus courte si on coupe,
        # sinon la plus longue (c'est la durée du fichier final).
        known = [d for d in (video_duration, audio_duration) if d]
        if known:
            duration = min(known) if self.shortest else max(known)
        else:
            duration = None

        if video_duration and audio_duration and abs(video_duration - audio_duration) > 2:
            self.log.emit(
                "⚠ Les durées diffèrent de plus de 2 secondes : vérifiez la synchronisation."
            )

        # --- 2. Construction de la commande ffmpeg -----------------------------
        output = ff.unique_path(self.output_file)
        output.parent.mkdir(parents=True, exist_ok=True)

        audio_codec = ["-c:a", "aac", "-b:a", "192k"] if self.reencode_audio else ["-c:a", "copy"]

        args = [
            "-i", str(self.video_file),   # entrée n°0
            "-i", str(self.audio_file),   # entrée n°1
            "-map", "0:v:0",              # vidéo  ← première piste vidéo de l'entrée 0
            "-map", "1:a:0",              # audio  ← première piste audio de l'entrée 1
            "-c:v", "copy",               # la vidéo n'est pas réencodée
            *audio_codec,
        ]
        if self.shortest:
            args.append("-shortest")
        if output.suffix.lower() == ".mp4":
            # Place l'index en tête de fichier : lecture immédiate en streaming.
            args += ["-movflags", "+faststart"]
        args.append(str(output))

        # --- 3. Exécution --------------------------------------------------------
        self.status.emit("Assemblage en cours…")
        self.log.emit(f"→ {output}")
        ff.run_ffmpeg(
            args,
            duration=duration,
            on_progress=self.progress.emit,
            is_cancelled=self.is_cancelled,
            on_log=self.log.emit,
            output_file=output,
        )

        self.log.emit(f"✔ Fichier assemblé : {output}")
        self.status.emit("Assemblage terminé")
        return output
