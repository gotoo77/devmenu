"""Optional browser acceptance with three in-memory services, never personal apps.

Provide an existing Playwright Node module and browser. No dependency is installed.
"""

from __future__ import annotations

import argparse
import http.client
import json
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from devmenu.hub.cli import main as hub_cli
from devmenu.hub.config import Store
from devmenu.hub.server import HubServer
from devmenu.hub.services import Controller, Result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--playwright-module", required=True)
    parser.add_argument("--browser-executable", required=True)
    parser.add_argument("--screenshots", type=Path, required=True)
    args = parser.parse_args()
    args.screenshots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="devmenu-hub-browser-") as temporary:
        directory = Path(temporary)
        definitions = []
        states: dict[str, bool] = {}
        for sid, port, name, icon in (
            ("video", 18780, "Vidéo factice", "🎬"),
            ("transcript", 15001, "Transcript factice", "📝"),
        ):
            unit = f"fake-{sid}.service"
            states[unit] = False
            definitions.append(
                {
                    "id": sid,
                    "backend": "systemd",
                    "unit": unit,
                    "url": f"http://127.0.0.1:{port}",
                    "name": name,
                    "description": "Service factice pour qualification sans application personnelle.",
                    "category": "Qualification",
                    "icon": icon,
                }
            )
        (directory / "services.json").write_text(
            json.dumps({"schema_version": 1, "services": definitions}), encoding="utf-8"
        )
        store = Store(directory)
        store.save_cards({"schema_version": 1, "cards": store.cards()})
        before_cards = store.cards_path.read_bytes()
        third = {
            "id": "third",
            "backend": "systemd",
            "unit": "generic-third.service",
            "url": "http://127.0.0.1:18002",
            "name": "Application générique",
            "description": "Organisation de séjours",
            "category": "Organisation",
            "icon": "📅",
            "tags": ["Python", "<img src=x onerror=window.hubXss=true>", "Straße", "ΟΣ"],
        }
        manifest = directory / ".devmenu-hub.json"
        manifest.write_text(json.dumps({"schema_version": 1, "service": third}), encoding="utf-8")

        def runner(argv: list[str], cwd: Path, timeout: float) -> Result:
            if argv[0].endswith("journalctl"):
                return Result(
                    0,
                    '<script>window.hubXss=true</script>\n<img src=x onerror="window.hubXss=true">\nJournal factice',
                )
            action, unit = argv[2:4]
            if action != "show":
                time.sleep(0.25)
                states[unit] = action != "stop"
                return Result(0, "")
            return Result(
                0,
                "LoadState=loaded\n"
                + (
                    "ActiveState=active\nSubState=running\n"
                    if states[unit]
                    else "ActiveState=inactive\nSubState=dead\n"
                ),
            )

        def probe(url: str) -> bool:
            definition = next(item for item in definitions if item["url"] == url)
            return states[definition["unit"]]

        # Register on disk while the Hub runs. Only an explicit reload may add the service.
        controller = Controller(store.services, runner=runner, probe=probe)
        with HubServer(store, port=0, controller=controller) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for mode in ("--dry-run", "--apply"):
                    assert (
                        hub_cli(["--config-dir", str(directory), "register", str(manifest), mode])
                        == 0
                    )
                connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    connection.request("GET", "/api/cards")
                    response = connection.getresponse()
                    assert response.status == 200
                    assert len(json.loads(response.read())["catalog"]) == 2
                finally:
                    connection.close()
                assert store.cards_path.read_bytes() == before_cards
                definitions.append(third)
                states[third["unit"]] = False
                subprocess.run(
                    [
                        "node",
                        str(Path(__file__).with_suffix(".cjs")),
                        server.origin,
                        args.playwright_module,
                        args.browser_executable,
                        str(args.screenshots.resolve()),
                    ],
                    check=True,
                    timeout=160,
                )
            finally:
                server.shutdown()
                thread.join(3)
        store = Store(directory)
        assert len(store.catalog()) == 3 and len(store.cards()) == 2
        # The same catalog and selection also survive a fresh server instance.
        with HubServer(store, port=0) as restarted:
            thread = threading.Thread(target=restarted.serve_forever, daemon=True)
            thread.start()
            client = http.client.HTTPConnection("127.0.0.1", restarted.server_port, timeout=5)
            try:
                client.request("GET", "/api/cards")
                response = client.getresponse()
                assert response.status == 200
                saved = json.loads(response.read())
                assert saved["catalog"] == store.catalog() and saved["cards"] == store.cards()
            finally:
                client.close()
                restarted.shutdown()
                thread.join(3)
        assert store.cards()[0]["name"] == "Carte <script>window.hubXss=true</script>"
        assert not any(states.values()), "Browser smoke must leave its fake services stopped"
    print(
        "PASS: third manifest/register/reload/select/controls; filters, pending state, text safety, desktop/mobile, persistence"
    )


if __name__ == "__main__":
    main()
