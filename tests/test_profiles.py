"""tests/test_profiles.py — ProfileManager"""

from __future__ import annotations

import pytest

from devmenu.core.exceptions import ProfileNotFoundError
from devmenu.core.models import DevMenuConfig, Menu, MenuItem, Profile, ProjectConfig
from devmenu.profiles import ProfileManager

# ── Fixtures ──────────────────────────────────────────────────────────────


def _make_config(profiles: dict, default: str = "") -> DevMenuConfig:
    return DevMenuConfig(
        project=ProjectConfig(
            name="test",
            type="node",
            lang="fr",
            default_profile=default or None,
        ),
        menus={
            "main": Menu(
                title="Main",
                items=[
                    MenuItem(label="Q", icon="x", key="x", action="exit"),
                ],
            )
        },
        profiles={k: Profile.from_dict(k, v) for k, v in profiles.items()},
    )


PROFILES = {
    "dev": {"env": {"NODE_ENV": "development", "API": "http://localhost"}},
    "staging": {"env": {"NODE_ENV": "staging"}},
    "prod": {"env": {"NODE_ENV": "production"}, "confirm": True},
}


@pytest.fixture
def cfg():
    return _make_config(PROFILES, default="dev")


@pytest.fixture
def pm(cfg, tmp_path):
    return ProfileManager(cfg, state_path=tmp_path / ".devmenu_profile")


# ── Tests ─────────────────────────────────────────────────────────────────


class TestProfileManagerInit:
    def test_default_profile_from_config(self, tmp_path):
        cfg = _make_config(PROFILES, default="staging")
        pm = ProfileManager(cfg, state_path=tmp_path / ".devmenu_profile")
        assert pm.active == "staging"

    def test_first_profile_if_no_default(self, tmp_path):
        cfg = _make_config(PROFILES)
        pm = ProfileManager(cfg, state_path=tmp_path / ".devmenu_profile")
        assert pm.active == "dev"

    def test_state_file_overrides_default(self, tmp_path):
        state = tmp_path / ".devmenu_profile"
        state.write_text("prod\n", encoding="utf-8")
        cfg = _make_config(PROFILES, default="dev")
        pm = ProfileManager(cfg, state_path=state)
        assert pm.active == "prod"

    def test_no_profiles_active_is_none(self, tmp_path):
        cfg = _make_config({})
        pm = ProfileManager(cfg, state_path=tmp_path / ".devmenu_profile")
        assert pm.active is None
        assert not pm.has_profiles


class TestProfileManagerSet:
    def test_set_valid(self, pm, tmp_path):
        pm.set("prod")
        assert pm.active == "prod"

    def test_set_persists_to_file(self, cfg, tmp_path):
        state = tmp_path / ".devmenu_profile"
        pm = ProfileManager(cfg, state_path=state)
        pm.set("staging")
        assert state.read_text(encoding="utf-8").strip() == "staging"

    def test_set_invalid_raises(self, pm):
        with pytest.raises(ProfileNotFoundError) as exc:
            pm.set("nonexistent")
        assert "nonexistent" in str(exc.value)
        assert "dev" in exc.value.available

    def test_set_reloads_from_state(self, cfg, tmp_path):
        state = tmp_path / ".devmenu_profile"
        pm1 = ProfileManager(cfg, state_path=state)
        pm1.set("prod")
        pm2 = ProfileManager(cfg, state_path=state)
        assert pm2.active == "prod"


class TestProfileManagerCycle:
    def test_cycle_advances(self, pm):
        pm.set("dev")
        assert pm.cycle() == "staging"
        assert pm.cycle() == "prod"
        assert pm.cycle() == "dev"  # boucle

    def test_cycle_no_profiles(self, tmp_path):
        cfg = _make_config({})
        pm = ProfileManager(cfg, state_path=tmp_path / ".devmenu_profile")
        assert pm.cycle() is None


class TestProfileManagerGetEnv:
    def test_returns_profile_env(self, pm):
        pm.set("dev")
        env = pm.get_env()
        assert env["NODE_ENV"] == "development"
        assert env["API"] == "http://localhost"

    def test_returns_empty_when_no_active(self, tmp_path):
        cfg = _make_config({})
        pm = ProfileManager(cfg, state_path=tmp_path / ".devmenu_profile")
        assert pm.get_env() == {}

    def test_does_not_mutate_original(self, pm):
        pm.set("dev")
        env = pm.get_env()
        env["EXTRA"] = "injected"
        assert "EXTRA" not in pm.get_env()


class TestProfileManagerBuildEnv:
    def test_priority_item_over_profile(self, pm):
        pm.set("dev")
        result = pm.build_env(
            base_env={"BASE": "1"},
            item_env={"NODE_ENV": "test"},  # écrase le profil
        )
        assert result["NODE_ENV"] == "test"
        assert result["BASE"] == "1"
        assert result["API"] == "http://localhost"

    def test_priority_profile_over_base(self, pm):
        pm.set("prod")
        result = pm.build_env(base_env={"NODE_ENV": "base_value"})
        assert result["NODE_ENV"] == "production"

    def test_base_not_mutated(self, pm):
        pm.set("dev")
        base = {"X": "1"}
        pm.build_env(base_env=base)
        assert "NODE_ENV" not in base

    def test_empty_profiles_passthrough(self, tmp_path):
        cfg = _make_config({})
        pm = ProfileManager(cfg, state_path=tmp_path / ".devmenu_profile")
        base = {"A": "1"}
        assert pm.build_env(base_env=base) == {"A": "1"}


class TestProfileManagerNeedsConfirm:
    def test_prod_needs_confirm(self, pm):
        pm.set("prod")
        assert pm.needs_confirm()

    def test_dev_no_confirm(self, pm):
        pm.set("dev")
        assert not pm.needs_confirm()

    def test_no_active_no_confirm(self, tmp_path):
        cfg = _make_config({})
        pm = ProfileManager(cfg, state_path=tmp_path / ".devmenu_profile")
        assert not pm.needs_confirm()


class TestProfileManagerBadge:
    def test_dev_badge(self, pm):
        pm.set("dev")
        assert "🟢" in pm.badge()
        assert "dev" in pm.badge()

    def test_prod_badge(self, pm):
        pm.set("prod")
        assert "🔴" in pm.badge()

    def test_staging_badge(self, pm):
        pm.set("staging")
        assert "🟡" in pm.badge()

    def test_no_active_empty_badge(self, tmp_path):
        cfg = _make_config({})
        pm = ProfileManager(cfg, state_path=tmp_path / ".devmenu_profile")
        assert pm.badge() == ""


class TestProfileManagerReload:
    def test_reload_keeps_valid_active(self, pm, cfg):
        pm.set("staging")
        pm.reload(cfg)
        assert pm.active == "staging"

    def test_reload_resets_invalid_active(self, tmp_path):
        state = tmp_path / ".devmenu_profile"
        cfg = _make_config(PROFILES, default="dev")
        pm = ProfileManager(cfg, state_path=state)
        pm.set("staging")  # persiste "staging" dans le state file
        # Nouvelle config sans "staging"
        new_cfg = _make_config({"dev": {"env": {}}}, default="dev")
        # Effacer le state file pour que reload() parte du default
        state.write_text("dev\n", encoding="utf-8")
        pm.reload(new_cfg)
        assert pm.active == "dev"
