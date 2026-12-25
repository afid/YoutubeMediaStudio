# YouTube Media Studio

Application de bureau Windows (Python + **Qt for Python / PySide6**, gérée avec **UV**) qui regroupe quatre outils :

| Menu **Outils** | Raccourci | Rôle |
|---|---|---|
| **Télécharger YouTube HD** | `Ctrl+1` | Analyse une vidéo YouTube, **affiche toutes les qualités disponibles** (jusqu'à 4K / HDR / 60 i/s) et **vous demande laquelle télécharger**. |
| **Télécharger l'audio YouTube** | `Ctrl+2` | Même principe, mais **uniquement l'audio** : piste d'origine (sans perte) ou conversion MP3 / AAC / FLAC / WAV, avec pochette et métadonnées. |
| **Extraire l'audio d'un fichier** | `Ctrl+3` | Décompose une vidéo de votre poste : extrait la piste audio et, en option, la vidéo sans le son. |
| **Assembler vidéo + audio** | `Ctrl+4` | Fusionne une vidéo et une piste audio en un seul fichier MP4 ou MKV. |

Chaque outil dispose :

- d'une **barre de progression** en temps réel (en pourcentage, avec un mode « animation » quand l'avancement ne peut pas être mesuré, par exemple pendant une analyse ou une fusion) ;
- d'un **message d'état** (vitesse, taille, temps restant…) et d'un **journal détaillé** ;
- d'un bouton **Annuler** (les fichiers incomplets sont supprimés) et d'un bouton **Ouvrir le dossier**.

La **barre latérale** se replie (icônes seules) ou se déplie (icônes et texte) avec le bouton **☰** ou `Ctrl+B` ; ce choix est conservé au prochain lancement.

Le menu **Protections** rassemble tout ce qui permet de **continuer à télécharger malgré les protections de YouTube** (voir la section 4).

---

## 1. Prérequis

| Outil | Obligatoire | Installation |
|---|---|---|
| **UV** | Oui | `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 \| iex"` |
| **ffmpeg** (avec ffprobe) | Oui | `winget install Gyan.FFmpeg` |
| **Moteur JavaScript** : Deno (recommandé), Node.js ou Bun | Fortement recommandé | `winget install DenoLand.Deno` |
| **git** et **Node.js 22+** | Pour le serveur PO Token (facultatif) | `winget install Git.Git` / `winget install OpenJS.NodeJS.LTS` |
| **Docker Desktop** | Alternative pour le serveur PO Token (facultatif) | <https://www.docker.com/> |

> **Python n'a pas besoin d'être installé** : UV télécharge lui-même Python 3.12 (la version fixée dans `.python-version`).
> PySide6 ne prend pas encore en charge les toutes dernières versions de Python, d'où ce choix.

---

## 2. Lancement

### Méthode simple

Double-cliquez sur **`install_and_run.bat`**. À chaque lancement, le script :

1. vérifie la présence de UV (et affiche un avertissement si ffmpeg manque) ;
2. exécute `uv sync --upgrade-package yt-dlp --upgrade-package yt-dlp-ejs`. Cette commande installe Python et les dépendances si nécessaire, et **met à jour yt-dlp automatiquement**. Sans connexion internet, ce sont les versions déjà installées qui sont utilisées ;
3. réinstalle la version **nightly** de yt-dlp si vous l'avez choisie dans le menu Protections ;
4. démarre l'application avec `uv run --no-sync youtube-media-studio`.

### En ligne de commande

```powershell
cd C:\Projets\YoutubeMediaStudio
uv sync                                   # installe / met à jour les dépendances
uv run youtube-media-studio               # lance l'application
# ou : uv run python -m youtube_media_studio
```

---

## 3. Utilisation

### 3.1 Télécharger une vidéo YouTube en HD

1. Collez l'URL (bouton **Coller**), puis appuyez sur `Entrée` ou cliquez sur **Analyser les qualités**.
2. L'application interroge YouTube **sans rien télécharger**. Si YouTube bloque ou limite la qualité, elle essaie automatiquement d'autres méthodes d'accès.
3. Une fenêtre affiche la **miniature**, le **titre**, la **chaîne**, la **durée** et un **tableau des versions** :

   | Colonne | Signification |
   |---|---|
   | Qualité | Résolution, images/s (`1080p60`) et `HDR` le cas échéant |
   | Vidéo / Audio | Codecs : H.264, VP9, AV1 / AAC, Opus |
   | Débit, Taille estimée | Pour anticiper l'espace disque nécessaire |
   | Compatibilité | **H.264 = universelle** (TV, téléphones, montage) ; AV1 = appareils récents |

4. Choisissez une ligne (un double-clic suffit), puis le **format du fichier** :
   - **Automatique** (conseillé) : MP4 quand les codecs le permettent (H.264 + AAC), sinon MKV ;
   - **MP4** ou **MKV** forcé.
5. Cliquez sur **Télécharger**. La barre progresse de 0 à 95 % pendant le téléchargement des flux vidéo puis audio, puis s'anime pendant la fusion par ffmpeg.

La dernière version choisie est présélectionnée la fois suivante.

### 3.2 Télécharger uniquement l'audio d'une vidéo YouTube

Le fonctionnement est identique, mais la fenêtre propose les versions audio :

| Version | Détail |
|---|---|
| **Original AAC** (.m4a) | Piste d'origine, aucune perte, lisible partout |
| **Original Opus** (.opus) | Piste d'origine de meilleure qualité, aucune perte (copiée sans réencodage) |
| **MP3 320 / 192 kb/s** | Conversion, compatibilité maximale |
| **AAC / M4A 256 kb/s** | Conversion, très bon rapport qualité/taille |
| **FLAC** | Conversion sans perte supplémentaire (fichier plus volumineux) |
| **WAV** | Non compressé, pour le montage audio |

- Si la vidéo propose **plusieurs langues audio** (doublages), chaque langue apparaît séparément et la piste **originale** est signalée.
- L'option **« Ajouter titre, artiste et pochette »** écrit les métadonnées dans le fichier et utilise la miniature YouTube comme pochette (sauf pour le WAV, qui ne le permet pas).

### 3.3 Extraire l'audio d'un fichier local

1. Choisissez un fichier vidéo, ou **glissez-le** depuis l'Explorateur dans le champ.
2. Choisissez le format : MP3 192 ou 320 kb/s, AAC 256 kb/s, FLAC, WAV, ou **copie du flux d'origine** (instantanée et sans perte).
3. Cochez, si besoin, **Exporter aussi la vidéo sans le son**.

### 3.4 Assembler une vidéo et un audio

1. Choisissez la vidéo et l'audio (glisser-déposer accepté). L'audio peut aussi provenir d'une autre vidéo.
2. Choisissez le format (MP4 ou MKV), indiquez si l'audio doit être réencodé en AAC (recommandé pour le MP4) et si le résultat doit être coupé à la durée du flux le plus court.
3. La vidéo est **copiée sans réencodage**, donc sans perte. Si elle contenait déjà un son, il est remplacé par le nouvel audio.

> Aucun fichier existant n'est jamais écrasé : un suffixe ` (1)`, ` (2)`… est ajouté si nécessaire.

---

## 4. Contourner les protections de YouTube

YouTube durcit régulièrement ses protections. L'application combine plusieurs parades :

| Protection YouTube | Symptôme | Parade intégrée |
|---|---|---|
| Changements fréquents du site | Erreurs soudaines après une mise à jour de YouTube | **yt-dlp est mis à jour à chaque lancement** ; menu *Protections* : mise à jour **stable** ou **nightly** |
| Défis JavaScript (signatures chiffrées) | Qualité limitée à 360p, `n challenge`, `signature` | Paquet **yt-dlp-ejs** + moteur JS détecté automatiquement (Deno, Node, Bun, QuickJS). Si les scripts locaux sont trop anciens, la version officielle est récupérée sur GitHub |
| Client bloqué / PO Token exigé | `HTTP Error 403`, `Sign in to confirm you're not a bot` | **Repli automatique** sur 5 méthodes d'accès (auto → TV → visionOS/iOS → Web/Safari → Web mobile). Plusieurs n'exigent pas de PO Token |
| PO Token (preuve « vrai navigateur ») | 403 persistants, « not a bot » | Plugin **bgutil-ytdlp-pot-provider** inclus + **serveur PO Token** installable et démarrable depuis le menu |
| Limite d'âge, vidéo privée ou réservée aux membres | `Sign in to confirm your age`, `Private video` | **Cookies** : fichier `cookies.txt` (recommandé) ou Firefox |
| Blocage géographique | `not available in your country` | Champ **Proxy** |
| Limitation de débit par IP | `HTTP Error 429` | Patienter, cookies ou proxy ; 10 nouvelles tentatives réseau automatiques |
| Détection « robot » côté réseau | Blocages aléatoires | **curl-cffi** permet à yt-dlp d'imiter un vrai navigateur |

> 📖 **Guides intégrés** : le menu **Aide** (touche `F1`) ouvre une fenêtre à trois onglets qui expliquent pas à pas :
> - **comment utiliser l'authentification** (quand elle est nécessaire, réglages, précautions) ;
> - **comment récupérer le fichier `cookies.txt`** (extensions conseillées, export depuis une fenêtre de navigation privée pour obtenir des cookies durables, vérifications) ;
> - **comment utiliser le serveur PO Token** (installation Node.js ou Docker, démarrage, vérification, dépannage).
>
> Les liens en bas du cadre « Protections YouTube » ouvrent directement le bon onglet.

### 4.1 Cadre « Protections YouTube » (outils 1 et 2)

- **Authentification** : aucune, fichier `cookies.txt`, ou cookies de Firefox, Chrome, Edge ou Brave.
  ⚠ Chrome, Edge et Brave chiffrent désormais leurs cookies (*App-Bound Encryption*), et yt-dlp ne parvient souvent plus à les lire sous Windows. Préférez **Firefox** ou un fichier **cookies.txt** exporté avec une extension de navigateur. Utilisez de préférence un **compte secondaire**, car YouTube peut sanctionner les comptes utilisés pour télécharger massivement.
- **Proxy** : `http://hote:port` ou `socks5://hote:port`.
- **Repli automatique** (coché par défaut) : en cas d'erreur « réessayable » (403, robot, format indisponible…), l'application essaie la méthode suivante. Les erreurs définitives (vidéo privée, supprimée, limite d'âge sans cookies) arrêtent tout de suite les essais, avec un conseil adapté.
- **PO Token** : indique si le serveur répond.

Ces réglages sont **communs** aux deux outils YouTube et mémorisés.

### 4.2 Menu « Protections »

| Entrée | Rôle |
|---|---|
| **Diagnostic…** | Tableau de l'état de chaque composant : version et âge de yt-dlp, yt-dlp-ejs, moteurs JS, ffmpeg, curl-cffi, plugin et serveur PO Token, git, Node.js, Docker |
| **Que faire si YouTube bloque ?** | Marche à suivre pas à pas |
| **Mettre à jour yt-dlp (stable)** | `uv lock --upgrade-package yt-dlp …` puis `uv sync`. Redémarrez ensuite l'application |
| **Installer yt-dlp nightly** | Version de développement, publiée chaque nuit, qui corrige les blocages plus vite. Elle est conservée aux lancements suivants (fichier témoin `.ytdlp-nightly`). Pour revenir à la version stable, utilisez l'entrée précédente |
| **Installer le serveur PO Token (Node.js)…** | Télécharge (git) et compile (npm + tsc) le serveur `bgutil-ytdlp-pot-provider` dans `tools\bgutil-pot`, dans la version qui correspond au plugin |
| **Démarrer / Arrêter le serveur PO Token** | Serveur natif Node.js, ou à défaut conteneur Docker publié **uniquement sur 127.0.0.1:4416** |
| **Démarrer le serveur PO Token au lancement** | Coché par défaut : le serveur natif installé démarre avec l'application et s'arrête à sa fermeture |

Installation manuelle du serveur avec Docker (équivalent) :

```powershell
docker run --name bgutil-provider -d --init -p 127.0.0.1:4416:4416 brainicism/bgutil-ytdlp-pot-provider
```

> Un PO Token ne garantit pas de passer tous les blocages, mais il rend les requêtes nettement plus « légitimes » aux yeux de YouTube.

---

## 5. Structure du projet

```
YoutubeMediaStudio/
├── install_and_run.bat                      # Lanceur Windows (double-clic), met à jour yt-dlp
├── pyproject.toml                  # Configuration UV : dépendances, commande de lancement
├── .python-version                 # Version de Python utilisée par UV (3.12)
├── .gitignore
├── README.md
├── tools/                          # (créé à la demande) serveur PO Token
└── src/youtube_media_studio/
    ├── __init__.py                 # Nom et version de l'application
    ├── __main__.py                 # Permet « python -m youtube_media_studio »
    ├── main.py                     # Création de QApplication et de la fenêtre
    ├── core/                       # Logique métier (sans interface)
    │   ├── ffmpeg_utils.py         # Détection, analyse (ffprobe), exécution avec progression
    │   ├── youtube.py              # Méthodes d'accès, diagnostic des erreurs, analyse des qualités
    │   ├── maintenance.py          # Diagnostic, mises à jour yt-dlp, serveur PO Token
    │   └── workers.py              # Tâches en arrière-plan (QThread) : Analyze / Download / Extract / Merge
    └── ui/                         # Interface graphique Qt
        ├── style.py                # Thème sombre (palette + feuille de style QSS)
        ├── widgets.py              # Sélecteur de chemin, panneau de progression, page de base
        ├── protections.py          # Cadre « Protections YouTube » (cookies, proxy, repli…)
        ├── quality_dialog.py       # Fenêtre « Quelle version voulez-vous télécharger ? »
        ├── task_dialogs.py         # Fenêtres de mise à jour / installation / diagnostic
        ├── help_dialog.py          # Guides du menu Aide (authentification, cookies.txt, PO Token)
        ├── main_window.py          # Fenêtre principale : menus, barre latérale, pages
        └── pages/
            ├── download_page.py    # Outils 1 et 2 : vidéo HD et audio YouTube
            ├── extract_page.py     # Outil 3 : extraction de l'audio d'un fichier
            └── merge_page.py       # Outil 4 : assemblage vidéo + audio
```

### Principes techniques

- **Interface toujours réactive** : chaque opération tourne dans un `QThread` (classe `BaseWorker`). Le worker communique avec l'interface uniquement par des **signaux Qt** (`progress`, `status`, `log`, `succeeded`, `failed`, `cancelled`), ce qui est sûr entre threads.
- **Analyse en deux temps** : `AnalyzeWorker` appelle `extract_info(download=False)`, puis `build_video_choices` / `build_audio_choices` regroupent la trentaine de formats YouTube en versions lisibles. Chaque version porte un **sélecteur exact** (`137+140`) et un **sélecteur de repli** (`bestvideo[height<=1080]+bestaudio/…`), utilisé si une autre méthode d'accès devient nécessaire au moment du téléchargement.
- **Progression YouTube** : les *hooks* de yt-dlp fournissent les octets téléchargés de chaque flux. La progression globale vaut `(flux terminés + fraction du flux en cours) / nombre de flux`.
- **Progression ffmpeg** : `-progress pipe:1` fournit `out_time_us`, que l'on divise par la durée obtenue avec `ffprobe`.
- **Annulation** : pour yt-dlp, une exception est levée depuis le hook de progression et les fichiers `.part` sont supprimés ; pour ffmpeg, le processus est arrêté et le fichier partiel supprimé.
- **Préférences** : `QSettings` (registre Windows, clé `HKCU\Software\YoutubeMediaStudio`).

---

## 6. Dépannage

| Problème | Solution |
|---|---|
| « UV est introuvable » | Installez UV (voir les prérequis), puis rouvrez l'Explorateur ou le terminal. |
| « ffmpeg introuvable » (barre d'état) | `winget install Gyan.FFmpeg`, puis relancez. |
| `Sign in to confirm you're not a bot` | 1) Mettez à jour yt-dlp, 2) installez et démarrez le serveur PO Token, 3) utilisez un fichier cookies.txt, 4) changez de réseau ou utilisez un proxy. |
| `HTTP Error 403` | Mettez à jour yt-dlp (stable, puis nightly si besoin) et démarrez le serveur PO Token. |
| Qualité maximale anormalement basse (360p) | Installez Deno (`winget install DenoLand.Deno`) et mettez à jour yt-dlp. |
| « Impossible de lire les cookies du navigateur » | Chrome/Edge chiffrent leurs cookies : utilisez Firefox ou un fichier cookies.txt. |
| Le MP4 ne se lit pas sur la TV | Choisissez une version **H.264** dans le tableau des qualités. |
| `install_and_run.bat` signale « Accès refusé » | L'application est déjà ouverte : fermez-la avant de relancer le script. |

Le menu **Protections › Diagnostic** indique ce qui manque.

---

## 7. Différences avec l'ancien projet `YoutubeVideoDownloaderHD`

| Ancien (`Extractor.py`) | Nouveau (`YoutubeMediaStudio`) |
|---|---|
| CustomTkinter, un seul fichier | Qt for Python (PySide6), code découpé en modules |
| `pip` + `requirements.txt` | UV + `pyproject.toml`, Python installé automatiquement |
| Qualité choisie automatiquement | Analyse puis **choix de la version** dans un tableau |
| — | Outil dédié **audio YouTube** (pistes d'origine, conversions, pochette) |
| Une seule méthode d'accès | **5 méthodes**, repli automatique, diagnostic des erreurs |
| OAuth (retiré de yt-dlp) | Cookies (fichier ou Firefox), proxy, **PO Token** |
| Pas de mise à jour | yt-dlp mis à jour à chaque lancement, canal nightly possible |
| Extraction MP3 uniquement | MP3, AAC, FLAC, WAV, copie brute, plus la vidéo sans le son |
| — | Outil d'assemblage vidéo + audio |
| Pas d'annulation | Bouton Annuler sur chaque outil |

---

## Avertissement

Ne téléchargez que des contenus dont vous détenez les droits ou dont la copie est autorisée. Respectez les conditions d'utilisation de YouTube et le droit d'auteur.
