"""
tests/conftest.py
-----------------
Configuration pytest partagée + fixtures globales.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

# ── Helpers ───────────────────────────────────────────────────────────────


def write_config(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


# ── Fixtures globales ─────────────────────────────────────────────────────


@pytest.fixture
def minimal_config_dict() -> dict:
    return {
        "project": {"name": "test_proj", "type": "node", "lang": "fr"},
        "menus": {
            "main": {
                "title": "Main",
                "items": [
                    {"label": "Build", "icon": "🔨", "key": "b", "command": "npm run build"},
                    {"label": "Quit", "icon": "🚪", "key": "x", "action": "exit"},
                ],
            }
        },
    }


@pytest.fixture
def config_with_profiles(minimal_config_dict) -> dict:
    return {
        **minimal_config_dict,
        "profiles": {
            "dev": {"env": {"NODE_ENV": "development", "API_URL": "http://localhost"}},
            "prod": {"env": {"NODE_ENV": "production"}, "confirm": True},
        },
    }


@pytest.fixture
def tmp_config_path(tmp_path, minimal_config_dict) -> Path:
    return write_config(tmp_path / ".devmenu.json", minimal_config_dict)


@pytest.fixture
def tmp_config_with_profiles(tmp_path, config_with_profiles) -> Path:
    return write_config(tmp_path / ".devmenu.json", config_with_profiles)
