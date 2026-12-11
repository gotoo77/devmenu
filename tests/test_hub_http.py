"""Exercise the HTTP boundary with fake services, never the personal applications."""

import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest

from devmenu.hub.config import Store
from devmenu.hub.server import HubServer
from devmenu.hub.services import ControlError
from test_hub_config import registry


class FakeController:
    def __init__(self):
        self.calls = []
        self.active = False
        self.failure = False

    def status(self, sid):
        self.calls.append((sid, "status"))
        return {
            "process": "active" if self.active else "stopped",
            "http": self.active,
            "state": "active" if self.active else "stopped",
            "error": "",
        }

    def action(self, sid, action):
        self.calls.append((sid, action))
        if self.failure:
            raise ControlError("délai de contrôle dépassé")
        self.active = action != "stop"
        return self.status(sid)

    def logs(self, sid):
        self.calls.append((sid, "logs"))
        return {
            "text": '<img src=x onerror="alert(1)">\n<script>bad()</script>',
            "truncated": False,
        }


@contextmanager
def running_hub(tmp_path, controller=None):
    (tmp_path / "services.json").write_text(json.dumps(registry(tmp_path)))
    server = HubServer(Store(tmp_path), port=0, controller=controller or FakeController())
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(3)


@pytest.fixture
def hub(tmp_path):
    with running_hub(tmp_path) as server:
        yield server


def request(hub, path, method="GET", body=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", hub.server_port, timeout=5)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def authenticated(hub):
    status, _, raw = request(hub, "/api/session")
    assert status == 200
    session = json.loads(raw)
    return {
        "Origin": session["origin"],
        "X-CSRF-Token": session["csrf_token"],
        "Content-Type": "application/json",
    }


def test_routes_and_polling_do_not_start_services(hub):
    for path in (
        "/",
        "/app.js",
        "/style.css",
        "/api/cards",
        "/api/services/video/status",
        "/api/services/video/logs",
    ):
        status, headers, raw = request(hub, path)
        assert status == 200
        assert headers["Cache-Control"] == "no-store"
        assert "default-src 'self'" in headers["Content-Security-Policy"]
        assert "Access-Control-Allow-Origin" not in headers
        assert raw
    assert hub.controller.calls == [("video", "status"), ("video", "logs")]


@pytest.mark.parametrize(
    ("path", "mime", "signature"),
    [
        ("/logo-devmenu-hub.svg", "image/svg+xml", b"<svg"),
        ("/favicon.svg", "image/svg+xml", b"<svg"),
        ("/favicon.ico", "image/x-icon", bytes((0, 0, 1, 0))),
    ],
)
def test_branding_assets_keep_http_boundary(hub, path, mime, signature):
    status, headers, raw = request(hub, path)
    assert status == 200
    assert headers["Content-Type"] == mime
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "no-store"
    assert "img-src 'self'" in headers["Content-Security-Policy"]
    assert "Access-Control-Allow-Origin" not in headers
    assert raw.startswith(signature)
    assert int(headers["Content-Length"]) == len(raw)
    assert request(hub, path, headers={"Host": "evil.example"})[0] == 403
    assert request(hub, path, headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert request(hub, path, "POST", "{}", authenticated(hub))[0] == 405
    assert not hub.controller.calls


def test_branding_html_references_only_local_assets(hub):
    status, _, raw = request(hub, "/")
    assert status == 200
    assert b'href="/favicon.ico"' in raw
    assert b'href="/favicon.svg"' in raw
    assert b'src="/logo-devmenu-hub.svg"' in raw
    assert request(hub, "/favicon.svg")[2] == request(hub, "/logo-devmenu-hub.svg")[2]
    assert request(hub, "/assets/logo-devmenu.svg")[0] == 404
    assert not hub.controller.calls


def test_catalog_exposes_normalized_tags_without_technical_definition(tmp_path):
    data = registry(tmp_path)
    data["services"][0]["tags"] = [" Local  web ", "LOCAL WEB", "<img src=x>"]
    (tmp_path / "services.json").write_text(json.dumps(data))
    store = Store(tmp_path)
    with HubServer(store, port=0, controller=FakeController()) as server:
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        thread.start()
        try:
            status, _, raw = request(server, "/api/cards")
            assert status == 200
            catalog = json.loads(raw)["catalog"]
            assert catalog[0]["tags"] == ["Local web", "<img src=x>"]
            assert catalog[1]["tags"] == []
            assert set(catalog[0]) == {
                "service_id",
                "url",
                "name",
                "description",
                "category",
                "icon",
                "tags",
            }
            assert not server.controller.calls
        finally:
            server.shutdown()
            thread.join(3)


@pytest.mark.parametrize(
    "host", ["evil.example", "localhost:8790", "127.0.0.1", "127.0.0.1:1", "127.0.0.1.evil:8790"]
)
def test_dns_rebinding_host_rejected_without_side_effects(hub, host):
    assert request(hub, "/api/services/video/status", headers={"Host": host})[0] == 403
    assert not hub.controller.calls


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "null"},
        {"Origin": "https://evil.example"},
        {"Origin": "http://127.0.0.1:8790", "X-CSRF-Token": "wrong"},
    ],
)
def test_mutations_require_exact_origin_and_token(hub, headers):
    assert request(hub, "/api/services/video/start", "POST", "{}", headers)[0] == 403
    assert not hub.controller.calls


def test_foreign_origin_and_cross_site_reads_rejected(hub):
    assert request(hub, "/api/session", headers={"Origin": "https://evil.test"})[0] == 403
    assert request(hub, "/api/session", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403


def test_valid_controls_and_errors(hub):
    headers = authenticated(hub)
    assert request(hub, "/api/services/video/start", "POST", "{}", headers)[0] == 200
    assert hub.controller.active
    assert request(hub, "/api/services/video/restart", "POST", "{}", headers)[0] == 200
    assert request(hub, "/api/services/video/stop", "POST", "{}", headers)[0] == 200
    hub.controller.failure = True
    status, _, raw = request(hub, "/api/services/video/start", "POST", "{}", headers)
    assert status == 502
    assert "délai" in json.loads(raw)["error"]


@pytest.mark.parametrize(
    "path,method,body,expected",
    [
        ("/api/services/unknown/start", "POST", "{}", 404),
        ("/api/services/video/exec", "POST", "{}", 404),
        ("/api/services/video/start", "GET", None, 405),
        ("/api/services/video/start", "DELETE", "{}", 405),
        ("/api/services/video/start", "POST", '{"command":"rm"}', 400),
        ("/api/services/video/start", "POST", '{"url":"http://evil"}', 400),
        ("/api/services/video/start", "POST", "{bad", 400),
        ("/api/services/video/start?args=evil", "POST", "{}", 404),
        ("/../../services.json", "GET", None, 404),
    ],
)
def test_unknown_inputs_never_reach_controller(hub, path, method, body, expected):
    status, _, _ = request(hub, path, method, body, authenticated(hub))
    assert status == expected
    assert not hub.controller.calls


def test_request_limits_content_type_and_transfer_encoding(hub):
    headers = authenticated(hub)
    assert request(hub, "/api/cards", "PUT", " " * 65537, headers)[0] == 413
    headers["Content-Type"] = "text/plain"
    assert request(hub, "/api/cards", "PUT", "{}", headers)[0] == 415
    headers["Transfer-Encoding"] = "chunked"
    assert request(hub, "/api/cards", "PUT", "{}", headers)[0] == 400


def test_cards_persist_and_invalid_input_does_not_overwrite(hub):
    headers = authenticated(hub)
    cards = json.loads(request(hub, "/api/cards")[2])["cards"]
    cards[0]["name"] = "Nouvelle carte <script>"
    body = json.dumps({"schema_version": 1, "cards": [cards[0]]})
    assert request(hub, "/api/cards", "PUT", body, headers)[0] == 200
    assert hub.store.cards()[0]["name"] == "Nouvelle carte <script>"
    before = hub.store.cards_path.read_bytes()
    cards[0]["unit"] = "other.service"
    assert (
        request(
            hub, "/api/cards", "PUT", json.dumps({"schema_version": 1, "cards": cards}), headers
        )[0]
        == 400
    )
    assert hub.store.cards_path.read_bytes() == before


def test_personal_tags_round_trip_existing_cards_endpoint_without_service_control(hub):
    headers = authenticated(hub)
    original = json.loads(request(hub, "/api/cards")[2])
    cards = original["cards"]
    cards[0]["personal_tags"] = ["  Perso  local ", "PERSO LOCAL", "<script>"]
    status, _, raw = request(
        hub, "/api/cards", "PUT", json.dumps({"schema_version": 1, "cards": cards}), headers
    )
    assert status == 200
    saved = json.loads(raw)
    assert saved["cards"][0]["personal_tags"] == ["Perso local", "<script>"]
    assert saved["catalog"] == original["catalog"]
    assert json.loads(request(hub, "/api/cards")[2]) == saved
    assert Store(hub.store.cards_path.parent).cards() == saved["cards"]
    assert hub.controller.calls == []


def test_tag_identity_metadata_uses_same_unicode_casefold_for_both_sources(hub):
    hub.store.services["video"] = replace(
        hub.store.services["video"], tags=("Straße", "ΟΣ", "ı", "I")
    )
    cards = hub.store.cards()
    cards[0]["personal_tags"] = ["STRASSE", "οσ", "i", "__proto__"]
    status, _, raw = request(
        hub,
        "/api/cards",
        "PUT",
        json.dumps({"schema_version": 1, "cards": cards}),
        authenticated(hub),
    )
    assert status == 200
    result = json.loads(raw)
    assert result["catalog"][0]["tags"] == ["Straße", "ΟΣ", "ı", "I"]
    assert result["cards"][0]["personal_tags"] == ["STRASSE", "οσ", "i", "__proto__"]
    assert result["tag_keys"] == {
        "Straße": "strasse",
        "STRASSE": "strasse",
        "ΟΣ": "οσ",
        "οσ": "οσ",
        "ı": "ı",
        "I": "i",
        "i": "i",
        "__proto__": "__proto__",
    }
    assert hub.controller.calls == []


def test_logs_are_json_text_not_executable_html(hub):
    status, headers, raw = request(hub, "/api/services/video/logs")
    assert status == 200
    assert headers["Content-Type"] == "application/json; charset=utf-8"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert json.loads(raw)["text"].startswith("<img")


def test_stopping_hub_preserves_managed_service_and_cards(tmp_path):
    controller = FakeController()
    with running_hub(tmp_path, controller) as server:
        headers = authenticated(server)
        request(server, "/api/services/video/start", "POST", "{}", headers)
        cards = server.store.cards()
        server.store.save_cards({"schema_version": 1, "cards": [cards[1]]})
        old_token = headers["X-CSRF-Token"]
    assert controller.active
    with running_hub(tmp_path, controller) as server:
        assert len(server.store.cards()) == 1
        assert server.store.cards()[0]["service_id"] == "transcript"
        assert authenticated(server)["X-CSRF-Token"] != old_token
    assert all(action != "stop" for _, action in controller.calls)


def test_concurrency_limit_rejects_excess_requests_then_recovers(hub):
    acquired = []
    try:
        while hub.slots.acquire(blocking=False):
            acquired.append(True)
        assert request(hub, "/api/cards")[0] == 503
    finally:
        for _ in acquired:
            hub.slots.release()
    assert request(hub, "/api/cards")[0] == 200


def test_loopback_server_startup_does_not_depend_on_reverse_dns(tmp_path, monkeypatch):
    def unavailable_resolver(*args):
        raise AssertionError("Loopback startup must not call the system resolver")

    monkeypatch.setattr(socket, "getfqdn", unavailable_resolver)
    with running_hub(tmp_path) as server:
        assert server.server_name == "127.0.0.1"
        assert request(server, "/api/cards")[0] == 200


def test_saturated_server_accepts_request_body_after_sending_503(hub):
    acquired = []
    try:
        while hub.slots.acquire(blocking=False):
            acquired.append(True)
        with socket.create_connection(hub.server_address, timeout=3) as client:
            # HTTP clients can send their body after the server has already
            # rejected the headers. Closing with unread input can reset TCP.
            client.sendall(
                b"POST /api/services/video/start HTTP/1.1\r\n"
                b"Host: 127.0.0.1\r\nContent-Length: 2\r\n\r\n"
            )
            response = http.client.HTTPResponse(client)
            try:
                response.begin()
                assert response.status == 503
                assert response.read() == b""
                client.sendall(b"{}")
                client.shutdown(socket.SHUT_WR)
                assert client.recv(1) == b""
            finally:
                response.close()
    finally:
        for _ in acquired:
            hub.slots.release()
    assert not hub.controller.calls
    assert request(hub, "/api/cards")[0] == 200


def test_saturated_server_drains_input_before_closing(hub, monkeypatch):
    unread = []
    closed = threading.Event()
    original = hub.shutdown_request

    def observe_close(connection):
        # Inspect the real receive queue at the transport boundary. This
        # catches unread data even on kernels that still deliver the 503.
        connection.setblocking(False)
        try:
            unread.append(connection.recv(4096, socket.MSG_PEEK))
        except BlockingIOError:
            unread.append(None)
        finally:
            original(connection)
            closed.set()

    monkeypatch.setattr(hub, "shutdown_request", observe_close)
    acquired = []
    try:
        while hub.slots.acquire(blocking=False):
            acquired.append(True)
        assert request(hub, "/api/cards")[0] == 503
        assert closed.wait(3)
        assert unread == [b""], "Rejected HTTP input must be drained before closing TCP"
    finally:
        for _ in acquired:
            hub.slots.release()
    assert request(hub, "/api/cards")[0] == 200


@pytest.mark.parametrize("drip", [False, True])
def test_saturated_server_bounds_drain_for_unfinished_clients(hub, monkeypatch, drip):
    closed = threading.Event()
    original = hub.shutdown_request

    def observe_close(connection):
        try:
            original(connection)
        finally:
            closed.set()

    monkeypatch.setattr(hub, "shutdown_request", observe_close)
    acquired = []
    sender = None
    stop = threading.Event()
    try:
        while hub.slots.acquire(blocking=False):
            acquired.append(True)
        with socket.create_connection(hub.server_address, timeout=3) as client:
            if drip:

                def send_slowly():
                    while not stop.is_set():
                        try:
                            client.sendall(b"x")
                        except OSError:
                            return
                        stop.wait(0.02)

                sender = threading.Thread(target=send_slowly, daemon=True)
                sender.start()
            response = http.client.HTTPResponse(client)
            try:
                response.begin()
                assert response.status == 503
                assert response.read() == b""
                # The peer remains open, optionally sending often enough to
                # defeat a per-recv timeout. The total deadline must still win.
                assert closed.wait(3), "An unfinished client blocked the accept loop"
            finally:
                response.close()
    finally:
        stop.set()
        if sender:
            sender.join(3)
            assert not sender.is_alive()
        for _ in acquired:
            hub.slots.release()
    assert not hub.controller.calls
    assert request(hub, "/api/cards")[0] == 200


def test_duplicate_host_origin_and_token_are_rejected(hub):
    headers = authenticated(hub)
    for key in ("Host", "Origin", "X-CSRF-Token"):
        connection = http.client.HTTPConnection("127.0.0.1", hub.server_port, timeout=3)
        try:
            connection.putrequest("POST", "/api/services/video/start")
            for name, value in headers.items():
                connection.putheader(name, value)
            connection.putheader(key, headers.get(key, f"127.0.0.1:{hub.server_port}"))
            if key != "Host":
                connection.putheader(key, headers[key])
            connection.putheader("Content-Length", "2")
            connection.endheaders(b"{}")
            response = connection.getresponse()
            assert response.status == 403
            response.read()
        finally:
            connection.close()
    assert not hub.controller.calls


def test_http_probe_ignores_proxy_and_does_not_follow_redirects(hub, monkeypatch):
    from devmenu.hub.services import probe_http

    # The root is real HTTP from our fake-service Hub; no personal app is polled.
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    assert probe_http(hub.origin) is True
    # A no-follow probe returns 3xx without contacting the external location.
    from devmenu.hub.server import Handler

    original = Handler._route

    def redirect(self):
        if self.path == "/":
            self.send_response(302)
            self.send_header("Location", "http://must-never-contact.invalid/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            original(self)

    monkeypatch.setattr(Handler, "_route", redirect)
    assert probe_http(hub.origin) is True


@pytest.mark.skipif(os.name == "nt", reason="POSIX Hub SIGINT lifecycle in WSL/Linux")
def test_sigint_during_start_does_not_interrupt_detached_control_client(tmp_path):
    import devmenu

    ready = tmp_path / "hub-ready"
    began = tmp_path / "control-began"
    finished = tmp_path / "control-finished"
    release = tmp_path / "control-release"
    stderr_path = tmp_path / "hub-stderr"
    fake_uv = tmp_path / "fake-uv"
    fake_uv.write_text(
        f"#!{sys.executable}\nimport sys,time\nfrom pathlib import Path\n"
        "if sys.argv[-1] == 'status':\n print('Serveur arrêté.'); sys.exit(1)\n"
        f"Path({str(began)!r}).write_text('began')\n"
        "deadline = time.monotonic() + 5\n"
        f"while not Path({str(release)!r}).exists():\n"
        " if time.monotonic() >= deadline: sys.exit('control release timed out')\n"
        " time.sleep(0.02)\n"
        f"Path({str(finished)!r}).write_text('finished')\n"
        "print('Serveur démarré (PID 123).')\n",
        encoding="utf-8",
    )
    fake_uv.chmod(0o700)
    data = registry(tmp_path)
    data["services"] = [data["services"][1]]
    data["services"][0]["uv"] = str(fake_uv)
    (tmp_path / "services.json").write_text(json.dumps(data), encoding="utf-8")
    program = (
        "import sys,faulthandler\nfaulthandler.dump_traceback_later(3)\n"
        "from pathlib import Path\nfrom devmenu.core.config import atomic_write\n"
        "from devmenu.hub.config import Store\n"
        "from devmenu.hub.server import HubServer\nfrom devmenu.hub.services import Controller\n"
        "store=Store(Path(sys.argv[1]))\n"
        "with HubServer(store,port=0,controller=Controller(store.services,probe=lambda url:False)) as server:\n"
        " faulthandler.cancel_dump_traceback_later()\n"
        " atomic_write(Path(sys.argv[2]),str(server.server_port))\n"
        " try: server.serve_forever()\n except KeyboardInterrupt: pass\n"
    )
    environment = dict(os.environ, PYTHONPATH=str(Path(devmenu.__file__).parent.parent))
    # A file keeps stderr observable without a pipe that could fill and block.
    with stderr_path.open("wb") as stderr:
        child = subprocess.Popen(
            [sys.executable, "-c", program, str(tmp_path), str(ready)],
            env=environment,
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=stderr,
        )

    def diagnostics():
        return (
            f"Hub returncode={child.poll()}, "
            f"stderr:\n{stderr_path.read_text(encoding='utf-8', errors='replace')}"
        )

    def wait_for_marker(path, *, hub_running=True):
        # Each phase has the original five-second bound; startup must not
        # consume the time needed to observe the control client finishing.
        deadline = time.monotonic() + 5
        while not path.exists() and time.monotonic() < deadline:
            if hub_running and child.poll() is not None:
                break
            time.sleep(0.02)
        assert path.exists(), f"Missing {path.name}; {diagnostics()}"
        if hub_running:
            assert child.poll() is None, diagnostics()

    connection = None
    try:
        wait_for_marker(ready)
        port = int(ready.read_text())
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        connection.request("GET", "/api/session")
        session = json.loads(connection.getresponse().read())
        connection.close()
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        connection.request(
            "POST",
            "/api/services/transcript/start",
            "{}",
            {
                "Origin": session["origin"],
                "X-CSRF-Token": session["csrf_token"],
                "Content-Type": "application/json",
            },
        )
        wait_for_marker(began)
        assert not finished.exists(), "Control client must wait until the Hub has exited"
        os.killpg(child.pid, signal.SIGINT)
        assert child.wait(timeout=3) == 0, diagnostics()
        release.write_text("release", encoding="utf-8")
        wait_for_marker(finished, hub_running=False)
        assert finished.exists(), "Closing the Hub must not interrupt a detached start client"
    finally:
        release.write_text("release", encoding="utf-8")
        if connection:
            connection.close()
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=3)


def test_session_exposes_build_snapshot_without_paths(hub):
    status, _, raw = request(hub, "/api/session")
    assert status == 200
    build = json.loads(raw)["build"]
    assert set(build) == {
        "version",
        "commit",
        "state",
        "provenance",
        "built_at",
        "python",
        "platform",
        "mode",
    }
    assert build["mode"] == "foreground"
    assert build == hub.build
    assert request(hub, "/api/session", headers={"Origin": "https://example.invalid"})[0] == 403
