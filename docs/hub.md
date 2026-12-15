# DevMenu Hub — portail local WSL/Linux

P0.2 ajoute le [manifeste portable, l'enregistrement et la recherche du catalogue](hub-p02.md).
Les intégrations et protections P0.1 décrites ci-dessous restent applicables.

Le Hub est un nouveau point d'entrée ; `devmenu` et `devmenu-wizard` conservent
leurs contrats. Python 3.11+, aucune nouvelle dépendance runtime ou modification
du lockfile. Serveur au premier plan sur **http://127.0.0.1:8790** uniquement.
Les services web disposent de leur propre gestionnaire. Le lancement au premier
plan reste le mode par défaut. P0.5 ajoute un mode systemd utilisateur explicite.
Le suivi natif Windows est limité à la session courante.

## Installation locale explicite

Depuis le checkout de revue `~/dev/devmenu` :

```bash
cd "$HOME/dev/devmenu"
uv sync --locked --extra dev --extra all
uv run --locked devmenu-hub init
uv run --locked devmenu-hub install-vid2txt-unit
systemctl --user daemon-reload
uv run --locked devmenu-hub
```

La dernière ligne est la **commande unique de lancement** après configuration.
Ouvrir http://127.0.0.1:8790 dans le navigateur Windows. Garder un seul terminal
pour le Hub ; aucun terminal dédié par application. Ctrl+C quitte le Hub.
Pour ce mode au premier plan, aucun `sudo`, `enable`, linger ou démarrage
Windows n'est nécessaire ou ajouté. Le mode systemd est décrit plus bas.

`init` inscrit les deux applications, résout `$HOME` et `uv`, utilise
`$XDG_DATA_HOME/yt-transcript` ou `~/.local/share/yt-transcript` pour les données
YT. **Avant `init`, vérifier le dossier de données de l'instance existante** :

```bash
uv run --offline --no-sync --project "$HOME/dev/yt_transcript" yt-transcript info
```

Si cette instance utilisait `YT_TRANSCRIPT_DATA_DIR`, `--data-dir .`, ou un autre
dossier, conserver exactement ce dossier (chemin absolu) :

```bash
uv run --locked devmenu-hub init --yt-data-dir /chemin/absolu/des/donnees
```

Le Hub n'hérite pas des overrides YT du terminal. Il passe `--data-dir`, `--host`
et `--port` explicitement. Les personnalisations `SECRET_KEY`/`DATABASE_URL`
externes ne sont pas importées ; une instance qui en dépend doit être examinée
avant de la gérer ici. Aucune migration de données n'est effectuée.

Les installateurs sont idempotents : un fichier identique est conservé ; un
registre ou une unité déjà présents et différents sont refusés avec une erreur.
Les cartes personnalisées valides sont conservées lors d'un nouvel `init`.
Il n'existe aucune option d'écrasement silencieux. Éditer ou sauvegarder les
fichiers localement pour modifier volontairement une installation existante.
L'installateur d'unité écrit uniquement le fichier ; le `daemon-reload` ci-dessus
reste une action explicite. Aucun service n'est démarré par l'installation.

Pour un wheel déjà construit, sans modifier ce checkout :

```bash
uv tool install --force ./dist/devmenu-1.0.0-py3-none-any.whl
devmenu-hub init
devmenu-hub install-vid2txt-unit
systemctl --user daemon-reload
devmenu-hub
```

`--force` remplace l'installation **de l'outil DevMenu** : l'utiliser seulement
si ce remplacement est voulu. Les fichiers de configuration restent séparés.

## P0.5 : Hub persistant sous systemd utilisateur (optionnel)

Le lancement au premier plan reste inchangé. Pour superviser le Hub lui-même
avec systemd, utiliser `devmenu-hub serve --systemd-managed`. Ce mode refuse
le backend historique `yt-transcript` avant l'ouverture du port. Si le catalogue
contient des applications natives Windows, `/usr/bin/systemd-run` doit être
exécutable. Un gestionnaire systemd utilisateur opérationnel est nécessaire.

### Préparer les applications web

Chaque application web doit avoir son propre gestionnaire indépendant. Ne pas
lier son cycle de vie à celui du Hub (`PartOf=`, `BindsTo=` ou équivalent).
Les unités existantes de Vid2Txt, PotoPlanner et FGH Monitor n'ont pas besoin
d'être modifiées pour ce principe.

Pour YT Transcript, conserver le backend historique en mode premier plan ou
migrer explicitement vers une unité dédiée. Exemple de commande foreground
pour un checkout dont l'environnement virtuel est déjà installé :

```text
%h/dev/yt_transcript/.venv/bin/python -m yt_transcript --data-dir %h/.local/share/yt-transcript serve --host 127.0.0.1 --port 5001
```

Cette commande est à adapter aux chemins réels et à placer dans `ExecStart`
d'une unité utilisateur indépendante (`Type=exec`, `KillMode=control-group`,
`WorkingDirectory` correspondant au dépôt, journal et arrêt borné). Avant
migration : terminer les tâches en cours, fermer le Hub, relever le gestionnaire
et le répertoire de données, sauvegarder le registre et les cartes. Arrêter
l'instance historique avec sa propre CLI, vérifier que le port est libre, puis
sauvegarder les données à l'arrêt et vérifier la base SQLite. Ne jamais lancer
les deux gestionnaires sur les mêmes données. Vérifier la disponibilité HTTP,
l'identité de la nouvelle instance et la conservation de l'historique avant de
valider la bascule.

Dans le registre local de confiance, conserver `id`, URL et présentation de la
carte YT ; remplacer son backend par `systemd`, ajouter `unit` (par exemple
`devmenu-yt-transcript.service`) et retirer `cwd`, `uv`, `data_dir` de cette
entrée. Valider le registre et le remplacer atomiquement, en conservant une
sauvegarde. Ne plus utiliser `start`, `stop`, `restart` de l'ancienne CLI sur
ces données. En cas d'échec, arrêter l'unité candidate, vérifier l'absence de
listener, restaurer le registre sauvegardé et reprendre l'ancien gestionnaire.
Ne pas restaurer une base de données par-dessus un serveur actif. Le retour
arrière doit être vérifié avant de le considérer comme acquis.

### Installer et utiliser le Hub

Le modèle [`examples/hub/devmenu-hub.service`](../examples/hub/devmenu-hub.service)
suppose un checkout stable dans `~/dev/devmenu` et son `.venv` synchronisé.
Adapter les chemins avant installation si nécessaire. Le modèle utilise le
répertoire de configuration par défaut de l'environnement du gestionnaire
systemd utilisateur ; en cas de configuration XDG personnalisée, vérifier le
chemin effectivement chargé ou préciser `--config-dir` avant `serve`.
Aucun installateur automatique ni changement de linger n'est effectué.

Fermer tout Hub foreground et vérifier que le port 8790 est libre. Ne pas
écraser une unité locale existante. Depuis le checkout stable :

```bash
(
set -euo pipefail
cd "$HOME/dev/devmenu"
uv sync --locked
unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$unit_dir"
if test -e "$unit_dir/devmenu-hub.service" || test -L "$unit_dir/devmenu-hub.service"; then
    echo "Unité existante : vérifier son contenu avant toute modification."
    exit 1
fi
install -m 0600 examples/hub/devmenu-hub.service "$unit_dir/devmenu-hub.service"
systemd-analyze --user verify "$unit_dir/devmenu-hub.service"
systemctl --user daemon-reload
systemctl --user start devmenu-hub.service
)
```

L'accès reste strictement local sur `http://127.0.0.1:8790/`. Commandes de
cycle de vie :

```bash
systemctl --user status devmenu-hub.service
systemctl --user restart devmenu-hub.service
journalctl --user -u devmenu-hub.service -n 100 --no-pager
systemctl --user stop devmenu-hub.service
```

Après recette, l'opérateur peut activer explicitement l'unité avec
`systemctl --user enable devmenu-hub.service` et la désactiver avec `disable`.
Cela concerne le démarrage du gestionnaire utilisateur, pas le lancement de
WSL par Windows. Linger éventuel et durée de vie de la distribution WSL restent
à vérifier ; aucune garantie de survie à `wsl --shutdown`, à la fermeture de
session Windows ou à un arrêt de la machine.

### Cycle de vie des applications natives et limites

En mode systemd, chaque lancement natif passe par `systemd-run --user --scope`
avec un nom unique `devmenu-native-<uuid>.scope`, un argv fixe sans shell et
l'environnement filtré déjà utilisé par le Hub. Les applications lancées dans
un scope établi sont indépendantes du cgroup du Hub. `Popen.poll()` suit le
lanceur synchrone et son code de sortie. Une erreur de création du scope ne
provoque aucun fallback vers un lancement direct. L'état actif initial peut
précéder la création effective du scope ; la survie pendant cette fenêtre de
lancement n'est pas garantie. Les codes non nuls peuvent aussi correspondre
à un échec du lanceur, et pas uniquement à un échec de l'application.

La prévention des doubles lancements et les codes de sortie restent limités
à la session courante du Hub. Après son redémarrage, une application native
encore ouverte peut apparaître « Non observé » ; ne pas la relancer. Fermer
les applications Windows normalement. Pas de découverte externe, de reprise
des handles, d'arrêt forcé ou de persistance du suivi dans P0.5.

Le Hub conserve `KillMode=control-group`, `KillSignal=SIGINT` et un arrêt borné.
Les clients temporaires ne doivent pas être rendus persistants pour contourner
le nettoyage. En cas de redémarrage pendant une mutation, contrôler l'état
réel de l'unité concernée ; l'achèvement de la mutation n'est pas garanti.

### Qualification et recette

Vérifier sur WSL réel : six cartes, quatre services web, historique et journaux
YT, lancement et fermeture normale des deux applications Windows, puis
redémarrage du Hub avec les deux jeux ouverts et contrôle de leur survie. Après
fermeture normale, vérifier que les scopes expérimentaux ne sont plus actifs.
Les tests unitaires avec mocks ne remplacent pas cette recette systemd/Interop.
Les tests pidfd de régression doivent également être exécutés sur un Python
compatible (les skips liés à l'interpréteur local ne sont pas des PASS).

## Les deux intégrations historiques

**Vid2Txt** : `devmenu-vid2txt.service`, unité systemd utilisateur dédiée, serveur
au premier plan, répertoire `~/dev/gotoo_vid2txt`, chemins absolus vérifiés pour
les deux binaires release, yt-dlp, whisper-cli et ggml-small.bin. Les arguments
correspondent à la commande observée fonctionnelle. Le serveur lui-même impose
127.0.0.1:8780. Le modèle générique se trouve dans
[`examples/hub/devmenu-vid2txt.service`](../examples/hub/devmenu-vid2txt.service).
Le générateur CLI résout les chemins et leur échappement systemd.

```bash
systemctl --user show devmenu-vid2txt.service -p LoadState -p ActiveState -p SubState
journalctl --user -u devmenu-vid2txt.service -n 100 --no-pager
```

Un ancien Vid2Txt lancé à la main ne sera jamais arrêté par le Hub. Si le port
8780 est occupé hors unité, arrêter volontairement cette instance avec son mode
de lancement d'origine avant de démarrer l'unité. Le Hub ne tue rien par port
ni par nom. Arrêter l'unité arrête son cgroup et ses descendants.

**YT Transcript (mode historique au premier plan)** : réutilisation de la CLI
appelée par `launch.sh`, sans unité
systemd supplémentaire. Le Hub appelle argv, sans shell :

```text
/chemin/uv run --offline --no-sync --project /chemin/yt_transcript \
  yt-transcript --data-dir /chemin/donnees status
```

Les autres actions sont `start --host 127.0.0.1 --port 5001`, `stop`, `restart
--host 127.0.0.1 --port 5001`, `logs --lines 100` (jamais `--follow`). L'installation
de l'application doit déjà être complète. Si nécessaire, l'opérateur installe
explicitement ses dépendances **dans son dépôt**, en dehors du polling :

```bash
cd "$HOME/dev/yt_transcript"
uv sync --locked
```

Le gestionnaire existant vérifie PID, date de création et commande avant
signalement. Son verrou protège son fichier d'identité ; le Hub sérialise ses
propres mutations par service. Statut 0 + message reconnu signifie actif,
1 + message exact « Serveur arrêté. » signifie arrêté ; toute autre réponse
est une erreur. Ne pas mettre YT Transcript sous double supervision.

## Configuration et personnalisation

Répertoire : `$XDG_CONFIG_HOME/devmenu-hub`, défaut `~/.config/devmenu-hub`.
Override opérateur : `devmenu-hub --config-dir /chemin/absolu serve`.
Le Hub charge le registre au lancement. Après un ajout local, ouvrir « Ajouter une application »
puis « Recharger le catalogue ». Le bouton « Actualiser » reste réservé aux états.
Le Hub relit le registre sur demande (`POST /api/catalog/reload`, corps JSON `{}`, Origin et
jeton CSRF requis). Il valide le registre et les cartes avant de rendre les ajouts disponibles.
Seuls les ajouts systemd, native-windows et process sont acceptés à chaud. Une collision, une définition
modifiée ou supprimée, ou un registre invalide bloque tout le lot. Le catalogue actif reste
inchangé. Pour modifier ou retirer un service, prévoir un redémarrage du Hub.
Le rechargement ne lance aucun service et ne réécrit ni le registre ni les cartes.

- `services.json` : schéma 1, registre de confiance **édité localement seulement**.
  Chaque service a `id`, `backend`, `name`, `description`, `category`,
  `icon`. Les backends web exigent également `url`.
  Backend `systemd` : `unit`. Backend `yt-transcript` : `cwd`, `uv`,
  `data_dir`, tous absolus. Backend `native-windows` : `executable` et
  `working_directory`, sans URL ni arguments.
  Backend `process` : `argv` (liste, `argv[0]` absolu) et `cwd`, avec `url`
  et `env` optionnels (voir [hub-process.md](hub-process.md)).
  Aucun backend shell ou commande libre : `argv` n'est jamais interprété par un shell.
  `tags` optionnel : jusqu'à 16 textes de 48 caractères, normalisés et dédoublonnés.
  `register` ajoute explicitement un manifeste systemd, native-windows ou process
  sans modifier les cartes.
- `cards.json` : schéma 1, liste de `service_id`, `name`, `description`,
  `category`, `icon`, `order` entier 0–9999 et `personal_tags` optionnel
  (jusqu'à 16 textes de 48 caractères). « Gérer les cartes » permet
  d'ajouter/retirer les cartes du registre, de changer ces cinq champs et de
  créer/modifier/supprimer vos tags personnels. Les tags du manifeste restent
  en lecture seule ; cartes, recherche et filtre utilisent les deux sources.
  Retirer une carte **n'arrête pas** son application. Pour contrôler un service
  masqué, remettre sa carte.

« Ajouter une application » prépare localement un manifeste et une commande Bash.
Le formulaire ne transmet ni chemins ni commandes au serveur. Les cartes Windows
natives portent la mention Windows et une teinte violette, y compris dans l’aperçu.
Depuis l’environnement du Hub, exécuter la commande `devmenu-hub add '<JSON>'`.
Si nécessaire, préfixer avec `uv run --locked` et placer `--config-dir /chemin/absolu`
avant `add`. Ne pas saisir de secrets (historique du shell). Vérifier la cible et la
définition puis taper `oui`. Le CLI vérifie à nouveau le registre sous verrou.
Une définition identique ne produit aucune écriture. Le parcours par fichier
`register --dry-run` puis `--apply` reste disponible. Après ajout, recharger le
catalogue et sélectionner la carte. Aucun service n’est installé ou démarré.
Les configurations P0.1/P0.2 restent lisibles sans migration ; les anciens
exécutables peuvent refuser le nouveau champ `personal_tags` une fois utilisé.

Exemples génériques : [`examples/hub`](../examples/hub/). Les champs inconnus,
doublons, versions et types invalides sont refusés. Maximum 32 services/cartes,
64 Kio par fichier/corps ; nom 200, description 1000, catégorie 100, icône 32
caractères. Icône = texte/emoji, jamais HTML ni téléchargement distant.
Pour les services web, seules les URL `http://127.0.0.1:PORT` sans chemin
sont acceptées. Les applications natives ne déclarent aucune URL.

L'écriture des cartes réutilise `devmenu.core.config.atomic_write` (temporaire
dans le même dossier puis `replace`). Les sauvegardes sont sérialisées ; la
dernière sauvegarde valide gagne. Un fichier existant invalide, même modifié
pendant l'exécution, n'est pas écrasé. Corriger le JSON localement ; au démarrage
le Hub échoue explicitement s'il est invalide. Un fichier de cartes absent
présente par défaut tous les services et sera créé lors d'une sauvegarde.

## États, erreurs et limites opérationnelles

Pour les services web, le polling toutes les 5 secondes
n'appelle que les statuts et une sonde HTTP
GET `/`, sans proxy, DNS ni suivi de redirection. Il ne lance aucune application.
HTTP « répond » signifie 2xx/3xx ; cela ne vérifie pas les fonctions internes ni
l'identité du serveur répondant. Un processus actif sans HTTP disponible apparaît
indisponible ; un HTTP disponible sans processus géré reste une preuve distincte.
Une transition observée et une opération Hub en cours sont indiquées comme telles.
Un timeout peut laisser une opération du gestionnaire en cours : le client de
contrôle est interrompu, pas le serveur. Actualiser puis vérifier les logs locaux.
À l'expiration d'une lecture externe `status` ou `logs` suivie par le Hub,
le groupe POSIX du client de lecture est aussi interrompu.
À la fermeture du Hub, les clients de lecture `status` et `logs` sont annulés
et leur nettoyage est attendu jusqu'à 3 s. Si ce délai est dépassé, un
avertissement est journalisé et le Hub quitte. Les mutations déjà engagées
restent détachées lors de la fermeture au premier plan. Sous systemd, les
clients de mutation encore présents dans le cgroup du Hub peuvent être
interrompus : vérifier le résultat auprès du gestionnaire après redémarrage.
Les unités applicatives indépendantes et les scopes natifs déjà établis ne
sont pas arrêtés par le seul arrêt du Hub.
La dernière erreur de mutation reste visible jusqu'à une opération réussie.

Délais : statuts/logs 5 s, contrôles systemd 25 s, contrôles YT 65 s (couvrant
verrouillage, arrêt et attente de disponibilité de son gestionnaire). Sorties
drainées continuellement, queue de 16 Kio ; logs 100 lignes puis 16 Kio maximum,
indication de troncature. Pas de suivi bloquant. Les séquences terminal sont
filtrées, les formes usuelles d'identifiants (secret/token/password, Authorization,
Cookie, URL avec mot de passe) masquées ; les diagnostics bruts des contrôles ne
sont pas renvoyés. Les journaux applicatifs restent des données locales privées :
ce filtre ne peut reconnaître un secret arbitraire sans étiquette. Ne pas y
écrire de secrets. L'environnement complet n'est jamais publié ni hérité.

16 requêtes concurrentes maximum ; excédent HTTP 503. Double mutation d'un même
service : HTTP 409. Les lectures continuent pendant une mutation. Le Hub ne
possède aucun serveur applicatif et ne lance pas un serveur persistant dans
l'exécuteur synchrone DevMenu. L'exécution et les modèles TUI sont inchangés.

## Modèle de confiance local

Bind strict 127.0.0.1, aucune option d'écoute distante. `Host` doit être exactement
`127.0.0.1:PORT_DU_HUB` ; `localhost` est volontairement refusé. Toutes les mutations
requièrent Origin exacte, jeton aléatoire du lancement et JSON, avec méthode
POST/PUT. Token récupéré par la page de même origine ; pas de CORS ni de cookies
de session. Un token précédent est invalide après redémarrage. CSP interdit scripts
inline, objets, framing ; affichage via `textContent`, logs compris. Assets sans
CDN et réponses sans cache. Pas de télémétrie.

Une page web tierce ne peut ni lire le jeton via CORS ni muter sans Origin/jeton.
Loopback seul n'est pas une authentification. Tout programme local sous ce compte
peut lire la configuration ou parler à l'API ; une extension de navigateur
privilégiée ou une compromission du compte dépasse ce modèle. Les gestionnaires,
leurs binaires et le registre doivent être de confiance. Ne pas exposer via
proxy, tunnel, LAN ou session multi-utilisateur ; pas d'authentification distante.

## Acceptation manuelle WSL / navigateur Windows

Ces actions contrôlent les applications personnelles : obtenir l'autorisation
avant de les exécuter. Ne pas les lancer dans les tests automatiques.

1. Relever les ports, les PID/gestionnaires et les données de l'instance YT.
   Si une application tourne déjà, conserver son état et éviter toute interruption
   sans accord. Installer le registre et l'unité explicitement comme ci-dessus.
2. Lancer `uv run --locked devmenu-hub`, ouvrir 127.0.0.1:8790 depuis Windows.
   Vérifier les cartes à largeur bureau puis mobile et les états initiaux réels.
3. Pour chaque application arrêtée : Démarrer, observer l'indication en cours,
   le processus géré puis HTTP. Ouvrir la page (8780 ou 5001) depuis Windows.
   Aucun média distant ni transcription n'est nécessaire à ce scénario.
4. Consulter Logs, vérifier le retour borné et le rendu texte ; Redémarrer,
   attendre processus et HTTP, puis Arrêter. Contrôler l'arrêt via le gestionnaire
   et HTTP. Ne jamais fermer un processus extérieur pour libérer un port.
5. Modifier nom, description, catégorie, icône et ordre ; retirer puis remettre
   une carte. Recharger la page : présentation conservée.
6. Avec les deux services démarrés par leurs gestionnaires, quitter le Hub et
   vérifier qu'ils répondent toujours. Relancer le Hub : cartes conservées et
   processus/HTTP toujours actifs. Restaurer l'état initial convenu.
7. Page web tierce : POST sans Origin exacte/token doit renvoyer 403. Aucun service
   ne doit changer. Les tests automatisés couvrent aussi ce refus.

Un test Linux automatisé ne prouve pas le forwarding Windows, l'accès d'un vrai
navigateur Windows ni un cycle de vie systemd réel. Rapporter ces limites.

## Qualification reproductible

```bash
uv sync --locked --extra dev --extra all
uv run --locked --extra dev --extra all make check
uv run --locked --extra dev --extra all ruff format --check src/ tests/
uv run --locked --extra dev --extra all python -m build --no-isolation
uv run --locked --extra dev --extra all twine check dist/*
git diff --check
git diff --cached --check
git status --short --branch
```

Les tests Hub n'utilisent que fichiers temporaires, exécutables factices et
sockets loopback temporaires. Aucun accès aux services personnels ou réseau
externe. Aucun workflow modifié ; la matrice OS/Python historique est conservée.

Smoke du wheel installé hors dépôt :

```bash
uv run --locked --extra dev --extra all python scripts/smoke_hub_wheel.py dist/devmenu-1.0.0-py3-none-any.whl
```

Smoke navigateur optionnel, avec une installation Playwright Node et un Chromium
déjà présents (aucune dépendance du Hub n'est ajoutée) :

```bash
uv run --locked --extra dev --extra all python scripts/smoke_hub_browser.py \
  --playwright-module /chemin/absolu/node_modules/playwright \
  --browser-executable /chemin/absolu/chromium \
  --screenshots /tmp/devmenu-hub-browser-review
```

Ce smoke pilote trois services en mémoire, bloque les requêtes navigateur hors du
Hub temporaire et vérifie actions, logs hostiles rendus comme texte, persistance
et largeur mobile. Il couvre aussi l'enregistrement du troisième service, les
filtres et le suivi d'une carte en cours de contrôle. Il ne pilote jamais les
applications personnelles.


## P0.4 : applications natives Windows

Le backend `native-windows` lance depuis WSL un exécutable Windows
préexistant, sans compilation ni installation automatique.
Le document P0.2 décrit le périmètre historique des manifestes systemd.

Exemple de manifeste :

```json
{
  "schema_version": 1,
  "service": {
    "id": "mon-jeu",
    "backend": "native-windows",
    "executable": "/mnt/i/dev/mon-jeu/target/release/jeu.exe",
    "working_directory": "/mnt/i/dev/mon-jeu",
    "name": "Mon jeu",
    "description": "Application Windows native",
    "category": "Jeux",
    "icon": "🎮",
    "tags": ["Rust", "Windows"]
  }
}
```

Utiliser le workflow habituel : `register --dry-run`, `register --apply`,
« Recharger le catalogue » et sélection de la carte.

### Contrat

- Lancement explicite, non bloquant sur la durée de vie de l'application,
  sans shell ni arguments libres.
- Chemins absolus WSL sous `/mnt/<lettre>/`.
- Validation du chemin canonique et de la signature PE avant lancement.
- Aucun lancement lors de l'enregistrement ou du polling.
- Statut initial non observé.
- Suivi du processus enfant et de son code de sortie.
- Mutations concurrentes refusées pour un même identifiant.
- Nouveau lancement ignoré tant que le processus suivi est actif.
- Aucune sonde HTTP, aucun arrêt forcé, aucun redémarrage ni log natif.
  La sortie standard et la sortie d'erreur natives ne sont pas collectées.
- Fermeture de l'application depuis sa fenêtre Windows.

### Limites

Le suivi est propre à une instance du Hub. Les processus lancés
extérieurement ne sont pas détectés. Après redémarrage du Hub,
l'état natif redevient non observé, même si une application existe encore.
Fermer les applications natives avant de redémarrer le Hub.

La déduplication des chemins est lexicale et insensible à la casse ;
elle ne garantit pas la détection de tous les alias physiques.

La collecte du code de sortie et le nettoyage du processus enfant
peuvent être différés si sa carte n'est plus observée.

Le contrôle PE est une vérification minimale de format, pas une
authentification du binaire. Les chemins, les exécutables et leurs
dépendances restent de confiance. Il ne s'agit pas d'une sandbox.

Le lancement nécessite WSL et son interopérabilité Windows.
La CI multiplateforme ne prouve pas le fonctionnement réel de cette
interopérabilité.

Les anciennes versions du Hub ne savent pas lire un registre contenant
le backend native-windows. Sauvegarder la configuration avant ajout
si un retour à une ancienne version est nécessaire.
