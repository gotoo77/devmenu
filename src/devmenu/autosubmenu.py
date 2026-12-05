"""
devmenu.autosubmenu
--------------------
Génération dynamique d'items de menu à partir de l'environnement projet.

Specs supportées :
  auto:git      — branches git locales
  auto:scripts  — scripts package.json
  auto:make     — cibles Makefile
  auto:docker   — services docker-compose

Chaque générateur retourne une list[MenuItem] prête à l'emploi,
ou une liste de fallback avec un message d'erreur si la ressource est indisponible.
Jamais d'exception levée vers l'appelant.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from devmenu.core.models import MenuItem

# ── Helpers internes ──────────────────────────────────────────────────────

_KEYS = "abcdefghilmnoprstuvwxyz1234567890"


def _exit_item() -> MenuItem:
    return MenuItem(label="Retour", icon="🚪", key="x", action="exit")


def _fallback(msg: str) -> list[MenuItem]:
    return [
        MenuItem(label=msg, icon="ℹ️", key="x", action="exit"),
    ]


def _run(args: list[str], timeout: int = 5) -> str | None:
    """Lance un subprocess et retourne stdout, ou None en cas d'erreur."""
    try:
        r = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return r.stdout if r.returncode == 0 else None
    except Exception:
        return None


# ════════════════════════════════════════════════════════════
# Générateurs
# ════════════════════════════════════════════════════════════


def _git_branches() -> list[MenuItem]:
    out = _run(["git", "branch", "--format=%(refname:short)"])
    if out is None:
        return _fallback("git indisponible")

    branches = [b.strip() for b in out.splitlines() if b.strip()]
    if not branches:
        return _fallback("Aucune branche trouvée")

    items: list[MenuItem] = []
    for i, b in enumerate(branches[: len(_KEYS) - 1]):
        icon = "⭐" if b in ("main", "master") else "🌿"
        items.append(
            MenuItem(
                label=b,
                icon=icon,
                key=_KEYS[i],
                command=f"git checkout {b}",
                desc=f"Basculer → {b}",
            )
        )
    items.append(_exit_item())
    return items


def _npm_scripts() -> list[MenuItem]:
    pkg = Path("package.json")
    if not pkg.exists():
        return _fallback("package.json introuvable")

    try:
        scripts: dict[str, str] = json.loads(pkg.read_text(encoding="utf-8")).get("scripts", {})
    except Exception:
        return _fallback("Erreur lecture package.json")

    if not scripts:
        return _fallback("Aucun script trouvé")

    icon_map: dict[str, str] = {
        "build": "🔨",
        "dev": "🚀",
        "test": "🧪",
        "lint": "🔍",
        "start": "▶️",
        "clean": "🧹",
        "typecheck": "🔠",
        "deploy": "🚢",
        "format": "✨",
    }
    items: list[MenuItem] = []
    for i, (name, cmd) in enumerate(list(scripts.items())[: len(_KEYS) - 1]):
        items.append(
            MenuItem(
                label=name,
                icon=icon_map.get(name, "📦"),
                key=_KEYS[i],
                command=f"npm run {name}",
                desc=cmd,
            )
        )
    items.append(_exit_item())
    return items


def _make_targets() -> list[MenuItem]:
    makefile = next(
        (p for p in (Path("Makefile"), Path("makefile"), Path("GNUmakefile")) if p.exists()),
        None,
    )
    if not makefile:
        return _fallback("Makefile introuvable")

    try:
        targets: list[str] = []
        for line in makefile.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([a-zA-Z0-9_-]+)\s*:", line)
            if m and not m.group(1).startswith("."):
                targets.append(m.group(1))
    except Exception:
        return _fallback("Erreur lecture Makefile")

    if not targets:
        return _fallback("Aucune cible trouvée")

    items: list[MenuItem] = [
        MenuItem(
            label=t,
            icon="⚙️",
            key=_KEYS[i],
            command=f"make {t}",
            desc=f"make {t}",
        )
        for i, t in enumerate(targets[: len(_KEYS) - 1])
    ]
    items.append(_exit_item())
    return items


def _docker_compose() -> list[MenuItem]:
    compose = next(
        (
            p
            for p in (
                Path("docker-compose.yml"),
                Path("docker-compose.yaml"),
                Path("compose.yml"),
                Path("compose.yaml"),
            )
            if p.exists()
        ),
        None,
    )
    if not compose:
        return _fallback("docker-compose introuvable")

    try:
        services = list(
            dict.fromkeys(
                re.findall(
                    r"^ {2}([a-zA-Z0-9_-]+)\s*:",
                    compose.read_text(encoding="utf-8"),
                    re.MULTILINE,
                )
            )
        )
    except Exception:
        return _fallback("Erreur lecture compose")

    if not services:
        return _fallback("Aucun service trouvé")

    ops = [
        ("up -d", "🐳", "Start"),
        ("down", "🛑", "Stop"),
        ("logs -f", "📜", "Logs"),
        ("restart", "🔄", "Restart"),
    ]
    items: list[MenuItem] = []
    i = 0
    for svc in services[:6]:
        for cmd, icon, verb in ops:
            if i >= len(_KEYS) - 1:
                break
            items.append(
                MenuItem(
                    label=f"{verb} {svc}",
                    icon=icon,
                    key=_KEYS[i],
                    command=f"docker compose {cmd} {svc}",
                )
            )
            i += 1

    items.append(_exit_item())
    return items


# ════════════════════════════════════════════════════════════
# Point d'entrée public
# ════════════════════════════════════════════════════════════

_GENERATORS = {
    "auto:git": _git_branches,
    "auto:scripts": _npm_scripts,
    "auto:make": _make_targets,
    "auto:docker": _docker_compose,
}


def generate(spec: str) -> list[MenuItem] | None:
    """
    Génère les items pour une spec auto-submenu.
    Retourne None si la spec n'est pas reconnue (pas un auto-submenu).
    Retourne toujours une liste non-vide si la spec est reconnue.
    """
    gen = _GENERATORS.get(spec)
    return gen() if gen is not None else None


def is_auto_spec(spec: str) -> bool:
    return spec in _GENERATORS
