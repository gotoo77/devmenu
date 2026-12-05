"""tests/test_autosubmenu.py — AutoSubmenu (subprocess/fs mockes)"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from devmenu import autosubmenu
from devmenu.core.models import MenuItem


def _keys(items):
    return [it.key for it in items if it.action != "exit"]


def _commands(items):
    return [it.command for it in items if it.command]


def _has_exit(items):
    return any(it.action == "exit" for it in items)


def _mock_run(stdout, returncode=0):
    m = MagicMock()
    m.returncode = returncode
    m.stdout = stdout
    return m


class TestGenerateDispatch:
    def test_unknown_spec_returns_none(self):
        assert autosubmenu.generate("auto:unknown") is None
        assert autosubmenu.generate("static_menu") is None
        assert autosubmenu.generate("") is None

    def test_known_specs_return_list(self):
        for spec in ("auto:git", "auto:scripts", "auto:make", "auto:docker"):
            result = autosubmenu.generate(spec)
            assert isinstance(result, list)
            assert len(result) >= 1

    def test_is_auto_spec_true(self):
        for spec in ("auto:git", "auto:scripts", "auto:make", "auto:docker"):
            assert autosubmenu.is_auto_spec(spec)

    def test_is_auto_spec_false(self):
        assert not autosubmenu.is_auto_spec("build_menu")
        assert not autosubmenu.is_auto_spec("")


class TestGitBranches:
    def test_branches_become_items(self):
        with patch(
            "devmenu.autosubmenu.subprocess.run",
            return_value=_mock_run("main\ndevelop\nfeature/x\n"),
        ):
            items = autosubmenu.generate("auto:git")
        cmds = _commands(items)
        assert "git checkout main" in cmds
        assert "git checkout develop" in cmds
        assert "git checkout feature/x" in cmds

    def test_main_gets_star_icon(self):
        with patch("devmenu.autosubmenu.subprocess.run", return_value=_mock_run("main\ndevelop\n")):
            items = autosubmenu.generate("auto:git")
        main_item = next(it for it in items if it.command and "main" in it.command)
        assert main_item.icon == "\u2b50"

    def test_feature_branch_gets_leaf_icon(self):
        with patch("devmenu.autosubmenu.subprocess.run", return_value=_mock_run("feature/login\n")):
            items = autosubmenu.generate("auto:git")
        assert items[0].icon == "\U0001f33f"

    def test_git_unavailable_returns_fallback(self):
        with patch("devmenu.autosubmenu.subprocess.run", side_effect=Exception("no git")):
            items = autosubmenu.generate("auto:git")
        assert len(items) == 1
        assert items[0].action == "exit"

    def test_no_branches_returns_fallback(self):
        with patch("devmenu.autosubmenu.subprocess.run", return_value=_mock_run("")):
            items = autosubmenu.generate("auto:git")
        assert len(items) == 1

    def test_git_failure_returns_fallback(self):
        with patch(
            "devmenu.autosubmenu.subprocess.run", return_value=_mock_run("", returncode=128)
        ):
            items = autosubmenu.generate("auto:git")
        assert _has_exit(items)
        assert not _commands(items)

    def test_exit_item_at_end(self):
        with patch("devmenu.autosubmenu.subprocess.run", return_value=_mock_run("main\n")):
            items = autosubmenu.generate("auto:git")
        assert _has_exit(items)

    def test_unique_keys(self):
        branches = "\n".join(f"branch-{i}" for i in range(20))
        with patch("devmenu.autosubmenu.subprocess.run", return_value=_mock_run(branches)):
            items = autosubmenu.generate("auto:git")
        keys = _keys(items)
        assert len(keys) == len(set(keys))


class TestNpmScripts:
    def _pkg(self, scripts):
        return json.dumps({"scripts": scripts})

    def test_missing_package_json_returns_fallback(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        items = autosubmenu.generate("auto:scripts")
        assert len(items) == 1
        assert items[0].action == "exit"

    def test_no_scripts_returns_fallback(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "package.json").write_text(json.dumps({"name": "test"}), encoding="utf-8")
        items = autosubmenu.generate("auto:scripts")
        assert len(items) == 1

    def test_known_scripts_get_icon(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "package.json").write_text(
            self._pkg({"build": "tsc", "test": "jest", "dev": "nodemon"}), encoding="utf-8"
        )
        items = autosubmenu.generate("auto:scripts")
        build = next((it for it in items if it.command and "build" in it.command), None)
        assert build is not None
        assert build.icon == "\U0001f528"

    def test_exit_item_present(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "package.json").write_text(self._pkg({"build": "tsc"}), encoding="utf-8")
        assert _has_exit(autosubmenu.generate("auto:scripts"))


class TestMakeTargets:
    def test_targets_become_items(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "Makefile").write_text(
            "build:\n\tgcc main.c\ntest:\n\t./run_tests\nclean:\n\trm -rf *.o\n", encoding="utf-8"
        )
        items = autosubmenu.generate("auto:make")
        cmds = _commands(items)
        assert "make build" in cmds
        assert "make test" in cmds
        assert "make clean" in cmds

    def test_private_targets_excluded(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "Makefile").write_text(
            "build:\n\techo build\n.PHONY: build\n.hidden:\n\techo hidden\n", encoding="utf-8"
        )
        items = autosubmenu.generate("auto:make")
        cmds = _commands(items)
        assert not any(".hidden" in c for c in cmds)

    def test_missing_makefile_returns_fallback(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        items = autosubmenu.generate("auto:make")
        assert len(items) == 1
        assert items[0].action == "exit"

    def test_exit_item_present(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "Makefile").write_text("build:\n\techo ok\n", encoding="utf-8")
        assert _has_exit(autosubmenu.generate("auto:make"))


class TestDockerCompose:
    COMPOSE_V2 = "  api:\n    image: node\n  db:\n    image: postgres\n"

    def test_services_become_items(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "docker-compose.yml").write_text(self.COMPOSE_V2, encoding="utf-8")
        items = autosubmenu.generate("auto:docker")
        cmds = _commands(items)
        assert any("api" in c for c in cmds)
        assert any("db" in c for c in cmds)

    def test_ops_generated(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "docker-compose.yml").write_text(self.COMPOSE_V2, encoding="utf-8")
        items = autosubmenu.generate("auto:docker")
        cmds = _commands(items)
        assert any("up -d" in c for c in cmds)
        assert any("down" in c for c in cmds)
        assert any("logs -f" in c for c in cmds)
        assert any("restart" in c for c in cmds)

    def test_missing_compose_returns_fallback(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        items = autosubmenu.generate("auto:docker")
        assert len(items) == 1
        assert items[0].action == "exit"

    def test_exit_item_present(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "docker-compose.yml").write_text(self.COMPOSE_V2, encoding="utf-8")
        assert _has_exit(autosubmenu.generate("auto:docker"))


class TestAllGeneratorsInvariants:
    @pytest.mark.parametrize("spec", ["auto:git", "auto:scripts", "auto:make", "auto:docker"])
    def test_always_returns_list(self, spec):
        result = autosubmenu.generate(spec)
        assert isinstance(result, list)

    @pytest.mark.parametrize("spec", ["auto:git", "auto:scripts", "auto:make", "auto:docker"])
    def test_always_non_empty(self, spec):
        result = autosubmenu.generate(spec)
        assert len(result) >= 1

    @pytest.mark.parametrize("spec", ["auto:git", "auto:scripts", "auto:make", "auto:docker"])
    def test_always_has_exit(self, spec):
        result = autosubmenu.generate(spec)
        assert _has_exit(result)

    @pytest.mark.parametrize("spec", ["auto:git", "auto:scripts", "auto:make", "auto:docker"])
    def test_all_items_are_valid_menuitems(self, spec):
        for item in autosubmenu.generate(spec):
            assert isinstance(item, MenuItem)
            assert item.label
            assert item.key
