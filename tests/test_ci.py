"""tests/test_ci.py — CIRunner (subprocess mocké)"""

from __future__ import annotations

import subprocess
from unittest.mock import MagicMock, patch

import pytest

from devmenu.ci import CIRunner
from devmenu.core.models import DevMenuConfig, Menu, MenuItem, Profile, ProjectConfig

# ── Fixtures ──────────────────────────────────────────────────────────────


def _make_config(
    extra_items: list[dict] | None = None, profiles: dict | None = None
) -> DevMenuConfig:
    base_items = [
        MenuItem(label="Build", icon="🔨", key="b", command="npm run build", desc="Build prod"),
        MenuItem(label="Test", icon="🧪", key="t", command="npm test", env={"NODE_ENV": "test"}),
        MenuItem(label="Info", icon="ℹ️", key="i", action="info"),
        MenuItem(label="Quit", icon="🚪", key="x", action="exit"),
    ]
    return DevMenuConfig(
        project=ProjectConfig(name="myapp", type="node", lang="fr", timeout=30),
        menus={"main": Menu(title="Main", items=base_items)},
        profiles={k: Profile.from_dict(k, v) for k, v in (profiles or {}).items()},
    )


@pytest.fixture
def cfg():
    return _make_config(
        profiles={
            "dev": {"env": {"NODE_ENV": "development"}},
            "prod": {"env": {"NODE_ENV": "production"}, "confirm": True},
        }
    )


@pytest.fixture
def runner(cfg, tmp_path):
    r = CIRunner(cfg)
    r.history = MagicMock()
    return r


def _completed(returncode: int = 0):
    # Ne pas utiliser spec= : platform.system() appelle subprocess en interne
    # sur Windows, ce qui déclencherait le mock. On retourne un objet minimal.
    m = MagicMock()
    m.returncode = returncode
    m.stdout = b""
    m.stderr = b""
    return m


# ════════════════════════════════════════════════════════════
# Init
# ════════════════════════════════════════════════════════════


class TestCIRunnerInit:
    def test_valid_profile(self, cfg, tmp_path):
        r = CIRunner(cfg, profile_name="dev")
        assert r.profiles.active == "dev"

    def test_invalid_profile_exits(self, cfg):
        with pytest.raises(SystemExit) as exc:
            CIRunner(cfg, profile_name="nonexistent")
        assert exc.value.code == 2

    def test_no_profile_ok(self, cfg):
        r = CIRunner(cfg)
        assert r is not None


# ════════════════════════════════════════════════════════════
# list_commands
# ════════════════════════════════════════════════════════════


class TestCIListCommands:
    def test_prints_commands(self, runner, capsys):
        runner.list_commands()
        out = capsys.readouterr().out
        assert "Build" in out
        assert "npm run build" in out
        assert "Test" in out

    def test_actions_not_listed(self, runner, capsys):
        runner.list_commands()
        out = capsys.readouterr().out
        assert "action:info" not in out
        assert "action:exit" not in out

    def test_profile_badge_shown(self, cfg, capsys, tmp_path):
        r = CIRunner(cfg, profile_name="prod")
        r.history = MagicMock()
        r.list_commands()
        assert "prod" in capsys.readouterr().out

    def test_item_env_shown(self, runner, capsys):
        runner.list_commands()
        assert "NODE_ENV=test" in capsys.readouterr().out


# ════════════════════════════════════════════════════════════
# run() — find_item
# ════════════════════════════════════════════════════════════


class TestCIRunnerFind:
    def test_no_run_no_key_returns_2(self, runner):
        assert runner.run() == 2

    def test_unknown_label_returns_1(self, runner):
        assert runner.run(run="Nonexistent") == 1

    def test_unknown_key_returns_1(self, runner):
        assert runner.run(run_key="z") == 1

    def test_action_item_not_found_by_key(self, runner):
        # "i" est une action (info), pas une commande
        assert runner.run(run_key="i") == 1

    def test_case_insensitive_label(self, runner):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", return_value=_completed(0)),
        ):
            rc = runner.run(run="build")
        assert rc == 0

    def test_case_insensitive_key(self, runner):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", return_value=_completed(0)),
        ):
            rc = runner.run(run_key="B")
        assert rc == 0


# ════════════════════════════════════════════════════════════
# run() — exécution
# ════════════════════════════════════════════════════════════


class TestCIRunnerExecute:
    def test_success_returns_0(self, runner):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", return_value=_completed(0)),
        ):
            assert runner.run(run="Build") == 0

    def test_failure_returns_nonzero(self, runner):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", return_value=_completed(1)),
        ):
            assert runner.run(run="Build") == 1

    def test_command_not_found_returns_127(self, runner):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", side_effect=FileNotFoundError("not found")),
        ):
            assert runner.run(run="Build") == 127

    def test_timeout_returns_124(self, runner):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch(
                "devmenu.executor.subprocess.run", side_effect=subprocess.TimeoutExpired("cmd", 30)
            ),
        ):
            assert runner.run(run="Build") == 124

    def test_keyboard_interrupt_returns_130(self, runner):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", side_effect=KeyboardInterrupt),
        ):
            assert runner.run(run="Build") == 130

    def test_history_add_called_on_success(self, runner):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", return_value=_completed(0)),
        ):
            runner.run(run="Build")
        runner.history.add.assert_called_once()
        call_args = runner.history.add.call_args[0]
        assert call_args[0] == "Build"
        assert call_args[2] == 0

    def test_history_add_called_on_failure(self, runner):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", return_value=_completed(2)),
        ):
            runner.run(run="Build")
        assert runner.history.add.call_args[0][2] == 2

    def test_history_not_called_on_interrupt(self, runner):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", side_effect=KeyboardInterrupt),
        ):
            runner.run(run="Build")
        runner.history.add.assert_not_called()


# ════════════════════════════════════════════════════════════
# Env injection
# ════════════════════════════════════════════════════════════


class TestCIEnvInjection:
    def test_profile_env_injected(self, cfg):
        r = CIRunner(cfg, profile_name="dev")
        r.history = MagicMock()
        captured = {}

        def mock_run(cmd, **kwargs):
            captured.update(kwargs.get("env", {}))
            return _completed(0)

        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", side_effect=mock_run),
        ):
            r.run(run="Build")
        assert captured.get("NODE_ENV") == "development"

    def test_item_env_overrides_profile(self, cfg):
        r = CIRunner(cfg, profile_name="dev")
        r.history = MagicMock()
        captured = {}

        def mock_run(cmd, **kwargs):
            captured.update(kwargs.get("env", {}))
            return _completed(0)

        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", side_effect=mock_run),
        ):
            r.run(run="Test")
        assert captured.get("NODE_ENV") == "test"

    def test_os_env_in_run_env(self, runner):
        captured = {}

        def mock_run(cmd, **kwargs):
            captured.update(kwargs.get("env", {}))
            return _completed(0)

        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", side_effect=mock_run),
            patch.dict("os.environ", {"MY_CUSTOM_VAR": "hello"}),
        ):
            runner.run(run="Build")
        assert captured.get("MY_CUSTOM_VAR") == "hello"


# ════════════════════════════════════════════════════════════
# Output
# ════════════════════════════════════════════════════════════


class TestCIRunnerOutput:
    def test_prints_command(self, runner, capsys):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", return_value=_completed(0)),
        ):
            runner.run(run="Build")
        assert "npm run build" in capsys.readouterr().out

    def test_prints_label(self, runner, capsys):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", return_value=_completed(0)),
        ):
            runner.run(run="Build")
        assert "Build" in capsys.readouterr().out

    def test_prints_success_indicator(self, runner, capsys):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", return_value=_completed(0)),
        ):
            runner.run(run="Build")
        assert "✅" in capsys.readouterr().out

    def test_prints_failure_indicator(self, runner, capsys):
        with (
            patch("devmenu.executor.platform.system", return_value="Linux"),
            patch("devmenu.executor.subprocess.run", return_value=_completed(1)),
        ):
            runner.run(run="Build")
        assert "❌" in capsys.readouterr().out
