"""Versioned trusted registry and strictly presentation-only browser data."""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from devmenu.core.config import atomic_write

MAX_CONFIG = 65536
MAX_SERVICES = 32
PRESENTATION = {"name": 200, "description": 1000, "category": 100, "icon": 32}
MAX_TAGS = 16
MAX_TAG_LENGTH = 48


class ConfigError(ValueError):
    """Invalid local configuration or rejected browser presentation."""


def config_directory() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    if not base.is_absolute():
        raise ConfigError("XDG_CONFIG_HOME doit être absolu.")
    return base / "devmenu-hub"


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ConfigError("Clé JSON dupliquée.")
        result[key] = value
    return result


def decode_json(raw: bytes) -> Any:
    if len(raw) > MAX_CONFIG:
        raise ConfigError("JSON trop volumineux (64 Kio maximum).")
    try:
        return json.loads(raw, object_pairs_hook=_unique_pairs)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise ConfigError("JSON invalide ou clés dupliquées.") from error


def read_json(path: Path) -> Any:
    try:
        with path.open("rb") as stream:
            return decode_json(stream.read(MAX_CONFIG + 1))
    except OSError as error:
        raise ConfigError(f"Impossible de lire {path.name}.") from error


def _object(data: Any, keys: set[str]) -> dict[str, Any]:
    if not isinstance(data, dict) or set(data) != keys:
        raise ConfigError("Champs manquants ou inconnus.")
    return data


def _text(value: Any, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ConfigError(f"Texte requis, de 1 à {maximum} caractères.")
    if any(ord(char) < 32 for char in value):
        raise ConfigError("Caractères de contrôle interdits.")
    try:
        value.encode("utf-8")
    except UnicodeError as error:
        raise ConfigError("Texte Unicode invalide.") from error
    return value


def _absolute(value: Any) -> Path:
    text = _text(value, 4096)
    path = Path(text)
    if not path.is_absolute():
        raise ConfigError("Chemin absolu requis dans le registre.")
    return path


def _versioned(data: Any, key: str) -> list[Any]:
    obj = _object(data, {"schema_version", key})
    if type(obj["schema_version"]) is not int or obj["schema_version"] != 1:
        raise ConfigError("schema_version doit être 1.")
    values = obj[key]
    if not isinstance(values, list) or len(values) > MAX_SERVICES:
        raise ConfigError("Liste invalide (32 entrées maximum).")
    return values


@dataclass(frozen=True)
class Service:
    id: str
    backend: str
    url: str
    presentation: dict[str, str]
    unit: str = ""
    cwd: Path = Path("/")
    uv: Path = Path("/usr/bin/uv")
    data_dir: Path = Path("/")
    tags: tuple[str, ...] = ()
    executable: str = ""
    working_directory: str = ""


def _tags(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or len(value) > MAX_TAGS:
        raise ConfigError("tags doit être une liste de 16 textes maximum.")
    result: list[str] = []
    seen: set[str] = set()
    for raw in value:
        tag = " ".join(_text(raw, MAX_TAG_LENGTH).split())
        key = tag.casefold()
        if key not in seen:
            result.append(tag)
            seen.add(key)
    return tuple(result)


def _native_path(value: Any) -> str:
    path = _text(value, 4096)
    if not re.fullmatch(r"/mnt/[a-z]/[^/]+(?:/[^/]+)*", path):
        raise ConfigError("Chemin WSL absolu sous /mnt requis.")
    if any(
        part in (".", "..") or part.endswith((".", " ")) or re.search(r'[\\:*?"<>|]', part)
        for part in path.split("/")[3:]
    ):
        raise ConfigError("Chemin Windows invalide ou ambigu.")
    return path


def parse_registry(data: Any) -> dict[str, Service]:
    result: dict[str, Service] = {}
    for raw in _versioned(data, "services"):
        if not isinstance(raw, dict):
            raise ConfigError("Définition de service invalide.")
        backend = raw.get("backend")
        if backend not in ("systemd", "yt-transcript", "native-windows"):
            raise ConfigError("Backend inconnu.")
        if backend == "native-windows":
            extra = {"executable", "working_directory"}
        elif backend == "systemd":
            extra = {"url", "unit"}
        else:
            extra = {"url", "cwd", "uv", "data_dir"}
        optional = {"tags"} if "tags" in raw else set()
        obj = _object(raw, {"id", "backend", *PRESENTATION, *extra, *optional})
        tags = _tags(obj.get("tags", []))
        sid = _text(obj["id"], 64)
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", sid) or sid in result:
            raise ConfigError("Identifiant invalide ou dupliqué.")
        if backend == "native-windows":
            executable = _native_path(obj["executable"])
            working_directory = _native_path(obj["working_directory"])

            if not executable.lower().endswith(".exe"):
                raise ConfigError("Executable Windows .exe requis.")

            if any(
                other.backend == backend and other.executable.casefold() == executable.casefold()
                for other in result.values()
            ):
                raise ConfigError("Executable natif deja enregistre.")

            presentation = {key: _text(obj[key], limit) for key, limit in PRESENTATION.items()}

            result[sid] = Service(
                sid,
                backend,
                "",
                presentation,
                tags=tags,
                executable=executable,
                working_directory=working_directory,
            )
            continue

        url = _text(obj["url"], 128)
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError as error:
            raise ConfigError("URL loopback HTTP invalide.") from error
        if (
            parts.scheme != "http"
            or parts.hostname != "127.0.0.1"
            or not port
            or url != f"http://127.0.0.1:{port}"
        ):
            raise ConfigError("URL attendue : http://127.0.0.1:PORT, sans chemin.")
        presentation = {key: _text(obj[key], limit) for key, limit in PRESENTATION.items()}
        if backend == "systemd":
            unit = _text(obj["unit"], 128)
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*\.service", unit):
                raise ConfigError("Nom d'unité systemd invalide.")
            service = Service(sid, backend, url, presentation, unit=unit, tags=tags)
        else:
            service = Service(
                sid,
                backend,
                url,
                presentation,
                cwd=_absolute(obj["cwd"]),
                uv=_absolute(obj["uv"]),
                data_dir=_absolute(obj["data_dir"]),
                tags=tags,
            )
        result[sid] = service
    return result


class Store:
    def __init__(self, directory: Path) -> None:
        self.cards_path = directory / "cards.json"
        self.services = parse_registry(read_json(directory / "services.json"))
        self.lock = threading.Lock()
        self.cards()  # Fail closed on existing invalid data, even before first request.

    def catalog(self) -> list[dict[str, Any]]:
        return [
            {
                "service_id": s.id,
                "url": s.url or None,
                **s.presentation,
                "tags": list(s.tags),
                **({"backend": s.backend} if s.backend == "native-windows" else {}),
            }
            for s in self.services.values()
        ]

    def _validate_cards(self, data: Any) -> list[dict[str, Any]]:
        cards: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw in _versioned(data, "cards"):
            optional = (
                {"personal_tags"} if isinstance(raw, dict) and "personal_tags" in raw else set()
            )
            obj = _object(raw, {"service_id", "order", *PRESENTATION, *optional})
            sid = _text(obj["service_id"], 64)
            if sid not in self.services or sid in seen:
                raise ConfigError("Service inconnu ou carte dupliquée.")
            order = obj["order"]
            if type(order) is not int or not 0 <= order <= 9999:
                raise ConfigError("Ordre entier requis entre 0 et 9999.")
            cards.append(
                {
                    "service_id": sid,
                    "order": order,
                    **{key: _text(obj[key], limit) for key, limit in PRESENTATION.items()},
                }
            )
            if "personal_tags" in obj:
                cards[-1]["personal_tags"] = list(_tags(obj["personal_tags"]))
            seen.add(sid)
        return sorted(cards, key=lambda card: (card["order"], card["service_id"]))

    def cards(self) -> list[dict[str, Any]]:
        if not self.cards_path.exists():
            return [
                {"service_id": s.id, "order": i, **s.presentation}
                for i, s in enumerate(self.services.values())
            ]
        return self._validate_cards(read_json(self.cards_path))

    def save_cards(self, data: Any) -> None:
        with self.lock:
            self.cards()  # Never overwrite an invalid file, including external edits.
            cards = self._validate_cards(data)
            serialized = (
                json.dumps({"schema_version": 1, "cards": cards}, ensure_ascii=False, indent=2)
                + "\n"
            )
            if len(serialized.encode()) > MAX_CONFIG:
                raise ConfigError("Configuration trop volumineuse.")
            atomic_write(self.cards_path, serialized)


def install_file(path: Path, content: str) -> bool:
    """Explicit create-only install. Existing identical content is a no-op."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as stream:
            stream.write(content)
        path.chmod(0o600)
        return True
    except FileExistsError:
        if path.read_text(encoding="utf-8") != content:
            raise ConfigError(
                f"{path} existe et diffère ; modification locale explicite requise."
            ) from None
        return False
