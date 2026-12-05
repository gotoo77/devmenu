"""
devmenu.watcher
---------------
Hot-reload : surveille les fichiers de config et notifie via callback.

Deux backends, sélection automatique :
  1. watchdog  (pip install devmenu[watch]) — inotify/kqueue/FSEvents, réactif
  2. Polling   (stdlib pure)               — fallback toutes les POLL_INTERVAL s

Le callback est toujours appelé depuis un thread de fond.
Il doit être thread-safe (typiquement : poser un threading.Event).
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from devmenu.core.constants import POLL_INTERVAL

# ════════════════════════════════════════════════════════════
# Backend polling (stdlib — toujours disponible)
# ════════════════════════════════════════════════════════════


class _PollingWatcher(threading.Thread):
    def __init__(self, paths: list[Path], callback: Callable[[], None]) -> None:
        super().__init__(daemon=True, name="devmenu-watcher-poll")
        self._paths = paths
        self._callback = callback
        self._stop = threading.Event()
        self._mtimes = self._snapshot()

    def _snapshot(self) -> dict[str, float]:
        snap: dict[str, float] = {}
        for p in self._paths:
            try:
                snap[str(p)] = p.stat().st_mtime
            except OSError:
                snap[str(p)] = 0.0
        return snap

    def stop(self) -> None:
        self._stop.set()

    def join(self, timeout: float | None = None) -> None:
        self._stop.set()
        super().join(timeout=timeout)

    def run(self) -> None:
        while not self._stop.wait(POLL_INTERVAL):
            snap = self._snapshot()
            if snap != self._mtimes:
                self._mtimes = snap
                with suppress(Exception):
                    self._callback()


# ════════════════════════════════════════════════════════════
# Backend watchdog (optionnel — pip install devmenu[watch])
# ════════════════════════════════════════════════════════════


class _WatchdogWatcher:
    """
    Wrapper autour de watchdog.observers.Observer.
    N'est instancié que si watchdog est disponible.
    """

    def __init__(self, paths: list[Path], callback: Callable[[], None]) -> None:
        from watchdog.events import FileSystemEvent, FileSystemEventHandler
        from watchdog.observers import Observer

        watched = {str(p.parent.resolve()) for p in paths}
        names = {p.name for p in paths}

        class _Handler(FileSystemEventHandler):
            def on_modified(self_, event: FileSystemEvent) -> None:  # noqa: N805
                if not event.is_directory and Path(str(event.src_path)).name in names:
                    with suppress(Exception):
                        callback()

        self._observer = Observer()
        handler = _Handler()
        for d in watched:
            self._observer.schedule(handler, d, recursive=False)

    def start(self) -> None:
        self._observer.start()

    def stop(self) -> None:
        self._observer.stop()

    def join(self, timeout: float | None = None) -> None:
        self._observer.join(timeout=timeout)


# ════════════════════════════════════════════════════════════
# Factory publique
# ════════════════════════════════════════════════════════════


class ConfigWatcher:
    """
    Surveille une liste de fichiers et appelle callback() à chaque modification.

    Utilise watchdog si disponible, sinon polling.
    Interface unifiée : start() / stop() / join().
    """

    def __init__(self, paths: list[Path], callback: Callable[[], None]) -> None:
        self._impl: _PollingWatcher | _WatchdogWatcher
        try:
            import watchdog  # noqa: F401

            self._impl = _WatchdogWatcher(paths, callback)
            self._backend = "watchdog"
        except ImportError:
            self._impl = _PollingWatcher(paths, callback)
            self._backend = "polling"

    @property
    def backend(self) -> str:
        """'watchdog' ou 'polling' — utile pour --info."""
        return self._backend

    def start(self) -> None:
        self._impl.start()

    def stop(self) -> None:
        self._impl.stop()

    def join(self, timeout: float = 1.0) -> None:
        self._impl.join(timeout=timeout)
