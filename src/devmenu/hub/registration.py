"""Explicit portable systemd registration; no service or unit side effects."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any

from devmenu.core.config import atomic_write
from devmenu.hub.config import MAX_CONFIG, ConfigError, Service, Store, parse_registry, read_json


def parse_manifest(data: Any) -> Service:
    if not isinstance(data, dict) or set(data) != {"schema_version", "service"}:
        raise ConfigError("Manifeste attendu : schema_version et service uniquement.")
    # The envelope has its own version; reuse the trusted service validator.
    services = parse_registry(
        {"schema_version": data["schema_version"], "services": [data["service"]]}
    )
    service = next(iter(services.values()))
    if service.backend not in ("systemd", "native-windows", "process"):
        raise ConfigError("Le manifeste supporte systemd utilisateur, native-windows et process.")
    return service


def check_collisions(services: dict[str, Service]) -> None:
    # P0.1 loading stays compatible. Registration requires an unambiguous
    # current and resulting registry, across both supported backends.
    endpoints: set[str] = set()
    units: set[str] = set()
    for service in services.values():
        if service.backend == "native-windows":
            continue
        if not service.url:
            if service.unit in units:
                raise ConfigError("Unité systemd déjà enregistrée.")
            units.add(service.unit)
            continue
        if service.url in endpoints:
            raise ConfigError("Endpoint déjà enregistré.")
        endpoints.add(service.url)
        if service.backend in ("systemd", "process"):
            if service.unit in units:
                raise ConfigError("Unité systemd déjà enregistrée.")
            units.add(service.unit)


@contextmanager
def _registration_lock(directory: Path) -> Iterator[None]:
    # mkdir is exclusive across processes on supported local filesystems. Never
    # unlink someone else's lock, including after a crash (manual recovery).
    lock = directory / ".register.lock"
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError:
        raise ConfigError(
            "Enregistrement concurrent ou verrou .register.lock restant ; "
            "réessayer, ou vérifier les processus avant suppression manuelle du verrou."
        ) from None
    try:
        yield
    finally:
        lock.rmdir()


def register_manifest(directory: Path, manifest_path: Path, *, apply: bool) -> str:
    """Validate the current files and proposed registry, optionally atomically add.

    dry-run creates nothing, including no lock. apply serializes the whole
    registry read/validate/write transaction against all other registrations.
    cards.json is read for validity and is never written here.
    """
    candidate = parse_manifest(read_json(manifest_path))
    return _register(directory, candidate, apply=apply)


def confirm_add(directory: Path, candidate: Service) -> str:
    """Preview and revalidate the same definition under the registration lock."""
    return _register(directory, candidate, apply=False, confirm=True)


def _register(directory: Path, candidate: Service, *, apply: bool, confirm: bool = False) -> str:
    definition = {
        "id": candidate.id,
        "backend": candidate.backend,
        **(
            {
                "executable": candidate.executable,
                "working_directory": candidate.working_directory,
            }
            if candidate.backend == "native-windows"
            else {
                "argv": list(candidate.argv),
                "cwd": str(candidate.cwd),
                **({"env": dict(candidate.env)} if candidate.env else {}),
                **({"restart": candidate.restart} if candidate.restart != "no" else {}),
                **({"url": candidate.url} if candidate.url else {}),
            }
            if candidate.backend == "process"
            else {"unit": candidate.unit, "url": candidate.url}
        ),
        **candidate.presentation,
        "tags": list(candidate.tags),
    }
    if not (apply and confirm):
        print("Définition proposée :")
        print(json.dumps(definition, ensure_ascii=True, indent=2))
        if candidate.backend == "native-windows":
            print("Executable non verifie ; aucun lancement effectue.")
        elif candidate.backend == "process":
            print("Programme non vérifié ; aucun lancement effectué par l'enregistrement.")
        else:
            print("Unité non vérifiée ; l'enregistrement ne prouve pas sa disponibilité.")
    path = directory / "services.json"
    if not directory.is_dir():
        raise ConfigError(
            "Registre requis : utiliser init ou restaurer services.json et cards.json."
        )
    with _registration_lock(directory) if apply else nullcontext():
        if not path.is_file():
            raise ConfigError("Registre requis : utiliser init ou restaurer services.json.")
        # Validate cards against the same registry snapshot that will be updated.
        try:
            store = Store(directory)
            current = read_json(path)
            services = parse_registry(current)
        except ConfigError as error:
            raise ConfigError(
                f"Configuration invalide : {error} "
                "Corriger ou restaurer services.json et cards.json avant register."
            ) from error
        # Store also checks presentation corruption. No other register can have
        # changed this snapshot while apply owns the lock; manual edits must wait.
        if services != store.services:
            raise ConfigError(
                "Registre modifié pendant la lecture ; réessayer sans édition concurrente."
            )
        check_collisions(services)
        existing = services.get(candidate.id)
        if existing is not None and existing != candidate:
            raise ConfigError("Identifiant déjà enregistré avec une définition différente.")
        if existing is not None:
            return "NO-OP : définition identique, registre conservé."
        current["services"].append(definition)
        check_collisions(parse_registry(current))  # Whole-registry validation and count limit.
        serialized = json.dumps(current, ensure_ascii=False, indent=2) + "\n"
        if len(serialized.encode("utf-8")) > MAX_CONFIG:
            raise ConfigError("Registre résultant trop volumineux (64 Kio UTF-8 maximum).")
        if apply:
            atomic_write(path, serialized, newline="\n")
            return "AJOUT effectué. Dans le Hub, ouvrir « Ajouter une application » puis « Recharger le catalogue »."
    verdict = "AJOUT proposé (dry-run), aucun fichier modifié."
    if not confirm:
        return verdict
    print(verdict)
    print(f"Registre cible : {directory / 'services.json'}")
    try:
        answer = input("Ajouter cette application ? Tapez oui pour confirmer : ")
    except EOFError:
        answer = ""
    if answer.strip().lower() != "oui":
        return "Ajout annulé. Aucun fichier modifié."
    return _register(directory, candidate, apply=True, confirm=True)
