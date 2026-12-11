# Changelog

Toutes les modifications notables sont documentées ici.
Format : [Keep a Changelog](https://keepachangelog.com/fr/1.0.0/)
Versioning : [Semantic Versioning](https://semver.org/lang/fr/)

Note historique : le portail DevMenu Hub a été introduit après v1.0.0 par [P0.1 (#1)](https://github.com/gotoo77/devmenu/commit/f542bedf72fdef22ab7b0ba123923f3dd2ce0078). Ce commit historique non conventionnel ne figure pas dans les entrées générées automatiquement. Les anciennes sections ci-dessous sont conservées comme archives.

- - -

## [1.0.0] — 2025-XX-XX

### Ajouté
- Package `src/devmenu/` avec architecture modulaire production-grade
- `devmenu.core` : modèles typés (`dataclass`), exceptions métier, validation complète
- Profils d'environnement (`dev` / `staging` / `prod`) avec badge TUI coloré
- Merge `.devmenu.local.json` (overrides personnels, gitignored)
- Mode `--ci` scriptable : `--run`, `--run-key`, `--list`, `--profile`
- `--validate` : validation de la config sans lancer le TUI
- `--dump-effective-config` : affiche la config mergée finale
- Hot-reload automatique de la config (polling + watchdog optionnel)
- Historique des exécutions rejouable (`.devmenu_history.json`)
- Sous-menus dynamiques : `auto:git`, `auto:scripts`, `auto:make`, `auto:docker`
- Variables d'env par item (`"env": {...}`)
- `cwd` par item (répertoire d'exécution dédié)
- `confirm` par item (écran de confirmation avant exécution)
- `platforms` par item (filtrage par OS)
- Wizard TUI interactif (`devmenu-wizard`)
- i18n fr/en avec clés par défaut embarquées
- Écriture config atomique (`mkstemp` + `os.replace`)
- `shell=False` + `shlex.split()` sur POSIX (anti-injection)
- Whitelist des actions autorisées
- Détection TTY Windows avec message d'erreur clair
- `windows-curses` installé automatiquement sur Windows
- Suite de tests pytest complète (core, models, config, merge)
- Pipeline CI/CD GitHub Actions (lint + types + tests 3 OS × 3 Python + PyPI OIDC)
- `Makefile` avec toutes les tâches dev

### Corrigé
- Clé `"k"` réservée présente dans les templates `node` et `go` → remplacée par `"o"`
- `--config` ignoré en mode TUI → propagé correctement à `DevMenu`
- `load_config()` appelé deux fois au démarrage → une seule fois
- `curses.initscr()` manuel après `endwin()` → supprimé partout
- `_extract_error_context()` non utilisé → branché sur `ConfigParseError`
- `input()` sans garde `EOFError` → `pause_console()` centralisé
- `curses.COLS` dans `draw_help()` → `w` de `getmaxyx()` utilisé à la place

### Sécurité
- `getattr(self, f"action_{name}")` protégé par whitelist vérifiée dès le chargement
- `_save_config()` non atomique → `atomic_write()` partagé
- Templates validés à l'import via `_assert_templates_valid()`

---

## [0.9.0] — 2025-XX-XX

### Ajouté
- Profils d'environnement (beta)
- Merge `.devmenu.local.json` (beta)
- Mode `--ci` (beta)
- Hot-reload, historique, sous-menus dynamiques

---

## [0.8.0] — 2025-XX-XX

### Ajouté
- Hot-reload automatique
- Variables d'env par item
- Historique des exécutions
- Sous-menus dynamiques (`auto:git`, `auto:scripts`, `auto:make`, `auto:docker`)

---

## [0.7.0] — 2025-XX-XX

### Corrigé
- Injection shell (`shell=False` + `shlex.split()`)
- RCE via action JSON (whitelist)
- `curses.initscr()` manuel supprimé
- Écriture config atomique
- Double `load_config()` supprimé
- Busy-loop terminal trop petit
- Validation complète des items JSON

---

## [0.6.0] — 2025-XX-XX

### Ajouté
- Version initiale publique
- Navigation TUI curses
- i18n fr/en
- Thème centralisé
- Cross-platform Windows/Linux/macOS

[1.0.0]: https://github.com/gotoo77/devmenu/tree/v1.0.0
