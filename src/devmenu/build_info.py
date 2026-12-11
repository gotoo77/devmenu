"""Diagnostic provenance, not a signature or integrity attestation."""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
from functools import cache
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from devmenu import __version__


def _git(root: Path, *args: str) -> str | None:
    # An unrelated project's Git environment must not select our repository.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=2,
            check=True,
        )
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _valid_commit(value: object) -> bool:
    return (
        isinstance(value, str) and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", value) is not None
    )


def _editable(root: Path) -> bool:
    try:
        raw = distribution("devmenu").read_text("direct_url.json")
        data = json.loads(raw or "{}")
        url = urlsplit(data["url"])
        return bool(
            data.get("dir_info", {}).get("editable") is True
            and url.scheme == "file"
            and url.netloc in ("", "localhost")
            and Path(url2pathname(url.path)).resolve() == root
        )
    except (PackageNotFoundError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def _collect(package: Path, version: str) -> dict[str, str]:
    package = package.resolve()
    system = platform.system()
    if system == "Linux" and "microsoft" in platform.release().lower():
        system = "Linux/WSL"
    info = {
        "version": version,
        "commit": "unknown",
        "state": "unknown",
        "provenance": "installed",
        "built_at": "unknown",
        "python": platform.python_version(),
        "platform": f"{system}/{platform.machine()}",
    }
    # Frozen provenance has priority. Never query Git for such a package.
    manifest = package / "_build_info.json"
    if manifest.exists():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            if (
                isinstance(data, dict)
                and data.get("version") == version
                and _valid_commit(data.get("commit"))
                and data.get("state") == "clean"
                and isinstance(data.get("built_at"), str)
                and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", data["built_at"])
            ):
                info.update(
                    commit=data["commit"],
                    state="clean",
                    provenance="build",
                    built_at=data["built_at"],
                )
        except (OSError, ValueError, TypeError):
            pass
        return info

    # Only the actual src/devmenu checkout is eligible, never the caller's cwd.
    root = package.parent.parent
    if package.parent.name != "src" or not (root / "pyproject.toml").is_file():
        return info
    info["provenance"] = "editable" if _editable(root) else "source"
    if not (root / ".git").exists():
        return info
    top = _git(root, "rev-parse", "--show-toplevel")
    if top is None or Path(top).resolve() != root:
        return info
    commit = _git(root, "rev-parse", "HEAD")
    if commit is None or not _valid_commit(commit):
        return info
    # Require the package itself to be tracked; untracked changes count as dirty.
    if _git(root, "ls-files", "--error-unmatch", "src/devmenu/__init__.py") is None:
        return info
    status = _git(root, "status", "--porcelain", "--untracked-files=normal")
    info["commit"] = commit
    if status is not None:
        info["state"] = "dirty" if status else "clean"
    return info


@cache
def build_info() -> dict[str, str]:
    """Snapshot at first use, shared by CLI/TUI/Hub in this process."""
    return _collect(Path(__file__).parent, __version__)


def version_text() -> str:
    info = build_info()
    return (
        f"v{info['version']} | commit={info['commit']} | state={info['state']} | "
        f"provenance={info['provenance']} | built_at={info['built_at']} | "
        f"Python {info['python']} | {info['platform']}"
    )
