"""Read-only WSL probe: python -m devmenu.hub.vid2txt_identity."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from devmenu.hub.services import ControlError, Runner, run_bounded

UNIT = "devmenu-vid2txt.service"
BINARY = "gotoo-vid2txt-web"


def _source(root: Path, run: Runner) -> dict[str, Any]:
    source: dict[str, Any] = {"worktree": root.name}
    if not (root / ".git").exists():
        return source
    result = run(
        [
            "/usr/bin/git",
            "--no-optional-locks",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.untrackedCache=false",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "protocol.allow=never",
            "-c",
            "status.submoduleSummary=false",
            "status",
            "--porcelain=v2",
            "--branch",
            "--untracked-files=normal",
        ],
        root,
        3,
    )
    if result.code or result.truncated:
        return source
    rows = result.output.splitlines()
    fields = {
        row.split(" ", 2)[1]: row.split(" ", 2)[2]
        for row in rows
        if row.startswith("# branch.") and row.count(" ") >= 2
    }
    oid = fields.get("branch.oid", "")
    head = fields.get("branch.head")
    if not head or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", oid):
        return source
    detached = head == "(detached)"
    source.update(
        commit=oid,
        branch=None if detached else head,
        detached=detached,
        dirty=any(not row.startswith("# ") for row in rows),
    )
    counts = re.fullmatch(r"\+(\d+) -(\d+)", fields.get("branch.ab", ""))
    if not detached and fields.get("branch.upstream") and counts:
        source.update(
            upstream_local=fields["branch.upstream"],
            ahead=int(counts[1]),
            behind=int(counts[2]),
        )
    return source


def observe(run: Runner = run_bounded) -> dict[str, Any]:
    """Never infer build metadata from a checkout, file date or process name."""
    process: dict[str, Any] = {"pid": None, "executable": None, "identity": None}
    build: dict[str, Any] = {"version": None, "commit": None, "built_at": None}
    report: dict[str, Any] = {"source": None, "build": build, "process": process}
    try:
        unit = run(
            [
                "/usr/bin/systemctl",
                "--user",
                "show",
                UNIT,
                "--property=WorkingDirectory,MainPID,LoadState",
            ],
            Path("/"),
            2,
        )
        if unit.code or unit.truncated:
            return report
        props = dict(line.split("=", 1) for line in unit.output.splitlines() if "=" in line)
        if props.get("LoadState") != "loaded":
            return report
        raw = props.get("MainPID", "")
        exe = None
        if re.fullmatch(r"[1-9][0-9]{0,8}", raw):
            process["pid"] = int(raw)
            exe = Path("/proc") / raw / "exe"
            try:
                process["executable"] = exe.readlink().name
            except OSError:
                exe = None

        root = Path(props.get("WorkingDirectory", ""))
        dev = Path.home() / "dev"
        if root not in (dev / "gotoo_vid2txt", dev / "gotoo_vid2txt-deploy") or root.is_symlink():
            return report
        candidate = root / "target/release" / BINARY
        build["candidate_present"] = candidate.is_file()
        if exe is not None:
            try:
                process["same_file_as_candidate"] = exe.samefile(candidate)
            except OSError:
                process["same_file_as_candidate"] = None
        report["source"] = _source(root, run)
    except (OSError, ControlError):
        return report
    return report


if __name__ == "__main__":
    print(json.dumps(observe(), indent=2))
