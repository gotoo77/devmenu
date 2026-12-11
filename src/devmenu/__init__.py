"""
devmenu — Menu de développement interactif configurable en JSON.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("devmenu")
except PackageNotFoundError:
    __version__ = "unknown"

__author__ = "gduval (et Claude :) )"
__license__ = "MIT"
