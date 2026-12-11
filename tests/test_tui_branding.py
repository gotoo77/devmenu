"""Check terminal-default contrast and compact branding without a real TTY."""

import curses
import runpy
from types import SimpleNamespace
from unittest.mock import Mock

from devmenu import __version__
from devmenu.theme import _CP, CursesTheme
from devmenu.tui.menu import DevMenu


def mock_colors(monkeypatch):
    pairs = {}
    monkeypatch.setattr(curses, "start_color", lambda: None)
    monkeypatch.setattr(curses, "use_default_colors", lambda: None)
    monkeypatch.setattr(curses, "init_pair", lambda idx, fg, bg: pairs.update({idx: (fg, bg)}))
    monkeypatch.setattr(curses, "color_pair", lambda idx: idx << 8)
    return pairs


def test_menu_uses_terminal_defaults_for_readability(monkeypatch):
    pairs = mock_colors(monkeypatch)
    theme = CursesTheme()
    theme.setup()
    for name in ("text", "info", "dim", "selected"):
        assert pairs[_CP[name]] == (-1, -1)
    assert theme.pair("selected") & curses.A_REVERSE
    assert not theme.pair("dim") & curses.A_REVERSE


def test_wizard_uses_terminal_defaults_for_readability(monkeypatch):
    wizard = SimpleNamespace(
        **runpy.run_module("devmenu.tui.wizard", run_name="devmenu.tui._branding_probe")
    )
    pairs = mock_colors(monkeypatch)
    wizard._setup_colors()
    for idx in (wizard._CP_TEXT, wizard._CP_DIM, wizard._CP_SELECT):
        assert pairs[idx] == (-1, -1)
    win = Mock()
    win.getmaxyx.return_value = (24, 80)
    wizard._draw_header(win, "Étape 1/4")
    assert any(call.args[2] == ">_ DevMenu wizard" for call in win.addstr.call_args_list)
    assert all(not call.args[3] & curses.A_DIM for call in win.addstr.call_args_list)


def test_menu_header_keeps_project_identity_and_three_rows(monkeypatch):
    mock_colors(monkeypatch)
    # Exercise the renderer alone, without starting watchers or reading config.
    fake = SimpleNamespace(
        stdscr=SimpleNamespace(getmaxyx=lambda: (24, 80)),
        theme=CursesTheme(),
        config=SimpleNamespace(project=SimpleNamespace(icon="*", name="fixture")),
        profiles=SimpleNamespace(has_profiles=False),
        _safe=Mock(),
    )
    DevMenu._draw_header(fake)
    calls = fake._safe.call_args_list
    assert [call.args[0] for call in calls] == [0, 1, 2]
    assert calls[1].args[2] == f">_ DevMenu v{__version__} | * fixture"


def test_wizard_leaves_terminal_cleanup_to_wrapper(monkeypatch):
    namespace = runpy.run_module("devmenu.tui.wizard", run_name="devmenu.tui._cleanup_probe")
    callback = namespace["_wizard_main"]
    instance = Mock()
    factory = Mock(return_value=instance)
    monkeypatch.setitem(callback.__globals__, "Wizard", factory)

    endwin = Mock()
    monkeypatch.setattr(curses, "endwin", endwin)

    for saved in (False, True):
        instance.run.return_value = saved
        assert callback(Mock()) is saved

    endwin.assert_not_called()
