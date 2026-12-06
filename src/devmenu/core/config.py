"""
devmenu.core.config
--------------------
Chargement, merge, validation et persistance de la configuration.

Responsabilites :
  - Lire les fichiers JSON
  - Merger base + local
  - Valider via les modeles
  - Filtrer les items selon 'platforms'
  - Ecrire de facon atomique

Ce module ne fait PAS de sys.exit(), ne lance PAS de wizard,
n'affiche PAS de messages UI. Il leve des exceptions.
"""

from __future__ import annotations

import json
import os
import platform
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Any

from devmenu.core.constants import CONFIG_FILE, DEFAULT_I18N
from devmenu.core.exceptions import (
    ConfigNotFoundError,
    ConfigParseError,
    ConfigValidationError,
)
from devmenu.core.models import DevMenuConfig

JSONDict = dict[str, Any]

# ── I/O bas niveau ────────────────────────────────────────────────────────


def atomic_write(path: Path, data: str, *, newline: str | None = None) -> None:
    """Ecriture atomique : ecrit dans un fichier temporaire, puis os.replace()."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp", prefix=f".{path.name}_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline=newline) as f:
            f.write(data)

        Path(tmp).replace(path)

    except Exception:
        with suppress(OSError):
            Path(tmp).unlink()
        raise


def read_json_file(path: Path) -> dict[str, Any]:
    """Lit et parse un fichier JSON. Leve ConfigParseError ou ConfigNotFoundError."""
    if not path.exists():
        raise ConfigNotFoundError(f"Fichier introuvable : {path}")
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ConfigValidationError(f"La racine JSON de {path} doit être un objet {{}}.")
        return data
    except json.JSONDecodeError as e:
        raise ConfigParseError(
            f"Syntaxe JSON invalide dans {path}",
            path=str(path),
            lineno=e.lineno,
            colno=e.colno,
        ) from e
    except OSError as e:
        raise ConfigValidationError(f"Impossible de lire {path} : {e}") from e


def extract_error_context(path: Path, lineno: int, window: int = 2) -> str:
    """Retourne les lignes autour d'une erreur JSON pour affichage diagnostique."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        start = max(lineno - window - 1, 0)
        end = min(lineno + window, len(lines))
        return "\n".join(
            f"{'>> ' if i == lineno - 1 else '   '}{i + 1:03d}: {lines[i]}"
            for i in range(start, end)
        )
    except Exception:
        return ""


# ── Merge ─────────────────────────────────────────────────────────────────


def deep_merge(base: JSONDict, override: JSONDict) -> JSONDict:
    """
    Merge recursif : les valeurs de 'override' ecrasent celles de 'base'.
    Les dict sont merges recursivement. Les listes sont remplacees.
    """
    result: JSONDict = dict(base)
    for k, v in override.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = deep_merge(result[k], v)
        else:
            result[k] = v
    return result


# ── Filtrage platforms ────────────────────────────────────────────────────


def _current_platform() -> str:
    """Retourne 'Windows', 'Linux' ou 'Darwin'."""
    return platform.system()


def _filter_platforms(
    config: DevMenuConfig,
    current_os: str | None = None,
) -> DevMenuConfig:
    """
    Retire des menus les items dont 'platforms' ne contient pas l'OS courant.
    Les items sans 'platforms' (liste vide) sont conserves sur tous les OS.
    """
    os_name = current_os or _current_platform()
    for menu in config.menus.values():
        menu.items = [
            item
            for item in menu.items
            if not item.platforms or any(p.lower() == os_name.lower() for p in item.platforms)
        ]
    return config


# ── Chargement principal ──────────────────────────────────────────────────


def load_raw(
    config_path: Path,
    local_path: Path | None = None,
) -> JSONDict:
    """Charge le JSON brut (base + local merge). Ne valide pas le contenu."""
    data = read_json_file(config_path)

    if local_path and local_path.exists():
        local = read_json_file(local_path)
        data = deep_merge(data, local)

    if "i18n" not in data:
        data["i18n"] = DEFAULT_I18N
    else:
        for lang, keys in DEFAULT_I18N.items():
            if lang not in data["i18n"]:
                data["i18n"][lang] = dict(keys)
            else:
                for k, v in keys.items():
                    data["i18n"][lang].setdefault(k, v)

    return data


def load_config(
    config_path: Path | str = CONFIG_FILE,
    local_path: Path | str | None = None,
    current_os: str | None = None,
) -> DevMenuConfig:
    """
    Point d'entree principal.
    Charge, merge, valide, filtre par OS et retourne un DevMenuConfig type.

    current_os : injectable pour les tests (defaut : platform.system())

    Leve :
      ConfigNotFoundError    -- fichier absent
      ConfigParseError       -- JSON invalide
      ConfigValidationError  -- contenu invalide
    """
    cfg = Path(config_path)

    if local_path is None:
        stem = cfg.stem
        loc = cfg.parent / f"{stem}.local{cfg.suffix}"
    else:
        loc = Path(local_path)

    raw = load_raw(cfg, loc if loc.exists() else None)

    try:
        result = DevMenuConfig.from_dict(raw)
        return _filter_platforms(result, current_os)
    except ConfigValidationError:
        raise
    except Exception as e:
        raise ConfigValidationError(f"Erreur inattendue lors de la validation : {e}") from e


def save_config(cfg: DevMenuConfig, path: Path) -> None:
    """Serialise et sauvegarde la config de facon atomique."""
    atomic_write(path, json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2) + "\n")


# ── Validation standalone ─────────────────────────────────────────────────


def validate_config_file(
    config_path: Path | str = CONFIG_FILE,
    local_path: Path | str | None = None,
) -> list[str]:
    """
    Valide la configuration et retourne une liste d'erreurs (vide = OK).
    Ne leve pas d'exception.
    """
    errors: list[str] = []
    try:
        load_config(config_path, local_path)
    except ConfigValidationError as e:
        errors.extend(e.errors or [str(e)])
    except ConfigParseError as e:
        errors.append(str(e))
    except ConfigNotFoundError as e:
        errors.append(str(e))
    except Exception as e:
        errors.append(f"Erreur inattendue : {e}")
    return errors


def dump_effective_config(
    config_path: Path | str = CONFIG_FILE,
    local_path: Path | str | None = None,
) -> str:
    """Retourne la config effective (base mergee + local) en JSON formate."""
    cfg = Path(config_path)
    if local_path is None:
        stem = cfg.stem
        loc = cfg.parent / f"{stem}.local{cfg.suffix}"
    else:
        loc = Path(local_path)
    raw = load_raw(cfg, loc if loc.exists() else None)
    return json.dumps(raw, ensure_ascii=False, indent=2)
