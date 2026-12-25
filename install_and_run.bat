@echo off
REM ============================================================================
REM  lancer.bat - Lance "YouTube Media Studio" via UV
REM ----------------------------------------------------------------------------
REM  Double-cliquez sur ce fichier pour demarrer l'application.
REM
REM  IMPORTANT : ce fichier est volontairement ecrit SANS ACCENTS (ASCII pur).
REM  cmd.exe lit mal les fichiers .bat en UTF-8 : les caracteres accentues
REM  decalent sa lecture et coupent des lignes au milieu des mots
REM  (erreurs du type "'rifier' n'est pas reconnu en tant que commande").
REM  Pour la meme raison, les parentheses dans les "echo" situes a l'interieur
REM  d'un bloc if ( ... ) sont echappees avec ^( et ^).
REM
REM  A chaque lancement, UV :
REM    1. telecharge Python 3.12 si necessaire (indique dans .python-version) ;
REM    2. cree / met a jour l'environnement virtuel .venv de ce dossier ;
REM    3. MET A JOUR yt-dlp et yt-dlp-ejs : YouTube change souvent ses
REM       protections, une version recente de yt-dlp est indispensable ;
REM    4. reinstalle la version "nightly" de yt-dlp si vous l'avez choisie
REM       (menu Protections de l'application, fichier temoin .ytdlp-nightly).
REM  Sans connexion internet, l'application demarre avec les versions deja installees.
REM ============================================================================

REM Se placer dans le dossier de ce script, quel que soit l'endroit d'ou il est lance.
cd /d "%~dp0"

REM Ignorer un environnement virtuel deja actif dans ce terminal (ex. un autre projet) :
REM UV doit utiliser le .venv de CE dossier.
set "VIRTUAL_ENV="

title YouTube Media Studio

REM --- 1. Verifier que UV est installe -----------------------------------------
where uv >nul 2>nul
if errorlevel 1 (
    echo [ERREUR] UV est introuvable.
    echo.
    echo Installez-le avec la commande PowerShell suivante, puis relancez ce fichier :
    echo   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    echo.
    pause
    exit /b 1
)

REM --- 2. Avertir si ffmpeg est absent (non bloquant) --------------------------
where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo [ATTENTION] ffmpeg est introuvable dans le PATH.
    echo             La fusion HD, les conversions audio, l'extraction et l'assemblage
    echo             ne fonctionneront pas. Installation conseillee : winget install Gyan.FFmpeg
    echo.
)

REM --- 3. Installer les dependances et mettre a jour yt-dlp --------------------
echo Preparation de l'environnement et mise a jour de yt-dlp...
uv sync --upgrade-package yt-dlp --upgrade-package yt-dlp-ejs
if errorlevel 1 (
    echo.
    echo [ATTENTION] Mise a jour impossible ^(pas de connexion, ou application deja ouverte ?^).
    echo             Utilisation des versions deja installees.
    uv sync --offline
)

REM --- 4. Version nightly de yt-dlp, si elle a ete choisie dans l'application ---
if exist ".ytdlp-nightly" (
    echo Installation de la version nightly de yt-dlp...
    uv pip install --python ".venv\Scripts\python.exe" --upgrade --pre "yt-dlp[default,curl-cffi]"
)

REM --- 5. Lancer l'application ------------------------------------------------
REM --no-sync : ne pas re-synchroniser (sinon la version nightly serait remplacee).
echo Lancement de YouTube Media Studio...
uv run --no-sync youtube-media-studio

REM En cas d'erreur, la fenetre reste ouverte pour pouvoir lire le message.
if errorlevel 1 (
    echo.
    echo [ERREUR] L'application s'est arretee avec une erreur ^(code %errorlevel%^).
    pause
)
