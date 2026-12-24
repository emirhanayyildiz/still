"""Paths and YAML config loading.

User files in ~/.config/timetrack override the packaged defaults key by key
(top-level), so a user config only needs the sections it changes.
"""

from __future__ import annotations

import os
import shutil
from functools import cache
from pathlib import Path
from typing import Any

import yaml

DEFAULTS_DIR = Path(__file__).parent / "defaults"


def _xdg(var: str, fallback: str) -> Path:
    return Path(os.environ.get(var) or Path.home() / fallback)


CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config") / "timetrack"
DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share") / "timetrack"
DB_PATH = DATA_DIR / "timetrack.db"
DEMO_DB_PATH = DATA_DIR / "demo.db"
REPORTS_DIR = DATA_DIR / "reports"


def db_path(demo: bool = False) -> Path:
    env = os.environ.get("TIMETRACK_DB")
    if env:
        return Path(env)
    return DEMO_DB_PATH if demo else DB_PATH


def _load(name: str) -> dict[str, Any]:
    with open(DEFAULTS_DIR / name) as f:
        data = yaml.safe_load(f) or {}
    user = CONFIG_DIR / name
    if user.exists():
        with open(user) as f:
            data.update(yaml.safe_load(f) or {})
    return data


@cache
def config() -> dict[str, Any]:
    return _load("config.yaml")


@cache
def categories_config() -> dict[str, Any]:
    return _load("categories.yaml")


def reload() -> None:
    config.cache_clear()
    categories_config.cache_clear()


def init_user_config(force: bool = False) -> list[Path]:
    """Copy the default YAML files into ~/.config/timetrack. Returns written paths."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    written = []
    for name in ("config.yaml", "categories.yaml"):
        dest = CONFIG_DIR / name
        if force or not dest.exists():
            shutil.copy(DEFAULTS_DIR / name, dest)
            written.append(dest)
    return written
