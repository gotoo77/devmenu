"""
devmenu.core.exceptions
-----------------------
Hiérarchie d'exceptions métier.
Plus de sys.exit() dans les couches basses — on lève, on centralise.
"""

from __future__ import annotations


class DevMenuError(Exception):
    """Racine de toutes les exceptions devmenu."""


# ── Configuration ─────────────────────────────────────────────────────────


class ConfigError(DevMenuError):
    """Erreur de configuration (lecture, parsing, validation)."""

    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        super().__init__(message)
        self.errors: list[str] = errors or []

    def __str__(self) -> str:
        if self.errors:
            lines = "\n".join(f"  - {e}" for e in self.errors)
            return f"{super().__str__()}\n{lines}"
        return super().__str__()


class ConfigNotFoundError(ConfigError):
    """Le fichier de configuration est introuvable."""


class ConfigParseError(ConfigError):
    """Erreur de syntaxe JSON dans le fichier de configuration."""

    def __init__(self, message: str, path: str = "", lineno: int = 0, colno: int = 0) -> None:
        super().__init__(message)
        self.path = path
        self.lineno = lineno
        self.colno = colno


class ConfigValidationError(ConfigError):
    """Le contenu de la configuration est invalide."""


# ── Profils ───────────────────────────────────────────────────────────────


class ProfileError(DevMenuError):
    """Erreur liée à la gestion des profils d'environnement."""


class ProfileNotFoundError(ProfileError):
    """Le profil demandé n'existe pas."""

    def __init__(self, name: str, available: list[str]) -> None:
        self.name = name
        self.available = available
        super().__init__(
            f"Profil '{name}' introuvable. Disponibles : {', '.join(available) or 'aucun'}"
        )


# ── Wizard ────────────────────────────────────────────────────────────────


class WizardCancelled(DevMenuError):
    """L'utilisateur a annulé le wizard sans sauvegarder."""


# ── Exécution ─────────────────────────────────────────────────────────────


class CommandNotFoundError(DevMenuError):
    """La commande demandée n'existe pas dans la config."""

    def __init__(self, needle: str) -> None:
        self.needle = needle
        super().__init__(f"Commande '{needle}' introuvable dans la configuration.")


class ActionNotAllowedError(DevMenuError):
    """L'action demandée n'est pas dans la whitelist."""

    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(f"Action '{name}' non autorisée.")
