# <img src="src/devmenu/hub/assets/logo-devmenu.svg" alt="" width="48" height="48"> DevMenu

> Menu de développement interactif, configurable en JSON, cross-platform.

[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-247%20passed-brightgreen)](.github/workflows/ci.yml)

---

## Présentation

**devmenu** est un menu TUI (terminal) interactif qui centralise toutes les commandes d'un projet dans un fichier JSON. Plus besoin de retaper `cmake --build build-debug`, `cargo clippy` ou `npm run typecheck` : une touche suffit.

```shell
╔══════════════════════════════════════════════════════╗
║ 📋  mon_projet — Dev Menu             🟢 dev        ║
╠══════════════════════════════════════════════════════╣
║ Menu Principal                                       ║
║ ↑↓ naviguer | Entrée sélectionner | ESC retour       ║
║                                                      ║
║   [b] 🔨 Build                                       ║
║ ▶ [d] 🚀 Dev                           ⚡2          ║
║   [t] 🧪 Tests                                       ║
║   [s] 📦 Scripts npm            → auto:scripts       ║
║   [g] 🌿 Git branches           → auto:git           ║
║   [f] 🎛️  Profil                                     ║
║   [h] 🕘 Historique                                  ║
║   [x] 🚪 Quitter                                     ║
╠══════════════════════════════════════════════════════╣
║ 🚀 Commande:                                         ║
║      npm run dev                                     ║
║      env: NODE_ENV=development  PORT=4000            ║
╚══════════════════════════════════════════════════════╝
```

**Fonctionnalités principales :**

- **Navigation clavier** — flèches, raccourcis directs, Vim keys (`j`/`k`)
- **Profils d'environnement** — `dev` / `staging` / `prod` avec badge coloré et confirmation sur prod
- **Variables d'env par item** — injectées proprement, sans `export`
- **Sous-menus dynamiques** — branches git, scripts npm, cibles make, services docker générés à la volée
- **Hot-reload** — modifiez `.devmenu.json` sans relancer le menu
- **Historique rejouable** — 50 dernières commandes avec statut et durée
- **Mode CI** — exécution scriptable sans curses pour les pipelines
- **Wizard interactif** — crée votre `.devmenu.json` en 5 étapes si absent
- **i18n** — français et anglais intégrés
- **Cross-platform** — Windows, Linux, macOS

---

## Installation

```bash
# Depuis PyPI
pip install devmenu

# Avec toutes les features optionnelles
pip install devmenu[all]

# Depuis les sources
git clone https://github.com/gotoo77/devmenu
cd devmenu
pip install -e ".[dev]"
```

### Dépendances optionnelles

| Extra      | Package    | Effet                                                    |
|------------|------------|----------------------------------------------------------|
| `[watch]`  | `watchdog` | Hot-reload réactif (inotify/FSEvents) au lieu du polling |
| `[notify]` | `plyer`    | Notifications OS natives en fin de commande longue       |
| `[fuzzy]`  | `thefuzz`  | Recherche fuzzy dans les menus                           |
| `[all]`    | tous       | Toutes les features ci-dessus                            |

> **Windows** : `windows-curses` est installé automatiquement.

---

## Démarrage rapide

```bash
# Dans le répertoire de votre projet
devmenu
```

Si aucun `.devmenu.json` n'est trouvé, le wizard se lance automatiquement.

Pour créer ou éditer la config manuellement :

```bash
devmenu-wizard          # Créer une nouvelle config
devmenu-wizard --edit   # Éditer la config existante
```

---

## Configuration — `.devmenu.json`

Le fichier `.devmenu.json` doit être placé à la racine du projet. Il est versionné dans git.
Les surcharges personnelles vont dans `.devmenu.local.json` (gitignored).

### Structure minimale

```json
{
  "project": {
    "name": "mon_projet",
    "type": "node",
    "icon": "🧩",
    "lang": "fr"
  },
  "menus": {
    "main": {
      "title": "Menu Principal",
      "items": [
        { "label": "Build", "icon": "🔨", "key": "b", "command": "npm run build" },
        { "label": "Quitter", "icon": "🚪", "key": "x", "action": "exit" }
      ]
    }
  }
}
```

### Champs `project`

| Champ             | Type   | Requis | Description                                                           |
|-------------------|--------|--------|-----------------------------------------------------------------------|
| `name`            | string | ✅     | Nom affiché dans le header                                            |
| `type`            | string | ✅     | Type de projet (`cpp`, `node`, `ts`, `rust`, `python`, `go`, `other`) |
| `lang`            | string | ✅     | Langue de l'interface (`fr` ou `en`)                                  |
| `icon`            | string | —      | Emoji affiché dans le header                                          |
| `timeout`         | int    | —      | Timeout subprocess en secondes (défaut : 600)                         |
| `default_profile` | string | —      | Profil activé au premier lancement                                    |

### Champs d'un item

| Champ       | Type   | Description                                                                            |
|-------------|--------|----------------------------------------------------------------------------------------|
| `label`     | string | Texte affiché dans le menu                                                             |
| `icon`      | string | Emoji                                                                                  |
| `key`       | string | Raccourci clavier (1 caractère)                                                        |
| `command`   | string | Commande shell à exécuter                                                              |
| `action`    | string | Action interne (`exit`, `info`, `history`, `switch_profile`, `switch_language`)        |
| `submenu`   | string | Nom d'un sous-menu statique ou d'un sous-menu dynamique                                |
| `desc`      | string | Description affichée sous la commande                                                  |
| `env`       | object | Variables d'env injectées pour cette commande                                          |
| `argv`      | array  | Commande structurée — `["cmake", "-B", "build"]` — `shell=False` garanti               |
| `commands`  | array  | Séquence de commandes — `[["cmake","-B","b"],["cmake","--build","b"]]` — stop on error |
| `cwd`       | string | Répertoire d'exécution (relatif ou absolu)                                             |
| `confirm`   | bool   | Demander confirmation avant exécution                                                  |
| `platforms` | array  | Restreindre à certains OS (`["Linux", "Windows", "Darwin"]`)                           |

> **Priorité d'exécution** : `argv` > `commands` > `command` (string). `argv` et `commands` sont mutuellement exclusifs avec `command`.
> **Clés réservées** : `j` et `k` sont réservées à la navigation et ne peuvent pas être utilisées comme raccourcis.

### Sous-menus dynamiques

Utilisez la valeur `submenu` avec un préfixe `auto:` pour générer des items à la volée :

| Valeur         | Génère                                                     |
|----------------|------------------------------------------------------------|
| `auto:git`     | Liste des branches git locales (`git checkout <branche>`)  |
| `auto:scripts` | Scripts de `package.json` (`npm run <script>`)             |
| `auto:make`    | Cibles du `Makefile` (`make <cible>`)                      |
| `auto:docker`  | Services du `docker-compose.yml` (start/stop/logs/restart) |

```json
{ "label": "Git branches", "icon": "🌿", "key": "g", "submenu": "auto:git" }
```

### Profils d'environnement

```json
{
  "project": { "default_profile": "dev"},

  "profiles": {
    "dev": {
      "env": { "NODE_ENV": "development", "API_URL": "http://localhost:3000" }
    },
    "staging": {
      "env": { "NODE_ENV": "staging", "API_URL": "https://staging.api.com" }
    },
    "prod": {
      "env": { "NODE_ENV": "production", "API_URL": "https://api.com" },
      "confirm": true
    }
  }
}
```

**Priorité d'injection :** `os.environ` → variables du profil actif → `env` de l'item (priorité maximale).

Switcher de profil : touche **`p`** dans le menu, ou item `"action": "switch_profile"`.

### Config locale (overrides personnels)

Créez `.devmenu.local.json` à la racine — il est mergé par-dessus `.devmenu.json` et **ne doit pas être commité** :

```json
{
  "project": { "default_profile": "dev", "timeout": 120 },
  "profiles": {
    "dev": {
      "env": {
        "DATABASE_URL": "postgresql://user:pass@localhost/mydb_dev"
      }
    }
  }
}
```

Ajoutez à votre `.gitignore` :

```shell
.devmenu.local.json
.devmenu_profile
.devmenu_history.json
```

---

## Usage CLI

```bash
# TUI interactif (défaut)
devmenu

# Pré-sélectionner un profil au lancement
devmenu --profile staging

# Fichier de config personnalisé
devmenu --config path/to/custom.json

# Valider la configuration (exit 0 = OK, 1 = erreurs)
devmenu --validate

# Afficher la configuration effective après merge base + local
devmenu --dump-effective-config
```

### Mode CI (non-interactif)

Idéal pour les pipelines GitHub Actions, GitLab CI, scripts shell :

```bash
# Lister toutes les commandes disponibles
devmenu --ci --list

# Exécuter par label (insensible à la casse)
devmenu --ci --run "Build Debug"

# Exécuter par raccourci clavier
devmenu --ci --run-key b

# Forcer un profil
devmenu --ci --profile prod --run "Deploy"
```

**Codes de sortie :**

| Code  | Signification                 |
|-------|-------------------------------|
| `0`   | Succès                        |
| `1`   | Erreur / commande introuvable |
| `2`   | Mauvais arguments CLI         |
| `124` | Timeout dépassé               |
| `130` | Interrompu (Ctrl+C)           |

---

## Navigation TUI

| Touche         | Action                                 |
|----------------|----------------------------------------|
| `↑` / `k`      | Item précédent                         |
| `↓` / `j`      | Item suivant                           |
| `Entrée` / `→` | Sélectionner / exécuter                |
| `ESC` / `←`    | Retour / quitter                       |
| raccourci      | Exécution directe (ex: `b` pour Build) |
| `p`            | Changer de profil d'environnement      |

---

## Développement

```bash
# Cloner et installer l'environnement de dev
git clone https://github.com/gotoo77/devmenu
cd devmenu
pip install -e ".[dev,all]"

# Ou avec make
make dev

# Lancer les tests
make test           # avec coverage
make test-fast      # sans coverage, plus rapide

# Qualité
make lint           # ruff
make typecheck      # mypy
make check          # lint + typecheck + tests (pipeline complet)

# Valider votre .devmenu.json
make validate

# Builder le package
make build

# Publier sur PyPI (nécessite PYPI_TOKEN)
make publish
```

### Structure du projet

```txt
src/devmenu/
├── main.py              # Point d'entrée CLI
├── theme.py             # Thème ANSI + curses
├── i18n.py              # Internationalisation
├── history.py           # Historique des exécutions
├── profiles.py          # Profils d'environnement
├── watcher.py           # Hot-reload (polling ou watchdog)
├── autosubmenu.py       # Sous-menus dynamiques
├── ci.py                # Mode CI
├── core/
│   ├── constants.py     # Constantes partagées
│   ├── exceptions.py    # Exceptions métier
│   ├── models.py        # Dataclasses typées
│   └── config.py        # Chargement, merge, validation
└── tui/
    ├── menu.py          # Menu TUI principal
    └── wizard.py        # Wizard de création de config
```

---

## Exemples de configurations

### Projet C++ avec CMake

```json
{
  "project": { "name": "myapp", "type": "cpp", "icon": "⚙️", "lang": "fr" },
  "menus": {
    "main": {
      "title": "Menu Principal",
      "items": [
        { "label": "Build Debug",   "icon": "🔨", "key": "d",
          "command": "cmake -B build-debug -DCMAKE_BUILD_TYPE=Debug && cmake --build build-debug" },
        { "label": "Build Release", "icon": "🚀", "key": "r",
          "command": "cmake -B build-release -DCMAKE_BUILD_TYPE=Release && cmake --build build-release" },
        { "label": "Tests",         "icon": "🧪", "key": "t",
          "command": "cd build-debug && ctest --output-on-failure" },
        { "label": "Make targets",  "icon": "⚙️",  "key": "m", "submenu": "auto:make" },
        { "label": "Git",           "icon": "🌿", "key": "g", "submenu": "auto:git" },
        { "label": "Quitter",       "icon": "🚪", "key": "x", "action": "exit" }
      ]
    }
  }
}
```

### Projet Node.js avec profils

```json
{
  "project": { "name": "myapi", "type": "node", "icon": "🟩", "lang": "fr", "default_profile": "dev" },
  "profiles": {
    "dev":  { "env": { "NODE_ENV": "development", "PORT": "3000" } },
    "prod": { "env": { "NODE_ENV": "production",  "PORT": "8080" }, "confirm": true }
  },
  "menus": {
    "main": {
      "title": "Menu Principal",
      "items": [
        { "label": "Dev",     "icon": "🚀", "key": "d", "command": "npm run dev" },
        { "label": "Build",   "icon": "🔨", "key": "b", "command": "npm run build" },
        { "label": "Tests",   "icon": "🧪", "key": "t", "command": "npm test",
          "env": { "NODE_ENV": "test" } },
        { "label": "Docker",  "icon": "🐳", "key": "o", "submenu": "auto:docker" },
        { "label": "Profil",  "icon": "🎛️", "key": "f", "action": "switch_profile" },
        { "label": "Quitter", "icon": "🚪", "key": "x", "action": "exit" }
      ]
    }
  }
}
```

---

## Licence

MIT — voir [LICENSE](LICENSE)

## <img src="src/devmenu/hub/assets/logo-devmenu-hub.svg" alt="" width="40" height="40"> Portail web local

`devmenu-hub` ajoute un portail WSL/Linux sur http://127.0.0.1:8790 pour gérer
Vid2Txt et YT Transcript, séparément de la TUI.
Voir [installation, configuration, sécurité et acceptation](docs/hub.md).

### Identifier la version exécutée

`devmenu --version` et `devmenu-hub --version` indiquent la version du package,
sa provenance, son commit (si connu), son état et l'environnement Python.
Le TUI affiche la version et le Hub expose son identité dans son pied de page.
Le commit et l'état d'une installation source sont observés au premier usage,
pas recalculés à chaque affichage. Un état `dirty` concerne le checkout entier.

Pour produire un wheel et un sdist avec une identité de build figée, depuis
un checkout Git propre :

```sh
uv run --locked --extra dev --extra all python scripts/build_release.py --outdir dist
```

Cette commande construit un snapshot du commit, sans publier ni taguer.
Un build standard sans manifeste reste utilisable, avec une provenance
`installed` et un commit `unknown`. Le manifeste est une information de
provenance déclarative, pas une signature ni une preuve d'intégrité du package
installé. Le champ `built_at` est l'heure de construction du snapshot.
