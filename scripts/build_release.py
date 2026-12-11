"""Build sdist and wheel from a clean, immutable Git snapshot (no publication)."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from datetime import UTC, datetime
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    out = args.outdir.resolve()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)

    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(root), *args], env=env, text=True, encoding="utf-8"
        ).strip()

    if Path(git("rev-parse", "--show-toplevel")).resolve() != root:
        parser.error("The script must reside in the DevMenu Git checkout")
    if git("status", "--porcelain", "--untracked-files=normal"):
        parser.error("Refusing a release build from a dirty checkout")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        parser.error("Output directory must be absent or empty")
    commit = git("rev-parse", "HEAD")
    with tempfile.TemporaryDirectory(prefix="devmenu-build-") as temporary:
        temp = Path(temporary)
        archive = temp / "source.zip"
        stage = temp / "source"
        subprocess.run(
            ["git", "-C", str(root), "archive", "--format=zip", f"--output={archive}", commit],
            env=env,
            check=True,
        )
        with zipfile.ZipFile(archive) as source:
            source.extractall(stage)
        version = tomllib.loads((stage / "pyproject.toml").read_text(encoding="utf-8"))["project"][
            "version"
        ]
        info = {
            "version": version,
            "commit": commit,
            "state": "clean",
            "built_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        (stage / "src/devmenu/_build_info.json").write_text(
            json.dumps(info, sort_keys=True) + "\n", encoding="utf-8"
        )
        out.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(out)],
            cwd=stage,
            env=env,
            check=True,
        )
        print(json.dumps(info, sort_keys=True))


if __name__ == "__main__":
    main()
