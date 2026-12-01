"""
A small local "card library": named snapshots of a card's identity (block 0),
so you can save your own cards/fobs and clone them back onto a blank card
later without needing the original physically present.

Stored as plain JSON next to this program. Each entry holds:
  - name           : whatever you called it
  - uid            : display UID (hex, as shown in the UI)
  - block0_hex     : the exact 16 bytes needed to restore it (via write_block0)
  - sector0_hex    : optional read-only reference dump of sector 0 (4 blocks,
                      64 bytes) taken with the default key, if it was
                      readable at save time. This is NOT currently
                      restorable -- see the tool's notes on why only block 0
                      read/write has been verified safe.
  - saved_at       : ISO timestamp
"""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Optional


def _default_library_path() -> str:
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "card_library.json")


DEFAULT_PATH = _default_library_path()


def load_library(path: str = DEFAULT_PATH) -> list[dict]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
    except (json.JSONDecodeError, OSError):
        pass
    return []


def save_library(entries: list[dict], path: str = DEFAULT_PATH) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2)
    os.replace(tmp, path)


def add_entry(
    name: str,
    uid_display: str,
    block0: bytes,
    sector0: Optional[bytes] = None,
    path: str = DEFAULT_PATH,
) -> dict:
    entries = load_library(path)
    entry = {
        "name": name,
        "uid": uid_display,
        "block0_hex": block0.hex(),
        "sector0_hex": sector0.hex() if sector0 else None,
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    entries.append(entry)
    save_library(entries, path)
    return entry


def delete_entry(index: int, path: str = DEFAULT_PATH) -> None:
    entries = load_library(path)
    if 0 <= index < len(entries):
        entries.pop(index)
        save_library(entries, path)


def get_block0(entry: dict) -> bytes:
    return bytes.fromhex(entry["block0_hex"])


def rename_entry(index: int, new_name: str, path: str = DEFAULT_PATH) -> None:
    entries = load_library(path)
    if 0 <= index < len(entries):
        entries[index]["name"] = new_name
        save_library(entries, path)


def export_library(dest_path: str, path: str = DEFAULT_PATH) -> int:
    """Writes the current library out to dest_path (a separate file).
    Returns the number of entries written."""
    entries = load_library(path)
    with open(dest_path, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2)
    return len(entries)


def import_library(src_path: str, path: str = DEFAULT_PATH) -> int:
    """Appends every entry found in src_path's JSON file onto the current
    library. Returns the number of entries imported (0 if the file was
    invalid or empty)."""
    try:
        with open(src_path, "r", encoding="utf-8") as f:
            incoming = json.load(f)
    except (json.JSONDecodeError, OSError):
        return 0
    if not isinstance(incoming, list):
        return 0
    entries = load_library(path)
    count = 0
    for item in incoming:
        if isinstance(item, dict) and "block0_hex" in item and "name" in item:
            entries.append(item)
            count += 1
    if count:
        save_library(entries, path)
    return count
