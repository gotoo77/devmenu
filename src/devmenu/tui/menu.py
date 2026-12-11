"""
devmenu.tui.menu
----------------
TUI principal — boucle curses, rendu, dispatch des actions.
"""

from __future__ import annotations

import curses
import os
import platform
import subprocess
import threading
from contextlib import suppress
from pathlib import Path

from devmenu import __version__, autosubmenu
from devmenu.build_info import build_info, version_text
from devmenu.core.config import load_config, save_config
from devmenu.core.constants import (
    CONFIG_FILE,
    EXIT_OK,
    MIN_TERMINAL_H,
    MIN_TERMINAL_W,
)
from devmenu.core.models import Menu, MenuItem
from devmenu.executor import resolve_command, run_item
from devmenu.history import History
from devmenu.i18n import I18n
from devmenu.profiles import ProfileManager
from devmenu.theme import CursesTheme
from devmenu.watcher import ConfigWatcher


def pause_console(prompt: str = "") -> None:
    """input() protégé contre EOFError (pipes, CI, tests)."""
    with suppress(EOFError):
        input("\n" + prompt)


class DevMenu:
    """
    Contrôleur TUI principal.

    Reçoit les chemins de config explicitement (fix du bug --config ignoré).
    """

    def __init__(
        self,
        stdscr: curses.window,
        config_path: Path | str = CONFIG_FILE,
        local_path: Path | str | None = None,
    ) -> None:
        self.stdscr = stdscr
        self.theme = CursesTheme()
        self.theme.setup()
        self.build_identity = build_info()

        self.config_path = Path(config_path)
        self.local_path = Path(local_path) if local_path else None

        self.config = load_config(self.config_path, self.local_path)
        self.i18n = I18n.from_config(self.config)
        self.history = History()
        self.profiles = ProfileManager(self.config)
        self._timeout = self.config.project.timeout
        self.exit_message: str | None = None

        self._reload_flag = threading.Event()
        watch_paths = [self.config_path]
        if self.local_path:
            watch_paths.append(self.local_path)
        self._watcher = ConfigWatcher(watch_paths, self._reload_flag.set)
        self._watcher.start()

        curses.curs_set(0)

    # ── Hot-reload ────────────────────────────────────────────────────────

    def _maybe_reload(self) -> bool:
        if not self._reload_flag.is_set():
            return False
        self._reload_flag.clear()
        try:
            new_cfg = load_config(self.config_path, self.local_path)
            self.config = new_cfg
            self.i18n = I18n.from_config(new_cfg)
            self.profiles.reload(new_cfg)
            self._timeout = new_cfg.project.timeout
            return True
        except Exception:
            return False  # config invalide → on garde l'ancienne

    # ── Résolution des items ──────────────────────────────────────────────

    def _resolve_items(self, menu_name: str) -> list[MenuItem]:
        """
        Retourne les items d'un menu, en résolvant les auto-submenus.
        Un menu virtuel (__history__, __auto_*__) peut être présent dans
        self.config.menus à titre temporaire.
        """
        menu = self.config.menus.get(menu_name)
        if menu is None:
            return []
        return menu.items

    def _inject_virtual_menu(self, name: str, title: str, items: list[MenuItem]) -> None:
        self.config.menus[name] = Menu(title=title, items=items)

    def _remove_virtual_menu(self, name: str) -> None:
        self.config.menus.pop(name, None)

    # ── Dessin ────────────────────────────────────────────────────────────

    def _safe(self, y: int, x: int, text: str, attr: int = 0) -> None:
        self.theme.safe_addstr(self.stdscr, y, x, text, attr)

    def _draw_header(self, reload_flash: bool = False) -> None:
        h, w = self.stdscr.getmaxyx()
        title = f">_ DevMenu v{__version__} | {self.config.project.icon} {self.config.project.name}"
        self._safe(0, 0, "═" * (w - 1), self.theme.pair("title"))
        self._safe(1, 2, title, self.theme.pair("title") | curses.A_BOLD)

        if self.profiles.has_profiles and self.profiles.active:
            badge = self.profiles.badge()
            self._safe(
                1,
                w - len(badge) - 4,
                badge,
                self.theme.profile_pair(self.profiles.active) | curses.A_BOLD,
            )

        if reload_flash:
            msg = "⚡ rechargé"
            self._safe(1, w - len(msg) - 20, msg, self.theme.pair("success") | curses.A_BOLD)

        self._safe(2, 0, "═" * (w - 1), self.theme.pair("title"))

    def _draw_help(self, y: int) -> None:
        txt = self.i18n.t("HELP")
        if self.profiles.has_profiles:
            txt += self.i18n.t("HELP_PROFILE")
        self._safe(y, 2, txt, self.theme.pair("dim"))

    def draw_menu(
        self,
        menu_name: str,
        selected: int,
        items: list[MenuItem] | None = None,
        reload_flash: bool = False,
    ) -> None:
        self.stdscr.erase()
        h, w = self.stdscr.getmaxyx()

        if h < MIN_TERMINAL_H or w < MIN_TERMINAL_W:
            self._safe(0, 0, self.i18n.t("TOO_SMALL"), self.theme.pair("warning"))
            self.stdscr.refresh()
            self.stdscr.getch()
            return

        self._draw_header(reload_flash)
        items = items or self._resolve_items(menu_name)
        menu = self.config.menus.get(menu_name)
        title = self.i18n.t(menu.title if menu else menu_name)

        self._safe(4, 2, title, self.theme.pair("title") | curses.A_BOLD)
        self._draw_help(5)

        y = 7
        for i, item in enumerate(items):
            merged = self.profiles.build_env({}, item.env)
            env_sfx = f" ⚡{len(merged)}" if merged else ""
            label = f"[{item.key}] {item.icon} {self.i18n.t(item.label)}{env_sfx}"
            attr = (
                (self.theme.pair("selected") | curses.A_BOLD)
                if i == selected
                else self.theme.pair("text")
            )
            prefix = "▶ " if i == selected else "  "
            self._safe(y, 2, prefix + label, attr)
            y += 1

        # Détails de l'item sélectionné
        y += 1
        self._safe(y, 0, "─" * (w - 1), self.theme.pair("dim"))
        y += 1
        item = items[selected]

        if item.command is not None or item.argv or item.commands:
            cmd_str, steps, _ = resolve_command(item)
            tag = ""
            if item.argv:
                tag = " [argv]"
            elif item.commands:
                tag = f" [x{len(steps)}]"
            self._safe(
                y,
                2,
                f"{self.theme.icon('build')} Commande{tag}:",
                self.theme.pair("info") | curses.A_BOLD,
            )
            y += 1
            self._safe(y, 5, cmd_str, self.theme.pair("info"))
            y += 1
            merged = self.profiles.build_env({}, item.env)
            if merged:
                self._safe(
                    y,
                    5,
                    "env: " + "  ".join(f"{k}={v}" for k, v in merged.items()),
                    self.theme.pair("warning"),
                )
                y += 1
            if item.cwd:
                self._safe(y, 5, f"cwd: {item.cwd}", self.theme.pair("dim"))
                y += 1
            if item.desc:
                self._safe(y, 5, self.i18n.t(item.desc), self.theme.pair("text"))
        elif item.action is not None:
            self._safe(
                y,
                2,
                f"{self.theme.icon('run')} Action:",
                self.theme.pair("success") | curses.A_BOLD,
            )
            y += 1
            self._safe(y, 5, item.action, self.theme.pair("success"))
        elif item.submenu is not None:
            badge = " 🤖 dynamique" if item.is_auto_submenu else ""
            self._safe(
                y,
                2,
                f"{self.theme.icon('next')} Sous-menu → {item.submenu}{badge}",
                self.theme.pair("info"),
            )

        self._safe(h - 2, 0, "─" * (w - 1), self.theme.pair("dim"))
        b = self.build_identity
        summary = f"{b['commit'][:7]} | {b['state']} | {b['provenance']} | Python {b['python']} | {b['platform']}"
        self._safe(h - 1, 2, summary, self.theme.pair("text"))
        self.stdscr.refresh()

    # ── Boucle de saisie ─────────────────────────────────────────────────

    def show_menu(self, menu_name: str) -> int | None:
        items = self._resolve_items(menu_name)
        selected = 0
        reload_flash = False

        while True:
            if not items:
                return None

            self.draw_menu(menu_name, selected, items, reload_flash)
            reload_flash = False

            self.stdscr.timeout(500)
            key = self.stdscr.getch()
            self.stdscr.timeout(-1)

            if self._maybe_reload():
                items = self._resolve_items(menu_name)
                selected = min(selected, max(0, len(items) - 1))
                reload_flash = True
                continue

            if key == -1:
                continue
            if key in (curses.KEY_UP, ord("k")):
                selected = (selected - 1) % len(items)
            elif key in (curses.KEY_DOWN, ord("j")):
                selected = (selected + 1) % len(items)
            elif key in (27, curses.KEY_LEFT):
                return None
            elif key in (curses.KEY_RIGHT, ord("\n")):
                return selected
            elif key == ord("p") and self.profiles.has_profiles:
                self._pick_profile()
                items = self._resolve_items(menu_name)
            else:
                try:
                    ch = chr(key).lower()
                except ValueError:
                    continue
                for i, item in enumerate(items):
                    if ch == item.key.lower():
                        return i

    # ── Sélecteur de profil ───────────────────────────────────────────────

    def _pick_profile(self) -> None:
        names = self.profiles.names
        if not names:
            return
        cur = names.index(self.profiles.active) if self.profiles.active in names else 0

        while True:
            self.stdscr.erase()
            h, w = self.stdscr.getmaxyx()
            self._draw_header()
            self._safe(
                4,
                2,
                "🎛️  Choisir un profil d'environnement",
                self.theme.pair("title") | curses.A_BOLD,
            )

            for i, name in enumerate(names):
                profile = self.config.profiles.get(name)
                env_vars = profile.env if profile else {}
                confirm = " ⚠️  confirm" if (profile and profile.confirm) else ""
                prefix = "▶ " if i == cur else "  "
                label = self.profiles.badge() if name == self.profiles.active else f"  {name}"
                self._safe(
                    6 + i * 2,
                    2,
                    f"{prefix}{label}{confirm}",
                    (self.theme.profile_pair(name) | curses.A_BOLD)
                    if i == cur
                    else self.theme.pair("text"),
                )
                preview = "  ".join(f"{k}={v}" for k, v in list(env_vars.items())[:4])
                self._safe(6 + i * 2 + 1, 6, preview[: w - 8], self.theme.pair("warning"))

            self._safe(h - 2, 0, "─" * (w - 1), self.theme.pair("dim"))
            self._safe(
                h - 1,
                2,
                "↑↓ naviguer  |  Entrée sélectionner  |  ESC annuler",
                self.theme.pair("dim"),
            )
            self.stdscr.refresh()

            key = self.stdscr.getch()
            if key in (curses.KEY_UP, ord("k")):
                cur = (cur - 1) % len(names)
            elif key in (curses.KEY_DOWN, ord("j")):
                cur = (cur + 1) % len(names)
            elif key in (curses.KEY_ENTER, ord("\n")):
                with suppress(Exception):
                    self.profiles.set(names[cur])
                return
            elif key in (27, ord("q")):
                return

    # ── Confirmation profil prod ──────────────────────────────────────────

    def _confirm_profile(self) -> bool:
        if not self.profiles.needs_confirm():
            return True
        self.stdscr.erase()
        h, w = self.stdscr.getmaxyx()
        lines = [
            f"⚠️  Profil actif : {self.profiles.badge()}",
            "",
            "Ce profil demande une confirmation avant exécution.",
            "",
            f"  {self.i18n.t('CONFIRM_YES')}",
            f"  {self.i18n.t('CONFIRM_NO')}",
        ]
        y0 = max(0, h // 2 - len(lines) // 2)
        for i, line in enumerate(lines):
            attr = (
                (self.theme.pair("profile_prod") | curses.A_BOLD)
                if i == 0
                else self.theme.pair("text")
            )
            self._safe(y0 + i, max(0, (w - len(line)) // 2), line, attr)
        self.stdscr.refresh()
        key = self.stdscr.getch()
        return key in (curses.KEY_ENTER, ord("\n"), ord("o"), ord("y"))

    # ── Confirmation par item ─────────────────────────────────────────────

    def _confirm_item(self, item: MenuItem) -> bool:
        """Confirmation par item (champ confirm: true sur l'item lui-même)."""
        if not item.confirm:
            return True
        self.stdscr.erase()
        h, w = self.stdscr.getmaxyx()
        cmd_str, _, _ = resolve_command(item)
        lines = [
            f"⚠️  Confirmer : {item.icon} {item.label}",
            "",
            f"  $ {cmd_str}",
            "",
            "  Entrée / o → Confirmer",
            "  Autre      → Annuler",
        ]
        y0 = max(0, h // 2 - len(lines) // 2)
        for i, line in enumerate(lines):
            attr = (
                (self.theme.pair("warning") | curses.A_BOLD) if i == 0 else self.theme.pair("text")
            )
            self._safe(y0 + i, max(0, (w - len(line)) // 2), line, attr)
        self.stdscr.refresh()
        key = self.stdscr.getch()
        return key in (curses.KEY_ENTER, ord("\n"), ord("o"), ord("y"))

    # ── Exécution d'une commande ──────────────────────────────────────────

    def run_command(self, item: MenuItem) -> None:
        if not self._confirm_profile():
            return
        if not self._confirm_item(item):
            return

        run_env = self.profiles.build_env(dict(os.environ), item.env)
        cmd_str, steps, _ = resolve_command(item)

        curses.endwin()
        print(self.theme.colorize(f"▶ {item.label}", "blue"))
        if self.profiles.active:
            print(self.theme.info(f"  profil: {self.profiles.badge()}"))
        merged = self.profiles.build_env({}, item.env)
        if merged:
            print(self.theme.warn("  env: " + "  ".join(f"{k}={v}" for k, v in merged.items())))
        if item.cwd:
            print(self.theme.colorize(f"  cwd: {item.effective_cwd(Path.cwd())}", "gray"))
        if item.argv:
            print(self.theme.colorize(f"$ {cmd_str}  [argv]", "magenta"))
        elif item.commands:
            print(self.theme.colorize(f"$ {cmd_str}  [x{len(steps)} étapes]", "magenta"))
        else:
            print(self.theme.colorize(f"$ {cmd_str}", "magenta"))

        result = run_item(item, run_env, timeout=self._timeout)

        if not result.interrupted:
            self.history.add(
                item.label,
                cmd_str,
                result.returncode,
                result.duration,
                self.profiles.active,
            )

        print("\n" + "=" * 60)
        steps_info = (
            f"  ({result.steps_run}/{result.steps_total} étapes)" if result.steps_total > 1 else ""
        )
        if result.interrupted:
            print(self.theme.warn(f"{self.theme.icon('warn')} Interrompu par l'utilisateur"))
        elif result.timed_out:
            print(self.theme.err(f"{self.theme.icon('warn')} Timeout ({self._timeout}s) dépassé"))
        elif result.returncode == EXIT_OK:
            print(
                self.theme.ok(
                    f"{self.theme.icon('success')} "
                    f"{self.i18n.t('SUCCESS')}{steps_info}  ({result.duration:.1f}s)"
                )
            )
        else:
            print(
                self.theme.err(
                    f"{self.theme.icon('failure')} "
                    f"{self.i18n.t('FAILURE', code=result.returncode)}"
                    f"{steps_info}  ({result.duration:.1f}s)"
                )
            )

        pause_console(self.i18n.t("PRESS_ENTER"))
        self.theme.setup()

    # ── Actions ───────────────────────────────────────────────────────────

    def action_exit(self) -> None:
        self._watcher.stop()
        self._watcher.join()
        self.exit_message = f"{self.theme.icon('exit')} {self.i18n.t('QUIT')}"

    def action_switch_language(self) -> None:
        languages = list(self.config.i18n.keys())
        if not languages:
            return
        current = self.config.project.lang
        next_lng = (
            languages[(languages.index(current) + 1) % len(languages)]
            if current in languages
            else languages[0]
        )
        self.config.project.lang = next_lng
        self.i18n = I18n.from_config(self.config)
        with suppress(Exception):
            save_config(self.config, self.config_path)

        curses.endwin()
        print(self.theme.ok(f"Langue → {next_lng}"))
        pause_console(self.i18n.t("PRESS_ENTER"))
        self.theme.setup()

    def action_switch_profile(self) -> None:
        self._pick_profile()

    def action_history(self) -> None:
        hist_items = self.history.as_menu_items()
        self._inject_virtual_menu("__history__", "🕘 Historique", hist_items)
        self.run_submenu("__history__")
        self._remove_virtual_menu("__history__")

    def action_info(self) -> None:
        curses.endwin()
        proj = self.config.project
        print(self.theme.info(f"\n{self.theme.icon('info')} Informations du projet\n"))
        print(f"DevMenu    : {version_text()}")
        print(f"Nom        : {proj.name}")
        print(f"Type       : {proj.type}")
        print(f"Langue     : {proj.lang}")
        print(f"Timeout    : {proj.timeout}s")
        print(f"Répertoire : {Path.cwd()}")
        print(f"Système    : {platform.platform()} ({platform.machine()})")
        print(f"Historique : {len(self.history)} entrée(s)")
        print(f"Hot-reload : {self._watcher.backend}")

        if self.profiles.has_profiles:
            print("\n--- Profils ---")
            for name, profile in self.config.profiles.items():
                active = " ← actif" if name == self.profiles.active else ""
                confirm = " (confirm)" if profile.confirm else ""
                print(f"  {name}{active}{confirm}")
                for k, v in profile.env.items():
                    print(f"    {k} = {v}")

        local = self.local_path or Path(".devmenu.local.json")
        if local.exists():
            print(f"\n⚡ Config locale active : {local}")

        try:
            r = subprocess.run(
                ["git", "rev-parse", "--is-inside-work-tree"],
                capture_output=True,
                timeout=5,
            )
            if r.returncode == 0:
                subprocess.run(["git", "status", "-sb"], timeout=5)
        except Exception:
            pass

        pause_console(self.i18n.t("PRESS_ENTER"))
        self.theme.setup()

    # ── Dispatch ──────────────────────────────────────────────────────────

    _ACTION_WHITELIST = {
        "exit": "action_exit",
        "switch_language": "action_switch_language",
        "switch_profile": "action_switch_profile",
        "history": "action_history",
        "info": "action_info",
    }

    def _dispatch_action(self, action_name: str) -> bool:
        """Exécute une action. Retourne True si c'est 'exit'."""
        method_name = self._ACTION_WHITELIST.get(action_name)
        if not method_name:
            curses.endwin()
            print(self.theme.err(f"{self.theme.icon('failure')} Action inconnue : {action_name}"))
            pause_console("Appuyez sur Entrée...")
            self.theme.setup()
            return False
        getattr(self, method_name)()
        return action_name == "exit"

    # ── Boucle submenu ────────────────────────────────────────────────────

    def run_submenu(self, menu_name: str) -> None:
        while True:
            items = self._resolve_items(menu_name)
            choice = self.show_menu(menu_name)
            if choice is None:
                if menu_name == "main":
                    self.action_exit()
                return
            if not items:
                return

            item = items[choice]

            if item.submenu is not None:
                sub = item.submenu
                if autosubmenu.is_auto_spec(sub):
                    generated = autosubmenu.generate(sub)
                    key = f"__auto_{sub}__"
                    self._inject_virtual_menu(key, f"🤖 {sub}", generated or [])
                    self.run_submenu(key)
                    self._remove_virtual_menu(key)
                elif sub in self.config.menus:
                    self.run_submenu(sub)
                else:
                    curses.endwin()
                    print(
                        self.theme.err(
                            f"{self.theme.icon('failure')} Sous-menu introuvable : {sub}"
                        )
                    )
                    pause_console("Appuyez sur Entrée...")
                    self.theme.setup()
                continue

            if item.has_executable:
                self.run_command(item)
                continue

            if item.action is not None:
                is_exit = self._dispatch_action(item.action)
                if is_exit:
                    return
                continue

    def run(self) -> str | None:
        self.run_submenu("main")
        return self.exit_message
