"""
tests/test_execution.py
------------------
Tests d executions :
  - argv / commands (commandes structurées)
  - cwd par item
  - confirm par item
  - platforms (filtrage OS)
  - executor.resolve_command + run_item
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from devmenu.core.config import _filter_platforms, load_config
from devmenu.core.exceptions import ConfigValidationError
from devmenu.core.models import DevMenuConfig, Menu, MenuItem, ProjectConfig
from devmenu.executor import resolve_command, run_item

# ════════════════════════════════════════════════════════════
# Helpers
# ════════════════════════════════════════════════════════════


def _item(**kwargs) -> MenuItem:
    defaults = {"label": "Test", "icon": "🧪", "key": "t"}
    return MenuItem(**{**defaults, **kwargs})


def _completed(rc: int = 0):
    m = MagicMock()
    m.returncode = rc
    m.stdout = b""
    m.stderr = b""
    return m


# ════════════════════════════════════════════════════════════
# argv
# ════════════════════════════════════════════════════════════


class TestArgv:
    def test_valid_argv(self):
        item = _item(argv=["cmake", "--version"])
        assert item.argv == ["cmake", "--version"]

    def test_argv_and_command_raises(self):
        with pytest.raises(ConfigValidationError, match="mutuellement exclusifs"):
            _item(argv=["cmake"], command="cmake")

    def test_argv_and_commands_raises(self):
        with pytest.raises(ConfigValidationError, match="mutuellement exclusifs"):
            _item(argv=["cmake"], commands=[["cmake"]])

    def test_argv_non_strings_raises(self):
        with pytest.raises(ConfigValidationError):
            _item(argv=["cmake", 42])  # type: ignore

    def test_argv_roundtrip(self):
        item = _item(argv=["cmake", "-B", "build"])
        back = MenuItem.from_dict(item.to_dict())
        assert back.argv == ["cmake", "-B", "build"]
        assert back.command is None

    def test_argv_item_type_is_command(self):
        item = _item(argv=["echo", "hello"])
        assert item.item_type == "command"
        assert item.has_executable


# ════════════════════════════════════════════════════════════
# commands séquentielles
# ════════════════════════════════════════════════════════════


class TestCommandsSequential:
    def test_valid_commands(self):
        item = _item(commands=[["cmake", "-B", "build"], ["cmake", "--build", "build"]])
        assert len(item.commands) == 2

    def test_commands_and_command_raises(self):
        with pytest.raises(ConfigValidationError, match="mutuellement exclusifs"):
            _item(commands=[["cmake"]], command="cmake")

    def test_empty_step_raises(self):
        with pytest.raises(ConfigValidationError):
            _item(commands=[["cmake"], []])  # step vide

    def test_non_string_in_step_raises(self):
        with pytest.raises(ConfigValidationError):
            _item(commands=[["cmake", 99]])  # type: ignore

    def test_roundtrip(self):
        steps = [["cmake", "-B", "build"], ["cmake", "--build", "build"]]
        item = _item(commands=steps)
        back = MenuItem.from_dict(item.to_dict())
        assert back.commands == steps

    def test_item_type_is_command(self):
        item = _item(commands=[["echo", "a"], ["echo", "b"]])
        assert item.item_type == "command"
        assert item.has_executable


# ════════════════════════════════════════════════════════════
# resolve_command
# ════════════════════════════════════════════════════════════


class TestResolveCommand:
    def test_argv_returns_single_step_no_shell(self):
        item = _item(argv=["cmake", "--version"])
        cmd_str, steps, use_shell = resolve_command(item)
        assert steps == [["cmake", "--version"]]
        assert use_shell is False
        assert "cmake" in cmd_str

    def test_commands_returns_multiple_steps(self):
        item = _item(commands=[["cmake", "-B", "b"], ["cmake", "--build", "b"]])
        cmd_str, steps, use_shell = resolve_command(item)
        assert len(steps) == 2
        assert use_shell is False
        assert "&&" in cmd_str

    def test_command_posix_no_shell(self):
        item = _item(command="echo hello world")
        with patch("devmenu.executor.platform.system", return_value="Linux"):
            cmd_str, steps, use_shell = resolve_command(item)
        assert use_shell is False
        assert steps == [["echo", "hello", "world"]]

    def test_command_windows_shell(self):
        item = _item(command="npm run build")
        with patch("devmenu.executor.platform.system", return_value="Windows"):
            cmd_str, steps, use_shell = resolve_command(item)
        assert use_shell is True

    def test_no_executable_raises(self):
        item = _item(action="exit")
        with pytest.raises(ValueError, match="aucune commande"):
            resolve_command(item)

    def test_rustflags_windows_uses_powershell(self):
        item = _item(command="RUSTFLAGS=-C opt-level=3 cargo build")
        with patch("devmenu.executor.platform.system", return_value="Windows"):
            cmd_str, steps, use_shell = resolve_command(item)
        assert "powershell" in steps[0][0].lower()
        assert use_shell is False


# ════════════════════════════════════════════════════════════
# run_item
# ════════════════════════════════════════════════════════════


class TestRunItem:
    def test_success(self):
        item = _item(argv=["echo", "hi"])
        with patch("devmenu.executor.subprocess.run", return_value=_completed(0)):
            result = run_item(item, run_env={})
        assert result.returncode == 0
        assert not result.interrupted
        assert not result.timed_out

    def test_failure_returncode(self):
        item = _item(argv=["false"])
        with patch("devmenu.executor.subprocess.run", return_value=_completed(1)):
            result = run_item(item, run_env={})
        assert result.returncode == 1

    def test_file_not_found(self):
        item = _item(argv=["nonexistent_cmd"])
        with patch("devmenu.executor.subprocess.run", side_effect=FileNotFoundError):
            result = run_item(item, run_env={})
        assert result.returncode == 127

    def test_timeout(self):
        item = _item(argv=["sleep", "999"])
        with patch(
            "devmenu.executor.subprocess.run", side_effect=subprocess.TimeoutExpired("cmd", 1)
        ):
            result = run_item(item, run_env={}, timeout=1)
        assert result.timed_out
        assert result.returncode == 124

    def test_keyboard_interrupt(self):
        item = _item(argv=["sleep", "999"])
        with patch("devmenu.executor.subprocess.run", side_effect=KeyboardInterrupt):
            result = run_item(item, run_env={})
        assert result.interrupted
        assert result.returncode == 130

    def test_commands_stop_on_error(self):
        """Séquence de 3 étapes — la 2e échoue, la 3e ne doit pas tourner."""
        item = _item(commands=[["a"], ["b"], ["c"]])
        call_count = 0

        def mock_run(args, **kwargs):
            nonlocal call_count
            call_count += 1
            return _completed(0 if call_count == 1 else 1)

        with patch("devmenu.executor.subprocess.run", side_effect=mock_run):
            result = run_item(item, run_env={})

        assert call_count == 2  # 3e étape jamais lancée
        assert result.returncode == 1
        assert result.steps_run == 2
        assert result.steps_total == 3

    def test_commands_all_success(self):
        item = _item(commands=[["a"], ["b"], ["c"]])
        with patch("devmenu.executor.subprocess.run", return_value=_completed(0)):
            result = run_item(item, run_env={})
        assert result.returncode == 0
        assert result.steps_run == 3
        assert result.steps_total == 3

    def test_env_passed_to_subprocess(self):
        item = _item(argv=["echo"])
        env = {"MY_VAR": "hello"}
        captured = {}

        def mock_run(args, **kwargs):
            captured.update(kwargs.get("env", {}))
            return _completed(0)

        with patch("devmenu.executor.subprocess.run", side_effect=mock_run):
            run_item(item, run_env=env)

        assert captured.get("MY_VAR") == "hello"

    def test_cwd_passed_to_subprocess(self, tmp_path):
        item = _item(argv=["echo"], cwd=str(tmp_path))
        captured = {}

        def mock_run(args, **kwargs):
            captured["cwd"] = kwargs.get("cwd")
            return _completed(0)

        with patch("devmenu.executor.subprocess.run", side_effect=mock_run):
            run_item(item, run_env={})

        assert captured["cwd"] == str(tmp_path)

    def test_duration_recorded(self):
        item = _item(argv=["echo"])
        with patch("devmenu.executor.subprocess.run", return_value=_completed(0)):
            result = run_item(item, run_env={})
        assert result.duration >= 0.0

    def test_label_in_result(self):
        item = _item(label="My Task", argv=["echo"])
        with patch("devmenu.executor.subprocess.run", return_value=_completed(0)):
            result = run_item(item, run_env={})
        assert result.label == "My Task"


# ════════════════════════════════════════════════════════════
# cwd par item
# ════════════════════════════════════════════════════════════


class TestCwdPerItem:
    def test_absolute_cwd(self, tmp_path):
        item = _item(command="echo", cwd=str(tmp_path))
        assert item.effective_cwd(Path("/base")) == tmp_path

    def test_relative_cwd(self, tmp_path):
        item = _item(command="echo", cwd="subdir")
        assert item.effective_cwd(tmp_path) == tmp_path / "subdir"

    def test_no_cwd_uses_base(self, tmp_path):
        item = _item(command="echo")
        assert item.effective_cwd(tmp_path) == tmp_path

    def test_empty_cwd_raises(self):
        with pytest.raises(ConfigValidationError, match="vide"):
            _item(command="echo", cwd="   ")

    def test_cwd_serialized(self):
        item = _item(command="echo", cwd="/some/path")
        assert item.to_dict()["cwd"] == "/some/path"

    def test_cwd_absent_not_serialized(self):
        item = _item(command="echo")
        assert "cwd" not in item.to_dict()


# ════════════════════════════════════════════════════════════
# confirm par item
# ════════════════════════════════════════════════════════════


class TestConfirmPerItem:
    def test_confirm_false_by_default(self):
        item = _item(command="echo")
        assert not item.confirm

    def test_confirm_true(self):
        item = _item(command="rm -rf build", confirm=True)
        assert item.confirm

    def test_confirm_serialized(self):
        item = _item(command="echo", confirm=True)
        assert item.to_dict()["confirm"] is True

    def test_confirm_false_not_serialized(self):
        item = _item(command="echo", confirm=False)
        assert "confirm" not in item.to_dict()

    def test_confirm_roundtrip(self):
        item = _item(command="echo", confirm=True)
        back = MenuItem.from_dict(item.to_dict())
        assert back.confirm is True


# ════════════════════════════════════════════════════════════
# platforms — filtrage au chargement
# ════════════════════════════════════════════════════════════


def _make_config_with_platforms(items_data: list[dict]) -> DevMenuConfig:
    items = [MenuItem.from_dict(d) for d in items_data]
    return DevMenuConfig(
        project=ProjectConfig(name="t", type="node", lang="fr"),
        menus={"main": Menu(title="T", items=items)},
    )


class TestPlatformsFilter:
    def test_no_platforms_always_shown(self):
        cfg = _make_config_with_platforms(
            [
                {"label": "A", "icon": "x", "key": "a", "command": "echo"},
            ]
        )
        filtered = _filter_platforms(cfg, "Linux")
        assert len(filtered.menus["main"].items) == 1

    def test_matching_platform_shown(self):
        cfg = _make_config_with_platforms(
            [
                {"label": "A", "icon": "x", "key": "a", "command": "echo", "platforms": ["Linux"]},
            ]
        )
        filtered = _filter_platforms(cfg, "Linux")
        assert len(filtered.menus["main"].items) == 1

    def test_non_matching_platform_hidden(self):
        cfg = _make_config_with_platforms(
            [
                {"label": "A", "icon": "x", "key": "a", "command": "echo", "platforms": ["Darwin"]},
            ]
        )
        filtered = _filter_platforms(cfg, "Linux")
        assert len(filtered.menus["main"].items) == 0

    def test_windows_item_hidden_on_linux(self):
        cfg = _make_config_with_platforms(
            [
                {"label": "W", "icon": "x", "key": "w", "command": "dir", "platforms": ["Windows"]},
                {"label": "L", "icon": "x", "key": "l", "command": "ls", "platforms": ["Linux"]},
                {"label": "A", "icon": "x", "key": "a", "command": "echo"},
            ]
        )
        filtered = _filter_platforms(cfg, "Linux")
        labels = [it.label for it in filtered.menus["main"].items]
        assert "W" not in labels
        assert "L" in labels
        assert "A" in labels

    def test_case_insensitive_platform(self):
        cfg = _make_config_with_platforms(
            [
                {"label": "A", "icon": "x", "key": "a", "command": "echo", "platforms": ["linux"]},
            ]
        )
        filtered = _filter_platforms(cfg, "Linux")
        assert len(filtered.menus["main"].items) == 1

    def test_multi_platform_item(self):
        cfg = _make_config_with_platforms(
            [
                {
                    "label": "A",
                    "icon": "x",
                    "key": "a",
                    "command": "echo",
                    "platforms": ["Linux", "Darwin"],
                },
            ]
        )
        assert len(_filter_platforms(cfg, "Linux").menus["main"].items) == 1
        assert len(_filter_platforms(cfg, "Darwin").menus["main"].items) == 1
        assert len(_filter_platforms(cfg, "Windows").menus["main"].items) == 0

    def test_platforms_roundtrip(self):
        item = _item(command="echo", platforms=["Linux", "Darwin"])
        back = MenuItem.from_dict(item.to_dict())
        assert back.platforms == ["Linux", "Darwin"]

    def test_load_config_filters_platforms(self, tmp_path):
        import json

        cfg_data = {
            "project": {"name": "t", "type": "node", "lang": "fr"},
            "menus": {
                "main": {
                    "title": "T",
                    "items": [
                        {
                            "label": "Linux only",
                            "icon": "x",
                            "key": "l",
                            "command": "ls",
                            "platforms": ["Linux"],
                        },
                        {"label": "All", "icon": "x", "key": "a", "command": "echo"},
                    ],
                }
            },
        }
        path = tmp_path / ".devmenu.json"
        path.write_text(json.dumps(cfg_data), encoding="utf-8")
        cfg = load_config(path, current_os="Windows")
        labels = [it.label for it in cfg.menus["main"].items]
        assert "Linux only" not in labels
        assert "All" in labels
