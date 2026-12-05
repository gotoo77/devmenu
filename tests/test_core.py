"""
tests/test_core.py
------------------
Suite de tests unitaires pour devmenu.core.
Couvre : models, config (load/merge/validate), constants, exceptions.

Lancer : py -m pytest tests/ -v
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from devmenu.core import (
    RESERVED_KEYS,
    WIZARD_TEMPLATES,
    ConfigNotFoundError,
    ConfigParseError,
    ConfigValidationError,
    DevMenuConfig,
    Menu,
    MenuItem,
    Profile,
    ProjectConfig,
    atomic_write,
    deep_merge,
    dump_effective_config,
    load_config,
    save_config,
    validate_config_file,
)

# ════════════════════════════════════════════════════════════
# Données de test partagées
# ════════════════════════════════════════════════════════════

MINIMAL_CONFIG: dict = {
    "project": {"name": "test", "type": "node", "lang": "fr"},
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

FULL_CONFIG: dict = {
    **MINIMAL_CONFIG,
    "profiles": {
        "dev": {"env": {"NODE_ENV": "development"}},
        "prod": {"env": {"NODE_ENV": "production"}, "confirm": True},
    },
    "i18n": {
        "fr": {
            "HELP": "aide",
            "QUIT": "quitter",
            "SUCCESS": "ok",
            "FAILURE": "echec {code}",
            "PRESS_ENTER": "entree",
            "TOO_SMALL": "trop petit",
            "PS_ADAPT": "ps",
            "POWER_ERR": "err",
            "HELP_PROFILE": " | profil",
            "CONFIRM_YES": "oui",
            "CONFIRM_NO": "non",
        },
    },
}


@pytest.fixture
def tmp_config(tmp_path: Path) -> Path:
    p = tmp_path / ".devmenu.json"
    p.write_text(json.dumps(MINIMAL_CONFIG, ensure_ascii=False), encoding="utf-8")
    return p


@pytest.fixture
def tmp_full_config(tmp_path: Path) -> Path:
    p = tmp_path / ".devmenu.json"
    p.write_text(json.dumps(FULL_CONFIG, ensure_ascii=False), encoding="utf-8")
    return p


# ════════════════════════════════════════════════════════════
# MenuItem
# ════════════════════════════════════════════════════════════


class TestMenuItem:
    def test_valid_command(self):
        item = MenuItem(label="Build", icon="🔨", key="b", command="make build")
        assert item.item_type == "command"
        assert not item.is_auto_submenu

    def test_valid_action(self):
        item = MenuItem(label="Quit", icon="🚪", key="x", action="exit")
        assert item.item_type == "action"

    def test_valid_auto_submenu(self):
        item = MenuItem(label="Git", icon="🌿", key="g", submenu="auto:git")
        assert item.is_auto_submenu

    def test_valid_static_submenu(self):
        item = MenuItem(label="Build menu", icon="🔨", key="m", submenu="build_menu")
        assert not item.is_auto_submenu

    def test_reserved_key_raises(self):
        for k in RESERVED_KEYS:
            with pytest.raises(ConfigValidationError, match="réservée"):
                MenuItem(label="X", icon="x", key=k, command="echo")

    def test_empty_label_raises(self):
        with pytest.raises(ConfigValidationError):
            MenuItem(label="", icon="x", key="a", command="echo")

    def test_multi_type_raises(self):
        with pytest.raises(ConfigValidationError, match="seul"):
            MenuItem(label="X", icon="x", key="a", command="echo", action="exit")

    def test_no_type_raises(self):
        with pytest.raises(ConfigValidationError, match="Ni"):
            MenuItem(label="X", icon="x", key="a")

    def test_unknown_action_raises(self):
        with pytest.raises(ConfigValidationError, match="non autorisée"):
            MenuItem(label="X", icon="x", key="a", action="__evil__")

    def test_empty_command_raises(self):
        with pytest.raises(ConfigValidationError):
            MenuItem(label="X", icon="x", key="a", command="   ")

    def test_key_must_be_single_char(self):
        with pytest.raises(ConfigValidationError):
            MenuItem(label="X", icon="x", key="ab", command="echo")

    def test_to_dict_roundtrip(self):
        item = MenuItem(
            label="Build",
            icon="🔨",
            key="b",
            command="make",
            desc="desc",
            env={"K": "V"},
            cwd="subdir",
            confirm=True,
            platforms=["Linux"],
        )
        back = MenuItem.from_dict(item.to_dict())
        assert back.label == item.label
        assert back.command == item.command
        assert back.env == item.env
        assert back.cwd == item.cwd
        assert back.confirm == item.confirm
        assert back.platforms == item.platforms

    def test_effective_cwd_absolute(self, tmp_path):
        item = MenuItem(label="X", icon="x", key="a", command="echo", cwd=str(tmp_path))
        assert item.effective_cwd(Path("/base")) == tmp_path

    def test_effective_cwd_relative(self, tmp_path):
        item = MenuItem(label="X", icon="x", key="a", command="echo", cwd="sub")
        assert item.effective_cwd(tmp_path) == tmp_path / "sub"

    def test_effective_cwd_none(self, tmp_path):
        item = MenuItem(label="X", icon="x", key="a", command="echo")
        assert item.effective_cwd(tmp_path) == tmp_path


# ════════════════════════════════════════════════════════════
# Menu
# ════════════════════════════════════════════════════════════


class TestMenu:
    def test_duplicate_keys_detected(self):
        m = Menu(
            title="T",
            items=[
                MenuItem(label="A", icon="x", key="a", command="echo a"),
                MenuItem(label="B", icon="x", key="a", command="echo b"),
            ],
        )
        errs = m.validate_keys()
        assert len(errs) == 1
        assert "'a'" in errs[0]

    def test_no_duplicate_ok(self):
        m = Menu(
            title="T",
            items=[
                MenuItem(label="A", icon="x", key="a", command="echo"),
                MenuItem(label="B", icon="x", key="b", command="echo"),
            ],
        )
        assert m.validate_keys() == []

    def test_roundtrip(self):
        m = Menu(
            title="Main",
            items=[
                MenuItem(label="Build", icon="🔨", key="b", command="make"),
            ],
        )
        back = Menu.from_dict(m.to_dict())
        assert back.title == m.title
        assert back.items[0].label == "Build"


# ════════════════════════════════════════════════════════════
# Profile
# ════════════════════════════════════════════════════════════


class TestProfile:
    def test_valid(self):
        p = Profile.from_dict("dev", {"env": {"NODE_ENV": "development"}})
        assert p.env["NODE_ENV"] == "development"
        assert not p.confirm

    def test_confirm(self):
        p = Profile.from_dict("prod", {"env": {}, "confirm": True})
        assert p.confirm

    def test_missing_env_raises(self):
        with pytest.raises(ConfigValidationError, match="'env' manquante"):
            Profile.from_dict("dev", {})

    def test_non_dict_raises(self):
        with pytest.raises(ConfigValidationError):
            Profile.from_dict("dev", "invalid")  # type: ignore[arg-type]

    def test_roundtrip(self):
        p = Profile(name="dev", env={"A": "1"}, confirm=True)
        back = Profile.from_dict("dev", p.to_dict())
        assert back.env == p.env
        assert back.confirm == p.confirm


# ════════════════════════════════════════════════════════════
# ProjectConfig
# ════════════════════════════════════════════════════════════


class TestProjectConfig:
    def test_valid(self):
        p = ProjectConfig.from_dict({"name": "x", "type": "node", "lang": "fr"})
        assert p.timeout == 600  # défaut

    def test_missing_field_raises(self):
        with pytest.raises(ConfigValidationError):
            ProjectConfig.from_dict({"name": "x", "type": "node"})  # lang manquant

    def test_invalid_timeout_raises(self):
        with pytest.raises(ConfigValidationError):
            ProjectConfig(name="x", type="node", lang="fr", timeout=-1)

    def test_roundtrip(self):
        p = ProjectConfig(name="proj", type="ts", lang="en", timeout=300, default_profile="dev")
        back = ProjectConfig.from_dict(p.to_dict())
        assert back.name == p.name
        assert back.timeout == p.timeout
        assert back.default_profile == p.default_profile


# ════════════════════════════════════════════════════════════
# DevMenuConfig
# ════════════════════════════════════════════════════════════


class TestDevMenuConfig:
    def test_minimal_valid(self):
        cfg = DevMenuConfig.from_dict(MINIMAL_CONFIG)
        assert cfg.project.name == "test"
        assert "main" in cfg.menus

    def test_full_valid(self):
        cfg = DevMenuConfig.from_dict(FULL_CONFIG)
        assert "dev" in cfg.profiles
        assert "prod" in cfg.profiles
        assert cfg.profiles["prod"].confirm

    def test_missing_main_menu_raises(self):
        bad = {**MINIMAL_CONFIG, "menus": {"other": MINIMAL_CONFIG["menus"]["main"]}}
        with pytest.raises(ConfigValidationError, match="main"):
            DevMenuConfig.from_dict(bad)

    def test_missing_menus_raises(self):
        bad = {k: v for k, v in MINIMAL_CONFIG.items() if k != "menus"}
        with pytest.raises(ConfigValidationError):
            DevMenuConfig.from_dict(bad)

    def test_duplicate_keys_in_menu_raises(self):
        bad = {
            **MINIMAL_CONFIG,
            "menus": {
                "main": {
                    "title": "T",
                    "items": [
                        {"label": "A", "icon": "x", "key": "a", "command": "echo"},
                        {"label": "B", "icon": "x", "key": "a", "command": "echo"},
                    ],
                }
            },
        }
        with pytest.raises(ConfigValidationError, match="dupliqué"):
            DevMenuConfig.from_dict(bad)

    def test_roundtrip(self):
        cfg = DevMenuConfig.from_dict(FULL_CONFIG)
        back = DevMenuConfig.from_dict(cfg.to_dict())
        assert back.project.name == cfg.project.name
        assert list(back.profiles.keys()) == list(cfg.profiles.keys())


# ════════════════════════════════════════════════════════════
# deep_merge
# ════════════════════════════════════════════════════════════


class TestDeepMerge:
    def test_simple_override(self):
        assert deep_merge({"a": 1, "b": 2}, {"b": 99}) == {"a": 1, "b": 99}

    def test_nested_merge(self):
        result = deep_merge(
            {"project": {"name": "base", "lang": "fr"}},
            {"project": {"lang": "en"}},
        )
        assert result["project"]["name"] == "base"
        assert result["project"]["lang"] == "en"

    def test_list_replaced_not_merged(self):
        result = deep_merge({"items": [1, 2, 3]}, {"items": [4, 5]})
        assert result["items"] == [4, 5]

    def test_base_not_mutated(self):
        base = {"a": {"x": 1}}
        deep_merge(base, {"a": {"x": 2}})
        assert base["a"]["x"] == 1

    def test_new_key_added(self):
        assert deep_merge({"a": 1}, {"b": 2}) == {"a": 1, "b": 2}

    def test_empty_override(self):
        base = {"a": 1}
        assert deep_merge(base, {}) == base

    def test_empty_base(self):
        assert deep_merge({}, {"a": 1}) == {"a": 1}


# ════════════════════════════════════════════════════════════
# load_config
# ════════════════════════════════════════════════════════════


class TestLoadConfig:
    def test_loads_valid_file(self, tmp_config):
        cfg = load_config(tmp_config)
        assert cfg.project.name == "test"

    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(ConfigNotFoundError):
            load_config(tmp_path / "nope.json")

    def test_invalid_json_raises(self, tmp_path):
        p = tmp_path / ".devmenu.json"
        p.write_text("{ invalid json }", encoding="utf-8")
        with pytest.raises(ConfigParseError):
            load_config(p)

    def test_merge_local_override(self, tmp_path):
        base = {**MINIMAL_CONFIG, "project": {**MINIMAL_CONFIG["project"], "lang": "fr"}}
        (tmp_path / ".devmenu.json").write_text(json.dumps(base), encoding="utf-8")
        (tmp_path / ".devmenu.local.json").write_text(
            json.dumps({"project": {"lang": "en"}}), encoding="utf-8"
        )
        cfg = load_config(tmp_path / ".devmenu.json")
        assert cfg.project.lang == "en"

    def test_local_file_absent_is_ok(self, tmp_config):
        assert load_config(tmp_config) is not None

    def test_custom_local_path(self, tmp_path):
        base_path = tmp_path / "custom.json"
        local_path = tmp_path / "custom.local.json"
        base_path.write_text(json.dumps(MINIMAL_CONFIG), encoding="utf-8")
        local_path.write_text(json.dumps({"project": {"lang": "en"}}), encoding="utf-8")
        cfg = load_config(base_path, local_path)
        assert cfg.project.lang == "en"

    def test_i18n_defaults_injected(self, tmp_config):
        cfg = load_config(tmp_config)
        assert "PRESS_ENTER" in cfg.i18n.get("fr", {})

    def test_profiles_loaded(self, tmp_full_config):
        cfg = load_config(tmp_full_config)
        assert "dev" in cfg.profiles
        assert cfg.profiles["prod"].confirm


# ════════════════════════════════════════════════════════════
# validate_config_file
# ════════════════════════════════════════════════════════════


class TestValidateConfigFile:
    def test_valid_returns_empty(self, tmp_config):
        assert validate_config_file(tmp_config) == []

    def test_missing_file_returns_error(self, tmp_path):
        errors = validate_config_file(tmp_path / "nope.json")
        assert len(errors) >= 1

    def test_invalid_json_returns_error(self, tmp_path):
        p = tmp_path / ".devmenu.json"
        p.write_text("not json", encoding="utf-8")
        assert len(validate_config_file(p)) >= 1

    def test_invalid_content_returns_errors(self, tmp_path):
        p = tmp_path / ".devmenu.json"
        p.write_text(json.dumps({"project": {}, "menus": {}}), encoding="utf-8")
        assert len(validate_config_file(p)) > 0


# ════════════════════════════════════════════════════════════
# atomic_write
# ════════════════════════════════════════════════════════════


class TestAtomicWrite:
    def test_writes_content(self, tmp_path):
        p = tmp_path / "out.txt"
        atomic_write(p, "hello")
        assert p.read_text() == "hello"

    def test_creates_parent_dirs(self, tmp_path):
        p = tmp_path / "sub" / "dir" / "out.txt"
        atomic_write(p, "data")
        assert p.exists()

    def test_no_tmp_left_on_success(self, tmp_path):
        p = tmp_path / "out.txt"
        atomic_write(p, "data")
        assert list(tmp_path.glob("*.tmp")) == []

    def test_overwrites_existing(self, tmp_path):
        p = tmp_path / "out.txt"
        atomic_write(p, "v1")
        atomic_write(p, "v2")
        assert p.read_text() == "v2"


# ════════════════════════════════════════════════════════════
# dump_effective_config
# ════════════════════════════════════════════════════════════


class TestDumpEffectiveConfig:
    def test_returns_json_string(self, tmp_config):
        out = dump_effective_config(tmp_config)
        assert json.loads(out)["project"]["name"] == "test"

    def test_includes_local_overrides(self, tmp_path):
        (tmp_path / ".devmenu.json").write_text(json.dumps(MINIMAL_CONFIG), encoding="utf-8")
        (tmp_path / ".devmenu.local.json").write_text(
            json.dumps({"project": {"lang": "en"}}), encoding="utf-8"
        )
        out = dump_effective_config(tmp_path / ".devmenu.json")
        assert json.loads(out)["project"]["lang"] == "en"


# ════════════════════════════════════════════════════════════
# save_config
# ════════════════════════════════════════════════════════════


class TestSaveConfig:
    def test_save_and_reload(self, tmp_path):
        cfg = DevMenuConfig.from_dict(MINIMAL_CONFIG)
        path = tmp_path / ".devmenu.json"
        save_config(cfg, path)
        back = load_config(path)
        assert back.project.name == cfg.project.name

    def test_saved_json_is_valid(self, tmp_path):
        cfg = DevMenuConfig.from_dict(FULL_CONFIG)
        path = tmp_path / ".devmenu.json"
        save_config(cfg, path)
        raw = json.loads(path.read_text(encoding="utf-8"))
        assert "project" in raw
        assert "menus" in raw


# ════════════════════════════════════════════════════════════
# WIZARD_TEMPLATES — invariants garantis par constants.py
# ════════════════════════════════════════════════════════════


class TestWizardTemplates:
    @pytest.mark.parametrize("tname", list(WIZARD_TEMPLATES.keys()))
    def test_no_reserved_keys(self, tname):
        for item in WIZARD_TEMPLATES[tname]:
            assert item["key"].lower() not in RESERVED_KEYS, (
                f"Template '{tname}' : clé réservée '{item['key']}'"
            )

    @pytest.mark.parametrize("tname", list(WIZARD_TEMPLATES.keys()))
    def test_no_duplicate_keys(self, tname):
        keys = [i["key"].lower() for i in WIZARD_TEMPLATES[tname]]
        assert len(keys) == len(set(keys)), f"Template '{tname}' : raccourcis dupliqués"

    @pytest.mark.parametrize("tname", list(WIZARD_TEMPLATES.keys()))
    def test_all_items_parseable(self, tname):
        for item in WIZARD_TEMPLATES[tname]:
            MenuItem.from_dict(item)

    @pytest.mark.parametrize("tname", list(WIZARD_TEMPLATES.keys()))
    def test_has_exit_action(self, tname):
        actions = [i.get("action") for i in WIZARD_TEMPLATES[tname]]
        assert "exit" in actions, f"Template '{tname}' : pas d'action 'exit'"
