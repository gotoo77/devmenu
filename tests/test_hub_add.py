"""One-command registration from the local assistant."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from devmenu.hub.cli import main
from devmenu.hub.config import Store


class AddTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "services.json"
        self.path.write_text('{"schema_version":1,"services":[]}', encoding="utf-8")
        Store(self.root).save_cards({"schema_version": 1, "cards": []})
        self.initial = self.path.read_bytes()
        self.service = {
            "backend": "systemd",
            "name": "L'atelier",
            "id": "atelier",
            "description": "Exemple",
            "category": "Web",
            "icon": "📦",
            "unit": "atelier.service",
            "url": "http://127.0.0.1:8000",
        }

    def invoke(self, answer):
        data = json.dumps({"schema_version": 1, "service": self.service})
        output = StringIO()
        with (
            redirect_stdout(output),
            redirect_stderr(output),
            patch("builtins.input", side_effect=answer) as prompt,
        ):
            status = main(["--config-dir", str(self.root), "add", data])
        return status, prompt.call_count, output.getvalue()

    def test_confirm_then_noop(self):
        before = (self.root / "cards.json").read_bytes()
        status, prompts, output = self.invoke(["oui"])
        self.assertEqual((status, prompts), (0, 1))
        self.assertIn("dry-run", output)
        self.assertIn(str(self.path), output)
        self.assertIn("atelier", Store(self.root).services)
        self.assertEqual((self.root / "cards.json").read_bytes(), before)
        self.assertEqual(self.invoke([])[:2], (0, 0))

    def test_cancel_or_eof(self):
        for answer in ([""], ["non"], EOFError):
            self.assertEqual(self.invoke(answer)[:2], (0, 1))
            self.assertEqual(self.path.read_bytes(), self.initial)

    def test_invalid_data_before_prompt(self):
        self.service["url"] = "https://example.org"
        self.assertEqual(self.invoke([])[:2], (1, 0))
        self.assertEqual(self.path.read_bytes(), self.initial)

    def test_concurrent_change_before_confirmation(self):
        def change(_prompt):
            self.path.write_text("{}", encoding="utf-8")
            return "oui"

        self.assertEqual(self.invoke(change)[:2], (1, 1))
        self.assertEqual(self.path.read_bytes(), b"{}")

    def test_native(self):
        del self.service["unit"], self.service["url"]
        self.service.update(
            backend="native-windows",
            executable="/mnt/i/Mon jeu/jeu.exe",
            working_directory="/mnt/i/Mon jeu",
        )
        self.assertEqual(self.invoke(["oui"])[:2], (0, 1))
        self.assertEqual(Store(self.root).services["atelier"].backend, "native-windows")
