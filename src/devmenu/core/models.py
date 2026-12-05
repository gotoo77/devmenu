"""
devmenu.core.models
--------------------
Modèles de données typés (dataclasses).
Toute la logique manipule ces objets — plus de dict nus.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from devmenu.core.constants import ALLOWED_ACTIONS, RESERVED_KEYS
from devmenu.core.exceptions import ConfigValidationError

# Les from_dict reçoivent le JSON hétérogène avant validation des modèles :
# Any reste limité aux valeurs de cette frontière de désérialisation.

# ── Item de menu ──────────────────────────────────────────────────────────


@dataclass
class MenuItem:
    """
    Un item de menu. Exactement l'un de command/action/submenu doit être défini.
    """

    label: str
    icon: str
    key: str  # 1 caractère, non réservé

    # Exactement un de ces trois
    command: str | None = None
    action: str | None = None
    submenu: str | None = None

    # Optionnels
    desc: str | None = None
    env: dict[str, str] = field(default_factory=dict)
    cwd: str | None = None  # répertoire d'exécution
    confirm: bool = False  # confirmation avant exec
    platforms: list[str] = field(default_factory=list)  # [] = tous OS

    # Commandes structurées (priorité sur 'command' si présentes)
    # argv     : ["cmake", "-B", "build"]           — un seul process, shell=False garanti
    # commands : [["cmake","-B","build"],["cmake","--build","build"]]  — séquence
    argv: list[str] = field(default_factory=list)
    commands: list[list[str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        errors: list[str] = []

        if not self.label:
            errors.append("'label' ne peut pas être vide.")
        if not self.icon:
            errors.append("'icon' ne peut pas être vide.")
        if not self.key or len(self.key) != 1:
            errors.append(f"'key' doit être un caractère unique (reçu : {self.key!r}).")
        elif self.key.lower() in RESERVED_KEYS:
            errors.append(f"'key' = '{self.key}' est réservée à la navigation.")

        defined = sum(x is not None for x in (self.command, self.action, self.submenu))
        has_structured = bool(self.argv or self.commands)
        if defined == 0 and not has_structured:
            errors.append(
                "Ni 'command', ni 'action', ni 'submenu', ni 'argv', ni 'commands' défini."
            )
        if defined > 1:
            errors.append("Un seul de 'command', 'action', 'submenu' doit être défini.")
        if self.argv and self.command:
            errors.append("'argv' et 'command' sont mutuellement exclusifs.")
        if self.commands and self.command:
            errors.append("'commands' et 'command' sont mutuellement exclusifs.")
        if self.argv and self.commands:
            errors.append("'argv' et 'commands' sont mutuellement exclusifs.")
        if self.argv and not all(isinstance(a, str) for a in self.argv):
            errors.append("'argv' : tous les elements doivent etre des strings.")
        if self.commands:
            for i, cmd in enumerate(self.commands):
                if not isinstance(cmd, list) or not cmd:
                    errors.append(f"'commands[{i}]' doit etre une liste non vide.")
                elif not all(isinstance(a, str) for a in cmd):
                    errors.append(f"'commands[{i}]' : tous les elements doivent etre des strings.")

        if self.action is not None and self.action not in ALLOWED_ACTIONS:
            errors.append(
                f"Action '{self.action}' non autorisée. "
                f"Valeurs acceptées : {', '.join(sorted(ALLOWED_ACTIONS))}."
            )
        if self.command is not None and not self.command.strip():
            errors.append("'command' ne peut pas être une chaîne vide.")
        if self.submenu is not None and not self.submenu.strip():
            errors.append("'submenu' ne peut pas être une chaîne vide.")
        if not isinstance(self.env, dict):
            errors.append("'env' doit être un objet clé/valeur.")
        if self.cwd is not None and not self.cwd.strip():
            errors.append("'cwd' ne peut pas être une chaîne vide.")
        # argv et commands sont mutuellement exclusifs avec command
        if self.argv and self.command:
            errors.append("'argv' et 'command' sont mutuellement exclusifs.")
        if self.commands and self.command:
            errors.append("'commands' et 'command' sont mutuellement exclusifs.")
        if self.argv and self.commands:
            errors.append("'argv' et 'commands' sont mutuellement exclusifs.")
        if self.argv and not isinstance(self.argv, list):
            errors.append("'argv' doit être une liste de strings.")
        if self.argv and not all(isinstance(a, str) for a in self.argv):
            errors.append("'argv' : tous les éléments doivent être des strings.")
        if self.commands:
            if not isinstance(self.commands, list):
                errors.append("'commands' doit être une liste de listes.")
            else:
                for i, cmd in enumerate(self.commands):
                    if not isinstance(cmd, list) or not cmd:
                        errors.append(f"'commands[{i}]' doit être une liste non vide.")
                    elif not all(isinstance(a, str) for a in cmd):
                        errors.append(
                            f"'commands[{i}]' : tous les éléments doivent être des strings."
                        )

        if errors:
            raise ConfigValidationError(f"Item '{self.label}' invalide.", errors=errors)

    @property
    def item_type(self) -> Literal["command", "action", "submenu"]:
        if self.command is not None or self.argv or self.commands:
            return "command"
        if self.action is not None:
            return "action"
        return "submenu"

    @property
    def has_executable(self) -> bool:
        """True si l'item peut être exécuté (command, argv ou commands défini)."""
        return bool(self.command or self.argv or self.commands)

    @property
    def is_auto_submenu(self) -> bool:
        return self.submenu is not None and self.submenu.startswith("auto:")

    def effective_cwd(self, base: Path) -> Path:
        """Retourne le répertoire d'exécution effectif."""
        if self.cwd:
            p = Path(self.cwd)
            return p if p.is_absolute() else base / p
        return base

    def to_dict(self) -> dict[str, Any]:
        """Sérialise vers un dict JSON-compatible (champs optionnels omis si vides)."""
        d: dict[str, Any] = {"label": self.label, "icon": self.icon, "key": self.key}
        if self.command is not None:
            d["command"] = self.command
        if self.action is not None:
            d["action"] = self.action
        if self.submenu is not None:
            d["submenu"] = self.submenu
        if self.argv:
            d["argv"] = self.argv
        if self.commands:
            d["commands"] = self.commands
        if self.desc:
            d["desc"] = self.desc
        if self.env:
            d["env"] = self.env
        if self.cwd:
            d["cwd"] = self.cwd
        if self.confirm:
            d["confirm"] = self.confirm
        if self.platforms:
            d["platforms"] = self.platforms
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MenuItem:
        return cls(
            label=data["label"],
            icon=data["icon"],
            key=data["key"],
            command=data.get("command"),
            action=data.get("action"),
            submenu=data.get("submenu"),
            desc=data.get("desc"),
            env=dict(data.get("env") or {}),
            cwd=data.get("cwd"),
            confirm=bool(data.get("confirm", False)),
            platforms=list(data.get("platforms") or []),
            argv=list(data.get("argv") or []),
            commands=[list(c) for c in (data.get("commands") or [])],
        )


# ── Menu ──────────────────────────────────────────────────────────────────


@dataclass
class Menu:
    title: str
    items: list[MenuItem] = field(default_factory=list)

    def validate_keys(self) -> list[str]:
        """Retourne la liste des erreurs de raccourcis dupliqués."""
        seen: set[str] = set()
        errors: list[str] = []
        for item in self.items:
            k = item.key.lower()
            if k in seen:
                errors.append(f"Raccourci '{k}' dupliqué dans le menu '{self.title}'.")
            seen.add(k)
        return errors

    def to_dict(self) -> dict[str, Any]:
        return {"title": self.title, "items": [i.to_dict() for i in self.items]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Menu:
        return cls(
            title=data.get("title", ""),
            items=[MenuItem.from_dict(i) for i in data.get("items", [])],
        )


# ── Profil ────────────────────────────────────────────────────────────────


@dataclass
class Profile:
    name: str
    env: dict[str, str] = field(default_factory=dict)
    confirm: bool = False

    def to_dict(self) -> dict[str, dict[str, str] | bool]:
        d: dict[str, dict[str, str] | bool] = {"env": self.env}
        if self.confirm:
            d["confirm"] = True
        return d

    @classmethod
    def from_dict(cls, name: str, data: dict[str, Any]) -> Profile:
        if not isinstance(data, dict):
            raise ConfigValidationError(f"Profil '{name}' doit être un objet.")
        if "env" not in data:
            raise ConfigValidationError(f"Profil '{name}' : clé 'env' manquante.")
        if not isinstance(data["env"], dict):
            raise ConfigValidationError(f"Profil '{name}' : 'env' doit être un objet.")
        return cls(
            name=name,
            env=dict(data["env"]),
            confirm=bool(data.get("confirm", False)),
        )


# ── Config projet ─────────────────────────────────────────────────────────


@dataclass
class ProjectConfig:
    name: str
    type: str
    lang: str
    icon: str = "🧩"
    timeout: int = 600
    default_profile: str | None = None

    def __post_init__(self) -> None:
        errors: list[str] = []
        if not self.name:
            errors.append("'project.name' ne peut pas être vide.")
        if not self.type:
            errors.append("'project.type' ne peut pas être vide.")
        if not self.lang:
            errors.append("'project.lang' ne peut pas être vide.")
        if not isinstance(self.timeout, int) or self.timeout <= 0:
            errors.append("'project.timeout' doit être un entier > 0.")
        if errors:
            raise ConfigValidationError("Section 'project' invalide.", errors=errors)

    def to_dict(self) -> dict[str, str | int]:
        d: dict[str, str | int] = {
            "name": self.name,
            "type": self.type,
            "lang": self.lang,
            "icon": self.icon,
            "timeout": self.timeout,
        }
        if self.default_profile:
            d["default_profile"] = self.default_profile
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProjectConfig:
        errors: list[str] = []
        for f in ("name", "type", "lang"):
            if f not in data:
                errors.append(f"'project.{f}' manquant.")
        if errors:
            raise ConfigValidationError("Section 'project' invalide.", errors=errors)
        return cls(
            name=data["name"],
            type=data["type"],
            lang=data["lang"],
            icon=data.get("icon", "🧩"),
            timeout=int(data.get("timeout", 600)),
            default_profile=data.get("default_profile"),
        )


# ── Config complète ───────────────────────────────────────────────────────


@dataclass
class DevMenuConfig:
    project: ProjectConfig
    menus: dict[str, Menu] = field(default_factory=dict)
    profiles: dict[str, Profile] = field(default_factory=dict)
    i18n: dict[str, dict[str, str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if "main" not in self.menus:
            raise ConfigValidationError(
                "Menu 'main' manquant.", errors=["La clé 'menus.main' est obligatoire."]
            )
        # Vérification des raccourcis dupliqués dans chaque menu
        dup_errors: list[str] = []
        for menu in self.menus.values():
            dup_errors.extend(menu.validate_keys())
        if dup_errors:
            raise ConfigValidationError("Raccourcis dupliqués détectés.", errors=dup_errors)

    def to_dict(self) -> dict[str, dict[str, Any]]:
        d: dict[str, dict[str, Any]] = {
            "project": self.project.to_dict(),
            "menus": {k: v.to_dict() for k, v in self.menus.items()},
        }
        if self.profiles:
            d["profiles"] = {k: v.to_dict() for k, v in self.profiles.items()}
        if self.i18n:
            d["i18n"] = self.i18n
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DevMenuConfig:
        if not isinstance(data, dict):
            raise ConfigValidationError("La racine JSON doit être un objet {}.")

        project = ProjectConfig.from_dict(data.get("project") or {})

        raw_menus = data.get("menus")
        if not raw_menus or not isinstance(raw_menus, dict):
            raise ConfigValidationError(
                "Clé 'menus' manquante ou invalide.",
                errors=["'menus' doit être un objet non vide."],
            )
        menus = {k: Menu.from_dict(v) for k, v in raw_menus.items()}

        profiles = {}
        for pname, pdata in (data.get("profiles") or {}).items():
            profiles[pname] = Profile.from_dict(pname, pdata)

        return cls(
            project=project,
            menus=menus,
            profiles=profiles,
            i18n=data.get("i18n") or {},
        )
