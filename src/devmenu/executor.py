"""
devmenu.executor
----------------
Moteur d'exécution des commandes — partagé par CIRunner et DevMenu.

Priorité de résolution pour un MenuItem :
  1. argv     → subprocess.run(argv, shell=False)           — le plus sûr
  2. commands → séquence de subprocess.run(), stop on error — sûr, multi-étapes
  3. command  → subprocess.run(shlex.split(cmd), shell=False) sur POSIX
              → subprocess.run(cmd, shell=True)             sur Windows
              (fallback rétrocompat)

Le cwd effectif, les variables d'env et le timeout sont gérés ici.
confirm et platforms sont résolus en amont (models + config).
"""

from __future__ import annotations

import platform
import re
import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from devmenu.core.constants import EXIT_INTERRUPTED, EXIT_OK, EXIT_TIMEOUT, SUBPROCESS_TIMEOUT
from devmenu.core.models import MenuItem

# ── Résultat d'exécution ─────────────────────────────────────────────────


@dataclass
class ExecResult:
    returncode: int
    duration: float
    label: str
    command_str: str  # représentation lisible de ce qui a été lancé
    interrupted: bool = False
    timed_out: bool = False
    steps_run: int = 1  # nb d'étapes pour commands séquentielles
    steps_total: int = 1


# ── Résolution de la commande ─────────────────────────────────────────────


def resolve_command(item: MenuItem) -> tuple[str, list[list[str]], bool]:
    """
    Retourne (command_str, steps, use_shell) selon la priorité argv > commands > command.

    command_str  : chaîne lisible pour l'affichage
    steps        : liste de listes d'arguments — chaque sous-liste = un subprocess.run()
    use_shell    : True uniquement pour command string sur Windows
    """
    system = platform.system()

    if item.argv:
        return (
            " ".join(item.argv),
            [list(item.argv)],
            False,
        )

    if item.commands:
        display = " && ".join(" ".join(c) for c in item.commands)
        return (
            display,
            [list(c) for c in item.commands],
            False,
        )

    if item.command:
        cmd = item.command

        # Adaptation PowerShell RUSTFLAGS (Windows)
        if "RUSTFLAGS=" in cmd and system == "Windows":
            m = re.search(r"RUSTFLAGS=(?:['\"]([^'\"]+)['\"]|(\S+))\s*(.*)", cmd)
            if m:
                flags = m.group(1) or m.group(2)
                rest = m.group(3)
                cmd = f"$env:RUSTFLAGS='{flags}'; {rest}"
                return cmd, [["powershell", "-Command", cmd]], False

        # Adaptation rm → PowerShell (Windows)
        if system == "Windows" and cmd.strip().startswith("rm"):
            log_path = (
                r"$env:TEMP\gwl_*.log" if not Path(r"C:\Temp").exists() else r"C:\Temp\gwl_*.log"
            )
            ps_cmd = (
                f"if (Test-Path '{log_path}') "
                f"{{ Remove-Item -Path '{log_path}' -Force -ErrorAction SilentlyContinue }} "
                f"else {{ Write-Host 'Rien a supprimer' }}"
            )
            cmd = f'powershell -NoProfile -Command "{ps_cmd}"'
            return cmd, [[cmd]], True

        if system == "Windows":
            return cmd, [[cmd]], True  # shell=True sur Windows pour && etc.
        return cmd, [shlex.split(cmd)], False  # shell=False sur POSIX

    raise ValueError(f"Item '{item.label}' : aucune commande à exécuter.")


# ── Exécution ─────────────────────────────────────────────────────────────


def run_item(
    item: MenuItem,
    run_env: dict[str, str],
    timeout: int = SUBPROCESS_TIMEOUT,
    base_cwd: Path | None = None,
) -> ExecResult:
    """
    Exécute un MenuItem et retourne un ExecResult.
    Ne lève pas d'exception — tout est capturé dans ExecResult.

    run_env  : environnement complet (os.environ + profil + item.env)
    base_cwd : répertoire de base pour résoudre item.cwd relatif
    """
    base = base_cwd or Path.cwd()
    cwd = str(item.effective_cwd(base))
    cmd_str, steps, use_shell = resolve_command(item)
    total = len(steps)

    t0 = time.monotonic()
    interrupted = False
    timed_out = False
    returncode = EXIT_OK
    steps_run = 0

    for step_args in steps:
        try:
            if use_shell:
                result = subprocess.run(
                    step_args[0] if len(step_args) == 1 else step_args,
                    shell=True,
                    env=run_env,
                    cwd=cwd,
                    timeout=timeout,
                )
            else:
                result = subprocess.run(
                    step_args,
                    shell=False,
                    env=run_env,
                    cwd=cwd,
                    timeout=timeout,
                )
            steps_run += 1
            returncode = result.returncode
            if returncode != EXIT_OK:
                break  # stop on error

        except FileNotFoundError:
            returncode = 127
            steps_run += 1
            break
        except subprocess.TimeoutExpired:
            returncode = EXIT_TIMEOUT
            timed_out = True
            steps_run += 1
            break
        except KeyboardInterrupt:
            returncode = EXIT_INTERRUPTED
            interrupted = True
            break

    duration = time.monotonic() - t0

    return ExecResult(
        returncode=returncode,
        duration=round(duration, 2),
        label=item.label,
        command_str=cmd_str,
        interrupted=interrupted,
        timed_out=timed_out,
        steps_run=steps_run,
        steps_total=total,
    )
