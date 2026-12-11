# Changelog

Toutes les modifications notables sont documentées ici.
Format : [Keep a Changelog](https://keepachangelog.com/fr/1.0.0/)
Versioning : [Semantic Versioning](https://semver.org/lang/fr/)

Note historique : le portail DevMenu Hub a été introduit après v1.0.0 par [P0.1 (#1)](https://github.com/gotoo77/devmenu/commit/f542bedf72fdef22ab7b0ba123923f3dd2ce0078). Ce commit historique non conventionnel ne figure pas dans les entrées générées automatiquement. Les anciennes sections ci-dessous sont conservées comme archives.

- - -
## [v1.2.0](https://github.com/gotoo77/devmenu/compare/e3b067b10b6538f2ff99f1a9afae844686b47a80..v1.2.0) - 2026-12-11
#### Features
- (**hub**) show Vid2Txt source, build and process identity on demand (#16) - ([74fe0ed](https://github.com/gotoo77/devmenu/commit/74fe0ede756a1ebe84b1c1b17663e69fe74e3e63)) - gotoo
- (**hub**) simplify cards and preserve observations during disconnects (#15) - ([be96c93](https://github.com/gotoo77/devmenu/commit/be96c93f102e2d2a2a4e4d9b0b1aa3c3a55958f0)) - gotoo

- - -

## [v1.1.0](https://github.com/gotoo77/devmenu/compare/f542bedf72fdef22ab7b0ba123923f3dd2ce0078..v1.1.0) - 2026-12-11
#### Features
- (**build**) expose runtime version and build provenance (#13) - ([3a500e2](https://github.com/gotoo77/devmenu/commit/3a500e243719f6d3c1ae76d00dd40c3578413d38)) - gotoo
- (**hub**) support persistent systemd supervision (#7) - ([ce974ff](https://github.com/gotoo77/devmenu/commit/ce974ffdde920c594ca18743e36f720dd12025e0)) - gotoo
- (**hub**) native Windows application support (#4) - ([08ad717](https://github.com/gotoo77/devmenu/commit/08ad717c86bdecd82838a1182a57c3279301e050)) - gotoo
- (**hub**) add application manifests and extensible catalog (#2) - ([249f132](https://github.com/gotoo77/devmenu/commit/249f132728a680d75858e2081ab2d06dce75b4dd)) - gotoo
- introduce visual identity and improve TUI readability (#11) - ([72aa7f5](https://github.com/gotoo77/devmenu/commit/72aa7f59e72b6f15933289b3e0ee80ecb65fe1cf)) - gotoo
#### Bug Fixes
- (**hub**) bound read client lifecycle and shutdown (Jankul audit) (#6) - ([a37ec41](https://github.com/gotoo77/devmenu/commit/a37ec413d3b32479827a356696fbc3adc336fcf6)) - gotoo
- (**hub**) handle disconnected HTTP clients (#3) - ([acec290](https://github.com/gotoo77/devmenu/commit/acec2902f75620cac80cd9eef6e5ed280d71fafb)) - gotoo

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
