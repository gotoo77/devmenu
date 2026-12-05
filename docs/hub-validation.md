# DEVMENU-HUB-P0.1 — qualification locale du 2026-12-05

**Verdict global : PARTIAL**, uniquement pour l'acceptation depuis le navigateur
Windows qui reste manuelle. Implémentation, qualification automatique et cycles
réels Linux/WSL : **PASS**. Aucun blocage fonctionnel identifié restant en WSL.

## Livraison

Branche `feat/devmenu-hub-p01`, HEAD et tag v1.0.0 conservés à
`df0401bc3758c5aa1d4ef2c9b520940c53d9a090`. Aucun commit, push, tag, publication ou
changement de version. Index vide. Le run CI `47565456349` est la référence fournie
dans la demande ; aucune nouvelle CI distante déclenchée.

Architecture : serveur Python stdlib loopback, assets embarqués, registre XDG de
confiance et présentation JSON distincts, écriture atomique DevMenu réutilisée.
Deux adaptateurs : unité systemd utilisateur Vid2Txt et gestionnaire CLI YT
existant via uv offline/no-sync. Aucun serveur persistant dans l'exécuteur TUI.
Pas de nouvelle dépendance ; lockfile, workflow et code historique inchangés.

Fichiers modifiés : `pyproject.toml` (entrée et assets), `MANIFEST.in` (conservation
du changelog, ajout lock/docs/exemples/smokes), `README.md` (lien vers le Hub).
Nouveaux fichiers :

- `src/devmenu/hub/{__init__,cli,config,server,services}.py` et
  `assets/{index.html,style.css,app.js}` ;
- `tests/test_hub_{cli,config,http,services}.py` ;
- `examples/hub/{services.json,cards.json,devmenu-vid2txt.service}` ;
- `scripts/smoke_hub_{browser.py,browser.cjs,wheel.py}` ;
- `docs/hub.md`, ce rapport et le plan `docs/superpowers/plans/2026-12-05-devmenu-hub-p01.md`.

## Commandes et résultats réellement obtenus

Environnement principal : WSL/Linux, Python 3.13.12, uv 0.10.9.

| Contrôle | Résultat |
| --- | --- |
| `uv sync --locked --extra dev --extra all` | PASS, aucune modification du lock |
| Référence initiale `uv run --locked --extra dev --extra all make check` | PASS, 249 tests, 70,75 % |
| Commande canonique finale identique | PASS, 335 tests, 78,76 % ; Ruff et Mypy PASS |
| `.venv/bin/ruff check src/ tests/ scripts/` | PASS |
| `.venv/bin/ruff format --check src/ tests/ scripts/` | PASS, 38 fichiers |
| `.venv/bin/mypy src/devmenu` | PASS, 24 modules |
| `node --check src/devmenu/hub/assets/app.js` et `node --check scripts/smoke_hub_browser.cjs` | PASS |
| `uv run --locked --extra dev --extra all python -m build --no-isolation` | PASS, wheel + sdist 1.0.0 |
| `uv run --locked --extra dev --extra all twine check dist/*` | PASS, deux distributions |
| `.venv/bin/python scripts/smoke_hub_wheel.py dist/devmenu-1.0.0-py3-none-any.whl` | PASS, venv temporaire hors dépôt, entrée installée, assets, API et persistance |
| Inspection ZIP/tar du packaging | PASS, assets dans wheel/sdist ; docs, exemples, lock, changelog dans sdist |
| Smoke `scripts/smoke_hub_browser.py` avec Playwright existant et Chromium headless Linux | PASS, bureau 1280×900 et mobile 390×844, actions, logs hostiles, édition et persistance |
| `git diff --check` et `git diff --cached --check` | PASS |
| Actionlint | NOT RUN : workflow inchangé |
| Clippy | NOT RUN : dépôt Python, aucun code Rust ni manifeste Cargo modifié |
| Matrice distante Windows/macOS/Python 3.11–3.13 | NOT RUN : aucun push/PR demandé ; workflow inchangé |
| Navigateur Windows et forwarding localhost Windows → WSL | NOT RUN : contrôle manuel restant |

Les 86 nouveaux tests couvrent schémas, champs inconnus, doublons, persistance,
erreurs disque, refus d'écrasement, routage, Host/Origin/CSRF, requêtes bornées,
concurrence, statuts réels, timeouts, logs bornés/masqués, client isolé du terminal,
pipe héritée à deadline, conservation au Ctrl+C et retry après échec.
Les tests automatiques n'administrent jamais les applications personnelles et
n'appellent aucun réseau externe. Le parsing systemd facultatif sur Linux porte
sur une unité et des exécutables factices, sans démarrage.

Les premières tentatives de sockets/cache uv ont été bloquées par le sandbox ;
les commandes ont été relancées hors sandbox avec autorisation. Les résultats
ci-dessus proviennent des exécutions réussies. Les défauts trouvés lors de la
revue et du parsing systemd ont été corrigés et les contrôles relancés.

## Acceptation réelle autorisée

État initial vérifié : ports 8780/5001/8790 libres, YT arrêté, unité Vid2Txt absente.
Les exécutables Vid2Txt Web/CLI, yt-dlp, whisper-cli, modèle et ffmpeg sont présents.
systemd utilisateur `running`. Dossier YT confirmé par `info` :
`~/.local/share/yt-transcript` ; statut exact « Serveur arrêté. », retour 1.

Après accord explicite de l'utilisateur :

1. `devmenu-hub init`, `devmenu-hub install-vid2txt-unit`, puis
   `systemctl --user daemon-reload` : PASS. Second passage des installateurs :
   PASS, fichiers identiques conservés. Aucun `enable`, linger ou démarrage au boot.
2. `systemd-analyze --user verify ~/.config/systemd/user/devmenu-vid2txt.service` :
   PASS après correction de la syntaxe de WorkingDirectory.
3. Via l'API du Hub, pour chaque application : Démarrer, état processus actif +
   HTTP disponible, Logs bornés (115 octets Vid2Txt, 1030 octets YT à cet instant,
   contenu privé non reproduit), Redémarrer puis HTTP disponible : PASS.
4. Liens « Ouvrir » depuis le vrai Hub dans Chromium **Linux** vers 8780 et 5001,
   pages rendues ; seules les trois origines loopback autorisées dans ce navigateur : PASS.
5. Modification temporaire de description, arrêt Hub par SIGINT, preuve que les
   deux services restent actifs/HTTP, redémarrage Hub, cartes et services conservés : PASS.
6. Présentation restaurée ; deux applications arrêtées et état initial arrêté
   confirmé : PASS. Aucun processus extérieur arrêté.

Les fichiers XDG installés restent disponibles :
`~/.config/devmenu-hub/{services.json,cards.json}` et
`~/.config/systemd/user/devmenu-vid2txt.service`. L'unité n'est pas activée au boot.
Une instance du Hub a ensuite été relancée pour essai Windows : HTTP 200 sur
127.0.0.1:8790, deux cartes, les deux services toujours arrêtés. PID observé : 594386.

Les dépôts applicatifs n'ont pas été édités. États Git observés et conservés :
`yt_transcript` a `M app.pid` ; `gotoo_vid2txt` a `?? scripts/__pycache__/`.
Les fichiers runtime YT de son dossier de données et les journaux utilisateur ont
évolué normalement durant les cycles autorisés ; aucun transcript/média lancé.

## Installation et lancement copiables

L'installation XDG ci-dessus est déjà effectuée dans cette session. Pour la
reproduire avec les chemins locaux par défaut :

```bash
cd "$HOME/dev/devmenu"
uv sync --locked --extra dev --extra all
uv run --locked devmenu-hub init
uv run --locked devmenu-hub install-vid2txt-unit
systemctl --user daemon-reload
uv run --locked devmenu-hub
```

La dernière commande suffit ensuite. Utiliser l'instance déjà active sur
http://127.0.0.1:8790 ; pour la fermer, `kill -INT 594386` n'affecte pas les
applications. Le scénario Windows complet et les variantes de dossier YT sont
documentés dans [hub.md](hub.md).

## État Git laissé pour revue

`git diff --stat` (fichiers déjà suivis ; les nouveaux restent non suivis) :

```text
 MANIFEST.in    | 4 ++++
 README.md      | 6 ++++++
 pyproject.toml | 4 +++-
 3 files changed, 13 insertions(+), 1 deletion(-)
```

`git status --short --branch` :

```text
## feat/devmenu-hub-p01
 M MANIFEST.in
 M README.md
 M pyproject.toml
?? docs/
?? examples/
?? scripts/
?? src/devmenu/hub/
?? tests/test_hub_cli.py
?? tests/test_hub_config.py
?? tests/test_hub_http.py
?? tests/test_hub_services.py
```

Tous les nouveaux fichiers sont listés dans la section Livraison. Rien n'est
stagé ou committé. Les artefacts `dist/` et captures sous `/tmp/` sont hors Git.
