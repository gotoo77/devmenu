"""Optional browser acceptance with two in-memory services, never personal apps.

Provide an existing Playwright Node module and browser. No dependency is installed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import threading
import time
from pathlib import Path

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

        controller = Controller(store.services, runner=runner, probe=probe)
        with HubServer(store, port=0, controller=controller) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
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
                    timeout=100,
                )
            finally:
                server.shutdown()
                thread.join(3)
        assert store.cards()[0]["name"] == "Carte <script>window.hubXss=true</script>"
        assert not any(states.values()), "Browser smoke must leave its fake services stopped"
    print("PASS: browser desktop/mobile, controls, logs escaping, presentation persistence")


if __name__ == "__main__":
    main()
