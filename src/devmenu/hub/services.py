"""Bounded control calls; the actual managers own the persistent processes."""

from __future__ import annotations

import http.client
import logging
import os
import platform
import re
import selectors
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from devmenu.hub.config import Service
from devmenu.hub.native import NativeLaunchError, NativeProcess

OUTPUT_LIMIT = 16384
_READ_SHUTDOWN_TIMEOUT = 3.0


class ControlError(RuntimeError):
    """Safe user-facing control failure; never contains raw command output."""


class _ReadCancelled(ControlError):
    """Read-only client cancelled when closing the Hub."""


class Busy(ControlError):
    """Another mutation of this service is already running."""


@dataclass(frozen=True)
class Result:
    code: int
    output: str
    truncated: bool = False


def control_environment() -> dict[str, str]:
    # Do not inherit application overrides, credentials, proxy or Python paths.
    names = ("HOME", "USER", "LOGNAME", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
    environment = {key: os.environ[key] for key in names if key in os.environ}
    environment.update(
        PATH="/usr/local/bin:/usr/bin:/bin",
        LANG="C.UTF-8",
        LC_ALL="C.UTF-8",
        PYTHONIOENCODING="utf-8",
        PYTHONUNBUFFERED="1",
        UV_NO_SYNC="1",
        UV_OFFLINE="1",
        SYSTEMD_PAGER="cat",
        SYSTEMD_COLORS="0",
    )
    return environment


def run_bounded(
    argv: list[str], cwd: Path, timeout: float, *, cancel: threading.Event | None = None
) -> Result:
    """Drain output continuously into a fixed-size tail, with a control deadline."""
    if os.name == "nt":
        raise ControlError("Le contrôle des services du Hub nécessite WSL/Linux.")

    def check_cancel() -> None:
        if cancel is not None and cancel.is_set():
            raise _ReadCancelled("Lecture annulée : fermeture du Hub.")

    check_cancel()
    try:
        child = subprocess.Popen(
            argv,
            cwd=cwd,
            env=control_environment(),
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=os.name != "nt",
        )
    except OSError as error:
        raise ControlError(
            "Contrôle impossible : exécutable ou répertoire indisponible."
        ) from error
    assert child.stdout is not None
    stream = child.stdout
    tail = bytearray()
    total = 0

    deadline = time.monotonic() + timeout
    try:
        os.set_blocking(stream.fileno(), False)
        with selectors.DefaultSelector() as selector:
            selector.register(stream, selectors.EVENT_READ)
            eof = False
            while not eof:
                check_cancel()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(argv, timeout)
                if selector.select(min(remaining, 0.1)):
                    chunk = os.read(stream.fileno(), 4096)
                    if not chunk:
                        eof = True
                    else:
                        total += len(chunk)
                        tail.extend(chunk)
                        del tail[:-OUTPUT_LIMIT]
            if cancel is None:
                child.wait(timeout=max(0.001, deadline - time.monotonic()))
            else:
                # A client can close stdout before it exits.
                while True:
                    check_cancel()
                    if child.poll() is not None:
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(argv, timeout)
                    cancel.wait(min(remaining, 0.1))
    except (subprocess.TimeoutExpired, _ReadCancelled) as error:
        if cancel is not None:
            # Only tracked reads pass a cancellation event. On both timeout and
            # cancellation, signal their private group before reaping its leader,
            # whose PID still pins the PGID even if the leader already exited.
            # A successful poll after EOF instead leaves through the normal path.
            with suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
        elif child.poll() is None:
            # Preserve the existing timeout behavior for manager clients.
            child.kill()
        try:
            child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            logging.getLogger(__name__).warning("Impossible de récolter un client du Hub.")
            raise ControlError("Arrêt du client de contrôle non confirmé.") from error
        if isinstance(error, _ReadCancelled):
            raise
        raise ControlError(
            "Le délai de contrôle est dépassé ; vérifier l'état et les logs."
        ) from error
    finally:
        stream.close()
    return Result(
        child.returncode, bytes(tail).decode("utf-8", errors="replace"), total > OUTPUT_LIMIT
    )


def probe_http(url: str) -> bool:
    """No proxy, DNS, redirect, body read or application start."""
    parts = urlsplit(url)
    connection = http.client.HTTPConnection("127.0.0.1", parts.port, timeout=1)
    try:
        connection.request("GET", "/", headers={"Host": parts.netloc, "Connection": "close"})
        response = connection.getresponse()
        return 200 <= response.status < 400
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def clean_text(text: str) -> str:
    # Drop terminal control sequences; browser renders the result with textContent.
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    text = "".join(char for char in text if char in "\n\t" or ord(char) >= 32)
    text = re.sub(
        r"(?im)(\b[\w-]*(?:secret|token|password|passwd|api[_-]?key|authorization|cookie)[\w-]*\s*[:=]\s*)[^\n]*",
        r"\1[masqué]",
        text,
    )
    return re.sub(r"(https?://)[^\s/@:]+:[^\s/@]+@", r"\1[masqué]@", text)


Runner = Callable[[list[str], Path, float], Result]


class _ReadControls:
    """Track only read-only control calls until their child has been handled."""

    def __init__(self) -> None:
        self.closing = threading.Event()
        self.condition = threading.Condition()
        self.active = 0

    def run(self, argv: list[str], cwd: Path, timeout: float) -> Result:
        with self.condition:
            if self.closing.is_set():
                raise _ReadCancelled("Lecture annulée : fermeture du Hub.")
            self.active += 1
        # Register before Popen, but do not hold the shutdown lock across it.
        try:
            return run_bounded(argv, cwd, timeout, cancel=self.closing)
        finally:
            with self.condition:
                self.active -= 1
                self.condition.notify_all()

    def close(self) -> bool:
        with self.condition:
            self.closing.set()
            return self.condition.wait_for(lambda: self.active == 0, _READ_SHUTDOWN_TIMEOUT)


def validate_native_target(executable: Path, cwd: Path) -> None:
    if platform.system() != "Linux" or "microsoft" not in platform.release().casefold():
        raise ControlError("Le lancement Windows natif necessite WSL.")

    try:
        if (
            executable.resolve(strict=True) != executable
            or cwd.resolve(strict=True) != cwd
            or not executable.is_file()
            or not cwd.is_dir()
        ):
            raise ControlError("Chemin natif indisponible ou non canonique.")

        with executable.open("rb") as stream:
            header = stream.read(64)

            if len(header) != 64 or header[:2] != b"MZ":
                raise ControlError("Executable Windows PE requis.")

            offset = int.from_bytes(header[60:64], "little")

            if offset < 64:
                raise ControlError("Executable Windows PE invalide.")

            stream.seek(offset)

            if stream.read(4) != b"PE\x00\x00":
                raise ControlError("Executable Windows PE invalide.")

    except (OSError, RuntimeError) as error:
        if isinstance(error, ControlError):
            raise
        raise ControlError("Executable ou repertoire natif indisponible.") from error


class Controller:
    def __init__(
        self,
        services: dict[str, Service],
        runner: Runner = run_bounded,
        probe: Callable[[str], bool] = probe_http,
        *,
        native_systemd_scope: bool = False,
    ) -> None:
        self.services = services
        self.native_systemd_scope = native_systemd_scope
        self._reads = _ReadControls()
        self.runner = runner
        self.read_runner: Runner = self._reads.run if runner is run_bounded else runner
        self.probe = probe
        self.locks = {sid: threading.Lock() for sid in services}
        self.cache: dict[str, dict[str, Any]] = {}
        self.errors: dict[str, str] = {}
        self.native = self._native_processes(services)

    def _native_processes(self, services: dict[str, Service]) -> dict[str, NativeProcess]:
        return {
            sid: NativeProcess(
                Path(service.executable),
                Path(service.working_directory),
                systemd_scope=self.native_systemd_scope,
            )
            for sid, service in services.items()
            if service.backend == "native-windows"
        }

    def extend_catalog(self, services: dict[str, Service]) -> None:
        """Publish only additions. Existing process handles and locks stay live."""
        if any(services.get(sid) != old for sid, old in self.services.items()):
            raise ControlError("Catalogue incompatible.")
        added = {sid: s for sid, s in services.items() if sid not in self.services}
        native = self._native_processes(added)
        self.locks.update({sid: threading.Lock() for sid in added})
        self.native.update(native)
        self.services = services

    def close_reads(self) -> bool:
        return self._reads.close()

    @staticmethod
    def _process_start_argv(service: Service) -> list[str]:
        """Transient user unit: independent of the Hub, no shell, no PID tracking."""
        return [
            "/usr/bin/systemd-run",
            "--user",
            "--quiet",
            # Collect clean exits only: a failed unit stays visible as "error" until the
            # next start or stop (which resets it), instead of silently reading "stopped".
            "--property=CollectMode=inactive",
            f"--unit={service.unit.removesuffix('.service')}",
            f"--working-directory={service.cwd}",
            "--property=Type=exec",
            "--property=TimeoutStopSec=10",
            *(("--property=Restart=on-failure",) if service.restart == "on-failure" else ()),
            *(f"--setenv={name}={value}" for name, value in service.env),
            "--",
            # systemd expands $VAR and ${VAR} in the command line: keep argv literal.
            *(arg.replace("$", "$$") for arg in service.argv),
        ]

    def _run(self, service: Service, action: str, *, read_only: bool = False) -> Result:
        if service.backend == "process" and action == "start":
            return self.runner(self._process_start_argv(service), Path("/"), 15)
        if service.backend in ("systemd", "process"):
            cwd = Path("/")
            if action == "logs":
                argv = [
                    "/usr/bin/journalctl",
                    "--user",
                    "--unit",
                    service.unit,
                    "--lines=100",
                    "--no-pager",
                    "--output=cat",
                    "--quiet",
                ]
            elif action == "status":
                argv = [
                    "/usr/bin/systemctl",
                    "--user",
                    "show",
                    service.unit,
                    "--property=LoadState,ActiveState,SubState",
                    "--no-pager",
                ]
            else:
                argv = ["/usr/bin/systemctl", "--user", action, service.unit]
        elif service.backend == "yt-transcript":
            cwd = Path(service.cwd)
            argv = [
                str(service.uv),
                "run",
                "--offline",
                "--no-sync",
                "--project",
                str(cwd),
                "yt-transcript",
                "--data-dir",
                str(service.data_dir),
                action,
            ]
            if action == "logs":
                argv += ["--lines", "100"]
            if action in ("start", "restart"):
                argv += ["--host", "127.0.0.1", "--port", str(urlsplit(service.url).port)]
        else:
            raise ControlError("Backend incompatible avec ce controle.")

        if action in ("status", "logs"):
            timeout = 5
        elif service.backend == "yt-transcript":
            timeout = 65
        elif service.backend == "process" and action == "stop":
            timeout = 30  # TimeoutStopSec (10 s) then SIGKILL, with margin
        else:
            timeout = 25
        runner = self.read_runner if read_only else self.runner
        return runner(argv, cwd, timeout)

    def _process(self, service: Service, *, read_only: bool = False) -> str:
        result = self._run(service, "status", read_only=read_only)
        if service.backend == "yt-transcript":
            if result.code == 0 and re.fullmatch(
                r"Serveur actif \(PID [1-9][0-9]*\)\.\s*", result.output
            ):
                return "active"
            if result.code == 1 and result.output.strip() == "Serveur arrêté.":
                return "stopped"
            raise ControlError(
                "Statut YT Transcript illisible ou en erreur ; vérifier l'installation."
            )
        if result.code:
            raise ControlError("Statut systemd indisponible ; vérifier le bus utilisateur.")
        fields = dict(line.split("=", 1) for line in result.output.splitlines() if "=" in line)
        if fields.get("LoadState") == "not-found":
            # A transient unit is collected once stopped: absence means stopped.
            return "stopped" if service.backend == "process" else "unavailable"
        if fields.get("LoadState") != "loaded":
            raise ControlError("Unité systemd non chargée ou statut illisible.")
        state = fields.get("ActiveState")
        if state == "active" and fields.get("SubState") == "running":
            return "active"
        if state == "inactive":
            return "stopped"
        if state in ("activating", "deactivating", "reloading"):
            return "transitioning"
        if state == "failed":
            return "error"
        raise ControlError("État systemd non reconnu ; consulter les logs.")

    def _native_status(self, sid: str) -> dict[str, Any]:
        native = self.native[sid].status()
        error = self.errors.get(sid, "")

        if native.state == "error" and not error:
            if native.exit_code is not None:
                error = f"Application terminee (code {native.exit_code})."
            else:
                error = "Echec du lancement natif."

        result = {
            "process": native.state,
            "process_observed": (
                native.state in ("active", "stopped") or native.exit_code is not None
            ),
            "http": None,
            "state": "error" if error else native.state,
            "error": error,
            "exit_code": native.exit_code,
        }

        self.cache[sid] = result
        return result

    def _status(self, sid: str, *, read_only: bool = False) -> dict[str, Any]:
        service = self.services[sid]

        if service.backend == "native-windows":
            return self._native_status(sid)
        error = self.errors.get(sid, "")
        observed = True
        try:
            process = self._process(service, read_only=read_only)
        except ControlError as failure:
            process, error = "error", str(failure)
            observed = False
        http = self.probe(service.url) if service.url else None
        state = "unavailable" if process == "active" and http is False else process
        if error:
            state = "error"
        result = {
            "process": process,
            "process_observed": observed,
            "http": http,
            "state": state,
            "error": error,
        }
        self.cache[sid] = result
        return result

    def status(self, sid: str) -> dict[str, Any]:
        self.services[sid]  # Reject unknown IDs before touching any process/network.
        if self.locks[sid].locked():
            previous = self.cache.get(sid, {"process": "unknown", "http": None, "error": ""})
            return {**previous, "state": "transitioning"}
        return self._status(sid, read_only=True)

    def action(self, sid: str, action: str) -> dict[str, Any]:
        service = self.services[sid]
        if action not in ("start", "stop", "restart"):
            raise ValueError("Action inconnue.")
        if service.backend == "native-windows" and action != "start":
            raise ControlError("Seul le lancement natif est autorise.")

        if not self.locks[sid].acquire(blocking=False):
            raise Busy("Une opération est déjà en cours pour ce service.")
        try:
            if service.backend == "native-windows":
                process = self.native[sid]

                if process.status().state != "active":
                    validate_native_target(
                        process.executable,
                        process.cwd,
                    )

                    try:
                        process.launch(control_environment())
                    except NativeLaunchError as failure:
                        raise ControlError(str(failure)) from failure

                self.errors.pop(sid, None)
                return self._native_status(sid)

            if service.backend == "process":
                return self._process_action(sid, service, action)
            if action in ("start", "restart"):
                before = self._status(sid)
                if not before["process_observed"] or before["process"] not in (
                    "active",
                    "stopped",
                    "error",
                ):
                    raise ControlError(
                        "État non contrôlable ; vérifier l'installation et les logs."
                    )
                if before["process"] != "active" and before["http"]:
                    raise ControlError(
                        "Le port répond hors du gestionnaire ; aucun processus extérieur ne sera arrêté."
                    )
                if action == "start" and before["process"] == "active":
                    self.errors.pop(sid, None)
                    return self._status(sid)
            result = self._run(service, action)
            if result.code:
                raise ControlError(
                    f"Échec de {action} (code {result.code}) ; consulter les logs locaux."
                )
            self.errors.pop(sid, None)
            return self._status(sid)
        except ControlError as failure:
            self.errors[sid] = str(failure)
            raise
        finally:
            self.locks[sid].release()

    def _unit_loaded(self, service: Service) -> bool:
        try:
            output = self._run(service, "status").output
        except ControlError:
            return False
        return "LoadState=loaded" in output.splitlines()

    def _process_action(self, sid: str, service: Service, action: str) -> dict[str, Any]:
        before = self._status(sid)
        controllable: tuple[str, ...] = ("active", "stopped", "error")
        if action in ("stop", "restart"):
            # A unit stuck in activating/deactivating must stay stoppable.
            controllable += ("transitioning",)
        if not before["process_observed"] or before["process"] not in controllable:
            raise ControlError("État non contrôlable ; vérifier l'installation et les logs.")
        if action == "start" and before["process"] == "active":
            self.errors.pop(sid, None)
            return self._status(sid)
        if action in ("stop", "restart") and before["process"] != "stopped":
            result = self._run(service, "stop")
            if result.code:
                raise ControlError(
                    f"Échec de stop (code {result.code}) ; consulter les logs locaux."
                )
            if action == "stop":
                self.errors.pop(sid, None)
                return self._status(sid)
        elif action == "stop":
            self.errors.pop(sid, None)
            return self._status(sid)
        after = self._status(sid)
        if after["process"] == "active":
            raise ControlError("L'unité est encore active ; redémarrage annulé.")
        if after["http"]:
            raise ControlError(
                "Le port répond hors du gestionnaire ; aucun processus extérieur ne sera arrêté."
            )
        with suppress(ControlError):
            # Drop a leftover failed unit so the transient name can be reused.
            self._run(service, "reset-failed")
        result = self._run(service, "start")
        for _ in range(2):
            # Right after a stop the transient unit may still be loaded for a moment.
            # A failure while the unit is not loaded is reported at once.
            if not result.code or not self._unit_loaded(service):
                break
            time.sleep(0.3)
            result = self._run(service, "start")
        if result.code:
            raise ControlError(f"Échec de start (code {result.code}) ; consulter les logs locaux.")
        final = self._status(sid)
        if final["process"] in ("stopped", "error"):
            # Type=exec reports exec failures, but a program may still exit right away:
            # never present a start that left nothing running as a success.
            raise ControlError("Le programme s'est arrêté dès le démarrage ; consulter les logs.")
        self.errors.pop(sid, None)
        return final

    def logs(self, sid: str) -> dict[str, Any]:
        if self.services[sid].backend == "native-windows":
            raise ControlError("Logs natifs non disponibles.")

        result = self._run(self.services[sid], "logs", read_only=True)
        if result.code:
            raise ControlError("Logs indisponibles ; vérifier le gestionnaire et le journal local.")
        raw = clean_text(result.output).encode("utf-8")
        text = raw[-OUTPUT_LIMIT:].decode("utf-8", errors="ignore")
        return {"text": text, "truncated": result.truncated or len(raw) > OUTPUT_LIMIT}
