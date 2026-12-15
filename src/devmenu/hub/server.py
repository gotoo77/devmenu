"""Small loopback-only HTTP boundary with bounded concurrency and strict origins."""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from socketserver import TCPServer
from typing import Any

from devmenu.build_info import build_info
from devmenu.hub.config import MAX_CONFIG, ConfigError, Store, decode_json
from devmenu.hub.registration import check_collisions
from devmenu.hub.services import Busy, ControlError, Controller
from devmenu.hub.vid2txt_identity import UNIT, observe


class HTTPError(ValueError):
    def __init__(self, status: int, message: str) -> None:
        self.status = status
        super().__init__(message)


class HubServer(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    allow_reuse_address = True

    def __init__(
        self,
        store: Store,
        port: int = 8790,
        controller: Controller | None = None,
        *,
        systemd_managed: bool = False,
    ) -> None:
        self.store = store
        self.build = {**build_info(), "mode": "systemd" if systemd_managed else "foreground"}
        self.controller = controller or Controller(
            store.services, native_systemd_scope=systemd_managed
        )
        self.token = secrets.token_urlsafe(32)
        self.identity_lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(("127.0.0.1", port), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"

    def reload_catalog(self) -> dict[str, Any]:
        # Serialize with card saves and other reloads, never with service actions.
        with self.store.lock:
            candidate = Store(self.store.cards_path.parent)
            services = candidate.services
            check_collisions(services)
            current = self.store.services
            if any(services.get(sid) != old for sid, old in current.items()):
                raise ConfigError("Modification ou suppression détectée. Redémarrage requis.")
            added = services.keys() - current.keys()
            for sid in added:
                backend = services[sid].backend
                if backend not in ("systemd", "native-windows", "process"):
                    raise ConfigError(
                        "Ajout limité aux unités systemd, processus et applications Windows."
                    )
                if (
                    backend == "process"
                    or (backend == "native-windows" and self.build["mode"] == "systemd")
                ) and not os.access("/usr/bin/systemd-run", os.X_OK):
                    raise ConfigError(
                        "systemd-run requis pour les applications natives et les processus."
                    )
            if added:
                self.controller.extend_catalog(services)
                self.store.services = services
            return {"added": len(added), "catalog": self.store.catalog()}

    def server_bind(self) -> None:
        # HTTPServer.server_bind performs reverse DNS, which can stall even
        # for loopback. This server uses only its fixed numeric address.
        TCPServer.server_bind(self)
        self.server_name = "127.0.0.1"
        self.server_port = self.server_address[1]

    def server_close(self) -> None:
        super().server_close()
        # Do not join mutation handlers: their detached clients may finish
        # after Hub exit. Only observation clients are cancelled and awaited.
        if isinstance(self.controller, Controller) and not self.controller.close_reads():
            logging.getLogger(__name__).warning(
                "Fermeture du Hub : nettoyage des clients de lecture non confirmé."
            )

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self.slots.acquire(blocking=False):
            try:
                deadline = time.monotonic() + 1
                request.settimeout(1)
                request.sendall(
                    b"HTTP/1.0 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
                )
                # Send FIN so clients can finish reading the rejection, then
                # drain input before close to avoid an abortive TCP reset.
                # No worker or handler is created; both time and bytes are
                # bounded, including clients that never finish sending.
                request.shutdown(socket.SHUT_WR)
                remaining = MAX_CONFIG + 8192
                while remaining > 0:
                    timeout = deadline - time.monotonic()
                    if timeout <= 0:
                        break
                    request.settimeout(timeout)
                    chunk = request.recv(min(4096, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            except OSError:
                pass  # A disconnected or stalled rejected client is already done.
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    server: HubServer
    server_version = "DevMenuHub"
    sys_version = ""

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, format: str, *args: Any) -> None:
        # No request bodies, tokens, service output or environment in access logs.
        pass

    def _single_header(self, name: str) -> str:
        values = self.headers.get_all(name, [])
        return values[0] if len(values) == 1 else ""

    def _guard(self) -> None:
        if self._single_header("Host") != self.server.origin.removeprefix("http://"):
            raise HTTPError(403, "Host refusé. Utiliser l'adresse 127.0.0.1 du Hub.")
        if sum(len(k) + len(v) for k, v in self.headers.items()) > 8192:
            raise HTTPError(431, "En-têtes trop volumineux.")
        if self.headers.get_all("Origin") and self._single_header("Origin") != self.server.origin:
            raise HTTPError(403, "Origine refusée.")
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise HTTPError(403, "Requête provenant d'un site tiers refusée.")
        if self.command != "GET":
            if self._single_header("Origin") != self.server.origin:
                raise HTTPError(403, "Origine du Hub requise.")
            token = self._single_header("X-CSRF-Token").encode("utf-8")
            if not secrets.compare_digest(token, self.server.token.encode()):
                raise HTTPError(403, "Jeton CSRF invalide ; actualiser la page.")

    def _body(self) -> Any:
        if self.headers.get_all("Transfer-Encoding"):
            raise HTTPError(400, "Transfer-Encoding refusé.")
        raw_length = self._single_header("Content-Length")
        if not re.fullmatch(r"[0-9]{1,10}", raw_length):
            raise HTTPError(400, "Content-Length valide requis.")
        length = int(raw_length)
        if length > MAX_CONFIG:
            raise HTTPError(413, "Requête trop volumineuse (64 Kio maximum).")
        if self._single_header("Content-Type") != "application/json":
            raise HTTPError(415, "Content-Type application/json requis.")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise HTTPError(400, "Corps de requête incomplet.")
        return decode_json(raw)

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        if len(body) > 262144:
            status, body, content_type = 500, b'{"error":"Response too large"}', "application/json"
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        self.send_header("Connection", "close")
        self.close_connection = True
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # The client disconnected before receiving the response.
            return

    def _json(self, status: int, data: Any) -> None:
        body = (
            json.dumps(data, ensure_ascii=False)
            .replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .encode("utf-8")
        )
        self._send(status, body, "application/json; charset=utf-8")

    def _route(self) -> None:
        path = self.path
        assets = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript; charset=utf-8"),
            "/style.css": ("style.css", "text/css; charset=utf-8"),
            "/logo-devmenu-hub.svg": ("logo-devmenu-hub.svg", "image/svg+xml"),
            "/favicon.svg": ("logo-devmenu-hub.svg", "image/svg+xml"),
            "/favicon.ico": ("favicon.ico", "image/x-icon"),
        }
        if path in assets:
            if self.command != "GET":
                raise HTTPError(405, "Méthode refusée.")
            name, mime = assets[path]
            self._send(
                200,
                files("devmenu.hub").joinpath("assets", name).read_bytes(),
                mime,
            )
            return
        if path == "/api/session":
            if self.command != "GET":
                raise HTTPError(405, "Méthode refusée.")
            self._json(
                200,
                {
                    "csrf_token": self.server.token,
                    "origin": self.server.origin,
                    "build": self.server.build,
                },
            )
            return
        if path == "/api/catalog/reload":
            if self.command != "POST":
                raise HTTPError(405, "Rechargement par POST uniquement.")
            if self._body() != {}:
                raise HTTPError(400, "Rechargement sans arguments uniquement.")
            self._json(200, self.server.reload_catalog())
            return
        if path == "/api/cards":
            if self.command == "PUT":
                self.server.store.save_cards(self._body())
            elif self.command != "GET":
                raise HTTPError(405, "Méthode refusée.")
            with self.server.store.lock:
                cards = self.server.store.cards()
                catalog = self.server.store.catalog()
                services = self.server.store.services
            identity_ids = [sid for sid, service in services.items() if service.unit == UNIT]
            # Share the validator's Unicode identity without changing stored presentation data.
            tag_keys = {tag: tag.casefold() for service in catalog for tag in service["tags"]}
            tag_keys.update(
                {tag: tag.casefold() for card in cards for tag in card.get("personal_tags", [])}
            )
            self._json(
                200,
                {
                    "schema_version": 1,
                    "cards": cards,
                    "catalog": catalog,
                    "tag_keys": tag_keys,
                    "identity_service_ids": identity_ids,
                },
            )
            return
        match = re.fullmatch(
            r"/api/services/([a-z][a-z0-9-]{0,63})/(status|logs|start|stop|restart|identity)", path
        )
        if not match or match[1] not in self.server.store.services:
            raise HTTPError(404, "Route ou service inconnu.")
        sid, action = match.groups()
        controller = self.server.controller
        native = self.server.store.services[sid].backend == "native-windows"
        if action == "identity":
            if self.server.store.services[sid].unit != UNIT:
                raise HTTPError(404, "Identité indisponible.")
            if self.command != "POST":
                raise HTTPError(405, "Observation par POST uniquement.")
            if self._body() != {}:
                raise HTTPError(400, "Observation sans arguments uniquement.")
            if not self.server.identity_lock.acquire(blocking=False):
                raise HTTPError(409, "Observation déjà en cours.")
            try:
                report = observe(controller.read_runner)
            finally:
                self.server.identity_lock.release()
            self._json(200, report)
            return
        if action in ("status", "logs"):
            if self.command != "GET":
                raise HTTPError(405, "Lecture par GET uniquement.")
            if native and action == "logs":
                raise HTTPError(405, "Logs natifs non disponibles.")
            data = controller.status(sid) if action == "status" else controller.logs(sid)
        else:
            if self.command != "POST":
                raise HTTPError(405, "Action par POST uniquement.")
            if self._body() != {}:
                raise HTTPError(400, "L'action attend un objet JSON vide, sans arguments.")
            if native and action != "start":
                raise HTTPError(405, "Seul le lancement natif est autorise.")
            data = controller.action(sid, action)
        self._json(200, data)

    def _handle(self) -> None:
        try:
            self._guard()
            self._route()
        except HTTPError as error:
            self._json(error.status, {"error": str(error)})
        except ConfigError as error:
            self._json(400, {"error": str(error)})
        except Busy as error:
            self._json(409, {"error": str(error)})
        except ControlError as error:
            self._json(502, {"error": str(error)})
        except (OSError, ValueError):
            self._json(
                500,
                {
                    "error": "Erreur locale de lecture ou d'écriture ; vérifier les fichiers et permissions."
                },
            )

    do_GET = _handle
    do_POST = _handle
    do_PUT = _handle
    do_DELETE = _handle
    do_HEAD = _handle
    do_OPTIONS = _handle
    do_PATCH = _handle
