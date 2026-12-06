"""Hub configuration must never turn browser input into executable definitions."""

import copy
import json
from pathlib import Path

import pytest

from devmenu.hub.config import ConfigError, Store, install_file, parse_registry


def registry(tmp_path: Path) -> dict:
    return {
        "schema_version": 1,
        "services": [
            {
                "id": "video",
                "backend": "systemd",
                "unit": "devmenu-vid2txt.service",
                "url": "http://127.0.0.1:8780",
                "name": "Vidéo",
                "description": "Transcrire",
                "category": "Audio",
                "icon": "🎬",
            },
            {
                "id": "transcript",
                "backend": "yt-transcript",
                "cwd": str(tmp_path),
                "uv": str(tmp_path / "uv"),
                "data_dir": str(tmp_path / "data"),
                "url": "http://127.0.0.1:5001",
                "name": "Transcript",
                "description": "Analyser",
                "category": "Audio",
                "icon": "📝",
            },
        ],
    }


@pytest.fixture
def store(tmp_path):
    (tmp_path / "services.json").write_text(json.dumps(registry(tmp_path)))
    return Store(tmp_path)


def test_cards_persist_selection_presentation_and_order(store, tmp_path):
    cards = store.cards()
    cards[0].update(name="Mon outil", description="<script>", order=7)
    store.save_cards({"schema_version": 1, "cards": [cards[0]]})
    fresh = Store(tmp_path)
    assert fresh.cards() == [cards[0]]
    assert len(fresh.catalog()) == 2
    assert "unit" not in fresh.catalog()[0]
    assert "cwd" not in fresh.catalog()[1]


@pytest.mark.parametrize(
    "field,value",
    [
        ("argv", ["rm"]),
        ("url", "http://evil"),
        ("unit", "other.service"),
        ("order", True),
        ("name", "x" * 201),
        ("service_id", "unknown"),
    ],
)
def test_browser_fields_strict_and_invalid_save_preserves_file(store, field, value):
    original = {"schema_version": 1, "cards": store.cards()}
    store.save_cards(original)
    before = store.cards_path.read_bytes()
    invalid = copy.deepcopy(original)
    invalid["cards"][0][field] = value
    with pytest.raises(ConfigError):
        store.save_cards(invalid)
    assert store.cards_path.read_bytes() == before


def test_invalid_existing_cards_never_overwritten(store):
    store.cards_path.write_text('{"schema_version":9,"cards":[]}')
    with pytest.raises(ConfigError):
        store.cards()
    with pytest.raises(ConfigError):
        store.save_cards({"schema_version": 1, "cards": []})
    assert '"schema_version":9' in store.cards_path.read_text()


@pytest.mark.parametrize(
    "change",
    [
        {"url": "https://example.com"},
        {"url": "http://localhost:8780"},
        {"url": "http://127.0.0.1:8780@evil.test"},
        {"url": "http://127.0.0.1:8780/path"},
        {"backend": "shell"},
        {"command": "echo hi"},
        {"unit": "--help"},
        {"id": "../other"},
        {"backend": "yt-transcript"},
    ],
)
def test_registry_rejects_unknown_or_unsafe_definitions(tmp_path, change):
    data = registry(tmp_path)
    data["services"][0].update(change)
    with pytest.raises(ConfigError):
        parse_registry(data)


@pytest.mark.parametrize(
    "data",
    [None, [], {}, {"schema_version": True, "services": []}, {"schema_version": 2, "services": []}],
)
def test_invalid_schema(tmp_path, data):
    with pytest.raises(ConfigError):
        parse_registry(data)


def test_duplicate_ids_and_cards_rejected(store, tmp_path):
    data = registry(tmp_path)
    data["services"].append(data["services"][0])
    with pytest.raises(ConfigError):
        parse_registry(data)
    cards = store.cards()
    with pytest.raises(ConfigError):
        store.save_cards({"schema_version": 1, "cards": [cards[0], cards[0]]})


def test_file_limits_and_malformed_json(tmp_path):
    path = tmp_path / "services.json"
    for data in ["{broken", " " * 65537, '{"schema_version":1,"schema_version":2,"services":[]}']:
        path.write_text(data)
        with pytest.raises(ConfigError):
            Store(tmp_path)


def test_install_is_idempotent_and_refuses_existing_different_data(tmp_path):
    path = tmp_path / "nested" / "file"
    assert install_file(path, "first") is True
    assert install_file(path, "first") is False
    with pytest.raises(ConfigError):
        install_file(path, "second")
    assert path.read_text() == "first"


def test_failed_atomic_replace_keeps_previous_cards(store, monkeypatch):
    original = {"schema_version": 1, "cards": store.cards()}
    store.save_cards(original)
    before = store.cards_path.read_bytes()

    def fail(*args):
        raise OSError("disk error")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(OSError):
        store.save_cards({"schema_version": 1, "cards": []})
    assert store.cards_path.read_bytes() == before
    assert not list(store.cards_path.parent.glob("*.tmp"))
