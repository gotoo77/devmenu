"""
devmenu.main
------------
Point d'entrée CLI unifié.

Modes :
  TUI interactif (défaut)
  --ci              Mode non-interactif (pipeline CI/CD)
  --validate        Valide la config et sort 0/1
  --dump-effective-config  Affiche la config mergée finale

Codes de sortie : voir devmenu.core.constants.EXIT_*
"""

from __future__ import annotations

import argparse
import platform
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

from devmenu.build_info import version_text
from devmenu.core.config import (
    dump_effective_config,
    load_config,
    validate_config_file,
)
from devmenu.core.constants import (
    CONFIG_FILE,
    EXIT_BAD_ARGS,
    EXIT_ERROR,
    EXIT_INTERRUPTED,
    EXIT_OK,
)
from devmenu.core.exceptions import (
    ConfigNotFoundError,
    ConfigParseError,
    ConfigValidationError,
)
from devmenu.theme import ConsoleTheme

# ── Helpers ────────────────────────────────────────────────────────────────


def _is_interactive_tty() -> bool:
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except Exception:
        return False


def _require_curses() -> None:
    """Importe curses avec message clair si indisponible."""
    try:
        import curses  # noqa: F401
    except ImportError as err:
        print("❌ curses indisponible. Sous Windows : pip install windows-curses")
        raise SystemExit(EXIT_ERROR) from err


def _launch_wizard(config_path: Path) -> bool:
    """
    Lance le wizard pour créer la config manquante.
    Retourne True si la config a été créée.
    """
    theme = ConsoleTheme()

    print(theme.info("⚙️  Aucune config trouvée — lancement du wizard…"))

    try:
        result = subprocess.run(
            [sys.executable, "-m", "devmenu.tui.wizard"],
            check=False,
        )
    except Exception as e:
        print(theme.err(f"Impossible de lancer le wizard : {e}"))
        return False

    if result.returncode != 0:
        print(theme.warn(f"⚠️  Wizard terminé avec code {result.returncode}."))

    return config_path.exists()


# ── Parseur CLI ────────────────────────────────────────────────────────────


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="devmenu",
        description="Menu de développement interactif",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemples :
  devmenu                                  # TUI interactif
  devmenu --profile staging                # TUI avec profil pré-sélectionné
  devmenu --validate                       # valide la config, sort 0/1
  devmenu --dump-effective-config          # affiche la config mergée
  devmenu --ci --list                      # liste les commandes
  devmenu --ci --run "Build Debug"         # exécute par label
  devmenu --ci --run-key b                 # exécute par raccourci
  devmenu --ci --profile prod --run "Deploy"
        """,
    )

    parser.add_argument("--version", action="store_true", help="Afficher la version et le build")

    # Config
    parser.add_argument(
        "--config",
        metavar="FILE",
        default=CONFIG_FILE,
        help=f"Fichier de config (défaut : {CONFIG_FILE})",
    )
    parser.add_argument(
        "--local-config",
        metavar="FILE",
        default=None,
        help="Fichier de config locale (défaut : dérivé de --config)",
    )
    parser.add_argument(
        "--profile",
        metavar="NAME",
        help="Forcer un profil d'environnement",
    )

    # Modes
    ci_group = parser.add_argument_group("Mode CI (non-interactif)")
    ci_group.add_argument("--ci", action="store_true", help="Mode non-interactif (sans curses)")
    ci_group.add_argument("--run", metavar="LABEL", help="Exécuter la commande avec ce label")
    ci_group.add_argument("--run-key", metavar="KEY", help="Exécuter la commande avec ce raccourci")
    ci_group.add_argument("--list", action="store_true", help="Lister les commandes disponibles")

    # Outils
    tools = parser.add_argument_group("Outils")
    tools.add_argument(
        "--validate", action="store_true", help="Valide la config et affiche les erreurs (exit 0/1)"
    )
    tools.add_argument(
        "--dump-effective-config",
        action="store_true",
        help="Affiche la config finale après merge base + local",
    )

    return parser


# ── Handlers des modes ─────────────────────────────────────────────────────


def _handle_validate(args: argparse.Namespace, theme: ConsoleTheme) -> int:
    errors = validate_config_file(args.config, args.local_config)
    if not errors:
        print(theme.ok(f"✅ Configuration valide : {args.config}"))
        return EXIT_OK
    print(theme.err(f"❌ {len(errors)} erreur(s) dans {args.config} :"))
    for e in errors:
        print(theme.warn(f"  - {e}"))
    return EXIT_ERROR


def _handle_dump(args: argparse.Namespace, theme: ConsoleTheme) -> int:
    try:
        print(dump_effective_config(args.config, args.local_config))
        return EXIT_OK
    except Exception as e:
        print(theme.err(f"❌ {e}"))
        return EXIT_ERROR


def _handle_ci(args: argparse.Namespace) -> int:
    from devmenu.ci import CIRunner

    try:
        config = load_config(args.config, args.local_config)
    except (ConfigNotFoundError, ConfigParseError, ConfigValidationError) as e:
        ConsoleTheme().err(str(e))
        return EXIT_ERROR

    runner = CIRunner(config, profile_name=args.profile)

    if args.list:
        runner.list_commands()
        return EXIT_OK

    if not args.run and not args.run_key:
        print(ConsoleTheme().err("❌ --run <label> ou --run-key <key> requis en mode --ci."))
        return EXIT_BAD_ARGS

    return runner.run(run=args.run, run_key=args.run_key)


def _handle_tui(args: argparse.Namespace, theme: ConsoleTheme) -> int:
    # Garde TTY Windows
    if platform.system() == "Windows" and not _is_interactive_tty():
        print(
            theme.err(
                "❌ TUI impossible : terminal interactif non détecté.\n"
                "   Lance devmenu dans PowerShell/cmd/Windows Terminal ou utilise --ci."
            )
        )
        return EXIT_ERROR

    _require_curses()
    import curses

    config_path = Path(args.config)

    # Lancement wizard si config absente
    if not config_path.exists():
        created = _launch_wizard(config_path)
        if not created:
            print(theme.warn("Aucune config créée par le wizard. Abandon."))
            return EXIT_OK

    # Forcer profil si demandé (persisté avant entrée dans curses)
    if args.profile:
        try:
            cfg = load_config(args.config, args.local_config)
            from devmenu.profiles import ProfileManager

            pm = ProfileManager(cfg)
            pm.set(args.profile)
        except Exception as e:
            print(theme.err(f"❌ {e}"))
            return EXIT_BAD_ARGS

    def _tui_main(stdscr: curses.window) -> str | None:
        from devmenu.tui.menu import DevMenu

        menu = DevMenu(
            stdscr,
            config_path=args.config,
            local_path=args.local_config,
        )
        return menu.run()

    try:
        exit_message = curses.wrapper(_tui_main)
        if exit_message:
            print(theme.ok(f"\n{exit_message}\n"))
        return EXIT_OK
    except KeyboardInterrupt:
        with suppress(Exception):
            curses.endwin()
        print(theme.warn("\n⚠️  Menu interrompu par Ctrl+C\n"))
        return EXIT_INTERRUPTED


# ── Entrée principale ──────────────────────────────────────────────────────


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    if args.version:
        print(f"DevMenu {version_text()}")
        return 0
    theme = ConsoleTheme()

    try:
        if args.validate:
            rc = _handle_validate(args, theme)
        elif args.dump_effective_config:
            rc = _handle_dump(args, theme)
        elif args.ci or args.run or args.run_key or args.list:
            rc = _handle_ci(args)
        else:
            rc = _handle_tui(args, theme)
    except SystemExit as e:
        return int(e.code or 0)
    except KeyboardInterrupt:
        print(theme.warn("\n⚠️  Interrompu.\n"))
        return EXIT_INTERRUPTED

    return rc


if __name__ == "__main__":
    main()
