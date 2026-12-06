import json
from unittest.mock import patch

import pytest

from devmenu.hub.config import ConfigError, Store, parse_registry
from devmenu.hub.registration import parse_manifest, register_manifest


def native_definition():
    return {
        "id": "minoku",
        "backend": "native-windows",
        "name": "Minoku",
        "description": "Puzzle",
        "category": "Jeux",
        "icon": "🐱",
        "tags": ["Rust", "Windows"],
        "executable": "/mnt/i/dev/minoku/target/release/minoku.exe",
        "working_directory": "/mnt/i/dev/minoku",
    }


def manifest(definition):
    return {"schema_version": 1, "service": definition}


def registry(*definitions):
    return {"schema_version": 1, "services": list(definitions)}


def test_native_manifest():
    service = parse_manifest(manifest(native_definition()))

    assert service.backend == "native-windows"
    assert service.url == ""
    assert service.executable.endswith("/minoku.exe")
    assert service.working_directory == "/mnt/i/dev/minoku"
    assert service.tags == ("Rust", "Windows")


@pytest.mark.parametrize(
    "change",
    [
        {"url": "http://127.0.0.1:8000"},
        {"args": ["--test"]},
        {"argv": ["cmd.exe"]},
        {"command": "echo test"},
        {"unit": "other.service"},
        {"executable": "minoku.exe"},
        {"executable": "/usr/bin/minoku.exe"},
        {"executable": "/mnt/i/dev/../minoku.exe"},
        {"executable": "/mnt/i/dev//minoku.exe"},
        {"executable": "/mnt/i/dev/minoku.sh"},
        {"executable": "/mnt/i/dev/minoku.exe:stream"},
        {"working_directory": "../minoku"},
        {"working_directory": "/mnt/i/dev/."},
        {"working_directory": "/mnt/i/dev/minoku "},
    ],
)
def test_invalid_native_manifest(change):
    with pytest.raises(ConfigError):
        parse_manifest(manifest({**native_definition(), **change}))


def test_native_fields_are_required():
    for field in ("executable", "working_directory"):
        definition = native_definition()
        del definition[field]

        with pytest.raises(ConfigError):
            parse_manifest(manifest(definition))


def test_duplicate_executable_rejected():
    first = native_definition()
    second = {
        **first,
        "id": "duplicate",
        "executable": first["executable"].replace("minoku.exe", "MINOKU.EXE"),
    }

    with pytest.raises(ConfigError):
        parse_registry(registry(first, second))


def test_native_catalog_does_not_expose_execution_paths(tmp_path):
    (tmp_path / "services.json").write_text(json.dumps(registry(native_definition())))

    store = Store(tmp_path)
    entry = store.catalog()[0]

    assert entry["backend"] == "native-windows"
    assert entry["url"] is None
    assert "executable" not in entry
    assert "working_directory" not in entry

    cards = store.cards()
    cards[0]["executable"] = "/mnt/i/other.exe"

    with pytest.raises(ConfigError):
        store.save_cards({"schema_version": 1, "cards": cards})


def test_native_registration_dry_run_apply_and_noop(tmp_path):
    path = tmp_path / "services.json"
    cards = tmp_path / "cards.json"
    definition = native_definition()

    path.write_text(json.dumps(registry()))
    cards.write_text(json.dumps({"schema_version": 1, "cards": []}))

    candidate = tmp_path / "manifest.json"
    candidate.write_text(json.dumps(manifest(definition)))

    before = path.read_bytes()
    before_cards = cards.read_bytes()

    with patch("subprocess.Popen") as popen:
        register_manifest(tmp_path, candidate, apply=False)

        assert path.read_bytes() == before

        register_manifest(tmp_path, candidate, apply=True)

        updated = path.read_bytes()

        assert "minoku" in Store(tmp_path).services
        assert updated != before

        register_manifest(tmp_path, candidate, apply=True)

        assert path.read_bytes() == updated
        assert cards.read_bytes() == before_cards
        popen.assert_not_called()


def test_multiple_native_apps_without_http_endpoint(tmp_path):
    path = tmp_path / "services.json"
    path.write_text(json.dumps(registry(native_definition())))

    other = {
        **native_definition(),
        "id": "dota",
        "executable": "/mnt/i/dev/dota/dota.exe",
        "working_directory": "/mnt/i/dev/dota",
    }

    candidate = tmp_path / "manifest.json"
    candidate.write_text(json.dumps(manifest(other)))

    register_manifest(tmp_path, candidate, apply=True)

    assert set(Store(tmp_path).services) == {"minoku", "dota"}
