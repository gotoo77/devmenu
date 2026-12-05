"""
devmenu.core.constants
----------------------
Source de vérité unique pour toutes les constantes partagées
entre devmenu.py, devmenu_wizard.py et les tests.
"""

from __future__ import annotations

from typing import Any  # ✅ ici

# ── Templates wizard ──────────────────────────────────────────────────────
# Définis ici pour être partagés entre wizard.py et les tests.
# Les clés "k" et "j" sont interdites (RESERVED_KEYS) — vérifiées à l'init.
WizardItem = dict[str, Any]

WIZARD_TEMPLATES: dict[str, list[WizardItem]] = {
    "cpp": [
        {
            "label": "Build Debug",
            "icon": "🔨",
            "key": "d",
            "command": "cmake -B build-debug -DCMAKE_BUILD_TYPE=Debug && cmake --build build-debug",
            "desc": "Compilation mode debug",
        },
        {
            "label": "Build Release",
            "icon": "🚀",
            "key": "r",
            "command": "cmake -B build-release -DCMAKE_BUILD_TYPE=Release && cmake --build build-release",
            "desc": "Compilation optimisée",
        },
        {
            "label": "Tests",
            "icon": "🧪",
            "key": "t",
            "command": "cd build-debug && ctest --output-on-failure",
        },
        {"label": "Clean", "icon": "🧹", "key": "c", "command": "rm -rf build-debug build-release"},
        {"label": "Make targets", "icon": "⚙️", "key": "m", "submenu": "auto:make"},
        {"label": "Git branches", "icon": "🌿", "key": "g", "submenu": "auto:git"},
        {"label": "Historique", "icon": "🕘", "key": "h", "action": "history"},
        {"label": "Infos", "icon": "ℹ️", "key": "i", "action": "info"},
        {"label": "Quitter", "icon": "🚪", "key": "x", "action": "exit"},
    ],
    "node": [
        {"label": "Scripts npm", "icon": "📦", "key": "s", "submenu": "auto:scripts"},
        {"label": "Install", "icon": "📦", "key": "i", "command": "npm install"},
        {
            "label": "Dev",
            "icon": "🚀",
            "key": "d",
            "command": "npm run dev",
            "env": {"NODE_ENV": "development"},
        },
        {
            "label": "Build",
            "icon": "🔨",
            "key": "b",
            "command": "npm run build",
            "env": {"NODE_ENV": "production"},
        },
        {"label": "Tests", "icon": "🧪", "key": "t", "command": "npm test"},
        {"label": "Docker", "icon": "🐳", "key": "o", "submenu": "auto:docker"},
        {"label": "Git branches", "icon": "🌿", "key": "g", "submenu": "auto:git"},
        {"label": "Historique", "icon": "🕘", "key": "h", "action": "history"},
        {"label": "Quitter", "icon": "🚪", "key": "x", "action": "exit"},
    ],
    "ts": [
        {"label": "Scripts npm", "icon": "📦", "key": "s", "submenu": "auto:scripts"},
        {
            "label": "Dev",
            "icon": "🚀",
            "key": "d",
            "command": "npm run dev",
            "env": {"NODE_ENV": "development"},
        },
        {"label": "Build", "icon": "🔨", "key": "b", "command": "npm run build"},
        {"label": "Typecheck", "icon": "🔠", "key": "c", "command": "npx tsc --noEmit"},
        {"label": "Tests", "icon": "🧪", "key": "t", "command": "npm test"},
        {"label": "Git branches", "icon": "🌿", "key": "g", "submenu": "auto:git"},
        {"label": "Historique", "icon": "🕘", "key": "h", "action": "history"},
        {"label": "Quitter", "icon": "🚪", "key": "x", "action": "exit"},
    ],
    "rust": [
        {"label": "Build Debug", "icon": "🔨", "key": "d", "command": "cargo build"},
        {
            "label": "Build Release",
            "icon": "🚀",
            "key": "r",
            "command": "cargo build --release",
            "env": {"RUSTFLAGS": "-C opt-level=3"},
        },
        {"label": "Tests", "icon": "🧪", "key": "t", "command": "cargo test"},
        {"label": "Clippy", "icon": "🔍", "key": "l", "command": "cargo clippy"},
        {"label": "Clean", "icon": "🧹", "key": "c", "command": "cargo clean"},
        {"label": "Git branches", "icon": "🌿", "key": "g", "submenu": "auto:git"},
        {"label": "Historique", "icon": "🕘", "key": "h", "action": "history"},
        {"label": "Quitter", "icon": "🚪", "key": "x", "action": "exit"},
    ],
    "python": [
        {"label": "Install", "icon": "📦", "key": "i", "command": "make install"},
        {"label": "Run", "icon": "🚀", "key": "r", "command": "python -m build"},
        {"label": "Tests", "icon": "🧪", "key": "t", "command": "pytest"},
        {"label": "Lint", "icon": "🔍", "key": "l", "command": "ruff check"},
        {"label": "Git branches", "icon": "🌿", "key": "g", "submenu": "auto:git"},
        {"label": "Historique", "icon": "🕘", "key": "h", "action": "history"},
        {"label": "Quitter", "icon": "🚪", "key": "x", "action": "exit"},
    ],
    "go": [
        {"label": "Build", "icon": "🔨", "key": "b", "command": "go build ./..."},
        {"label": "Run", "icon": "🚀", "key": "r", "command": "go run main.go"},
        {"label": "Tests", "icon": "🧪", "key": "t", "command": "go test ./..."},
        {"label": "Vet", "icon": "🔍", "key": "v", "command": "go vet ./..."},
        {"label": "Docker", "icon": "🐳", "key": "o", "submenu": "auto:docker"},
        {"label": "Git branches", "icon": "🌿", "key": "g", "submenu": "auto:git"},
        {"label": "Historique", "icon": "🕘", "key": "h", "action": "history"},
        {"label": "Quitter", "icon": "🚪", "key": "x", "action": "exit"},
    ],
    "other": [
        {"label": "Commande 1", "icon": "🚀", "key": "a", "command": "echo hello"},
        {"label": "Git branches", "icon": "🌿", "key": "g", "submenu": "auto:git"},
        {"label": "Historique", "icon": "🕘", "key": "h", "action": "history"},
        {"label": "Quitter", "icon": "🚪", "key": "x", "action": "exit"},
    ],
}
# ── Fichiers runtime ──────────────────────────────────────────────────────
CONFIG_FILE = ".devmenu.json"
LOCAL_CONFIG_FILE = ".devmenu.local.json"
HISTORY_FILE = ".devmenu_history.json"
PROFILE_STATE_FILE = ".devmenu_profile"

# ── Limites ───────────────────────────────────────────────────────────────
HISTORY_MAX = 50
SUBPROCESS_TIMEOUT = 600  # secondes
POLL_INTERVAL = 1.5  # secondes entre deux polls hot-reload
MIN_TERMINAL_H = 20
MIN_TERMINAL_W = 80

# ── Sécurité / validation ─────────────────────────────────────────────────
ALLOWED_ACTIONS: frozenset[str] = frozenset(
    {
        "exit",
        "switch_language",
        "info",
        "history",
        "switch_profile",
    }
)

# Clés de navigation réservées — ne peuvent pas être assignées à un item
RESERVED_KEYS: frozenset[str] = frozenset({"j", "k"})

# Types de projet reconnus (utilisés dans les templates du wizard)
PROJ_TYPES: tuple[str, ...] = ("cpp", "node", "ts", "rust", "python", "go", "other")

# Sous-menus dynamiques reconnus
AUTO_SUBMENU_SPECS: tuple[str, ...] = (
    "auto:git",
    "auto:scripts",
    "auto:make",
    "auto:docker",
)

# ── Codes de sortie normalisés ────────────────────────────────────────────
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_BAD_ARGS = 2
EXIT_TIMEOUT = 124
EXIT_INTERRUPTED = 130

# ── i18n par défaut (embarquées — surchargeable dans le JSON) ─────────────
DEFAULT_I18N: dict[str, dict[str, str]] = {
    "fr": {
        "HELP": "↑↓ naviguer  |  Entrée/→ sélectionner  |  ESC/← retour  |  raccourci direct",
        "HELP_PROFILE": "  |  p profil",
        "QUIT": "À bientôt !",
        "SUCCESS": "Commande terminée avec succès.",
        "FAILURE": "Échec (code {code}).",
        "PRESS_ENTER": "Appuyez sur Entrée pour revenir au menu",
        "TOO_SMALL": "Terminal trop petit (min 80×20). Agrandissez la fenêtre.",
        "PS_ADAPT": "Adaptation PowerShell détectée.",
        "POWER_ERR": "PowerShell introuvable.",
        "CONFIRM_YES": "Entrée / o → Confirmer",
        "CONFIRM_NO": "Autre       → Annuler",
    },
    "en": {
        "HELP": "↑↓ navigate  |  Enter/→ select  |  ESC/← back  |  shortcut key",
        "HELP_PROFILE": "  |  p profile",
        "QUIT": "Goodbye!",
        "SUCCESS": "Command completed successfully.",
        "FAILURE": "Failed (code {code}).",
        "PRESS_ENTER": "Press Enter to return to menu",
        "TOO_SMALL": "Terminal too small (min 80×20). Please resize.",
        "PS_ADAPT": "PowerShell adaptation detected.",
        "POWER_ERR": "PowerShell not found.",
        "CONFIRM_YES": "Enter / y → Confirm",
        "CONFIRM_NO": "Other     → Cancel",
    },
}


def _assert_templates_valid() -> None:
    """Vérifie à l'import que les templates ne contiennent pas de clés réservées."""
    for tname, items in WIZARD_TEMPLATES.items():
        seen: set[str] = set()
        for item in items:
            k = item.get("key", "").lower()
            assert k not in RESERVED_KEYS, (
                f"Template '{tname}' : clé réservée '{k}' dans item '{item.get('label')}'"
            )
            assert k not in seen, f"Template '{tname}' : clé dupliquée '{k}'"
            seen.add(k)


_assert_templates_valid()
