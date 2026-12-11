import http.client
import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from devmenu.hub.config import Store
from devmenu.hub.server import HubServer
from devmenu.hub.services import Controller, Result
from devmenu.hub.vid2txt_identity import UNIT


class IdentityHTTPTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        services = [
            {
                "id": sid,
                "backend": "systemd",
                "unit": unit,
                "url": f"http://127.0.0.1:{port}",
                "name": sid,
                "description": "Test",
                "category": "Test",
                "icon": "V",
            }
            for sid, unit, port in [("video", UNIT, 18780), ("vid2txt", "other.service", 18781)]
        ]
        (root / "services.json").write_text(
            json.dumps({"schema_version": 1, "services": services}), encoding="utf-8"
        )
        store = Store(root)
        self.calls = []

        def runner(argv, cwd, timeout):
            self.calls.append(argv)
            return Result(0, "LoadState=loaded\nMainPID=0\nWorkingDirectory=/private\n")

        controller = Controller(store.services, runner=runner)
        self.server = HubServer(store, port=0, controller=controller)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.server.shutdown)

    def request(self, method="POST", path="/api/services/video/identity", body="{}", **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            defaults = {
                "Content-Type": "application/json",
                "Origin": self.server.origin,
                "X-CSRF-Token": self.server.token,
            }
            conn.request(method, path, body, defaults | headers)
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_explicit_and_scoped(self):
        code, data = self.request("GET", "/api/cards", None)
        self.assertEqual(code, 200)
        catalog = {item["service_id"]: item for item in data["catalog"]}
        self.assertEqual(data["identity_service_ids"], ["video"])
        self.assertNotIn("can_observe_identity", catalog["video"])
        self.assertNotIn("can_observe_identity", catalog["vid2txt"])
        self.assertEqual(self.calls, [])
        code, report = self.request()
        self.assertEqual(code, 200)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][:4], ["/usr/bin/systemctl", "--user", "show", UNIT])
        self.assertNotIn("/private", str(report))
        self.assertIsNone(report["build"]["commit"])

    def test_reject_before_probe(self):
        self.assertEqual(self.request("GET", body=None)[0], 405)
        self.assertEqual(self.request(path="/api/services/vid2txt/identity")[0], 404)
        self.assertEqual(self.request(body='{"path":"/tmp"}')[0], 400)
        self.assertEqual(self.request(Origin="http://example.org")[0], 403)
        self.assertEqual(self.request(**{"X-CSRF-Token": "bad"})[0], 403)
        with self.server.identity_lock:
            self.assertEqual(self.request()[0], 409)
        self.assertEqual(self.calls, [])
