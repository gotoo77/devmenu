"""The installed package metadata is the version source of truth."""

import importlib.metadata
import runpy
from pathlib import Path

import devmenu


def test_version_matches_installed_metadata():
    assert devmenu.__version__ == importlib.metadata.version("devmenu")


def test_uninstalled_source_does_not_invent_version(monkeypatch):
    def missing(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", missing)
    namespace = runpy.run_path(str(Path(devmenu.__file__)))
    assert namespace["__version__"] == "unknown"
