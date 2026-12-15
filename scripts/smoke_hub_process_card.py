"""Browser acceptance of the process card family with in-memory fake services.

Provide an existing Playwright Node module and browser. No dependency is installed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import threading
from pathlib import Path

from devmenu.hub.config import Store
from devmenu.hub.server import HubServer
from devmenu.hub.services import Controller, Result

PRESENTATION = {"description": "Service factice.", "category": "Qualification"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--playwright-module", required=True)
    parser.add_argument("--browser-executable", required=True)
    parser.add_argument("--screenshots", type=Path, required=True)
    args = parser.parse_args()
    args.screenshots.mkdir(parents=True, exist_ok=True)
    definitions = [
        {
            "id": "web",
            "backend": "systemd",
            "unit": "fake-web.service",
            "url": "http://127.0.0.1:18781",
            "name": "Web factice",
            "icon": "🌐",
            **PRESENTATION,
        },
        {
            "id": "proc-url",
            "backend": "process",
            "argv": ["/bin/true"],
            "cwd": "/",
            "url": "http://127.0.0.1:18782",
            "name": "Processus avec URL",
            "icon": "⚙",
            **PRESENTATION,
        },
        {
            "id": "proc-bare",
            "backend": "process",
            "argv": ["/bin/true"],
            "cwd": "/",
            "name": "Processus sans URL",
            "icon": "⚙",
            **PRESENTATION,
        },
    ]
    active: dict[str, bool] = {}

    def runner(argv: list[str], cwd: Path, timeout: float) -> Result:
        if argv[0].endswith("journalctl"):
            return Result(0, "Journal factice")
        if argv[0].endswith("systemd-run"):
            unit = next(a for a in argv if a.startswith("--unit=")).split("=", 1)[1]
            active[unit + ".service"] = True
            return Result(0, "")
        if argv[2] == "show":
            unit = argv[3]
            if active.get(unit):
                return Result(0, "LoadState=loaded\nActiveState=active\nSubState=running\n")
            state = "LoadState=loaded" if unit.startswith("fake-") else "LoadState=not-found"
            return Result(0, state + "\nActiveState=inactive\nSubState=dead\n")
        active[argv[3]] = argv[2] != "stop"
        return Result(0, "")

    with tempfile.TemporaryDirectory(prefix="devmenu-hub-process-") as temporary:
        directory = Path(temporary)
        (directory / "services.json").write_text(
            json.dumps({"schema_version": 1, "services": definitions}), encoding="utf-8"
        )
        store = Store(directory)
        controller = Controller(
            store.services,
            runner=runner,
            probe=lambda url: (
                url.endswith("18782") and bool(active.get("devmenu-proc-proc-url.service"))
            ),
        )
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
                    timeout=120,
                )
            finally:
                server.shutdown()
                thread.join(3)
    print("PASS: process card family (badge, data-family, aria-label, no HTTP row without URL)")


if __name__ == "__main__":
    main()
