"""Explicit local installers are idempotent and never start or enable a service."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from devmenu.hub.cli import main, render_vid2txt_unit
from devmenu.hub.config import ConfigError, Store


def make_vid2txt(home):
    for relative in (
        "dev/gotoo_vid2txt/target/release/gotoo-vid2txt-web",
        "dev/gotoo_vid2txt/target/release/gotoo-vid2txt",
        ".local/bin/yt-dlp-vid2txt",
        "dev/whisper.cpp/build-cuda/bin/whisper-cli",
    ):
        path = home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fake executable")
        path.chmod(0o700)
    model = home / "dev/whisper.cpp/models/ggml-small.bin"
    model.parent.mkdir(parents=True)
    model.write_text("fake model")


def test_init_resolves_paths_and_is_idempotent_without_starting(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    directory = tmp_path / "settings"
    args = ["--config-dir", str(directory), "init"]
    assert main(args) == 0
    before = (directory / "services.json").read_bytes()
    assert main(args) == 0
    assert (directory / "services.json").read_bytes() == before
    store = Store(directory)
    assert store.services["yt-transcript"].data_dir == tmp_path / "data/yt-transcript"
    assert store.services["yt-transcript"].cwd == tmp_path / "dev/yt_transcript"
    assert len(store.cards()) == 2
    assert not (tmp_path / ".config/systemd").exists()


def test_init_refuses_modified_configuration(tmp_path):
    directory = tmp_path / "config"
    assert main(["--config-dir", str(directory), "init"]) == 0
    path = directory / "services.json"
    path.write_text("invalid existing data")
    assert main(["--config-dir", str(directory), "init"]) == 1
    assert path.read_text() == "invalid existing data"


def test_unit_foreground_absolute_paths_and_no_boot_activation(tmp_path):
    home = tmp_path / "home with spaces%$"
    make_vid2txt(home)
    content = render_vid2txt_unit(home)
    assert "Type=exec" in content
    assert "WorkingDirectory=" in content
    assert "--yt-dlp-bin" in content and "--model" in content
    assert "home with spaces%%$$" in content
    working_directory = next(
        line for line in content.splitlines() if line.startswith("WorkingDirectory=")
    )
    assert "$$" not in working_directory
    assert "[Install]" not in content
    assert "&" not in content
    assert "Restart=no" in content


def test_unit_missing_dependencies_and_control_characters_rejected(tmp_path):
    with pytest.raises(ConfigError):
        render_vid2txt_unit(tmp_path)
    with pytest.raises(ConfigError):
        render_vid2txt_unit(tmp_path / "bad\nname")


@pytest.mark.skipif(
    os.name == "nt" or not shutil.which("systemd-analyze"),
    reason="Linux systemd parser is optional on other CI platforms",
)
def test_generated_unit_is_accepted_by_real_systemd_parser(tmp_path):
    make_vid2txt(tmp_path)
    unit = tmp_path / "devmenu-vid2txt.service"
    unit.write_text(render_vid2txt_unit(tmp_path), encoding="utf-8")
    result = subprocess.run(
        ["systemd-analyze", "--user", "verify", str(unit)],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_unit_install_writes_only_and_requires_explicit_daemon_reload(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    make_vid2txt(tmp_path)
    assert main(["install-vid2txt-unit"]) == 0
    path = tmp_path / "config/systemd/user/devmenu-vid2txt.service"
    before = path.read_bytes()
    assert main(["install-vid2txt-unit"]) == 0
    assert path.read_bytes() == before
    assert "systemctl --user daemon-reload" in capsys.readouterr().out
    path.write_text("my unit")
    assert main(["install-vid2txt-unit"]) == 1
    assert path.read_text() == "my unit"


def test_invalid_config_fails_before_listening(tmp_path, capsys):
    (tmp_path / "services.json").write_text(json.dumps({"schema_version": 9, "services": []}))
    assert main(["--config-dir", str(tmp_path), "serve"]) == 1
    assert "schema_version" in capsys.readouterr().err
