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

import csv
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
    full_dump: Optional[dict] = None,
) -> dict:
    """`full_dump`, if given, is the {sector_index: {"blocks": bytes64, "key":
    bytes|None}} shape returned by NfcReader.dump_card_1k() -- stored so the
    whole card (not just block 0) can be restored later with
    restore_card_1k(). Keys are stored as hex since they're needed to re-auth
    sectors that use a non-default key; this is kept local, never exported
    accidentally (export_library includes it too, since it's the only way an
    export can be restored in full -- treat exported files like the original
    card)."""
    entries = load_library(path)
    entry = {
        "name": name,
        "uid": uid_display,
        "block0_hex": block0.hex(),
        "sector0_hex": sector0.hex() if sector0 else None,
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "full_dump": _dump_to_json(full_dump) if full_dump else None,
    }
    entries.append(entry)
    save_library(entries, path)
    return entry


def _dump_to_json(dump: dict) -> dict:
    return {
        str(sector): {
            "blocks": info["blocks"].hex(),
            "key": info["key"].hex() if info.get("key") else None,
        }
        for sector, info in dump.items()
    }


def dump_from_json(raw: dict) -> dict:
    return {
        int(sector): {
            "blocks": bytes.fromhex(info["blocks"]),
            "key": bytes.fromhex(info["key"]) if info.get("key") else None,
        }
        for sector, info in raw.items()
    }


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


def export_csv(dest_path: str, path: str = DEFAULT_PATH) -> int:
    """Writes name/UID/saved-date/has-full-dump columns to a CSV file --
    handy for sharing a batch of card names without the raw key material a
    JSON export carries. Returns the number of rows written."""
    entries = load_library(path)
    with open(dest_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["name", "uid", "saved_at", "has_full_dump"])
        for entry in entries:
            writer.writerow([entry["name"], entry["uid"], entry["saved_at"], bool(entry.get("full_dump"))])
    return len(entries)


def render_labels_html(path: str = DEFAULT_PATH, title: str = "Card Library") -> str:
    """Builds a simple print-friendly HTML page, one label per card, for
    printing or saving as a quick visual reference sheet. Returns the HTML
    as a string (caller decides where to write it)."""
    entries = load_library(path)
    cards_html = []
    for entry in entries:
        cards_html.append(
            "<div class='label'>"
            f"<div class='name'>{_escape(entry['name'])}</div>"
            f"<div class='uid'>UID {_escape(entry['uid'])}</div>"
            f"<div class='date'>saved {_escape(entry['saved_at'])}</div>"
            "</div>"
        )
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{_escape(title)}</title>"
        "<style>"
        "body{font-family:Segoe UI,Arial,sans-serif;margin:24px;}"
        "h1{font-size:16px;}"
        ".sheet{display:flex;flex-wrap:wrap;gap:12px;}"
        ".label{border:1px solid #888;border-radius:8px;padding:10px 14px;width:220px;}"
        ".name{font-weight:bold;font-size:14px;margin-bottom:4px;}"
        ".uid{font-family:Consolas,monospace;font-size:12px;}"
        ".date{font-size:10px;color:#666;margin-top:4px;}"
        "@media print{h1{display:none;} body{margin:0;}}"
        "</style></head><body>"
        f"<h1>{_escape(title)} ({len(entries)} card(s))</h1>"
        f"<div class='sheet'>{''.join(cards_html) or '<p>No cards saved yet.</p>'}</div>"
        "</body></html>"
    )


def _escape(text: str) -> str:
    return (
        str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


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
