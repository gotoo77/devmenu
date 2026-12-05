"""
devmenu.ci
----------
Mode non-interactif pour pipelines CI/CD et scripts shell.

Codes de sortie normalisés (constants.EXIT_*) :
  0   succès
  1   erreur générique / commande non trouvée
  2   mauvais arguments CLI
  124 timeout
  130 interrompu (Ctrl+C / SIGINT)
"""

from __future__ import annotations

import os
from contextlib import suppress

from devmenu.core.constants import EXIT_ERROR, EXIT_OK
from devmenu.core.exceptions import ProfileNotFoundError
from devmenu.core.models import DevMenuConfig, MenuItem
from devmenu.executor import ExecResult, run_item
from devmenu.history import History
from devmenu.profiles import ProfileManager
from devmenu.theme import ConsoleTheme


def _pause_console(prompt: str) -> None:
    with suppress(EOFError):
        input("\n" + prompt)


class CIRunner:
    """
    Exécution scriptable, sans curses.

    Usage typique :
        runner = CIRunner(config, profile_name="prod")
        sys.exit(runner.run(run="Build Release"))
    """

    def __init__(
        self,
        config: DevMenuConfig,
        profile_name: str | None = None,
    ) -> None:
        self.config = config
        self.theme = ConsoleTheme()
        self.history = History()
        self.profiles = ProfileManager(config)
        self._timeout = config.project.timeout

        if profile_name:
            try:
                self.profiles.set(profile_name)
            except ProfileNotFoundError as e:
                print(self.theme.err(f"❌ {e}"))
                raise SystemExit(2) from e

    # ── Accès aux items ───────────────────────────────────────────────────

    def _all_items(self) -> list[MenuItem]:
        return self.config.menus.get("main", None) and self.config.menus["main"].items or []

    def _find(self, label: str | None, key: str | None) -> MenuItem | None:
        for item in self._all_items():
            if not item.has_executable:
                continue
            if label and item.label.lower() == label.lower():
                return item
            if key and item.key.lower() == key.lower():
                return item
        return None

    # ── Listing ───────────────────────────────────────────────────────────

    def list_commands(self) -> None:
        badge = self.profiles.badge()
        print(
            self.theme.info(
                f"\n{self.theme.icon('menu')} {self.config.project.name} — commandes"
                + (f"  {badge}" if badge else "")
            )
        )
        print("─" * 60)
        for item in self._all_items():
            if item.command is None:
                continue
            merged_env = self.profiles.build_env({}, item.env)
            print(self.theme.ok(f"  [{item.key}] {item.icon} {item.label}"))
            print(self.theme.colorize(f"       $ {item.command}", "magenta"))
            if item.desc:
                print(self.theme.colorize(f"       {item.desc}", "gray"))
            if merged_env:
                env_str = "  ".join(f"{k}={v}" for k, v in merged_env.items())
                print(self.theme.warn(f"       env: {env_str}"))
        print()

    # ── Exécution ─────────────────────────────────────────────────────────

    def run(
        self,
        run: str | None = None,
        run_key: str | None = None,
    ) -> int:
        """
        Exécute une commande identifiée par label ou raccourci.
        Retourne le code de sortie (int).
        """
        if not run and not run_key:
            print(self.theme.err("❌ --run <label> ou --run-key <key> requis."))
            return 2

        item = self._find(run, run_key)
        if item is None:
            needle = run or run_key or ""
            print(self.theme.err(f"❌ Commande '{needle}' introuvable."))
            self.list_commands()
            return EXIT_ERROR

        return self._execute(item)

    def _execute(self, item: MenuItem) -> int:
        profile_badge = f" [{self.profiles.active}]" if self.profiles.active else ""
        run_env = self.profiles.build_env(dict(os.environ), item.env)

        print(self.theme.colorize(f"\n▶ {item.label}{profile_badge}", "blue"))
        if self.profiles.active:
            print(self.theme.info(f"  profil: {self.profiles.badge()}"))
        merged_env = self.profiles.build_env({}, item.env)
        if merged_env:
            print(self.theme.warn("  env: " + "  ".join(f"{k}={v}" for k, v in merged_env.items())))
        if item.cwd:
            print(self.theme.colorize(f"  cwd: {item.cwd}", "gray"))

        from devmenu.executor import resolve_command

        cmd_str, _, _ = resolve_command(item)
        print(self.theme.colorize(f"$ {cmd_str}\n", "magenta"))

        result = run_item(item, run_env, timeout=self._timeout)

        self._record_history(item, result)
        self._print_result(result)
        return result.returncode

    def _record_history(self, item: MenuItem, result: ExecResult) -> None:
        if not result.interrupted:
            from devmenu.executor import resolve_command

            cmd_str, _, _ = resolve_command(item)
            self.history.add(
                item.label,
                cmd_str,
                result.returncode,
                result.duration,
                self.profiles.active,
            )

    def _print_result(self, result: ExecResult) -> None:
        print("\n" + "─" * 60)
        steps_info = (
            f"  ({result.steps_run}/{result.steps_total} étapes)" if result.steps_total > 1 else ""
        )
        if result.interrupted:
            print(self.theme.warn("⚠️  Interrompu."))
        elif result.timed_out:
            print(self.theme.err(f"❌ Timeout ({self._timeout}s) dépassé."))
        elif result.returncode == EXIT_OK:
            print(self.theme.ok(f"✅ Succès{steps_info}  ({result.duration:.1f}s)"))
        else:
            print(
                self.theme.err(
                    f"❌ Échec (code {result.returncode}){steps_info}  ({result.duration:.1f}s)"
                )
            )
