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
        ("tags", ["Cannot edit manifest tags"]),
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


@pytest.mark.parametrize("manifest_tags", [None, ["Python", "Local"]])
def test_personal_tags_create_edit_clear_and_reload_without_registry_changes(
    tmp_path, manifest_tags
):
    data = registry(tmp_path)
    if manifest_tags is not None:
        data["services"][0]["tags"] = manifest_tags
    registry_path = tmp_path / "services.json"
    registry_path.write_text(json.dumps(data))
    store = Store(tmp_path)
    before_registry = registry_path.read_bytes()
    before_catalog = store.catalog()
    legacy = {"schema_version": 1, "cards": store.cards()}
    store.save_cards(legacy)
    before_cards = store.cards_path.read_bytes()
    assert Store(tmp_path).cards() == legacy["cards"]
    assert store.cards_path.read_bytes() == before_cards

    cards = store.cards()
    cards[0]["personal_tags"] = [" Mes  outils ", "MES OUTILS", "Straße", "STRASSE", "A,B"]
    store.save_cards({"schema_version": 1, "cards": cards})
    fresh = Store(tmp_path)
    assert fresh.cards()[0]["personal_tags"] == ["Mes outils", "Straße", "A,B"]
    assert "personal_tags" not in fresh.cards()[1]
    cards = fresh.cards()
    cards[0]["personal_tags"] = ["Modifié", "<img src=x>"]
    fresh.save_cards({"schema_version": 1, "cards": cards})
    assert Store(tmp_path).cards()[0]["personal_tags"] == ["Modifié", "<img src=x>"]
    cards[0]["personal_tags"] = []
    fresh.save_cards({"schema_version": 1, "cards": cards})
    assert Store(tmp_path).cards()[0]["personal_tags"] == []
    assert fresh.catalog() == before_catalog
    assert registry_path.read_bytes() == before_registry


@pytest.mark.parametrize(
    "tags",
    [None, "tag", {}, [1], [True], [""], ["  "], ["a\nb"], ["x" * 49], ["\ud800"], ["x"] * 17],
)
def test_invalid_personal_tags_preserve_both_files(store, tags):
    store.save_cards({"schema_version": 1, "cards": store.cards()})
    before_cards = store.cards_path.read_bytes()
    registry_path = store.cards_path.parent / "services.json"
    before_registry = registry_path.read_bytes()
    cards = store.cards()
    cards[0]["personal_tags"] = tags
    with pytest.raises(ConfigError):
        store.save_cards({"schema_version": 1, "cards": cards})
    assert store.cards_path.read_bytes() == before_cards
    assert registry_path.read_bytes() == before_registry


def test_personal_tags_maximum_and_atomic_failure(store, monkeypatch):
    cards = store.cards()
    tags = [f"{index:02}" + "é" * 46 for index in range(16)]
    cards[0]["personal_tags"] = tags
    store.save_cards({"schema_version": 1, "cards": cards})
    assert store.cards()[0]["personal_tags"] == tags
    before = store.cards_path.read_bytes()

    def fail(*args):
        raise OSError("disk error")

    monkeypatch.setattr(Path, "replace", fail)
    cards[0]["personal_tags"] = ["New"]
    with pytest.raises(OSError):
        store.save_cards({"schema_version": 1, "cards": cards})
    assert store.cards_path.read_bytes() == before


def test_personal_tags_cannot_overwrite_invalid_existing_cards(store, tmp_path):
    cards = store.cards()
    cards[0]["personal_tags"] = "invalid"
    store.cards_path.write_text(json.dumps({"schema_version": 1, "cards": cards}))
    before = store.cards_path.read_bytes()
    with pytest.raises(ConfigError):
        Store(tmp_path)
    with pytest.raises(ConfigError):
        store.save_cards({"schema_version": 1, "cards": []})
    assert store.cards_path.read_bytes() == before


def test_personal_tags_respect_total_cards_byte_limit(store):
    # Each individual card/tag is valid, but the complete UTF-8 file exceeds 64 KiB.
    from dataclasses import replace

    store.save_cards({"schema_version": 1, "cards": store.cards()})
    before = store.cards_path.read_bytes()
    for index in range(2, 32):
        sid = f"tool-{index}"
        store.services[sid] = replace(store.services["video"], id=sid)
    cards = [
        {"service_id": service.id, "order": index, **service.presentation}
        for index, service in enumerate(store.services.values())
    ]
    for card in cards:
        card["description"] = "é" * 1000
        card["personal_tags"] = [f"tag-{index}" + "é" * 40 for index in range(16)]
    with pytest.raises(ConfigError, match="volumineuse"):
        store.save_cards({"schema_version": 1, "cards": cards})
    assert store.cards_path.read_bytes() == before
