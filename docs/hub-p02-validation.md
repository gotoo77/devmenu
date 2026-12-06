# DevMenu Hub P0.2 — rapport de livraison local

Rapport P0.2, complété par la clôture documentaire finale ci-dessous.
La correction UX antérieure et sa validation sont décrites
dans [la clôture UX](hub-p02-ux-closure.md) : tags personnels, aide intégrée,
405 tests et smoke bureau/mobile.

Verdict **PASS pour P0.2** sur Linux/WSL, Python 3.13.12. Intégration réelle
PotoPlanner : prochaine étape, non qualifiée. Travail laissé non commité sur
`feat/devmenu-hub-p02` dans `/home/gduval/dev/devmenu`. Aucun commit, push, merge,
tag, publication ou contrôle d'application personnelle effectué.

## Clôture documentaire finale — 2026-12-06

**Acceptation utilisateur Chrome Windows : 10/10 PASS**, confirmée par
l'utilisateur dans la demande « DEVMENU-HUB-P0.2 - Final Closure ».
Cette preuve d'acceptation utilisateur complète les validations locales
Linux/WSL ; elle n'est pas une nouvelle exécution native Windows par l'agent.
Les mentions Windows « NOT RUN » dans les rapports antérieurs décrivent leur
état au moment de ces validations.

La [réserve d'idées](hub-idea-pool.md) consigne les huit pistes au statut
**PARKED**, avec leur intérêt et une condition concrète d'exploration. Elle
rappelle la roadmap indicative P0.3–P0.9, sans engager de nouvelle fonctionnalité.

### Justification du diff de `src/devmenu/core/config.py`

Le diff fonctionnel P0.2 préexistant par rapport à HEAD comporte seulement
deux lignes modifiées : ajout du paramètre nommé optionnel
`newline: str | None = None` à `atomic_write`, puis transmission de ce paramètre
à `os.fdopen`. Le seul appel qui précise cette option est l'enregistrement du
registre dans `hub/registration.py`, avec `newline="\n"`.
Il garantit que la sérialisation validée à 65536 octets UTF-8 maximum est écrite
avec les mêmes octets sous Windows ; une traduction LF vers CRLF pourrait
dépasser cette limite. Les appels historiques conservent le défaut `None`.

Le test existant
`test_registry_byte_limit_uses_same_newlines_as_atomic_writer` simule la
traduction Windows et vérifie un registre qui tient en LF mais dépasserait la
limite en CRLF. Aucun changement de comportement supplémentaire n'est ajouté
par cette clôture : les **238 CRLF du fichier source** ont uniquement été
normalisés en **238 LF**, comme dans HEAD. La comparaison binaire avec le
fichier relevé au préflight, après remplacement CRLF → LF, est identique.

### Compatibilité descendante de `personal_tags`

Limitation vérifiée dans le [contrat P0.2](hub-p02.md#clôture-ux--tags-personnels-et-aide-dajout),
le [guide général](hub.md) et la [clôture UX](hub-p02-ux-closure.md#limites-restantes) :
le Hub corrigé lit les anciennes configurations P0.1/P0.2 sans migration ni
réécriture au chargement. En revanche, les anciens exécutables peuvent refuser
`cards.json` dès que `personal_tags` y figure, **même avec une liste vide après
suppression**. Le schéma reste en version 1 ; aucune compatibilité inverse avec
ces anciens exécutables n'est promise.

### Validation finale de clôture

Contrôles réexécutés sur Linux/WSL, Python 3.13.12, après normalisation LF.
Les commandes ci-dessous utilisent l'environnement `.venv` existant.

| Résultat | Commande / preuve |
| --- | --- |
| PASS | Acceptation utilisateur Chrome Windows : **10/10 PASS**, déclaration utilisateur dans la demande de clôture |
| FAIL | Première tentative de `make check RUFF=.venv/bin/ruff MYPY=.venv/bin/mypy PYTEST=.venv/bin/pytest` dans la sandbox : 368 tests PASS, 4 échecs et 33 erreurs liés aux sockets locales interdites (`PermissionError: [Errno 1] Operation not permitted`) |
| PASS | Même commande `make check RUFF=.venv/bin/ruff MYPY=.venv/bin/mypy PYTEST=.venv/bin/pytest` relancée hors sandbox avec autorisation : **405 tests PASS**, aucun skip, couverture **80,41 %**, Ruff PASS et Mypy PASS sur **25 fichiers** |
| PASS | `.venv/bin/ruff check src/ tests/ scripts/smoke_hub_browser.py scripts/smoke_hub_wheel.py` |
| PASS | `.venv/bin/ruff format --check src/ tests/ scripts/smoke_hub_browser.py scripts/smoke_hub_wheel.py` : **40 fichiers** déjà formatés |
| PASS | `git diff --check` et `git diff --cached --check` |
| PASS | Comparaison binaire avec le relevé de préflight : `config.py` diffère uniquement par CRLF → LF ; les 21 autres fichiers préexistants, hors rapport complété, sont inchangés |
| PASS | Contrôle documentaire : huit pistes PARKED, sept jalons indicatifs P0.3–P0.9, limitation `personal_tags` et inventaire exhaustif des 24 fichiers |
| NOT RUN | **Clippy** : non applicable, dépôt Python ; aucun code Rust ni manifeste Cargo concerné |
| NOT RUN | Nouvelle exécution native Windows par l'agent, matrice Windows/macOS, CI distante, nouveaux smokes navigateur/packaging et intégration PotoPlanner réelle : hors périmètre de cette clôture documentaire |

La restriction de sockets est confirmée par les traces dans `socket.socket`
et par la réussite de la même suite hors sandbox, sans correction de code ni
modification des contrôles. Aucun blocage restant pour cette clôture.
Logs locaux : `/tmp/devmenu-p02-final-closure-check.log` (tentative sandbox)
et `/tmp/devmenu-p02-final-closure-check-unrestricted.log` (validation PASS).
Le relevé binaire de préflight est conservé dans
`/tmp/devmenu-final-closure-before.json` pour la vérification de périmètre.
Aucun ajout fonctionnel, refactoring, commit, push ou changement de l'index Git.

### Inventaire exhaustif du checkout par rapport à HEAD

**24 fichiers : 15 suivis modifiés et 9 nouveaux non suivis.** La colonne
« Clôture finale » distingue les trois fichiers touchés dans cette mission des
changements P0.2/UX déjà présents au préflight. Aucun fichier supprimé ou renommé.

| Fichier | État Git | Clôture finale |
| --- | --- | --- |
| `MANIFEST.in` | Modifié | Préexistant, conservé |
| `docs/hub.md` | Modifié | Préexistant, conservé |
| `pyproject.toml` | Modifié | Préexistant, conservé |
| `scripts/smoke_hub_browser.cjs` | Modifié | Préexistant, conservé |
| `scripts/smoke_hub_browser.py` | Modifié | Préexistant, conservé |
| `scripts/smoke_hub_wheel.py` | Modifié | Préexistant, conservé |
| `src/devmenu/core/config.py` | Modifié | Normalisation LF seule |
| `src/devmenu/hub/assets/app.js` | Modifié | Préexistant, conservé |
| `src/devmenu/hub/assets/index.html` | Modifié | Préexistant, conservé |
| `src/devmenu/hub/assets/style.css` | Modifié | Préexistant, conservé |
| `src/devmenu/hub/cli.py` | Modifié | Préexistant, conservé |
| `src/devmenu/hub/config.py` | Modifié | Préexistant, conservé |
| `src/devmenu/hub/server.py` | Modifié | Préexistant, conservé |
| `tests/test_hub_config.py` | Modifié | Préexistant, conservé |
| `tests/test_hub_http.py` | Modifié | Préexistant, conservé |
| `docs/hub-idea-pool.md` | Nouveau | Créé dans cette mission |
| `docs/hub-p02-ux-closure.md` | Nouveau | Préexistant, conservé |
| `docs/hub-p02-validation.md` | Nouveau | Rapport préexistant complété |
| `docs/hub-p02.md` | Nouveau | Préexistant, conservé |
| `docs/superpowers/plans/2026-12-06-devmenu-hub-p02-ux-closure.md` | Nouveau | Préexistant, conservé |
| `docs/superpowers/plans/2026-12-06-devmenu-hub-p02.md` | Nouveau | Préexistant, conservé |
| `examples/hub/.devmenu-hub.json` | Nouveau | Préexistant, conservé |
| `src/devmenu/hub/registration.py` | Nouveau | Préexistant, conservé |
| `tests/test_hub_registration.py` | Nouveau | Préexistant, conservé |

## Historique — baseline initiale

Préflight : checkout propre, `main`, `origin/main` et branche distante main à
`f542bedf72fdef22ab7b0ba123923f3dd2ce0078`. Tag existant `v1.0.0` sur `df0401b`.
PR #1 fusionnée par squash vers ce main, ancien HEAD
`1ae691ab659df68cf77aa20a7c15204a79021164`. Run CI `47638308076` : 13 contrôles
SUCCESS sur cet ancien HEAD. Le workflow déclenche également les pushes sur
main : run `47642829705` sur `f542bed`, terminé SUCCESS, vérifié en lecture seule.
Aucune CI distante P0.2 revendiquée. Reproduction locale avant modifications : `uv sync` PASS,
`make check` PASS, 340 tests et 78,96 % de couverture.

## Livré et fichiers concernés

- `src/devmenu/hub/config.py` : tags optionnels, normalisation, catalogue sans
  définition exécutable et rejet propre de textes Unicode invalides.
- `src/devmenu/hub/registration.py` (nouveau), `cli.py` : manifeste strict,
  validation du registre complet, collisions, no-op, verrou interprocessus,
  dry-run sans effet et apply explicite. `cards.json` conservé octet pour octet.
- `src/devmenu/core/config.py` : seul ajout à l'écriture atomique partagée,
  paramètre optionnel `newline` ; register impose LF pour que les octets écrits
  correspondent à la limite vérifiée même sous Windows. Valeur par défaut et
  appels historiques conservés.
- `src/devmenu/hub/assets/{app.js,index.html,style.css}` : recherche locale,
  catégorie/tag, trois tris, reset/vide, tags rendus en texte. Les filtres
  déplacent/masquent les nœuds existants et préservent les contrôles en cours.
  Le polling ne remplace plus leur résultat par une simple date d'observation.
- `tests/test_hub_registration.py` (nouveau), `tests/test_hub_http.py` :
  enregistrement isolé, limites, collisions, concurrence réelle de processus,
  corruption, erreur atomique, compatibilité, XDG et API.
- `scripts/smoke_hub_browser.{py,cjs}`, `scripts/smoke_hub_wheel.py` : troisième
  service générique, deux instances successives du Hub, sélection et contrôles
  factices, filtres et résultats reçus sur carte masquée, installation hors dépôt.
- `examples/hub/.devmenu-hub.json` (nouveau), `docs/hub-p02.md` (nouveau),
  `docs/hub.md`, `MANIFEST.in`, `pyproject.toml` : exemple, contrat, fiche
  PotoPlanner, roadmap proposée et inclusion dans wheel/sdist.
- `docs/superpowers/plans/2026-12-06-devmenu-hub-p02.md` et ce rapport : suivi et
  preuves. Aucune modification du contrôleur, des modèles TUI, de la CI, du
  lockfile ou des projets intégrés ; aucune dépendance runtime ajoutée.

## Contrat et scénario manuel

Le [contrat détaillé](hub-p02.md) documente chaque champ et chaque limite.
L'exemple `.devmenu-hub.json` version 1 contient un service systemd utilisateur
unique : id, backend, unit, URL loopback, nom, description, catégorie, icône,
tags optionnels (16 × 48 caractères maximum, espaces normalisés, dédoublonnés
sans tenir compte de la casse). Aucun backend ou champ futur accepté mais ignoré.

Avec un registre existant valide, copier/adapter l'exemple au projet et à son
unité utilisateur déjà installée, puis :

```bash
uv run --locked devmenu-hub register /chemin/projet/.devmenu-hub.json --dry-run
uv run --locked devmenu-hub register /chemin/projet/.devmenu-hub.json --apply
```

Fermer le Hub puis relancer `uv run --locked devmenu-hub`. Dans « Gérer les
cartes », sélectionner la nouvelle application et enregistrer. L'override global
`--config-dir /chemin/absolu` peut précéder `register` ou `serve` ; employer le
même répertoire à chaque étape. Ne pas relancer `init` pour ajouter le projet.

Le dry-run ne démarre rien, ne sonde pas les ports et ne crée même pas de verrou.
Apply autorise uniquement le manifeste lu dans cet appel ; pas de dialogue
supplémentaire ni de force/update. Identique après validation = no-op sans
réécriture ; collisions ID/unité/endpoint = refus. Registre résultant : 32
services maximum et 65536 octets UTF-8 après sérialisation pour un ajout. Un
fichier compact valide reste accepté pour un no-op. Le verrou protège les
processus register ; éditions manuelles sans enregistrement concurrent.

Décisions d'exécution : conserver le checkout et la branche demandés, sans
worktree supplémentaire ; laisser les changements non commités. Les anciens
registres P0.1 restent lisibles, y compris d'anciens doublons d'unités/endpoints,
mais register refuse ces ambiguïtés jusqu'à correction locale. Les nouveaux tags
ne sont pas nécessairement lisibles par un ancien Hub. La roadmap reste une
proposition ; aucun backend de tâches CLI, import graphique, pipeline d'images,
build-info ou orchestration n'est implémenté.

## Historique — validation initiale exécutée (avant clôture UX)

Les chemins absolus ci-dessous désignent uniquement les outils déjà disponibles
et les artefacts temporaires de cette session.

| Résultat | Commande / preuve |
| --- | --- |
| PASS | `uv sync --locked --extra dev --extra all` |
| PASS | `uv run --locked --extra dev --extra all make check` : Ruff, mypy (25 fichiers), **385 tests**, couverture **80,28 %**, aucun skip Linux supplémentaire |
| PASS | `.venv/bin/pytest tests/test_hub_registration.py --no-cov -q --tb=short` : 44 tests ; le seuil de couverture de la suite complète reste inchangé |
| PASS | `uv run --locked --extra dev --extra all ruff format --check src/ tests/` : 38 fichiers |
| PASS | `.venv/bin/ruff check scripts/smoke_hub_browser.py scripts/smoke_hub_wheel.py` et format des scripts |
| PASS | `node --check src/devmenu/hub/assets/app.js` et `node --check scripts/smoke_hub_browser.cjs` |
| PASS | `uv run --locked --extra dev --extra all python -m build --no-isolation --outdir /tmp/devmenu-hub-p02-final-dist` : wheel + sdist |
| PASS | `uv run --locked --extra dev --extra all twine check /tmp/devmenu-hub-p02-final-dist/*` : deux artefacts |
| PASS | `uv run --locked --extra dev --extra all python scripts/smoke_hub_wheel.py /tmp/devmenu-hub-p02-final-dist/devmenu-1.0.0-py3-none-any.whl` |
| PASS | Inspection zip/tar : module registration, manifeste caché, docs et assets inclus ; sources de validation présentes dans le sdist. Exemple validé par le validateur partagé |
| PASS | `.venv/bin/python scripts/smoke_hub_browser.py --playwright-module /home/gduval/.npm/_npx/db89d7302a373f10/node_modules/playwright --browser-executable /home/gduval/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome --screenshots /tmp/devmenu-hub-p02-browser` |
| PASS | `git diff --check`, `git diff --cached --check`, inspection du diff et statut final |
| NOT RUN | **Clippy** : dépôt Python, aucun code Rust ni manifeste Cargo modifié |
| NOT RUN | PotoPlanner réel, contrôle d'une vraie unité, navigateur Windows/forwarding WSL, tests natifs Windows/macOS et CI distante P0.2 |

Le smoke navigateur prouve manifeste → register → premier Hub inchangé → arrêt
du premier serveur → second Hub → catalogue → sélection → actions et logs via
le contrôleur générique avec runner/sonde factices. Il vérifie aussi qu'aucune
mutation de configuration ou commande supplémentaire ne provient des filtres,
et que succès/erreur reçus pendant le masquage survivent à une observation avant
réaffichage. Les captures bureau/mobile restent dans le dossier indiqué.

Revue indépendante effectuée en lecture seule. Les constats importants ont été
reproduits puis corrigés avec régressions : octets LF/CRLF, no-op compact,
compatibilité historique, sortie cp1252/Unicode, suivi masqué et preuve du
redémarrage HTTP. Diagnostic de restauration et référence au manifeste corrigés.
Aucun constat différé. Les fins de ligne Windows sont **simulées** dans un test
Python ; ceci ne constitue pas une exécution native Windows.

Logs : `/tmp/devmenu-p02-baseline.log`, `/tmp/devmenu-p02-check.log`,
`/tmp/devmenu-hub-p02-final-build.log`, `/tmp/devmenu-hub-p02-final-wheel.log`,
`/tmp/devmenu-p02-browser-red.log` (ce dernier contient le run navigateur final
PASS malgré son nom de phase initiale).

## Prochaine étape

Qualifier PotoPlanner avec l'opérateur : dépendances effectives, données et
environnement, état de son gestionnaire de développement, port effectivement
retenu, unité systemd utilisateur et mode sans reloader. Sa commande observée
est `.venv/bin/python -m app.run`, port par défaut 8000, bind par défaut 0.0.0.0 ;
aucune unité `potoplanner.service` inspectée n'était installée. Aucun lancement
fonctionnel via le Hub n'est donc revendiqué. Voir la fiche dans `hub-p02.md`.
