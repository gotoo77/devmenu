"""Portable registration changes only a valid isolated trusted registry."""

import copy
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from devmenu.hub.cli import main
from devmenu.hub.config import Store, parse_registry
from test_hub_config import registry


@pytest.fixture
def registration(tmp_path):
    directory = tmp_path / "config"
    directory.mkdir()
    (directory / "services.json").write_text(json.dumps(registry(tmp_path)), encoding="utf-8")
    store = Store(directory)
    store.save_cards({"schema_version": 1, "cards": [store.cards()[1]]})
    definition = {
        "id": "third",
        "backend": "systemd",
        "unit": "third.service",
        "url": "http://127.0.0.1:8000",
        "name": "Third application",
        "description": "A generic third service",
        "category": "Organisation",
        "icon": "📅",
        "tags": [" Python  ", "python", "Local   web"],
    }
    manifest = tmp_path / ".devmenu-hub.json"
    manifest.write_text(json.dumps({"schema_version": 1, "service": definition}), encoding="utf-8")
    return directory, manifest, definition


def run_registration(registration, mode="--apply"):
    directory, manifest, _ = registration
    return main(["--config-dir", str(directory), "register", str(manifest), mode])


def snapshot(directory):
    return {
        str(p.relative_to(directory)): p.read_bytes() for p in directory.rglob("*") if p.is_file()
    }


def test_dry_run_no_files_and_apply_preserves_cards_and_existing_services(registration, capsys):
    directory, _, definition = registration
    before = snapshot(directory)
    assert run_registration(registration, "--dry-run") == 0
    assert snapshot(directory) == before
    assert sorted(p.name for p in directory.iterdir()) == ["cards.json", "services.json"]
    assert "AJOUT" in capsys.readouterr().out
    old_store = Store(directory)
    assert run_registration(registration) == 0
    output = capsys.readouterr().out
    assert "third.service" in output and "8000" in output
    fresh = Store(directory)
    assert "third" not in old_store.services  # Loaded only on restart.
    assert fresh.catalog()[-1]["tags"] == ["Python", "Local web"]
    assert fresh.services["third"].tags == ("Python", "Local web")
    assert fresh.services["video"] == old_store.services["video"]
    assert fresh.services["transcript"] == old_store.services["transcript"]
    assert (directory / "cards.json").read_bytes() == before["cards.json"]
    assert [card["service_id"] for card in fresh.cards()] == ["transcript"]
    selected = {"service_id": "third", "order": 9, **fresh.services["third"].presentation}
    fresh.save_cards({"schema_version": 1, "cards": [*fresh.cards(), selected]})
    assert Store(directory).cards()[-1]["service_id"] == "third"
    assert definition["id"] == "third"


def test_noop_normalized_tags_does_not_rewrite_registry(registration, monkeypatch, capsys):
    directory, manifest, _ = registration
    assert run_registration(registration) == 0
    before = snapshot(directory)
    timestamp = (directory / "services.json").stat().st_mtime_ns
    data = json.loads(manifest.read_text())
    data["service"]["tags"] = ["Python", "Local web", "LOCAL WEB"]
    manifest.write_text(json.dumps(data))
    assert run_registration(registration) == 0
    assert "NO-OP" in capsys.readouterr().out
    assert snapshot(directory) == before
    assert (directory / "services.json").stat().st_mtime_ns == timestamp


def test_registration_preserves_personal_tags_bytes(registration):
    directory, _, _ = registration
    store = Store(directory)
    cards = store.cards()
    cards[0]["personal_tags"] = ["Personnel", "A,B"]
    store.save_cards({"schema_version": 1, "cards": cards})
    before = store.cards_path.read_bytes()
    assert run_registration(registration, "--dry-run") == 0
    assert store.cards_path.read_bytes() == before
    assert run_registration(registration) == 0
    assert store.cards_path.read_bytes() == before
    assert Store(directory).cards()[0]["personal_tags"] == ["Personnel", "A,B"]


def test_absent_tags_equivalent_to_empty_and_missing_cards_show_all(registration):
    directory, manifest, _ = registration
    (directory / "cards.json").unlink()
    data = json.loads(manifest.read_text())
    data["service"].pop("tags")
    manifest.write_text(json.dumps(data))
    assert run_registration(registration) == 0
    before = (directory / "services.json").read_bytes()
    data["service"]["tags"] = []
    manifest.write_text(json.dumps(data))
    assert run_registration(registration) == 0
    assert (directory / "services.json").read_bytes() == before
    assert not (directory / "cards.json").exists()
    assert len(Store(directory).cards()) == 3


@pytest.mark.parametrize("mode", [[], ["--apply", "--dry-run"]])
def test_cli_requires_exactly_one_mode(registration, mode):
    directory, manifest, _ = registration
    before = snapshot(directory)
    with pytest.raises(SystemExit) as error:
        main(["--config-dir", str(directory), "register", str(manifest), *mode])
    assert error.value.code == 2
    assert snapshot(directory) == before


@pytest.mark.parametrize(
    "change",
    [
        {"id": "video"},
        {"unit": "devmenu-vid2txt.service"},
        {"url": "http://127.0.0.1:8780"},
        {"url": "http://127.0.0.1:5001"},
        {"backend": "yt-transcript"},
        {"argv": ["echo", "bad"]},
        {"url": "http://localhost:8000"},
        {"tags": "Python"},
        {"tags": [1]},
        {"tags": [""]},
        {"tags": ["x" * 49]},
        {"tags": ["tag"] * 17},
        {"tags": ["bad\nlabel"]},
    ],
)
def test_refusals_preserve_all_files(registration, change, capsys):
    directory, manifest, _ = registration
    data = json.loads(manifest.read_text())
    data["service"].update(change)
    manifest.write_text(json.dumps(data))
    before = snapshot(directory)
    for mode in ("--dry-run", "--apply"):
        assert run_registration(registration, mode) == 1
        assert snapshot(directory) == before
    assert "REFUS" in capsys.readouterr().err


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        {},
        {"schema_version": 2, "service": {}},
        {"schema_version": True, "service": {}},
        {"schema_version": 1, "service": {}, "future": True},
    ],
)
def test_invalid_manifest_envelope(registration, data):
    directory, manifest, _ = registration
    manifest.write_text(json.dumps(data))
    before = snapshot(directory)
    assert run_registration(registration) == 1
    assert snapshot(directory) == before


@pytest.mark.parametrize("name", ["services.json", "cards.json"])
def test_corrupt_configuration_is_never_overwritten(registration, name, capsys):
    directory, _, _ = registration
    (directory / name).write_text("{broken")
    before = snapshot(directory)
    assert run_registration(registration) == 1
    assert snapshot(directory) == before
    assert "restaurer" in capsys.readouterr().err


def test_missing_registry_does_not_initialize_or_create_auxiliary_files(registration, capsys):
    directory, _, _ = registration
    (directory / "services.json").unlink()
    before = snapshot(directory)
    assert run_registration(registration, "--dry-run") == 1
    assert run_registration(registration) == 1
    assert snapshot(directory) == before
    assert "init" in capsys.readouterr().err


def test_nonexistent_config_dir_dry_run_and_apply_do_not_create_it(registration):
    directory, manifest, definition = registration
    missing = directory / "missing"
    for mode in ("--dry-run", "--apply"):
        assert run_registration((missing, manifest, definition), mode) == 1
    assert not missing.exists()


def test_full_registry_count_and_utf8_serialized_limits(registration):
    directory, _, definition = registration
    path = directory / "services.json"
    (directory / "cards.json").unlink()
    entries = []
    for i in range(32):
        item = copy.deepcopy(definition)
        item.update(id=f"app-{i}", unit=f"app-{i}.service", url=f"http://127.0.0.1:{9000 + i}")
        entries.append(item)
    path.write_text(json.dumps({"schema_version": 1, "services": entries}))
    before = path.read_bytes()
    assert run_registration(registration) == 1
    assert path.read_bytes() == before
    # Compact input fits 64 KiB; the validated resulting UTF-8 serialization does not.
    for item in entries:
        item.update(name="📅" * 200, description="é" * 800, category="c" * 100)
        item.pop("tags")
    entries = entries[:24]
    path.write_text(
        json.dumps(
            {"schema_version": 1, "services": entries}, ensure_ascii=False, separators=(",", ":")
        ),
        encoding="utf-8",
    )
    assert path.stat().st_size <= 65536
    before = path.read_bytes()
    assert run_registration(registration) == 1
    assert path.read_bytes() == before


def test_atomic_replace_failure_preserves_registry_and_cleans_lock(registration, monkeypatch):
    directory, _, _ = registration
    before = snapshot(directory)

    def fail(*args):
        raise OSError("disk error")

    monkeypatch.setattr(Path, "replace", fail)
    assert run_registration(registration) == 1
    assert snapshot(directory) == before
    assert sorted(p.name for p in directory.iterdir()) == ["cards.json", "services.json"]


def test_occupied_interprocess_lock_refuses_apply_but_dry_run_is_read_only(registration):
    directory, _, _ = registration
    lock = directory / ".register.lock"
    lock.mkdir()
    assert run_registration(registration, "--dry-run") == 0
    before = snapshot(directory)
    assert run_registration(registration) == 1
    assert snapshot(directory) == before
    assert lock.is_dir()


def test_concurrent_cli_processes_never_lose_accepted_registration(registration):
    directory, manifest, _ = registration
    second = manifest.with_name("second.json")
    data = json.loads(manifest.read_text())
    data["service"].update(id="fourth", unit="fourth.service", url="http://127.0.0.1:8001")
    second.write_text(json.dumps(data))
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}

    def invoke(path):
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "devmenu.hub.cli",
                "--config-dir",
                str(directory),
                "register",
                str(path),
                "--apply",
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(invoke, (manifest, second)))
    services = Store(directory).services
    accepted = 0
    for sid, result in zip(("third", "fourth"), results, strict=True):
        assert result.returncode in (0, 1), result.stderr
        if result.returncode == 0:
            accepted += 1
            assert sid in services
        else:
            assert "concurrent" in result.stderr
    assert accepted >= 1
    assert len(services) == 2 + accepted


def test_init_refuses_to_reset_registered_service(registration):
    original_directory, manifest, definition = registration
    directory = original_directory.parent / "initialized"
    assert main(["--config-dir", str(directory), "init"]) == 0
    assert run_registration((directory, manifest, definition)) == 0
    before = snapshot(directory)
    assert main(["--config-dir", str(directory), "init"]) == 1
    assert snapshot(directory) == before


def test_legacy_registry_tags_and_duplicate_endpoints(registration):
    directory, _, _ = registration
    data = json.loads((directory / "services.json").read_text())
    services = parse_registry(data)
    assert services["video"].tags == ()
    data["services"][0]["tags"] = ["  Local  web ", "LOCAL WEB", "Python"]
    assert parse_registry(data)["video"].tags == ("Local web", "Python")
    data["services"][1]["url"] = data["services"][0]["url"]
    # P0.1 could read such files; only new registrations must refuse collisions.
    assert len(parse_registry(data)) == 2
    (directory / "services.json").write_text(json.dumps(data))
    before = snapshot(directory)
    assert run_registration(registration) == 1
    assert snapshot(directory) == before


def test_xdg_default_and_registration_never_invokes_process_or_installs_unit(
    registration, monkeypatch
):
    directory, manifest, _ = registration
    xdg = directory.parent / "xdg"
    xdg.mkdir()
    target = xdg / "devmenu-hub"
    directory.rename(target)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))

    def forbidden(*args, **kwargs):
        pytest.fail("Registration must not run subprocesses or install units")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    assert main(["register", str(manifest), "--dry-run"]) == 0
    assert main(["register", str(manifest), "--apply"]) == 0
    assert "third" in Store(target).services
    assert not (xdg / "systemd").exists()


def test_valid_yt_definition_is_registry_only_not_portable(registration):
    directory, manifest, _ = registration
    data = json.loads((directory / "services.json").read_text())
    manifest.write_text(json.dumps({"schema_version": 1, "service": data["services"][1]}))
    before = snapshot(directory)
    assert run_registration(registration) == 1
    assert snapshot(directory) == before


@pytest.mark.parametrize(
    "raw", ["{broken", " " * 65537, '{"schema_version":1,"schema_version":1,"service":{}}']
)
def test_unreadable_or_malformed_manifest_preserves_registry(registration, raw):
    directory, manifest, _ = registration
    manifest.write_text(raw)
    before = snapshot(directory)
    assert run_registration(registration, "--dry-run") == 1
    assert run_registration(registration) == 1
    assert snapshot(directory) == before
    manifest.unlink()
    assert run_registration(registration) == 1
    assert snapshot(directory) == before


def test_preexisting_duplicate_units_are_rejected(registration):
    directory, _, definition = registration
    path = directory / "services.json"
    data = json.loads(path.read_text())
    extra = {**definition, "unit": "devmenu-vid2txt.service"}
    data["services"].append(extra)
    path.write_text(json.dumps(data))
    before = snapshot(directory)
    assert run_registration(registration) == 1
    assert snapshot(directory) == before


def near_limit_entries(definition, description_length):
    return [
        {
            **definition,
            "id": f"app-{i}",
            "unit": f"app-{i}.service",
            "url": f"http://127.0.0.1:{9000 + i}",
            "name": "📅" * 200,
            "description": "é" * description_length,
            "category": "c" * 100,
            "tags": [],
        }
        for i in range(24)
    ]


def test_identical_compact_registry_noop_does_not_require_reindentation(registration):
    directory, manifest, definition = registration
    (directory / "cards.json").unlink()
    data = {"schema_version": 1, "services": near_limit_entries(definition, 805)}
    compact = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    assert len(compact) <= 65536 < len(json.dumps(data, ensure_ascii=False, indent=2).encode())
    (directory / "services.json").write_bytes(compact)
    manifest.write_text(json.dumps({"schema_version": 1, "service": data["services"][0]}))
    for mode in ("--dry-run", "--apply"):
        assert run_registration(registration, mode) == 0
        assert (directory / "services.json").read_bytes() == compact


def test_registry_byte_limit_uses_same_newlines_as_atomic_writer(registration, monkeypatch):
    directory, _, definition = registration
    (directory / "cards.json").unlink()
    # Model Windows text-mode translation on any host; explicit LF must override it.
    fdopen = os.fdopen

    def windows_fdopen(fd, mode, **kwargs):
        if kwargs.get("newline") is None:
            kwargs["newline"] = "\r\n"
        return fdopen(fd, mode, **kwargs)

    monkeypatch.setattr(os, "fdopen", windows_fdopen)
    data = {"schema_version": 1, "services": near_limit_entries(definition, 786)}
    proposed = {"schema_version": 1, "services": [*data["services"], definition]}
    proposed["services"][-1] = {**definition, "tags": ["Python", "Local web"]}
    serialized = json.dumps(proposed, ensure_ascii=False, indent=2) + "\n"
    assert len(serialized.encode()) <= 65536 < len(serialized.replace("\n", "\r\n").encode())
    (directory / "services.json").write_bytes(json.dumps(data, ensure_ascii=False).encode())
    assert run_registration(registration) == 0
    assert (directory / "services.json").stat().st_size <= 65536
    assert "third" in Store(directory).services


def test_cp1252_console_prints_manifest_and_verdict_without_crashing(registration):
    directory, manifest, _ = registration
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "devmenu.hub.cli",
            "--config-dir",
            str(directory),
            "register",
            str(manifest),
            "--dry-run",
        ],
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert b"AJOUT" in result.stdout


def test_json_escaped_lone_surrogate_is_a_validation_error(registration):
    directory, manifest, _ = registration
    data = json.loads(manifest.read_text())
    data["service"]["tags"] = ["\ud800"]
    manifest.write_text(json.dumps(data))
    before = snapshot(directory)
    assert run_registration(registration) == 1
    assert snapshot(directory) == before
