"""Install a wheel in a throwaway venv and exercise its entry point outside the repo."""

from __future__ import annotations

import argparse
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--expect-commit")
    args = parser.parse_args()
    wheel = args.wheel.resolve()
    with zipfile.ZipFile(wheel) as archive:
        provenance = (
            json.loads(archive.read("devmenu/_build_info.json"))
            if "devmenu/_build_info.json" in archive.namelist()
            else None
        )
        for asset in (
            "index.html",
            "style.css",
            "app.js",
            "logo-devmenu.svg",
            "logo-devmenu-hub.svg",
            "favicon.ico",
        ):
            assert f"devmenu/hub/assets/{asset}" in archive.namelist()
        example = next(
            name
            for name in archive.namelist()
            if name.endswith("/share/devmenu/examples/hub/.devmenu-hub.json")
        )
        manifest_bytes = archive.read(example)
        assert any(name.endswith("/share/doc/devmenu/hub-p02.md") for name in archive.namelist())
    if args.expect_commit is not None:
        assert provenance is not None and provenance["commit"] == args.expect_commit
    with tempfile.TemporaryDirectory(prefix="devmenu-hub-wheel-") as temporary:
        root = Path(temporary)
        environment = dict(os.environ)
        environment.pop("PYTHONPATH", None)
        subprocess.run(
            ["uv", "venv", "--python", sys.executable, str(root / "venv")],
            cwd=root,
            env=environment,
            check=True,
        )
        bin_dir = root / "venv" / ("Scripts" if os.name == "nt" else "bin")
        python = bin_dir / ("python.exe" if os.name == "nt" else "python")
        entry = bin_dir / ("devmenu-hub.exe" if os.name == "nt" else "devmenu-hub")
        subprocess.run(
            ["uv", "pip", "install", "--python", str(python), "--no-deps", str(wheel)],
            cwd=root,
            env=environment,
            check=True,
        )
        subprocess.run(
            [str(entry), "--help"], cwd=root, env=environment, check=True, stdout=subprocess.DEVNULL
        )
        unrelated = root / "unrelated-repository"
        unrelated.mkdir()
        git_env = {k: v for k, v in environment.items() if not k.startswith("GIT_")}
        subprocess.run(
            ["git", "init", "--quiet", "--template=", str(unrelated)], env=git_env, check=True
        )
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Wheel Smoke",
                "-c",
                "user.email=wheel@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "--quiet",
                "--allow-empty",
                "-m",
                "test: unrelated repository",
            ],
            cwd=unrelated,
            env=git_env,
            check=True,
        )
        foreign_commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=unrelated, env=git_env, text=True
        ).strip()
        tui_entry = bin_dir / ("devmenu.exe" if os.name == "nt" else "devmenu")
        expected_commit = provenance["commit"] if provenance else "unknown"
        for command in (tui_entry, entry):
            args = [str(command), "--version"]
            first = subprocess.check_output(args, cwd=root, env=environment, text=True)
            second = subprocess.check_output(args, cwd=unrelated, env=environment, text=True)
            assert first == second
            assert f"commit={expected_commit} |" in second
            assert foreign_commit not in second
            assert f"provenance={'build' if provenance else 'installed'}" in second
        config = root / "settings"
        config.mkdir()
        (config / "services.json").write_text(
            '{"schema_version":1,"services":[]}', encoding="utf-8"
        )
        manifest = root / ".devmenu-hub.json"
        manifest.write_bytes(manifest_bytes)
        for mode in ("--dry-run", "--apply", "--apply"):
            subprocess.run(
                [str(entry), "--config-dir", str(config), "register", str(manifest), mode],
                cwd=root,
                env=environment,
                check=True,
            )
        assert not (config / "cards.json").exists()
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        child = subprocess.Popen(
            [str(entry), "--config-dir", str(config), "serve", "--port", str(port)],
            cwd=root,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 10
            while True:
                try:
                    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                    connection.request("GET", "/api/session")
                    response = connection.getresponse()
                    assert response.status == 200
                    session = json.loads(response.read())
                    assert session["build"]["commit"] == expected_commit
                    assert session["build"]["mode"] == "foreground"
                    connection.close()
                    break
                except OSError:
                    connection.close()
                    if child.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("Installed Hub did not start") from None
                    time.sleep(0.05)
            for path, mime in (
                ("/", "text/html"),
                ("/app.js", "text/javascript"),
                ("/style.css", "text/css"),
                ("/logo-devmenu-hub.svg", "image/svg+xml"),
                ("/favicon.svg", "image/svg+xml"),
                ("/favicon.ico", "image/x-icon"),
            ):
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                try:
                    connection.request("GET", path)
                    response = connection.getresponse()
                    assert response.status == 200 and mime in response.getheader("Content-Type")
                    assert response.read()
                finally:
                    connection.close()
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            try:
                connection.request("GET", "/api/cards")
                response = connection.getresponse()
                assert response.status == 200
                data = json.loads(response.read())
                assert data["catalog"][0]["service_id"] == "example-app"
                assert data["catalog"][0]["tags"] == ["Local", "Web"]
                assert data["cards"][0]["service_id"] == "example-app"
            finally:
                connection.close()
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            try:
                connection.request(
                    "PUT",
                    "/api/cards",
                    '{"schema_version":1,"cards":[]}',
                    {
                        "Content-Type": "application/json",
                        "Origin": session["origin"],
                        "X-CSRF-Token": session["csrf_token"],
                    },
                )
                response = connection.getresponse()
                assert response.status == 200
                assert json.loads(response.read())["cards"] == []
            finally:
                connection.close()
        finally:
            child.terminate()
            child.communicate(timeout=5)
        assert json.loads((config / "cards.json").read_text())["cards"] == []
    print(
        "PASS: installed wheel outside repository, entry point, assets, API and atomic persistence"
    )


if __name__ == "__main__":
    main()
