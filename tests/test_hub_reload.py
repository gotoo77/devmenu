"""Explicit catalog reload on the same live server, without personal apps."""

import http.client
import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from devmenu.hub.config import Store
from devmenu.hub.server import HubServer
from devmenu.hub.services import Controller, Result


def web(sid, port):
    return {
        "id": sid,
        "name": sid,
        "category": "Test",
        "description": "Service factice",
        "icon": "W",
        "backend": "systemd",
        "unit": f"{sid}.service",
        "url": f"http://127.0.0.1:{port}",
    }


def proc(sid):
    return {
        "id": sid,
        "name": sid,
        "category": "Test",
        "description": "Processus factice",
        "icon": "P",
        "backend": "process",
        "argv": ["/bin/true"],
        "cwd": "/",
    }


def game(sid):
    return {
        "id": sid,
        "name": sid,
        "category": "Test",
        "description": "Jeu factice",
        "icon": "G",
        "backend": "native-windows",
        "executable": f"/mnt/i/games/{sid}.exe",
        "working_directory": "/mnt/i/games",
    }


class ReloadTests(unittest.TestCase):
    def write(self, *services):
        self.path.write_text(
            json.dumps({"schema_version": 1, "services": services}), encoding="utf-8"
        )

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.path = root / "services.json"
        self.initial = [web("first", 18001), game("one")]
        self.write(*self.initial)
        self.store = Store(root)
        self.store.save_cards({"schema_version": 1, "cards": self.store.cards()})
        self.before = self.store.cards_path.read_bytes()
        self.calls = []

        def runner(argv, cwd, timeout):
            self.calls.append(argv)
            return Result(0, "LoadState=loaded\nActiveState=active\nSubState=running\n")

        self.ctrl = Controller(
            self.store.services, runner=runner, probe=lambda url: True, native_systemd_scope=True
        )
        self.server = HubServer(self.store, 0, self.ctrl, systemd_managed=True)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.server.shutdown)

    def request(self, method="POST", path="/api/catalog/reload", body="{}", **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            defaults = {
                "Origin": self.server.origin,
                "X-CSRF-Token": self.server.token,
                "Content-Type": "application/json",
            }
            conn.request(method, path, body, defaults | headers)
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_reload_adds_process_card_and_requires_systemd_run(self):
        self.write(*self.initial, proc("daemon"))
        with patch("devmenu.hub.server.os.access", return_value=False):
            status, _ = self.request()
            self.assertNotEqual(status, 200)
            self.assertEqual(len(self.store.services), 2)
        with patch("devmenu.hub.server.os.access", return_value=True):
            status, data = self.request()
        self.assertEqual(status, 200)
        self.assertEqual(data["added"], 1)
        entry = next(item for item in data["catalog"] if item["service_id"] == "daemon")
        self.assertEqual(entry["backend"], "process")
        self.assertIsNone(entry["url"])
        self.assertNotIn("argv", entry)
        self.assertIn("daemon", self.ctrl.locks)

    def test_reload_preserves_live_state(self):
        token = self.server.token
        native = self.ctrl.native["one"]
        lock = self.ctrl.locks["first"]
        self.write(*self.initial, web("second", 18002), game("two"))
        registry = self.path.read_bytes()
        self.assertEqual(len(self.request("GET", "/api/cards", None)[1]["catalog"]), 2)
        with lock, patch("devmenu.hub.server.os.access", return_value=True):
            status, data = self.request()
            self.assertEqual(status, 200)
            self.assertEqual(data["added"], 2)
            self.assertIs(lock, self.ctrl.locks["first"])
            self.assertEqual(self.ctrl.status("first")["state"], "transitioning")
        self.assertEqual(self.request()[1]["added"], 0)
        self.assertIs(native, self.ctrl.native["one"])
        self.assertTrue(self.ctrl.native["two"].systemd_scope)
        self.assertEqual(self.server.token, token)
        self.assertEqual(self.store.cards_path.read_bytes(), self.before)
        self.assertEqual(self.path.read_bytes(), registry)
        self.assertEqual(self.calls, [])
        self.assertEqual(len(data["catalog"]), 4)
        self.assertNotIn("executable", str(data))
        code, result = self.request("GET", "/api/services/two/status", None)
        self.assertEqual((code, result["state"]), (200, "unknown"))
        code, result = self.request("GET", "/api/services/second/status", None)
        self.assertEqual((code, result["state"]), (200, "active"))

    def test_invalid_reload_never_publishes_partial_state(self):
        original = self.store.services
        valid = web("second", 18002)
        for invalid in (
            [*self.initial, valid, web("third", 18001)],
            [*self.initial, valid, dict(web("third", 18003), unit="first.service")],
            [dict(self.initial[0], unit="other.service"), self.initial[1], valid],
            [*self.initial, valid, game("one")],
        ):
            self.write(*invalid)
            self.assertEqual(self.request()[0], 400)
            self.assertIs(self.store.services, original)
            self.assertNotIn("second", self.ctrl.locks)
        self.path.write_text("{", encoding="utf-8")
        self.assertEqual(self.request()[0], 400)
        self.assertEqual(self.request("GET", "/api/cards", None)[0], 200)
        self.assertEqual(self.request("GET", "/api/services/second/status", None)[0], 404)
        self.assertEqual(self.calls, [])

    def test_runtime_prerequisite_and_invalid_cards_reject_all_additions(self):
        self.write(*self.initial, web("second", 18002), game("two"))
        with patch("devmenu.hub.server.os.access", return_value=False):
            self.assertEqual(self.request()[0], 400)
        self.assertNotIn("second", self.ctrl.services)
        self.assertNotIn("two", self.ctrl.native)
        self.write(*self.initial, web("second", 18002))
        self.store.cards_path.write_text("{", encoding="utf-8")
        self.assertEqual(self.request()[0], 400)
        self.assertNotIn("second", self.ctrl.services)
        self.assertEqual(self.store.cards_path.read_bytes(), b"{")

    def test_legacy_backend_cannot_be_added_to_managed_hub(self):
        legacy = web("legacy", 18009)
        del legacy["unit"]
        base = str(self.path.parent)
        legacy.update(backend="yt-transcript", cwd=base, uv=base, data_dir=base)
        self.write(*self.initial, legacy)
        self.assertIn("legacy", Store(self.path.parent).services)
        self.assertEqual(self.request()[0], 400)
        self.assertNotIn("legacy", self.ctrl.services)

    def test_removal_even_when_hidden(self):
        self.store.save_cards({"schema_version": 1, "cards": []})
        self.write(self.initial[0])
        self.assertEqual(self.request()[0], 400)
        self.assertIn("one", self.ctrl.native)
        self.assertIn("one", self.store.services)

    def test_protected_and_no_client_definitions(self):
        self.write(*self.initial, web("second", 18002))
        self.assertEqual(self.request("GET", body=None)[0], 405)
        self.assertEqual(self.request(Origin="https://example.org")[0], 403)
        self.assertEqual(self.request(**{"X-CSRF-Token": "bad"})[0], 403)
        self.assertEqual(self.request(body='{"path":"services.json"}')[0], 400)
        self.assertNotIn("second", self.store.services)
        self.assertEqual(self.calls, [])
