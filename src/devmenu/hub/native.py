"""Track native processes launched by the current Hub instance."""

from __future__ import annotations

import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


class NativeLaunchError(RuntimeError):
    """Safe native launch failure."""


@dataclass(frozen=True)
class NativeStatus:
    state: Literal["unknown", "active", "stopped", "error"]
    exit_code: int | None = None


class NativeProcess:
    def __init__(self, executable: Path, cwd: Path) -> None:
        self.executable = executable
        self.cwd = cwd
        self._child: subprocess.Popen[bytes] | None = None
        self._failed = False
        self._lock = threading.Lock()

    def _status(self) -> NativeStatus:
        if self._failed:
            return NativeStatus("error")

        if self._child is None:
            return NativeStatus("unknown")

        code = self._child.poll()

        if code is None:
            return NativeStatus("active")

        return NativeStatus(
            "stopped" if code == 0 else "error",
            code,
        )

    def status(self) -> NativeStatus:
        with self._lock:
            return self._status()

    def launch(self, environment: dict[str, str]) -> NativeStatus:
        with self._lock:
            before = self._status()

            if before.state == "active":
                return before

            try:
                self._child = subprocess.Popen(
                    [str(self.executable)],
                    cwd=self.cwd,
                    env=environment,
                    shell=False,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            except OSError as error:
                self._child = None
                self._failed = True
                raise NativeLaunchError("Impossible de lancer l'application native.") from error

            self._failed = False
            return self._status()
