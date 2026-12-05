"""tests/test_history.py — History"""

from __future__ import annotations

import json

import pytest

from devmenu.history import History


@pytest.fixture
def hist(tmp_path):
    return History(path=tmp_path / ".devmenu_history.json")


class TestHistoryAdd:
    def test_add_entry(self, hist):
        hist.add("Build", "make build", 0, 1.23)
        assert len(hist) == 1
        e = hist.entries()[0]
        assert e.label == "Build"
        assert e.command == "make build"
        assert e.returncode == 0
        assert e.duration == 1.23
        assert e.profile is None

    def test_add_with_profile(self, hist):
        hist.add("Deploy", "make deploy", 0, 5.0, profile="prod")
        assert hist.entries()[0].profile == "prod"

    def test_most_recent_first(self, hist):
        hist.add("A", "cmd a", 0, 1.0)
        hist.add("B", "cmd b", 0, 2.0)
        assert hist.entries()[0].label == "B"
        assert hist.entries()[1].label == "A"

    def test_max_entries_respected(self, tmp_path):
        h = History(path=tmp_path / ".hist.json")
        for i in range(60):
            h.add(f"cmd{i}", f"echo {i}", 0, 0.1)
        assert len(h) == 50

    def test_failure_stored(self, hist):
        hist.add("Fail", "make fail", 1, 0.5)
        assert hist.entries()[0].returncode == 1


class TestHistoryPersistence:
    def test_persists_to_file(self, tmp_path):
        path = tmp_path / ".hist.json"
        h1 = History(path=path)
        h1.add("Build", "make", 0, 1.0)
        h2 = History(path=path)
        assert len(h2) == 1
        assert h2.entries()[0].label == "Build"

    def test_corrupted_file_gives_empty(self, tmp_path):
        path = tmp_path / ".hist.json"
        path.write_text("not json", encoding="utf-8")
        h = History(path=path)
        assert len(h) == 0

    def test_missing_file_gives_empty(self, tmp_path):
        h = History(path=tmp_path / "nope.json")
        assert len(h) == 0

    def test_saved_json_is_valid(self, tmp_path):
        path = tmp_path / ".hist.json"
        h = History(path=path)
        h.add("X", "echo x", 0, 0.1)
        data = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(data, list)
        assert data[0]["label"] == "X"


class TestHistoryAsMenuItems:
    def test_empty_gives_fallback(self, hist):
        items = hist.as_menu_items()
        assert len(items) == 1
        assert items[0].action == "exit"

    def test_entries_become_items(self, hist):
        hist.add("Build", "make build", 0, 1.0)
        hist.add("Test", "make test", 1, 2.0)
        items = hist.as_menu_items()
        assert items[0].label.endswith("Test")
        assert items[1].label.endswith("Build")

    def test_success_icon(self, hist):
        hist.add("OK", "echo ok", 0, 0.1)
        assert hist.as_menu_items()[0].icon == "\u2705"

    def test_failure_icon(self, hist):
        hist.add("KO", "echo ko", 1, 0.1)
        assert hist.as_menu_items()[0].icon == "\u274c"

    def test_profile_in_label(self, hist):
        hist.add("Deploy", "make deploy", 0, 1.0, profile="prod")
        assert "[prod]" in hist.as_menu_items()[0].label

    def test_exit_item_at_end(self, hist):
        hist.add("A", "echo a", 0, 0.1)
        assert hist.as_menu_items()[-1].action == "exit"

    def test_items_have_unique_keys(self, hist):
        for i in range(10):
            hist.add(f"cmd{i}", f"echo {i}", 0, 0.1)
        items = hist.as_menu_items()
        keys = [it.key for it in items if it.action != "exit"]
        assert len(keys) == len(set(keys))

    def test_items_are_valid_menuitems(self, hist):
        hist.add("Build", "make", 0, 1.0)
        for item in hist.as_menu_items():
            assert item.label
            assert item.key
