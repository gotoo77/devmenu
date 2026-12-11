"""Provenance is bounded, explicit, and never borrowed from cwd."""

import json
from pathlib import Path
from unittest.mock import Mock

from devmenu import __version__
from devmenu.build_info import _collect
from devmenu.hub.cli import main as hub_main
from devmenu.main import main as tui_main


def test_frozen_build_does_not_consult_git(tmp_path, monkeypatch):
    git = Mock(side_effect=AssertionError("Git must not be used by installed packages"))
    monkeypatch.setattr("devmenu.build_info._git", git)
    package = tmp_path / "site-packages" / "devmenu"
    package.mkdir(parents=True)
    (package / "_build_info.json").write_text(
        json.dumps(
            {
                "version": "1.1.0",
                "commit": "a" * 40,
                "state": "clean",
                "built_at": "2026-12-11T18:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    info = _collect(package, "1.1.0")
    assert info["commit"] == "a" * 40
    assert info["provenance"] == "build"
    assert info["state"] == "clean"
    assert _collect(package, "1.2.0")["commit"] == "unknown"
    git.assert_not_called()


def test_unidentified_install_never_borrows_cwd_git(tmp_path, monkeypatch):
    monkeypatch.setattr("devmenu.build_info._git", Mock(side_effect=AssertionError))
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    info = _collect(tmp_path / "venv/site-packages/devmenu", "1.0.0")
    assert info["commit"] == "unknown"
    assert info["provenance"] == "installed"


def test_source_uses_its_own_root_and_reports_dirty(tmp_path, monkeypatch):
    root = (tmp_path / "devmenu").resolve()
    package = root / "src/devmenu"
    package.mkdir(parents=True)
    (root / "pyproject.toml").touch()
    (root / ".git").touch()
    git = Mock(
        side_effect=[str(root), "b" * 40, "src/devmenu/build_info.py", " M src/devmenu/main.py"]
    )
    monkeypatch.setattr("devmenu.build_info._git", git)
    monkeypatch.setattr("devmenu.build_info._editable", lambda root: True)
    monkeypatch.chdir(tmp_path)
    info = _collect(package, "1.0.0")
    assert info["commit"] == "b" * 40
    assert info["state"] == "dirty"
    assert info["provenance"] == "editable"
    assert all(call.args[0] == root for call in git.call_args_list)


def test_hub_version_without_configuration(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert hub_main(["--version"]) == 0
    assert f"DevMenu Hub v{__version__}" in capsys.readouterr().out
    assert not list(Path.cwd().iterdir())


def test_tui_version_without_configuration(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["devmenu", "--version"])
    assert tui_main() == 0
    assert f"DevMenu v{__version__}" in capsys.readouterr().out
    assert not list(Path.cwd().iterdir())
