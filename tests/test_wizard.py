"""Regression tests for the wizard's executable module entry point."""

import platform
import runpy
import sys
from unittest.mock import patch

import pytest


@pytest.mark.parametrize(("saved", "exit_code"), [(False, 1), (True, 0)])
def test_wizard_module_exits_with_wizard_result(tmp_path, monkeypatch, saved, exit_code):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["devmenu.tui.wizard"])
    monkeypatch.setattr(platform, "system", lambda: "Linux")

    # Curses needs a real terminal; keep main's dispatch and exit handling real.
    with patch("curses.wrapper", return_value=saved), pytest.raises(SystemExit) as exc:
        runpy.run_module("devmenu.tui.wizard", run_name="__main__")

    assert exc.value.code == exit_code
