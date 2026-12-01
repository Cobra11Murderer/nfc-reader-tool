"""Optional override for the reader's USB VID/PID.

Most people never need this -- it exists so a differently-badged reader from
the same vendor family (a different PID) can be pointed at without editing
source. Lives next to the other small JSON settings files.
"""
from __future__ import annotations

import json
import os
import sys

_FILENAME = "device_config.json"


def _config_path() -> str:
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, _FILENAME)


def load_vid_pid(default_vid: int, default_pid: int) -> tuple[int, int]:
    path = _config_path()
    if not os.path.exists(path):
        return default_vid, default_pid
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        vid = int(data.get("vendor_id", default_vid), 0) if isinstance(data.get("vendor_id"), str) else int(data.get("vendor_id", default_vid))
        pid = int(data.get("product_id", default_pid), 0) if isinstance(data.get("product_id"), str) else int(data.get("product_id", default_pid))
        return vid, pid
    except Exception:
        return default_vid, default_pid


def save_vid_pid(vid: int, pid: int) -> None:
    path = _config_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"vendor_id": f"0x{vid:04X}", "product_id": f"0x{pid:04X}"}, f, indent=2)


def get_current() -> tuple[int, int]:
    return load_vid_pid(0x0483, 0x4343)
