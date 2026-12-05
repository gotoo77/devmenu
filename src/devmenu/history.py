"""
devmenu.history
---------------
Persistance et consultation de l'historique des exécutions.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from devmenu.core.config import atomic_write
from devmenu.core.constants import HISTORY_FILE, HISTORY_MAX
from devmenu.core.models import MenuItem


@dataclass
class HistoryEntry:
    ts: str  # "2025-01-15 14:32:01"
    label: str
    command: str
    returncode: int
    duration: float  # secondes
    profile: str | None  # nom du profil actif au moment de l'exec


class History:
    """
    Gère le fichier .devmenu_history.json.
    Thread-safe en lecture (le watcher ne modifie pas l'historique).
    Écriture atomique via atomic_write().
    """

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or Path(HISTORY_FILE)
        self._entries: list[HistoryEntry] = []
        self._load()

    # ── Persistance ───────────────────────────────────────────────────────

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            self._entries = [
                HistoryEntry(
                    ts=e.get("ts", ""),
                    label=e.get("label", ""),
                    command=e.get("command", ""),
                    returncode=int(e.get("returncode", -1)),
                    duration=float(e.get("duration", 0.0)),
                    profile=e.get("profile"),
                )
                for e in (raw if isinstance(raw, list) else [])
            ]
        except Exception:
            self._entries = []

    def _save(self) -> None:
        try:
            data = json.dumps(
                [asdict(e) for e in self._entries],
                ensure_ascii=False,
                indent=2,
            )
            atomic_write(self._path, data)
        except Exception:
            pass  # historique non critique — on ne bloque jamais l'utilisateur

    # ── API publique ──────────────────────────────────────────────────────

    def add(
        self,
        label: str,
        command: str,
        returncode: int,
        duration: float,
        profile: str | None = None,
    ) -> None:
        entry = HistoryEntry(
            ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            label=label,
            command=command,
            returncode=returncode,
            duration=round(duration, 2),
            profile=profile,
        )
        self._entries.insert(0, entry)
        self._entries = self._entries[:HISTORY_MAX]
        self._save()

    def entries(self) -> list[HistoryEntry]:
        return list(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    # ── Conversion en items de menu ───────────────────────────────────────

    def as_menu_items(self) -> list[MenuItem]:
        """
        Retourne l'historique sous forme d'items MenuItem rejouables.
        Séparation claire : History produit des données, le TUI les affiche.
        """
        keys = "abcdefghilmnoprstuvwxyz1234567890"
        items: list[MenuItem] = []

        for i, e in enumerate(self._entries[: len(keys)]):
            icon = "✅" if e.returncode == 0 else "❌"
            profile = f" [{e.profile}]" if e.profile else ""
            items.append(
                MenuItem(
                    label=f"{e.ts[11:16]} {e.label}{profile}",
                    icon=icon,
                    key=keys[i],
                    command=e.command,
                    desc=f"exit={e.returncode}  {e.duration}s",
                )
            )

        if not items:
            items.append(
                MenuItem(
                    label="Aucun historique",
                    icon="ℹ️",
                    key="x",
                    action="exit",
                )
            )
        else:
            items.append(
                MenuItem(
                    label="Retour",
                    icon="🚪",
                    key="x",
                    action="exit",
                )
            )

        return items
