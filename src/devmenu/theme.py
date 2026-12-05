"""
devmenu.theme
-------------
Deux responsabilités strictement séparées :

  ConsoleTheme  — colorisation ANSI pour la sortie console (mode CI, erreurs pre-TUI)
  CursesTheme   — paires de couleurs curses + icônes pour le TUI

Aucun import curses au niveau module : CursesTheme importe curses localement
afin que ConsoleTheme reste utilisable même sans terminal curses (ex: CI, tests).
"""

from __future__ import annotations

# ════════════════════════════════════════════════════════════
# ConsoleTheme — ANSI, utilisable partout
# ════════════════════════════════════════════════════════════


class ConsoleTheme:
    """Colorisation ANSI pour stdout/stderr standard."""

    ANSI: dict[str, str] = {
        "reset": "\033[0m",
        "bold": "\033[1m",
        "cyan": "\033[1;36m",
        "blue": "\033[1;34m",
        "magenta": "\033[1;35m",
        "green": "\033[1;32m",
        "yellow": "\033[1;33m",
        "red": "\033[1;31m",
        "gray": "\033[1;30m",
    }

    ICONS: dict[str, str] = {
        "success": "✅",
        "failure": "❌",
        "warn": "⚠️",
        "info": "ℹ️",
        "run": "🚀",
        "build": "🔨",
        "check": "🔍",
        "clean": "🧹",
        "exit": "👋",
        "next": "➡️",
        "menu": "📋",
        "doc": "📚",
        "error": "💥",
        "test": "🧪",
        "star": "⭐",
        "history": "🕘",
        "profile": "🎛️",
    }

    def colorize(self, text: str, color: str) -> str:
        return f"{self.ANSI.get(color, '')}{text}{self.ANSI['reset']}"

    def icon(self, name: str) -> str:
        return self.ICONS.get(name, "")

    def ok(self, text: str) -> str:
        return self.colorize(text, "green")

    def err(self, text: str) -> str:
        return self.colorize(text, "red")

    def warn(self, text: str) -> str:
        return self.colorize(text, "yellow")

    def info(self, text: str) -> str:
        return self.colorize(text, "cyan")


# ════════════════════════════════════════════════════════════
# CursesTheme — paires de couleurs + helpers TUI
# ════════════════════════════════════════════════════════════

# Index des paires de couleurs curses (1-10, 0 est réservé)
_CP: dict[str, int] = {
    "title": 1,
    "success": 2,
    "warning": 3,
    "info": 4,
    "text": 5,
    "selected": 6,
    "dim": 7,
    "profile_dev": 8,
    "profile_warn": 9,
    "profile_prod": 10,
    "input": 11,
    "error_bg": 12,
}


class CursesTheme(ConsoleTheme):
    """
    Étend ConsoleTheme avec les paires de couleurs curses.
    Doit être instancié APRÈS curses.wrapper() — setup() appelle start_color().
    """

    def setup(self) -> None:
        """Initialise les paires de couleurs. À appeler après curses.initscr()."""
        import curses

        curses.start_color()
        curses.use_default_colors()

        def p(idx: int, fg: int, bg: int = -1) -> None:
            curses.init_pair(idx, fg, bg)

        p(_CP["title"], curses.COLOR_CYAN, -1)
        p(_CP["success"], curses.COLOR_GREEN, -1)
        p(_CP["warning"], curses.COLOR_YELLOW, -1)
        p(_CP["info"], curses.COLOR_MAGENTA, -1)
        p(_CP["text"], curses.COLOR_WHITE, -1)
        p(_CP["selected"], curses.COLOR_BLACK, curses.COLOR_GREEN)
        p(_CP["dim"], curses.COLOR_BLACK, -1)
        p(_CP["profile_dev"], curses.COLOR_GREEN, -1)
        p(_CP["profile_warn"], curses.COLOR_YELLOW, -1)
        p(_CP["profile_prod"], curses.COLOR_RED, -1)
        p(_CP["input"], curses.COLOR_WHITE, curses.COLOR_BLUE)
        p(_CP["error_bg"], curses.COLOR_WHITE, curses.COLOR_RED)

    def pair(self, name: str) -> int:
        """Retourne l'attribut curses pour une paire nommée."""
        import curses

        idx = _CP.get(name, _CP["text"])
        return curses.color_pair(idx)

    def profile_pair(self, profile_name: str) -> int:
        """Retourne la paire de couleur adaptée au nom du profil."""
        n = (profile_name or "").lower()
        if n in ("prod", "production"):
            return self.pair("profile_prod")
        if n in ("staging", "preprod"):
            return self.pair("profile_warn")
        return self.pair("profile_dev")

    def safe_addstr(
        self,
        win: object,
        y: int,
        x: int,
        text: str,
        attr: int = 0,
    ) -> None:
        """
        addstr protégé : ignore silencieusement les coordonnées hors-fenêtre
        et les débordements de ligne — évite les curses.error en prod.
        """
        import curses

        try:
            h, w = win.getmaxyx()  # type: ignore[attr-defined]
            if y < 0 or y >= h or x < 0 or x >= w:
                return
            max_len = max(0, w - x - 1)
            win.addstr(y, x, str(text)[:max_len], attr)  # type: ignore[attr-defined]
        except curses.error:
            pass
