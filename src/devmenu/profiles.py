"""
devmenu.profiles
----------------
Gestion des profils d'environnement (dev / staging / prod / …).

Priorité d'injection des variables :
    os.environ  <  profil actif  <  item.env

Le profil actif est persisté dans .devmenu_profile (une ligne, gitignored)
afin de survivre aux redémarrages du menu.
"""

from __future__ import annotations

from contextlib import suppress
from pathlib import Path

from devmenu.core.config import atomic_write
from devmenu.core.constants import PROFILE_STATE_FILE
from devmenu.core.exceptions import ProfileNotFoundError
from devmenu.core.models import DevMenuConfig, Profile


class ProfileManager:
    """
    Gère la sélection et l'application des profils d'environnement.

    Cycle de vie :
        pm = ProfileManager(config)
        pm.active          # → "dev" | None
        pm.get_env()       # → {"NODE_ENV": "development", ...}
        pm.set("prod")     # persiste dans .devmenu_profile
        pm.cycle()         # passe au profil suivant
    """

    def __init__(
        self,
        config: DevMenuConfig,
        state_path: Path | None = None,
    ) -> None:
        self._profiles: dict[str, Profile] = config.profiles
        self._state_path: Path = state_path or Path(PROFILE_STATE_FILE)
        default = config.project.default_profile or ""
        self._active: str = self._load_state() or default or (next(iter(self._profiles), ""))

    # ── Persistance de l'état ─────────────────────────────────────────────

    def _load_state(self) -> str:
        try:
            return self._state_path.read_text(encoding="utf-8").strip()
        except Exception:
            return ""

    def _save_state(self) -> None:
        with suppress(Exception):
            atomic_write(self._state_path, (self._active or "") + "\n")

    # ── Propriétés ────────────────────────────────────────────────────────

    @property
    def active(self) -> str | None:
        """Nom du profil actif, ou None si aucun profil configuré / invalide."""
        return self._active if self._active in self._profiles else None

    @property
    def names(self) -> list[str]:
        return list(self._profiles.keys())

    @property
    def has_profiles(self) -> bool:
        return bool(self._profiles)

    # ── Accès aux données ─────────────────────────────────────────────────

    def get_profile(self) -> Profile | None:
        if not self.active:
            return None
        return self._profiles.get(self.active)

    def get_env(self) -> dict[str, str]:
        """Variables d'env du profil actif (dict vide si aucun profil actif)."""
        p = self.get_profile()
        return dict(p.env) if p else {}

    def needs_confirm(self) -> bool:
        """True si le profil actif demande une confirmation avant exécution."""
        p = self.get_profile()
        return p.confirm if p else False

    # ── Mutations ─────────────────────────────────────────────────────────

    def set(self, name: str) -> None:
        """
        Active un profil par nom.
        Lève ProfileNotFoundError si le profil n'existe pas.
        """
        if name not in self._profiles:
            raise ProfileNotFoundError(name, self.names)
        self._active = name
        self._save_state()

    def cycle(self) -> str | None:
        """
        Passe au profil suivant dans la liste (boucle circulaire).
        Retourne le nom du nouveau profil, ou None si aucun profil.
        """
        if not self._profiles:
            return None
        names = self.names
        cur = self._active if self._active in names else None
        nxt = names[(names.index(cur) + 1) % len(names)] if cur else names[0]
        self._active = nxt
        self._save_state()
        return nxt

    def reload(self, config: DevMenuConfig) -> None:
        """
        Recharge les profils depuis une config hot-reloadée.
        Conserve le profil actif s'il existe toujours, sinon recharge depuis l'état.
        """
        self._profiles = config.profiles
        if self._active not in self._profiles:
            self._active = (
                self._load_state()
                or config.project.default_profile
                or (next(iter(self._profiles), ""))
            )

    # ── Badge UI ──────────────────────────────────────────────────────────

    def badge(self) -> str:
        """Retourne le badge textuel du profil actif (ex: '🟢 dev')."""
        if not self.active:
            return ""
        icons: dict[str, str] = {
            "dev": "🟢",
            "development": "🟢",
            "staging": "🟡",
            "preprod": "🟡",
            "prod": "🔴",
            "production": "🔴",
        }
        icon = icons.get(self.active.lower(), "⚪")
        return f"{icon} {self.active}"

    # ── Injection d'env ───────────────────────────────────────────────────

    def build_env(
        self,
        base_env: dict[str, str],
        item_env: dict[str, str] | None = None,
    ) -> dict[str, str]:
        """
        Construit l'environnement final en respectant la priorité :
            base_env  (os.environ)
          + profil actif
          + item.env  (priorité maximale)

        Retourne un nouveau dict — ne modifie jamais base_env.
        """
        result = dict(base_env)
        result.update({str(k): str(v) for k, v in self.get_env().items()})
        if item_env:
            result.update({str(k): str(v) for k, v in item_env.items()})
        return result
