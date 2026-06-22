"""Paths that work in dev and in a PyInstaller .exe."""

from __future__ import annotations

import sys
from pathlib import Path


def get_app_dir() -> Path:
    """Folder containing the app (project root in dev, exe folder when frozen)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def env_file() -> Path:
    return get_app_dir() / ".env"


def monitor_state_file() -> Path:
    return get_app_dir() / ".incentive_monitor_state.json"
