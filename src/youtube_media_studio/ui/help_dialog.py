"""
help_dialog.py — Fenêtre « Guide » du menu Aide.

Trois onglets expliquent pas à pas :
    1. **Authentification** : quand et comment utiliser les cookies dans l'application ;
    2. **Fichier cookies.txt** : comment l'exporter proprement depuis un navigateur ;
    3. **Serveur PO Token** : à quoi il sert, comment l'installer, le démarrer et le vérifier.

Le contenu est écrit en HTML et affiché dans des ``QTextBrowser`` (les liens
s'ouvrent dans le navigateur par défaut). Pour ouvrir directement un onglet :
``HelpDialog(parent, tab=HelpDialog.TAB_COOKIES).exec()``.
"""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTabWidget, QTextBrowser, QVBoxLayout

from youtube_media_studio.core import maintenance

# Mise en forme commune des pages d'aide (feuille de style du QTextBrowser).
_CSS = """
h2 { color: #ff5a52; margin-bottom: 4px; }
h3 { color: #e6e6e6; margin-top: 16px; margin-bottom: 4px; }
p, li { line-height: 140%; }
code { background-color: #2a2c33; color: #f0c674; }
.warn { color: #ffb74d; }
.ok { color: #66bb6a; }
table { border-collapse: collapse; }
td, th { padding: 4px 8px; border: 1px solid #3c3f48; }
th { background-color: #2a2c33; }
a { color: #ff8a80; }
"""

# ---------------------------------------------------------------------------
#  Onglet 1 : l'authentification
# ---------------------------------------------------------------------------
_AUTH_HTML = """
<h2>Utiliser l'authentification (cookies)</h2>

<p>Par défaut, l'application télécharge <b>sans compte</b>, comme un visiteur anonyme.
C'est suffisant pour la grande majorité des vidéos publiques.</p>

<h3>Quand faut-il s'authentifier ?</h3>
<table>
<tr><th>Situation / message d'erreur</th><th>Authentification</th></tr>
<tr><td>Vidéo soumise à une limite d'âge (<code>Sign in to confirm your age</code>)</td>
    <td>Obligatoire (compte majeur)</td></tr>
<tr><td>Vidéo privée ou non répertoriée partagée avec votre compte</td>
    <td>Obligatoire (compte autorisé)</td></tr>
<tr><td>Vidéo réservée aux membres de la chaîne</td><td>Obligatoire (compte membre)</td></tr>
<tr><td><code>Sign in to confirm you're not a bot</code> qui persiste</td>
    <td>Recommandée, avec le serveur PO Token</td></tr>
<tr><td>Vidéo publique ordinaire</td><td>Inutile</td></tr>
</table>

<h3>Principe</h3>
<p>L'application ne vous demande jamais votre mot de passe. Elle réutilise les
<b>cookies de session</b> d'un navigateur dans lequel vous êtes déjà connecté à YouTube :
pour YouTube, les téléchargements semblent alors venir de ce navigateur.</p>

<h3>Réglage dans l'application</h3>
<ol>
<li>Ouvrez l'outil <b>Télécharger YouTube HD</b> ou <b>Télécharger l'audio YouTube</b>.</li>
<li>Dans le cadre <b>Protections YouTube</b>, liste <b>Authentification</b>, choisissez :
  <ul>
  <li><b>Fichier cookies.txt (recommandé)</b>, puis indiquez le fichier avec
      <b>Parcourir…</b> (ou glissez-le dans le champ). Voir l'onglet
      <i>Fichier cookies.txt</i> pour l'obtenir ;</li>
  <li>ou <b>Cookies de Firefox</b> : l'application lit directement les cookies du profil
      Firefox le plus récemment utilisé. Connectez-vous d'abord à youtube.com dans Firefox.</li>
  </ul></li>
<li>Lancez l'analyse comme d'habitude. Le réglage est mémorisé et partagé par les deux outils YouTube.</li>
</ol>

<h3>Chrome, Edge, Brave</h3>
<p class="warn">⚠ Sous Windows, ces navigateurs chiffrent désormais leurs cookies
(« App-Bound Encryption ») : yt-dlp n'arrive généralement plus à les lire, et l'erreur
« Impossible de lire les cookies du navigateur » apparaît. Si vous utilisez l'un d'eux,
<b>exportez plutôt un fichier cookies.txt</b>.</p>

<h3>Précautions importantes</h3>
<ul>
<li><b>Utilisez de préférence un compte YouTube secondaire</b> : YouTube peut suspendre,
    temporairement ou définitivement, un compte utilisé pour télécharger en masse.</li>
<li>Évitez d'enchaîner des centaines de téléchargements : espacez-les.</li>
<li><b>Les cookies donnent accès à votre compte</b> : ne partagez jamais votre fichier
    cookies.txt, ne l'envoyez pas par e-mail et ne le publiez pas (il est exclu de git
    par le fichier <code>.gitignore</code> du projet).</li>
<li>Les cookies expirent. Si les erreurs d'authentification reviennent après quelques
    semaines, exportez un nouveau fichier.</li>
<li>Repassez sur <b>Aucune</b> pour les vidéos publiques : moins votre compte est utilisé,
    moins il risque d'être signalé.</li>
</ul>
"""

# ---------------------------------------------------------------------------
#  Onglet 2 : récupérer le fichier cookies.txt
# ---------------------------------------------------------------------------
_COOKIES_HTML = """
<h2>Récupérer le fichier cookies.txt</h2>

<p>Le fichier <code>cookies.txt</code> est un simple fichier texte au <b>format Netscape</b>.
Sa première ligne est <code># Netscape HTTP Cookie File</code> (ou <code># HTTP Cookie File</code>).
On l'obtient avec une extension de navigateur.</p>

<h3>1. Installer une extension d'export (une seule fois)</h3>
<ul>
<li><b>Firefox</b> : <a href="https://addons.mozilla.org/fr/firefox/addon/cookies-txt/">cookies.txt</a></li>
<li><b>Chrome / Edge / Brave</b> :
    <a href="https://chromewebstore.google.com/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpdbgdldlbecc">Get cookies.txt LOCALLY</a></li>
</ul>
<p class="warn">⚠ N'installez pas l'ancienne extension « Get cookies.txt » (sans
« LOCALLY ») : elle a été retirée du Chrome Web Store après avoir été signalée comme
malveillante. Ce sont les deux extensions ci-dessus que
recommandent les auteurs de yt-dlp.</p>

<h3>2. Exporter les cookies YouTube (méthode recommandée par yt-dlp)</h3>
<p>YouTube renouvelle régulièrement les cookies des onglets ouverts : un fichier exporté
depuis votre navigation habituelle risque de ne plus être valable au bout de quelques
minutes. Pour obtenir des cookies durables :</p>
<ol>
<li>Ouvrez une <b>fenêtre de navigation privée</b> (Ctrl+Maj+P dans Firefox,
    Ctrl+Maj+N dans Chrome/Edge). Dans Firefox, autorisez l'extension en navigation
    privée (Gestionnaire des modules › l'extension › « Exécution dans les fenêtres
    privées : Autoriser »).</li>
<li>Connectez-vous à <b>youtube.com</b> avec le compte à utiliser (de préférence secondaire).</li>
<li>Dans <b>le même onglet</b>, allez à l'adresse
    <code>https://www.youtube.com/robots.txt</code>. Cette page n'exécute aucun script,
    elle ne déclenche donc pas de renouvellement des cookies.</li>
<li>Cliquez sur l'icône de l'extension et exportez les cookies du site actuel
    (bouton <i>Export</i> / <i>Current Site</i>). Enregistrez le fichier, par exemple sous
    <code>C:\\Projets\\YoutubeMediaStudio\\cookies.txt</code>.</li>
<li><b>Fermez immédiatement la fenêtre de navigation privée</b>, sans vous déconnecter.
    Cette session ne sera ainsi plus jamais utilisée par le navigateur, et ses cookies
    resteront valables pour l'application.</li>
</ol>

<h3>3. Utiliser le fichier dans l'application</h3>
<ol>
<li>Cadre <b>Protections YouTube</b> › <b>Authentification</b> : <b>Fichier cookies.txt</b>.</li>
<li><b>Fichier</b> : <b>Parcourir…</b> puis sélectionnez le fichier (ou glissez-le dans le champ).</li>
<li>Lancez l'analyse : si la vidéo s'affiche, l'authentification fonctionne.</li>
</ol>

<h3>Si ça ne marche pas</h3>
<ul>
<li><b>Erreur de lecture du fichier</b> : vérifiez qu'il commence bien par
    <code># Netscape HTTP Cookie File</code> et qu'il contient des lignes
    <code>.youtube.com</code>.</li>
<li><b>« Sign in to confirm your age » malgré les cookies</b> : le compte n'a pas
    confirmé son âge, ou les cookies ont expiré. Refaites l'export.</li>
<li><b>Les erreurs reviennent après quelques jours</b> : session expirée ou déconnectée
    (par exemple si vous vous êtes déconnecté de YouTube sur ce compte). Refaites l'export.</li>
</ul>

<p>Documentation officielle :
<a href="https://github.com/yt-dlp/yt-dlp/wiki/Extractors#exporting-youtube-cookies">yt-dlp — Exporting YouTube cookies</a>
et <a href="https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp">FAQ yt-dlp</a>.</p>
"""

# ---------------------------------------------------------------------------
#  Onglet 3 : le serveur PO Token
# ---------------------------------------------------------------------------
_POT_HTML = """
<h2>Utiliser le serveur PO Token</h2>

<h3>À quoi sert-il ?</h3>
<p>YouTube exige de plus en plus un <b>PO Token</b> (<i>Proof of Origin</i>) : un jeton
qui prouve que la requête vient d'un vrai navigateur. Sans ce jeton, certaines méthodes
d'accès renvoient des erreurs <code>HTTP Error 403</code> ou
<code>Sign in to confirm you're not a bot</code>.</p>
<p>L'application contient déjà le plugin <b>bgutil-ytdlp-pot-provider</b> (version
<b>{plugin}</b>). Ce plugin demande les jetons à un petit <b>serveur local</b>
(adresse <code>{url}</code>), qu'il faut installer une fois puis faire tourner.</p>
<p><b>Le serveur est facultatif</b> : sans lui, l'application fonctionne et passe
automatiquement aux méthodes qui n'exigent pas de jeton. Installez-le si les blocages
persistent.</p>

<h3>Option A — Installation native avec Node.js (recommandée)</h3>
<p>Prérequis : <b>git</b> (<code>winget install Git.Git</code>) et <b>Node.js 22 ou plus
récent</b> (<code>winget install OpenJS.NodeJS.LTS</code>).
Le menu <b>Protections › Diagnostic</b> indique s'ils sont présents.</p>
<ol>
<li>Menu <b>Protections › Installer le serveur PO Token (Node.js)…</b> puis <b>Oui</b>.</li>
<li>L'application télécharge le serveur depuis GitHub dans
    <code>{folder}</code> (dans la version qui correspond au plugin), puis le compile
    (<code>npm ci</code> + <code>npx tsc</code>). Comptez une à deux minutes.</li>
<li>À la fin, le serveur démarre automatiquement.</li>
</ol>
<p>Ensuite, rien d'autre à faire : avec l'option <b>Protections › Démarrer le serveur
PO Token au lancement</b> (cochée par défaut), il démarre avec l'application et s'arrête
à sa fermeture.</p>

<h3>Option B — Avec Docker</h3>
<ol>
<li>Installez puis <b>démarrez Docker Desktop</b>.</li>
<li>Menu <b>Protections › Démarrer le serveur PO Token</b> : si le serveur natif n'est
    pas installé, l'application crée le conteneur
    <code>bgutil-provider</code>, publié <b>uniquement</b> sur 127.0.0.1 (il n'est jamais
    accessible depuis le réseau).</li>
</ol>
<p>Commande manuelle équivalente :<br>
<code>docker run --name bgutil-provider -d --init -p 127.0.0.1:4416:4416 brainicism/bgutil-ytdlp-pot-provider</code></p>
<p>Le conteneur n'est pas démarré automatiquement avec l'application : relancez-le avec
le menu <b>Démarrer</b> après un redémarrage de l'ordinateur.</p>

<h3>Vérifier qu'il fonctionne</h3>
<ul>
<li>En bas à droite de la fenêtre : <span class="ok"><b>PO Token : actif</b></span>.</li>
<li>Dans le cadre <b>Protections YouTube</b> : « ✔ Serveur actif (version …) ».</li>
<li>Menu <b>Protections › Diagnostic</b> : ligne « Serveur PO Token » cochée.</li>
</ul>
<p>Une fois le serveur actif, il n'y a rien à régler : les jetons sont demandés
automatiquement pendant l'analyse et le téléchargement.</p>

<h3>Arrêter / mettre à jour</h3>
<ul>
<li><b>Protections › Arrêter le serveur PO Token</b> arrête le serveur natif et le conteneur Docker.</li>
<li>La version du serveur doit correspondre à celle du plugin. Si le plugin est mis à
    jour un jour (commande <code>uv lock --upgrade</code>), relancez
    <b>Installer le serveur PO Token</b> : l'ancienne version est remplacée.
    <code>lancer.bat</code> ne met à jour que yt-dlp, ce qui conserve la concordance.</li>
</ul>

<h3>Dépannage</h3>
<ul>
<li><b>L'installation échoue</b> : consultez le journal de la fenêtre d'installation ;
    vérifiez git, Node.js 22+ et la connexion internet, puis relancez l'installation.</li>
<li><b>« PO Token : inactif » malgré le démarrage</b> : consultez le fichier
    <code>{folder}\\server.log</code>. Un autre programme utilise peut-être déjà le port 4416
    (par exemple un conteneur Docker resté actif : arrêtez-le depuis Docker Desktop).</li>
<li><b>Toujours bloqué avec le serveur actif</b> : un PO Token ne garantit pas de passer
    tous les blocages. Combinez-le avec un fichier <b>cookies.txt</b>, mettez à jour yt-dlp
    (<b>Protections › Mettre à jour</b>, voire <b>nightly</b>), ou changez de réseau.</li>
</ul>

<p>Documentation :
<a href="https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide">PO Token Guide (yt-dlp)</a> —
<a href="https://github.com/Brainicism/bgutil-ytdlp-pot-provider">bgutil-ytdlp-pot-provider</a>.</p>
"""


class HelpDialog(QDialog):
    """Fenêtre d'aide à onglets."""

    TAB_AUTH = 0
    TAB_COOKIES = 1
    TAB_POT = 2

    def __init__(self, parent=None, tab: int = TAB_AUTH) -> None:
        super().__init__(parent)
        self.setWindowTitle("Guide — authentification, cookies et PO Token")
        self.resize(860, 680)

        # Valeurs réelles insérées dans l'aide du serveur PO Token.
        pot_html = _POT_HTML.format(
            plugin=maintenance.package_version("bgutil-ytdlp-pot-provider") or "non installé",
            url=maintenance.POT_URL,
            folder=maintenance.pot_install_dir(),
        )

        self.tabs = QTabWidget()
        for title, html in (
            ("Authentification", _AUTH_HTML),
            ("Fichier cookies.txt", _COOKIES_HTML),
            ("Serveur PO Token", pot_html),
        ):
            self.tabs.addTab(self._make_page(html), title)
        self.tabs.setCurrentIndex(tab)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Fermer")
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(buttons)

    @staticmethod
    def _make_page(html: str) -> QTextBrowser:
        """Crée une page HTML en lecture seule ; les liens s'ouvrent dans le navigateur."""
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.document().setDefaultStyleSheet(_CSS)
        browser.setHtml(html)
        return browser
