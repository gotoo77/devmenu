"""Bounded control calls; the actual managers own the persistent processes."""

from __future__ import annotations

import http.client
import os
import re
import selectors
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from devmenu.hub.config import Service

OUTPUT_LIMIT = 16384


class ControlError(RuntimeError):
    """Safe user-facing control failure; never contains raw command output."""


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


def run_bounded(argv: list[str], cwd: Path, timeout: float) -> Result:
    """Drain output continuously into a fixed-size tail, with a control deadline."""
    if os.name == "nt":
        raise ControlError("Le contrôle des services du Hub nécessite WSL/Linux.")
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
            child.wait(timeout=max(0.001, deadline - time.monotonic()))
    except subprocess.TimeoutExpired as error:
        # Kill only this short-lived control client. The service belongs to its
        # manager and must survive an interrupted Hub/control request.
        if child.poll() is None:
            child.kill()
        child.wait(timeout=2)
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


class Controller:
    def __init__(
        self,
        services: dict[str, Service],
        runner: Runner = run_bounded,
        probe: Callable[[str], bool] = probe_http,
    ) -> None:
        self.services = services
        self.runner = runner
        self.probe = probe
        self.locks = {sid: threading.Lock() for sid in services}
        self.cache: dict[str, dict[str, Any]] = {}
        self.errors: dict[str, str] = {}

    def _run(self, service: Service, action: str) -> Result:
        if service.backend == "systemd":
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
        else:
            cwd = service.cwd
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
        timeout = (
            5
            if action in ("status", "logs")
            else (65 if service.backend == "yt-transcript" else 25)
        )
        return self.runner(argv, cwd, timeout)

    def _process(self, service: Service) -> str:
        result = self._run(service, "status")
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
            return "unavailable"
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

    def _status(self, sid: str) -> dict[str, Any]:
        service = self.services[sid]
        error = self.errors.get(sid, "")
        observed = True
        try:
            process = self._process(service)
        except ControlError as failure:
            process, error = "error", str(failure)
            observed = False
        http = self.probe(service.url)
        state = "unavailable" if process == "active" and not http else process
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
        return self._status(sid)

    def action(self, sid: str, action: str) -> dict[str, Any]:
        service = self.services[sid]
        if action not in ("start", "stop", "restart"):
            raise ValueError("Action inconnue.")
        if not self.locks[sid].acquire(blocking=False):
            raise Busy("Une opération est déjà en cours pour ce service.")
        try:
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

    def logs(self, sid: str) -> dict[str, Any]:
        result = self._run(self.services[sid], "logs")
        if result.code:
            raise ControlError("Logs indisponibles ; vérifier le gestionnaire et le journal local.")
        raw = clean_text(result.output).encode("utf-8")
        text = raw[-OUTPUT_LIMIT:].decode("utf-8", errors="ignore")
        return {"text": text, "truncated": result.truncated or len(raw) > OUTPUT_LIMIT}
