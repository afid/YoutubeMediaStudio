"""
youtube.py — Tout ce qui concerne YouTube : contournement des protections,
diagnostic des erreurs et analyse des qualités disponibles.

Ce module ne dépend PAS de Qt.

Les protections de YouTube et les parades mises en place
---------------------------------------------------------
YouTube complique volontairement le téléchargement. Voici les mécanismes
rencontrés et la réponse apportée par l'application :

1. **Défis JavaScript (signature « n » / « sig »)**
   Les adresses des flux sont chiffrées ; il faut exécuter le code JavaScript
   du lecteur YouTube pour les déchiffrer. Parade : le paquet ``yt-dlp-ejs`` +
   un moteur JS installé (Deno, Node, Bun ou QuickJS), détecté automatiquement.
   Si les scripts locaux sont trop anciens, yt-dlp peut télécharger la dernière
   version officielle depuis GitHub (``remote_components = ejs:github``).

2. **« Sign in to confirm you're not a bot » / erreurs HTTP 403**
   YouTube exige un « PO Token » (preuve que la requête vient d'un vrai
   navigateur) pour certains « clients » (web, mweb…). Parades :
     a) changer de **client** : YouTube expose plusieurs API (TV, visionOS…),
        dont certaines n'exigent pas de PO Token → voir :data:`STRATEGIES` ;
     b) le plugin ``bgutil-ytdlp-pot-provider`` génère des PO Tokens via un
        petit serveur local (voir ``maintenance.py``) ;
     c) s'authentifier avec des **cookies** (fichier cookies.txt ou navigateur).

3. **Limite d'âge, vidéos privées ou réservées aux membres**
   Seule parade : les cookies d'un compte qui a le droit de voir la vidéo.

4. **Restrictions géographiques**
   Parade : un **proxy** situé dans un pays autorisé.

5. **Changements fréquents côté YouTube**
   Parade : mise à jour automatique de yt-dlp à chaque lancement (lancer.bat)
   et menu « Protections → Mettre à jour yt-dlp ».

En cas d'échec, l'application essaie automatiquement la stratégie suivante
(voir ``DownloadWorker`` / ``AnalyzeWorker`` dans ``workers.py``).
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from youtube_media_studio.core import ffmpeg_utils as ff

# =============================================================================
#  Stratégies de contournement (« clients » YouTube)
# =============================================================================


@dataclass(frozen=True)
class Strategy:
    """Une manière d'interroger YouTube."""

    key: str                       # identifiant interne
    label: str                     # libellé affiché dans le journal
    clients: tuple[str, ...] = ()  # clients YouTube à utiliser ; () = choix automatique de yt-dlp


# Ordre d'essai. Les clients sans PO Token obligatoire (tv*, visionos,
# ios_producer) sont prioritaires ; les clients « web » viennent en dernier
# car ils profitent surtout du serveur PO Token s'il est démarré.
STRATEGIES: tuple[Strategy, ...] = (
    Strategy("auto", "Méthode automatique de yt-dlp"),
    Strategy("tv", "Client « Télévision » (sans PO Token)", ("tv", "tv_downgraded")),
    Strategy("apple", "Clients Apple visionOS / iOS (sans PO Token)", ("visionos", "ios_producer")),
    Strategy("web", "Clients Web / Safari (PO Token recommandé)", ("web_safari", "web")),
    Strategy("mweb", "Client Web mobile (PO Token recommandé)", ("mweb",)),
)

STRATEGIES_BY_KEY = {s.key: s for s in STRATEGIES}


def strategy_order(preferred: str | None) -> list[Strategy]:
    """Retourne les stratégies en commençant par ``preferred`` (celle qui a marché à l'analyse)."""
    ordered = list(STRATEGIES)
    if preferred in STRATEGIES_BY_KEY:
        first = STRATEGIES_BY_KEY[preferred]
        ordered.remove(first)
        ordered.insert(0, first)
    return ordered


# =============================================================================
#  Paramètres réseau / authentification communs à l'analyse et au téléchargement
# =============================================================================


@dataclass
class NetworkSettings:
    """Réglages choisis par l'utilisateur dans le cadre « Protections »."""

    cookies_file: str | None = None   # chemin d'un cookies.txt (format Netscape)
    browser: str | None = None        # « firefox », « chrome », « edge »…
    proxy: str | None = None          # ex. « http://127.0.0.1:8080 » ou « socks5://… »
    auto_fallback: bool = True        # essayer d'autres stratégies en cas de blocage


def available_js_runtimes() -> dict:
    """
    Moteurs JavaScript présents sur le poste (nécessaires aux défis YouTube).

    yt-dlp n'active que Deno par défaut : on lui déclare explicitement tous
    ceux qui sont installés.
    """
    runtimes: dict = {}
    for name in ("deno", "node", "bun", "quickjs"):
        if shutil.which(name):
            runtimes[name] = {}
    return runtimes


def base_options(settings: NetworkSettings, strategy: Strategy, logger) -> dict:
    """
    Construit les options yt-dlp communes à l'analyse et au téléchargement.

    Args:
        settings: réglages d'authentification / réseau.
        strategy: stratégie (clients YouTube) à utiliser pour cette tentative.
        logger: objet possédant debug/info/warning/error (journal de l'interface).
    """
    options: dict = {
        "logger": logger,
        "quiet": False,
        "noprogress": True,          # pas de barre texte : on a notre barre graphique
        "noplaylist": True,          # « &list=… » : uniquement la vidéo indiquée
        "windowsfilenames": True,    # noms de fichiers valides sous Windows
        # Robustesse réseau : on réessaie au lieu d'abandonner au premier incident.
        "retries": 10,
        "fragment_retries": 10,
        "extractor_retries": 3,
        "socket_timeout": 30,
        # Si les scripts EJS installés ne correspondent plus au lecteur YouTube,
        # yt-dlp est autorisé à récupérer la version officielle sur GitHub.
        "remote_components": ["ejs:github"],
    }

    runtimes = available_js_runtimes()
    if runtimes:
        options["js_runtimes"] = runtimes

    # Clients YouTube imposés par la stratégie (sinon : choix automatique de yt-dlp).
    if strategy.clients:
        options["extractor_args"] = {"youtube": {"player_client": list(strategy.clients)}}

    ffmpeg = ff.find_ffmpeg()
    if ffmpeg:
        options["ffmpeg_location"] = str(Path(ffmpeg).parent)

    if settings.cookies_file:
        options["cookiefile"] = settings.cookies_file
    elif settings.browser:
        options["cookiesfrombrowser"] = (settings.browser,)

    if settings.proxy:
        options["proxy"] = settings.proxy

    return options


# =============================================================================
#  Diagnostic des erreurs
# =============================================================================


@dataclass(frozen=True)
class ErrorDiagnosis:
    """Résultat de l'analyse d'un message d'erreur yt-dlp."""

    category: str     # identifiant court (bot, age, private…)
    advice: str       # conseil en français pour l'utilisateur
    retryable: bool   # True = une autre stratégie (client) a des chances de réussir


# (motifs à chercher en minuscules, catégorie, conseil, réessayable)
_ERROR_RULES: tuple[tuple[tuple[str, ...], str, str, bool], ...] = (
    (
        ("could not copy", "permission denied", "failed to decrypt", "dpapi", "app-bound"),
        "cookies",
        "Impossible de lire les cookies du navigateur. Chrome/Edge chiffrent désormais "
        "leurs cookies (« App-Bound Encryption ») et yt-dlp ne peut souvent plus les lire "
        "sous Windows. Utilisez Firefox, ou exportez un fichier cookies.txt.",
        False,
    ),
    (
        ("confirm your age", "age-restricted", "inappropriate for some users"),
        "age",
        "Vidéo soumise à une limite d'âge : activez l'authentification (cookies d'un "
        "compte majeur, fichier cookies.txt recommandé).",
        False,
    ),
    (
        ("not a bot", "sign in to confirm", "use --cookies"),
        "bot",
        "YouTube soupçonne un robot. Solutions : démarrer le serveur PO Token "
        "(menu Protections), utiliser des cookies, changer d'adresse IP ou de proxy, "
        "ou patienter quelques minutes.",
        True,
    ),
    (
        ("private video",),
        "private",
        "Vidéo privée : seuls les cookies d'un compte autorisé permettent d'y accéder.",
        False,
    ),
    (
        ("members-only", "join this channel", "members only"),
        "members",
        "Vidéo réservée aux membres de la chaîne : cookies d'un compte membre nécessaires.",
        False,
    ),
    (
        ("not available in your country", "geo restrict", "geo-restrict", "blocked it in your country"),
        "geo",
        "Vidéo bloquée dans votre pays : utilisez un proxy situé dans un pays autorisé.",
        False,
    ),
    (
        ("drm",),
        "drm",
        "Contenu protégé par DRM (films, certaines musiques) : téléchargement impossible.",
        False,
    ),
    (
        ("video unavailable", "video is unavailable", "has been removed", "account associated with this video has been terminated",
         "this video is no longer available"),
        "unavailable",
        "La vidéo n'existe plus ou n'est pas disponible.",
        False,
    ),
    (
        ("http error 429", "too many requests", "rate-limit", "rate limit"),
        "rate",
        "YouTube limite le nombre de requêtes depuis votre adresse IP : patientez "
        "(15 min à 1 h), utilisez des cookies ou un proxy.",
        True,
    ),
    (
        ("http error 403", "forbidden"),
        "forbidden",
        "Accès refusé (403) : souvent un PO Token manquant ou yt-dlp trop ancien. "
        "Démarrez le serveur PO Token et/ou mettez à jour yt-dlp (menu Protections).",
        True,
    ),
    (
        ("requested format is not available", "only images are available", "no video formats found"),
        "format",
        "Aucun flux téléchargeable n'a été obtenu. Mettez à jour yt-dlp et/ou démarrez "
        "le serveur PO Token (menu Protections).",
        True,
    ),
    (
        ("challenge", "signature", "javascript runtime", "js runtime", "ejs", "nsig"),
        "js",
        "Échec de la résolution des défis JavaScript : installez Deno "
        "(winget install DenoLand.Deno) et mettez à jour yt-dlp.",
        True,
    ),
    (
        ("unable to download", "timed out", "connection", "getaddrinfo", "network is unreachable"),
        "network",
        "Problème réseau : vérifiez votre connexion internet ou le proxy.",
        True,
    ),
)


def diagnose_error(message: str) -> ErrorDiagnosis:
    """Associe un message d'erreur yt-dlp à une catégorie et à un conseil lisible."""
    lowered = message.lower()
    for patterns, category, advice, retryable in _ERROR_RULES:
        if any(p in lowered for p in patterns):
            return ErrorDiagnosis(category, advice, retryable)
    return ErrorDiagnosis(
        "unknown",
        "Erreur inattendue : mettez à jour yt-dlp (menu Protections) puis réessayez.",
        True,
    )


# =============================================================================
#  Analyse des qualités disponibles
# =============================================================================


@dataclass
class FormatChoice:
    """Une « version » téléchargeable proposée à l'utilisateur."""

    kind: str                    # « video » ou « audio »
    label: str                   # ex. « 1080p60 HDR »
    height: int = 0
    fps: int = 0
    vcodec: str = ""             # libellé lisible : H.264, VP9, AV1…
    acodec: str = ""             # AAC, Opus…
    hdr: bool = False
    size: float | None = None    # taille estimée en octets
    bitrate: float | None = None # débit total estimé en kb/s
    compat: str = ""             # compatibilité de lecture
    format_spec: str = ""        # sélecteur exact, ex. « 137+140 »
    fallback_spec: str = ""      # sélecteur souple utilisé si la méthode change
    container: str = "mp4"       # conteneur conseillé
    audio_convert: str | None = None  # codec de conversion ffmpeg (mp3, m4a, flac…) ou None
    audio_quality: str = "192"        # qualité de conversion (kb/s pour MP3/AAC)
    language: str = ""                # langue de la piste audio (pistes multilingues)
    original: bool = False            # True = piste audio d'origine (pas un doublage)
    note: str = ""


@dataclass
class VideoAnalysis:
    """Résultat de l'analyse d'une URL."""

    url: str
    title: str
    uploader: str
    duration: float | None
    thumbnail: bytes | None
    strategy: str                       # clé de la stratégie qui a fonctionné
    video_choices: list[FormatChoice] = field(default_factory=list)
    audio_choices: list[FormatChoice] = field(default_factory=list)

    @property
    def max_height(self) -> int:
        return max((c.height for c in self.video_choices), default=0)


def _codec_label(codec: str | None) -> str:
    """Transforme un identifiant de codec technique en libellé lisible."""
    codec = (codec or "").lower()
    if codec.startswith("avc"):
        return "H.264"
    if codec.startswith(("vp09", "vp9")):
        return "VP9"
    if codec.startswith("av01"):
        return "AV1"
    if codec.startswith(("hev", "hvc", "h265")):
        return "H.265"
    if codec.startswith("mp4a"):
        return "AAC"
    if codec.startswith("opus"):
        return "Opus"
    if codec.startswith("vorbis"):
        return "Vorbis"
    if codec.startswith("ac-3") or codec.startswith("ac3"):
        return "AC-3"
    if codec.startswith("ec-3") or codec.startswith("eac3"):
        return "E-AC-3"
    return codec.split(".")[0].upper() or "?"


# Compatibilité de lecture de chaque codec vidéo (affichée dans le tableau).
_COMPAT = {
    "H.264": "Universelle",
    "VP9": "Très bonne",
    "H.265": "Bonne",
    "AV1": "Appareils récents",
}


def _size(fmt: dict, duration: float | None) -> float | None:
    """Taille d'un flux en octets : exacte, approximative, ou estimée par le débit."""
    size = fmt.get("filesize") or fmt.get("filesize_approx")
    if size:
        return float(size)
    if fmt.get("tbr") and duration:
        return fmt["tbr"] * 1000 / 8 * duration  # kb/s → octets
    return None


def _is_audio_only(fmt: dict) -> bool:
    return fmt.get("vcodec") == "none" and fmt.get("acodec") not in (None, "none")


def _is_video(fmt: dict) -> bool:
    return fmt.get("vcodec") not in (None, "none") and bool(fmt.get("height"))


def build_video_choices(info: dict) -> list[FormatChoice]:
    """
    Versions proposées dans l'outil « Télécharger YouTube HD » (vidéo + son).

    Transforme la liste brute des formats YouTube en versions lisibles.

    YouTube propose souvent plus de 30 formats. On les regroupe par
    (résolution, images/s, codec, HDR) et on ne garde que le meilleur de chaque
    groupe. yt-dlp trie déjà ses formats du moins bon au meilleur : il suffit
    donc de garder le DERNIER rencontré dans chaque groupe.
    """
    duration = info.get("duration")
    formats = [
        f for f in info.get("formats", [])
        if not f.get("has_drm") and f.get("ext") != "mhtml"  # mhtml = vignettes « storyboard »
    ]

    # --- Pistes audio : meilleure globale et meilleure en AAC (pour le MP4) ------------
    audios = [f for f in formats if _is_audio_only(f)]
    best_audio = audios[-1] if audios else None
    best_m4a = next((f for f in reversed(audios) if f.get("ext") == "m4a"), None)

    # --- Regroupement des pistes vidéo -----------------------------------------------
    groups: dict[tuple, dict] = {}
    for fmt in formats:
        if not _is_video(fmt):
            continue
        hdr = (fmt.get("dynamic_range") or "SDR").upper() != "SDR"
        key = (fmt["height"], round(fmt.get("fps") or 0), _codec_label(fmt.get("vcodec")), hdr)
        groups[key] = fmt  # le dernier (meilleur) écrase les précédents

    choices: list[FormatChoice] = []
    for (height, fps, vcodec, hdr), fmt in groups.items():
        combined = fmt.get("acodec") not in (None, "none")  # flux unique déjà avec son

        if combined:
            audio = None
            spec = fmt["format_id"]
        else:
            # H.264 → audio AAC (MP4 lisible partout) ; sinon meilleur audio (souvent Opus).
            audio = best_m4a if (vcodec == "H.264" and best_m4a) else best_audio
            if audio is None:
                continue  # vidéo muette sans audio disponible : sans intérêt
            spec = f"{fmt['format_id']}+{audio['format_id']}"

        acodec = _codec_label((audio or fmt).get("acodec"))
        video_size = _size(fmt, duration)
        audio_size = _size(audio, duration) if audio else 0
        size = (video_size + (audio_size or 0)) if video_size else None
        bitrate = (fmt.get("tbr") or 0) + ((audio or {}).get("tbr") or 0) or None

        label = f"{height}p{fps if fps > 30 else ''}{' HDR' if hdr else ''}"
        fps_filter = f"[fps<={fps + 1}]" if fps else ""
        choices.append(FormatChoice(
            kind="video",
            label=label,
            height=height,
            fps=fps,
            vcodec=vcodec,
            acodec=acodec,
            hdr=hdr,
            size=size,
            bitrate=bitrate,
            compat=_COMPAT.get(vcodec, "Variable"),
            format_spec=spec,
            fallback_spec=(
                f"bestvideo[height<={height}]{fps_filter}+bestaudio"
                f"/best[height<={height}]/best"
            ),
            # MP4 si les deux codecs y sont bien supportés, sinon MKV (accepte tout).
            container="mp4" if vcodec == "H.264" and acodec == "AAC" else "mkv",
            note="flux unique" if combined else "",
        ))

    # Tri : résolution décroissante, puis images/s, puis codec le plus compatible d'abord.
    codec_rank = {"H.264": 0, "VP9": 1, "H.265": 2, "AV1": 3}
    choices.sort(key=lambda c: (-c.height, -c.fps, c.hdr, codec_rank.get(c.vcodec, 9)))

    return choices


# Conversions proposées dans l'outil « Audio YouTube » :
# (libellé, codec ffmpeg pour yt-dlp, qualité, extension, débit affiché kb/s, compatibilité)
AUDIO_CONVERSIONS: tuple[tuple[str, str, str, str, int | None, str], ...] = (
    ("MP3 320 kb/s", "mp3", "320", "mp3", 320, "Universelle"),
    ("MP3 192 kb/s", "mp3", "192", "mp3", 192, "Universelle"),
    ("AAC / M4A 256 kb/s", "m4a", "256", "m4a", 256, "Universelle"),
    ("FLAC (sans perte)", "flac", "0", "flac", None, "Bonne"),
    ("WAV (non compressé)", "wav", "0", "wav", 1411, "Universelle"),
)


def _audio_language(fmt: dict) -> tuple[str, bool]:
    """
    Langue d'une piste audio et indicateur « piste originale ».

    YouTube propose parfois plusieurs pistes audio (doublages automatiques) :
    ``format_note`` contient alors par ex. « French (France), medium » ou
    « English original, high ».
    """
    note = (fmt.get("format_note") or "").lower()
    language = fmt.get("language") or ""
    return language, "original" in note


def build_audio_choices(info: dict) -> list[FormatChoice]:
    """
    Versions proposées dans l'outil « Télécharger l'audio YouTube ».

    1. **Pistes d'origine** (aucune perte) : pour chaque langue disponible, la
       meilleure piste AAC (.m4a) et la meilleure piste Opus.
       L'Opus est « remuxé » en .opus (copie sans réencodage) pour pouvoir
       recevoir la pochette et les métadonnées.
    2. **Conversions** par ffmpeg à partir de la meilleure piste d'origine :
       MP3 320/192, AAC 256, FLAC, WAV.
    """
    duration = info.get("duration")
    audios = [
        f for f in info.get("formats", [])
        if _is_audio_only(f) and not f.get("has_drm")
    ]
    if not audios:
        return []

    # --- Regroupement par (langue, codec) : le dernier = le meilleur (tri yt-dlp) ---------
    groups: dict[tuple[str, str], dict] = {}
    for fmt in audios:
        language, _original = _audio_language(fmt)
        groups[(language, _codec_label(fmt.get("acodec")))] = fmt

    languages = {lang for lang, _codec in groups}
    multilingual = len(languages) > 1

    choices: list[FormatChoice] = []
    for (language, codec), fmt in groups.items():
        _lang, original = _audio_language(fmt)
        lang_text = ""
        if multilingual:
            lang_text = f" — {language or 'langue inconnue'}{' (originale)' if original else ''}"
        lang_filter = f"[language={language}]" if language else ""
        is_opus = codec == "Opus"
        choices.append(FormatChoice(
            kind="audio",
            label=f"Original {codec}{lang_text}",
            acodec=codec,
            size=_size(fmt, duration),
            bitrate=fmt.get("abr") or fmt.get("tbr"),
            compat="Universelle" if codec == "AAC" else "Très bonne",
            format_spec=fmt["format_id"],
            fallback_spec=f"bestaudio{lang_filter}/bestaudio/best",
            container="opus" if is_opus else (fmt.get("ext") or "m4a"),
            # Opus : copie du flux dans un fichier .opus (aucune perte, pochette possible).
            audio_convert="opus" if is_opus else None,
            language=language,
            original=original,
            note="aucune perte, aucun réencodage",
        ))

    # Pistes originales d'abord, puis par langue, puis AAC avant Opus.
    choices.sort(key=lambda c: (not c.original, c.language, c.acodec != "AAC"))

    # --- Conversions à partir de la meilleure piste (originale de préférence) ------------
    originals = [f for f in audios if _audio_language(f)[1]]
    source = (originals or audios)[-1]
    for label, codec, quality, ext, kbps, compat in AUDIO_CONVERSIONS:
        choices.append(FormatChoice(
            kind="audio",
            label=label,
            acodec=label.split(" ")[0],
            size=(duration * kbps * 1000 / 8) if (duration and kbps) else None,
            bitrate=kbps,
            compat=compat,
            format_spec=source["format_id"],
            fallback_spec="bestaudio/best",
            container=ext,
            audio_convert=codec,
            audio_quality=quality,
            note="converti par ffmpeg",
        ))
    return choices
