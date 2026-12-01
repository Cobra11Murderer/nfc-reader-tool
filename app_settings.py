"""Tiny persisted-settings store for the GUI (dark mode, window geometry),
saved as plain JSON next to the program -- same pattern as card_library.py."""
from __future__ import annotations

import json
import os
import sys


def _default_path() -> str:
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "app_settings.json")


DEFAULT_PATH = _default_path()

DEFAULTS = {
    "dark_mode": False,
    "geometry": "820x960",
    "language": "en",
    "minimize_to_tray": False,
}


def load_settings(path: str = DEFAULT_PATH) -> dict:
    data = dict(DEFAULTS)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                data.update(saved)
        except (json.JSONDecodeError, OSError):
            pass
    return data


def save_settings(settings: dict, path: str = DEFAULT_PATH) -> None:
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
        os.replace(tmp, path)
    except OSError:
        pass  # settings are a convenience, never worth crashing over
