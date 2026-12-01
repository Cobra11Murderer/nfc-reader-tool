"""
GUI for the CYBDZKJ-BSJ / TCC-TSY-TBY USB NFC reader
(sold under names like "nfctools", "NFC-X", "NFC ultra").

Reads card UID / type / (when possible) sector-0 data; can clone a card's
UID onto a blank/magic card, reset a card to a fresh blank UID, write a
chosen UID, live-watch for cards, and save/restore/export named card
identities to a local library file.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
import webbrowser
from tkinter import ttk, scrolledtext, simpledialog, messagebox, filedialog

import app_settings
import app_tray
import card_library
import device_config
import i18n
from nfc_protocol import NfcReader, NfcDeviceError, parse_card_info
from version import __version__ as APP_VERSION

DONATE_URL = (
    "https://www.paypal.com/donate/?business=XVM2FPJGKNFW6&no_recurring=0"
    "&item_name=Thank+you+for+your+support.+This+will+inspire+me+to+continue"
    "+working+to+add+more+programs+and+features&currency_code=USD"
)

GITHUB_REPO = "Cobra11Murderer/nfc-reader-tool"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"


def _parse_version(text: str) -> tuple[int, ...]:
    """'v1.2.0' / '1.2.0' -> (1, 2, 0); non-numeric parts are dropped."""
    text = text.strip().lstrip("vV")
    parts = []
    for p in text.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def check_for_update(timeout: float = 5.0) -> dict | None:
    """Hits the GitHub Releases API once. Returns a dict with 'tag', 'url',
    'is_newer', and (when found) 'installer_url' pointing at the release's
    installer .exe asset, so the caller can offer a one-click download +
    install instead of just opening the releases page. Returns None if the
    check itself failed (no internet, rate-limited, etc -- never raises)."""
    try:
        req = urllib.request.Request(
            RELEASES_API_URL,
            headers={"User-Agent": "nfc-reader-tool-update-check", "Accept": "application/vnd.github+json"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
        tag = data.get("tag_name", "")
        url = data.get("html_url") or RELEASES_PAGE_URL
        if not tag:
            return None
        is_newer = _parse_version(tag) > _parse_version(APP_VERSION)
        installer_url = None
        for asset in data.get("assets", []):
            name = asset.get("name", "")
            if "setup" in name.lower() and name.lower().endswith(".exe"):
                installer_url = asset.get("browser_download_url")
                break
        return {"tag": tag, "url": url, "is_newer": is_newer, "installer_url": installer_url}
    except Exception:
        return None


def download_file(url: str, dest_path: str, on_progress=None, timeout: float = 30.0) -> None:
    """Streams url to dest_path. `on_progress`, if given, is called as
    on_progress(downloaded_bytes, total_bytes_or_None) periodically."""
    req = urllib.request.Request(url, headers={"User-Agent": "nfc-reader-tool-update-check"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        total = resp.length
        downloaded = 0
        with open(dest_path, "wb") as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                downloaded += len(chunk)
                if on_progress is not None:
                    on_progress(downloaded, total)


def _app_dir() -> str:
    """The folder the exe/script lives in -- same place app_settings.json
    and card_library.json are written, so the log sits alongside them."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _setup_file_logging() -> logging.Logger:
    """A small rotating log file (1 MB x 3 backups) capturing everything
    that goes through the on-screen Log tab, so a session's history survives
    after the window is closed -- handy for after-the-fact troubleshooting.
    Never raises; if the log file can't be created (e.g. read-only folder),
    logging is just silently disabled."""
    logger = logging.getLogger("nfc_reader_tool")
    logger.setLevel(logging.INFO)
    try:
        path = os.path.join(_app_dir(), "nfc_reader_tool.log")
        handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%Y-%m-%d %H:%M:%S"))
        logger.addHandler(handler)
    except OSError:
        pass
    return logger


FILE_LOGGER = _setup_file_logging()


def _resource_path(name: str) -> str:
    """Resolves a bundled resource (e.g. the .ico) whether running as a
    plain script or as a PyInstaller-frozen .exe."""
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, name)


class App(tk.Tk):
    _light_palette = {
        "bg": "#f3f4f6", "fg": "#111827", "entry_bg": "#ffffff", "hint_fg": "#6b7280",
        "widget_bg": "#ffffff", "widget_fg": "#111827", "select_bg": "#2563eb",
        "select_fg": "#ffffff", "btn_bg": "#e5e7eb", "status_ok": "#15803d",
        "status_bad": "#b91c1c", "details_bg": "#f9fafb", "accent": "#2563eb",
        "accent_fg": "#ffffff", "danger": "#dc2626", "danger_fg": "#ffffff",
        "card_bg": "#ffffff", "header_bg": "#111827", "header_fg": "#ffffff",
        "pill_ok_bg": "#dcfce7", "pill_bad_bg": "#fee2e2", "pill_neutral_bg": "#e5e7eb",
        "border": "#d1d5db",
    }
    _dark_palette = {
        "bg": "#1f2328", "fg": "#e5e7eb", "entry_bg": "#2d333b", "hint_fg": "#9ca3af",
        "widget_bg": "#17191c", "widget_fg": "#e5e7eb", "select_bg": "#3b82f6",
        "select_fg": "#ffffff", "btn_bg": "#2d333b", "status_ok": "#4ade80",
        "status_bad": "#f87171", "details_bg": "#15181c", "accent": "#3b82f6",
        "accent_fg": "#ffffff", "danger": "#ef4444", "danger_fg": "#ffffff",
        "card_bg": "#262b32", "header_bg": "#111417", "header_fg": "#f3f4f6",
        "pill_ok_bg": "#14331f", "pill_bad_bg": "#3a1414", "pill_neutral_bg": "#2d333b",
        "border": "#3a3f46",
    }

    def __init__(self) -> None:
        super().__init__()
        self.title("NFC Reader Tool")

        self._settings = app_settings.load_settings()
        i18n.set_language(self._settings.get("language", "en"))
        self.geometry(self._settings.get("geometry", "820x960"))
        self.minsize(680, 720)

        try:
            self.iconbitmap(default=_resource_path("app_icon.ico"))
        except tk.TclError:
            pass  # icon is cosmetic only -- never let a missing/bad file stop the app

        self._reader: NfcReader | None = None
        self._busy = False
        self._cloned_block0: bytes | None = None
        self._library: list[dict] = []
        self._status_ok: bool | None = None
        self._result_ok: bool | None = None
        self._last_uid: str | None = None
        self._watch_stop = threading.Event()
        self._watch_thread: threading.Thread | None = None
        self._update_info: dict | None = None
        self._full_dump: dict | None = None
        self._batch_stop = threading.Event()
        self._batch_thread: threading.Thread | None = None
        self._last_card_type: str | None = None
        self._tray = app_tray.AppTray(_resource_path("app_icon.ico"), self._tray_show, self._tray_quit)

        self._build_ui()
        self._set_status(i18n.tr("not_connected"), ok=None)
        self._refresh_library_list()
        self.dark_mode_var.set(bool(self._settings.get("dark_mode", False)))
        self._apply_theme(self.dark_mode_var.get())
        self.protocol("WM_DELETE_WINDOW", self._on_window_close)
        self.bind("<Unmap>", self._on_unmap)
        self._check_updates_on_startup()
        if self._settings.get("minimize_to_tray") and app_tray.TRAY_AVAILABLE:
            self._tray.start()

    # ---- UI ---------------------------------------------------------------

    def _build_ui(self) -> None:
        header = tk.Frame(self, padx=16, pady=14)
        header.pack(fill="x")
        self._header_frame = header

        title_box = tk.Frame(header)
        title_box.pack(side="left")
        self._title_label = tk.Label(
            title_box, text=f"\U0001F4E1  {i18n.tr('app_title')}", font=("Segoe UI", 16, "bold")
        )
        self._title_label.pack(anchor="w")
        self._subtitle_label = tk.Label(
            title_box, text=f"CYBDZKJ-BSJ / TCC-TSY-TBY reader  --  v{APP_VERSION}", font=("Segoe UI", 9)
        )
        self._subtitle_label.pack(anchor="w")

        right_box = tk.Frame(header)
        right_box.pack(side="right")

        self.status_pill = tk.Label(
            right_box, text="● Not connected", font=("Segoe UI", 10, "bold"),
            padx=10, pady=4,
        )
        self.status_pill.pack(side="top", anchor="e")

        self.type_badge_var = tk.StringVar(value="")
        self.type_badge = tk.Label(
            right_box, textvariable=self.type_badge_var, font=("Segoe UI", 9, "bold"),
            padx=8, pady=2,
        )
        # packed only once a card type is known -- see _set_type_badge()

        toggles = ttk.Frame(right_box)
        toggles.pack(side="top", anchor="e", pady=(8, 0))
        self.dark_mode_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            toggles, text=i18n.tr("dark_mode"), variable=self.dark_mode_var, command=self.on_toggle_dark_mode
        ).pack(side="left", padx=(0, 10))
        self.watch_var = tk.BooleanVar(value=False)
        self.watch_check = ttk.Checkbutton(
            toggles, text=i18n.tr("live_watch"), variable=self.watch_var, command=self.on_toggle_watch,
            state="disabled",
        )
        self.watch_check.pack(side="left", padx=(10, 0))

        ttk.Button(
            toggles, text=f"\U0001F504 {i18n.tr('check_updates')}", command=self.on_check_updates,
        ).pack(side="left", padx=(10, 0))

        ttk.Button(
            toggles, text=f"\U0001F49B {i18n.tr('donate')}", command=self.on_donate,
        ).pack(side="left", padx=(10, 0))

        self._lang_codes = list(i18n.LANGUAGES.keys())
        self.lang_display_var = tk.StringVar(value=i18n.LANGUAGES[i18n.get_language()])
        self.lang_box = ttk.Combobox(
            toggles, textvariable=self.lang_display_var, state="readonly", width=10,
            values=[i18n.LANGUAGES[code] for code in self._lang_codes],
        )
        self.lang_box.pack(side="left", padx=(10, 0))
        self.lang_box.bind("<<ComboboxSelected>>", self.on_change_language)

        ttk.Button(
            toggles, text=f"⚙ {i18n.tr('settings')}", command=self.on_open_settings,
        ).pack(side="left", padx=(10, 0))

        self.update_btn = ttk.Button(
            right_box, text="⬆ Update Available", style="Accent.TButton", command=self.on_open_update,
        )
        # hidden until a newer release is actually found

        self.progress = ttk.Progressbar(self, mode="indeterminate")

        btns = ttk.Frame(self, padding=(16, 8, 16, 8))
        btns.pack(fill="x")

        self.connect_btn = ttk.Button(btns, text=f"\U0001F50C {i18n.tr('connect')}", style="Accent.TButton", command=self.on_connect)
        self.connect_btn.pack(side="left", padx=(0, 6))

        self.disconnect_btn = ttk.Button(btns, text=f"⏏ {i18n.tr('disconnect')}", command=self.on_disconnect, state="disabled")
        self.disconnect_btn.pack(side="left", padx=6)

        self.read_btn = ttk.Button(btns, text=f"\U0001F50D {i18n.tr('read_card')}", command=self.on_read, state="disabled")
        self.read_btn.pack(side="left", padx=6)

        self.copy_uid_btn = ttk.Button(btns, text=f"\U0001F4CB {i18n.tr('copy_last_uid')}", command=self.on_copy_last_uid, state="disabled")
        self.copy_uid_btn.pack(side="left", padx=6)

        self.clear_btn = ttk.Button(btns, text=f"\U0001F9F9 {i18n.tr('clear_log')}", command=self.on_clear)
        self.clear_btn.pack(side="left", padx=6)

        self.watch_status_var = tk.StringVar(value="")
        self.watch_status_label = ttk.Label(self, textvariable=self.watch_status_var, style="Hint.TLabel", padding=(16, 0))
        self.watch_status_label.pack(fill="x")

        self.result_var = tk.StringVar(value="")
        self.result_label = tk.Label(
            self, textvariable=self.result_var, font=("Segoe UI", 11, "bold"),
            anchor="w", padx=16, pady=8,
        )
        self.result_label.pack(fill="x")

        tab_bar = ttk.Frame(self)
        tab_bar.pack(fill="x", padx=16, pady=(8, 0))

        tab_body = ttk.Frame(self)
        tab_body.pack(fill="both", expand=True, padx=16, pady=(0, 16))

        read_tab = ttk.Frame(tab_body)
        library_tab = ttk.Frame(tab_body)
        dump_tab = ttk.Frame(tab_body)
        editor_tab = ttk.Frame(tab_body)
        log_tab = ttk.Frame(tab_body)
        self._tab_frames = {
            "read": read_tab, "library": library_tab, "dump": dump_tab,
            "editor": editor_tab, "log": log_tab,
        }
        self._tab_buttons: dict[str, ttk.Button] = {}
        for key, i18n_key in [
            ("read", "tab_read"), ("library", "tab_library"),
            ("dump", "tab_dump"), ("editor", "tab_editor"), ("log", "tab_log"),
        ]:
            btn = ttk.Button(tab_bar, text=i18n.tr(i18n_key), command=lambda k=key: self._show_tab(k))
            btn.pack(side="left", padx=(0 if key == "read" else 6, 0))
            self._tab_buttons[key] = btn
        self._active_tab = "read"

        hint = ttk.Label(
            read_tab,
            padding=(0, 0, 0, 8),
            style="HintRoot.TLabel",
            text=i18n.tr("hint_read"),
            wraplength=640,
            justify="left",
        )
        hint.pack(fill="x")

        clone = ttk.LabelFrame(read_tab, text=i18n.tr("clone_frame_title"), padding=12)
        clone.pack(fill="x")

        self.clone_read_btn = ttk.Button(
            clone, text=i18n.tr("clone_step1"), command=self.on_clone_read, state="disabled"
        )
        self.clone_read_btn.grid(row=0, column=0, padx=(0, 6), pady=(0, 4), sticky="w")

        self.clone_write_btn = ttk.Button(
            clone, text=i18n.tr("clone_step2"), style="Accent.TButton", command=self.on_clone_write, state="disabled"
        )
        self.clone_write_btn.grid(row=0, column=1, padx=6, pady=(0, 4), sticky="w")

        self.reset_uid_btn = ttk.Button(
            clone, text=i18n.tr("reset_uid_btn"), command=self.on_reset_uid, state="disabled"
        )
        self.reset_uid_btn.grid(row=0, column=2, padx=6, pady=(0, 4), sticky="w")

        custom_row = ttk.Frame(clone)
        custom_row.grid(row=3, column=0, columnspan=3, sticky="w", pady=(10, 0))
        ttk.Label(custom_row, text=i18n.tr("write_uid_label")).pack(side="left")
        self.custom_uid_var = tk.StringVar()
        ttk.Entry(custom_row, textvariable=self.custom_uid_var, width=14).pack(side="left", padx=6)
        self.write_custom_uid_btn = ttk.Button(
            custom_row, text=i18n.tr("write_uid_btn"), command=self.on_write_custom_uid, state="disabled"
        )
        self.write_custom_uid_btn.pack(side="left")

        self.clone_status_var = tk.StringVar(value="No source card read yet.")
        ttk.Label(clone, textvariable=self.clone_status_var, style="Hint.TLabel").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(6, 0)
        )

        clone_hint = ttk.Label(
            clone,
            style="Hint.TLabel",
            wraplength=600,
            justify="left",
            text=(
                "Place the ORIGINAL card and click step 1, then swap in a blank "
                "rewritable \"magic\" card (UID/CUID/FUID/UFUID) and click step 2. "
                "This only works on such blank cards -- normal cards reject the "
                "write. Only clone cards you own or are authorized to copy.\n\n"
                "\"Reset This Card\" gives whatever card is on the reader right now "
                "a fresh random UID, undoing a previous clone. It only resets the "
                "UID block -- it does not erase sector keys or stored data (that "
                "needs a different command this tool does not yet support)."
            ),
        )
        clone_hint.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))

        batch_row = ttk.Frame(clone)
        batch_row.grid(row=4, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.batch_var = tk.BooleanVar(value=False)
        self.batch_check = ttk.Checkbutton(
            batch_row, text=i18n.tr("batch_clone") + " (stamp the stored UID onto card after card)",
            variable=self.batch_var, command=self.on_toggle_batch, state="disabled",
        )
        self.batch_check.pack(side="left")
        self.batch_status_var = tk.StringVar(value="")
        ttk.Label(clone, textvariable=self.batch_status_var, style="Hint.TLabel").grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(2, 0)
        )

        erase = ttk.LabelFrame(read_tab, text=i18n.tr("erase_frame_title"), padding=12)
        erase.pack(fill="x", pady=(10, 0))

        self.erase_btn = ttk.Button(
            erase, text=i18n.tr("erase_btn"),
            style="Danger.TButton", command=self.on_erase_card, state="disabled",
        )
        self.erase_btn.pack(anchor="w")

        self.erase_status_var = tk.StringVar(value="")
        ttk.Label(erase, textvariable=self.erase_status_var, style="Hint.TLabel").pack(
            anchor="w", pady=(6, 0)
        )

        ttk.Label(
            erase,
            style="Hint.TLabel",
            wraplength=600,
            justify="left",
            text=(
                "Zeroes every data block and resets every sector's key back to the "
                "standard default (FF FF FF FF FF FF), using backdoor access so it "
                "works regardless of the card's current keys. The UID (block 0) is "
                "left untouched -- use Reset above if you also want a new UID. "
                "This CANNOT be undone unless you saved the card to the library first. "
                "Only tested on MIFARE Classic 1K magic cards."
            ),
        ).pack(fill="x", pady=(2, 0))

        library = ttk.LabelFrame(library_tab, text=i18n.tr("library_frame_title"), padding=12)
        library.pack(fill="x")

        lib_list_frame = ttk.Frame(library)
        lib_list_frame.pack(fill="x")
        self.library_listbox = tk.Listbox(lib_list_frame, height=5, font=("Consolas", 9), borderwidth=0, highlightthickness=1)
        self.library_listbox.pack(side="left", fill="x", expand=True)
        lib_scroll = ttk.Scrollbar(lib_list_frame, orient="vertical", command=self.library_listbox.yview)
        lib_scroll.pack(side="left", fill="y")
        self.library_listbox.configure(yscrollcommand=lib_scroll.set)
        self.library_listbox.bind("<<ListboxSelect>>", self.on_library_select)

        lib_btns = ttk.Frame(library)
        lib_btns.pack(fill="x", pady=(8, 0))

        self.lib_save_btn = ttk.Button(
            lib_btns, text=i18n.tr("lib_save_btn"), style="Accent.TButton", command=self.on_library_save, state="disabled"
        )
        self.lib_save_btn.pack(side="left", padx=(0, 6))

        self.lib_restore_btn = ttk.Button(
            lib_btns, text=i18n.tr("lib_restore_btn"), command=self.on_library_restore, state="disabled"
        )
        self.lib_restore_btn.pack(side="left", padx=6)

        self.lib_rename_btn = ttk.Button(
            lib_btns, text=i18n.tr("lib_rename_btn"), command=self.on_library_rename, state="disabled"
        )
        self.lib_rename_btn.pack(side="left", padx=6)

        self.lib_copy_btn = ttk.Button(
            lib_btns, text=f"\U0001F4CB {i18n.tr('copy_uid')}", command=self.on_library_copy_uid, state="disabled"
        )
        self.lib_copy_btn.pack(side="left", padx=6)

        self.lib_delete_btn = ttk.Button(
            lib_btns, text=i18n.tr("lib_delete_btn"), style="Danger.TButton", command=self.on_library_delete, state="disabled"
        )
        self.lib_delete_btn.pack(side="left", padx=6)

        self.lib_save_full_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            lib_btns, text=i18n.tr("include_full_dump"), variable=self.lib_save_full_var,
        ).pack(side="left", padx=(12, 0))

        lib_btns2 = ttk.Frame(library)
        lib_btns2.pack(fill="x", pady=(6, 0))

        ttk.Button(
            lib_btns2, text="\U0001F4E4 Export Library...", command=self.on_library_export
        ).pack(side="left", padx=(0, 6))
        ttk.Button(
            lib_btns2, text=i18n.tr("import_library"), command=self.on_library_import
        ).pack(side="left", padx=6)
        ttk.Button(
            lib_btns2, text=f"\U0001F4CA {i18n.tr('export_csv')}", command=self.on_library_export_csv
        ).pack(side="left", padx=6)
        ttk.Button(
            lib_btns2, text=f"\U0001F5A8 {i18n.tr('export_labels')}", command=self.on_library_print_labels
        ).pack(side="left", padx=6)

        self.library_details = tk.Text(
            library, height=6, font=("Consolas", 9), wrap="word", state="disabled",
            borderwidth=0, highlightthickness=1,
        )
        self.library_details.pack(fill="x", pady=(8, 0))

        ttk.Label(
            library,
            style="Hint.TLabel",
            wraplength=600,
            justify="left",
            text=(
                "Saves the card's UID/identity (block 0) under a name you choose, "
                "so you can restore it onto a blank card later without the "
                "original present. A read-only sector-0 snapshot is kept for your "
                "records when available, but is not restorable."
            ),
        ).pack(fill="x", pady=(8, 0))

        # ---- Full Dump & Keys tab ------------------------------------------
        dump_frame = ttk.LabelFrame(dump_tab, text="  \U0001F4BF  Full card dump (all 16 sectors)  ", padding=12)
        dump_frame.pack(fill="x")

        dump_btns = ttk.Frame(dump_frame)
        dump_btns.pack(fill="x")
        self.dump_read_btn = ttk.Button(
            dump_btns, text=f"\U0001F4E5 {i18n.tr('full_dump_read')}", style="Accent.TButton",
            command=self.on_dump_read, state="disabled",
        )
        self.dump_read_btn.pack(side="left", padx=(0, 6))
        self.dump_restore_btn = ttk.Button(
            dump_btns, text=f"\U0001F4E4 {i18n.tr('full_dump_restore')}", command=self.on_dump_restore, state="disabled",
        )
        self.dump_restore_btn.pack(side="left", padx=6)
        self.dump_save_lib_btn = ttk.Button(
            dump_btns, text="\U0001F4BE Save Dump to Library...", command=self.on_dump_save_to_library, state="disabled",
        )
        self.dump_save_lib_btn.pack(side="left", padx=6)

        self.dump_status_var = tk.StringVar(value="No dump read yet.")
        ttk.Label(dump_frame, textvariable=self.dump_status_var, style="Hint.TLabel").pack(anchor="w", pady=(8, 0))

        dump_list_frame = ttk.Frame(dump_frame)
        dump_list_frame.pack(fill="both", expand=True, pady=(8, 0))
        self.dump_listbox = tk.Listbox(dump_list_frame, height=10, font=("Consolas", 9), borderwidth=0, highlightthickness=1)
        self.dump_listbox.pack(side="left", fill="both", expand=True)
        dump_scroll = ttk.Scrollbar(dump_list_frame, orient="vertical", command=self.dump_listbox.yview)
        dump_scroll.pack(side="left", fill="y")
        self.dump_listbox.configure(yscrollcommand=dump_scroll.set)

        ttk.Label(
            dump_frame, style="Hint.TLabel", wraplength=600, justify="left",
            text=(
                "Reads every sector, trying backdoor access first and falling back "
                "to a small dictionary of common MIFARE Classic keys per sector so "
                "the key actually in use on each sector is shown below. Restoring "
                "writes every sector's data and trailer back (block 0's UID is left "
                "alone -- use the Read & Clone tab for that). Unverified against a "
                "card using non-default, non-dictionary keys on real hardware."
            ),
        ).pack(fill="x", pady=(8, 0))

        # ---- Block Editor tab ----------------------------------------------
        editor_frame = ttk.LabelFrame(editor_tab, text="  \U0001F527  Raw block editor  ", padding=12)
        editor_frame.pack(fill="x")

        editor_row = ttk.Frame(editor_frame)
        editor_row.pack(fill="x")
        ttk.Label(editor_row, text="Block #:").pack(side="left")
        self.editor_block_var = tk.StringVar(value="0")
        ttk.Entry(editor_row, textvariable=self.editor_block_var, width=5).pack(side="left", padx=(4, 10))
        ttk.Label(editor_row, text="Key A/B (hex, 6 bytes):").pack(side="left")
        self.editor_key_var = tk.StringVar(value="FFFFFFFFFFFF")
        ttk.Entry(editor_row, textvariable=self.editor_key_var, width=16).pack(side="left", padx=(4, 10))
        ttk.Label(editor_row, text="Key type:").pack(side="left")
        self.editor_keytype_var = tk.StringVar(value="2 (backdoor)")
        ttk.Combobox(
            editor_row, textvariable=self.editor_keytype_var, state="readonly", width=14,
            values=["2 (backdoor)", "1 (normal)"],
        ).pack(side="left", padx=(4, 0))

        editor_btns = ttk.Frame(editor_frame)
        editor_btns.pack(fill="x", pady=(8, 0))
        self.editor_read_btn = ttk.Button(
            editor_btns, text="Read Block", command=self.on_editor_read, state="disabled",
        )
        self.editor_read_btn.pack(side="left", padx=(0, 6))
        self.editor_write_btn = ttk.Button(
            editor_btns, text="Write Block", style="Danger.TButton", command=self.on_editor_write, state="disabled",
        )
        self.editor_write_btn.pack(side="left", padx=6)

        ttk.Label(editor_frame, text="16 bytes, hex (32 characters):").pack(anchor="w", pady=(8, 0))
        self.editor_hex_var = tk.StringVar(value="")
        ttk.Entry(editor_frame, textvariable=self.editor_hex_var, font=("Consolas", 10)).pack(fill="x", pady=(2, 0))

        self.editor_status_var = tk.StringVar(value="")
        ttk.Label(editor_frame, textvariable=self.editor_status_var, style="Hint.TLabel").pack(anchor="w", pady=(6, 0))

        ttk.Label(
            editor_frame, style="Hint.TLabel", wraplength=600, justify="left",
            text=(
                "Reads or writes any single 16-byte block directly. Block 0 and "
                "sector trailers (every 4th block) behave specially on magic cards "
                "-- see the other tabs for the guided flows. Writing arbitrary data "
                "blocks outside those is unverified on real hardware; some cards "
                "were observed echoing synthetic data rather than real memory for "
                "non-zero block reads."
            ),
        ).pack(fill="x", pady=(8, 0))

        self.log = scrolledtext.ScrolledText(log_tab, height=16, font=("Consolas", 10), borderwidth=0, highlightthickness=1)
        self.log.pack(fill="both", expand=True)
        self.log.configure(state="disabled")

        self._show_tab("read")

    def _show_tab(self, key: str) -> None:
        self._active_tab = key
        for name, frame in self._tab_frames.items():
            if name == key:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()
        for name, btn in self._tab_buttons.items():
            btn.configure(style="Accent.TButton" if name == key else "TButton")

    def _set_status(self, text: str, ok: bool | None) -> None:
        self.status_var_text = text
        self._status_ok = ok
        palette = self._dark_palette if self.dark_mode_var.get() else self._light_palette
        fg = {True: palette["status_ok"], False: palette["status_bad"], None: palette["hint_fg"]}[ok]
        bg = {True: palette["pill_ok_bg"], False: palette["pill_bad_bg"], None: palette["pill_neutral_bg"]}[ok]
        dot = "●"
        self.status_pill.configure(text=f"{dot} {text}", foreground=fg, background=bg)

    def _set_type_badge(self, type_guess: str | None) -> None:
        """Shows a small colored badge for the detected card type (MIFARE
        Classic 1K/4K, Ultralight/NTAG, unknown) next to the status pill."""
        self._last_card_type = type_guess
        palette = self._dark_palette if self.dark_mode_var.get() else self._light_palette
        if not type_guess:
            self.type_badge.pack_forget()
            return
        short = type_guess.split(" (")[0]
        self.type_badge_var.set(f"\U0001F3F7 {short}")
        self.type_badge.configure(background=palette["pill_neutral_bg"], foreground=palette["fg"])
        self.type_badge.pack(side="top", anchor="e", pady=(4, 0))

    def _set_result(self, text: str, ok: bool | None) -> None:
        """Updates the always-visible result banner above the tabs, so the
        outcome of an action is seen immediately without switching to the
        Log tab. Also mirrors the text into the log for the full history."""
        self._result_ok = ok
        palette = self._dark_palette if self.dark_mode_var.get() else self._light_palette
        fg = {True: palette["status_ok"], False: palette["status_bad"], None: palette["fg"]}[ok]
        bg = {True: palette["pill_ok_bg"], False: palette["pill_bad_bg"], None: palette["bg"]}[ok]
        icon = {True: "✅", False: "❌", None: "ℹ"}[ok]
        self.result_var.set(f"{icon}  {text}")
        self.result_label.configure(foreground=fg, background=bg)
        self._log(text)

    def on_toggle_dark_mode(self) -> None:
        self._apply_theme(self.dark_mode_var.get())

    def _apply_theme(self, dark: bool) -> None:
        p = self._dark_palette if dark else self._light_palette
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            ".", background=p["bg"], foreground=p["fg"], fieldbackground=p["entry_bg"],
            font=("Segoe UI", 10), bordercolor=p["bg"], lightcolor=p["bg"], darkcolor=p["bg"],
            troughcolor=p["bg"], focuscolor=p["bg"],
        )
        style.configure("TFrame", background=p["bg"])
        style.configure("TLabel", background=p["bg"], foreground=p["fg"])
        style.configure(
            "TButton", background=p["btn_bg"], foreground=p["fg"], padding=6,
            borderwidth=0, relief="flat", focuscolor=p["btn_bg"],
            bordercolor=p["btn_bg"], lightcolor=p["btn_bg"], darkcolor=p["btn_bg"],
        )
        style.map(
            "TButton",
            background=[("active", p["select_bg"]), ("disabled", p["btn_bg"])],
            foreground=[("active", p["select_fg"]), ("disabled", p["hint_fg"])],
            bordercolor=[("active", p["select_bg"]), ("disabled", p["btn_bg"])],
            lightcolor=[("active", p["select_bg"]), ("disabled", p["btn_bg"])],
            darkcolor=[("active", p["select_bg"]), ("disabled", p["btn_bg"])],
            focuscolor=[("active", p["select_bg"])],
        )
        style.configure(
            "Accent.TButton", background=p["accent"], foreground=p["accent_fg"], padding=6,
            borderwidth=0, relief="flat", focuscolor=p["accent"],
            bordercolor=p["accent"], lightcolor=p["accent"], darkcolor=p["accent"],
        )
        style.map(
            "Accent.TButton",
            background=[("active", p["accent"]), ("disabled", p["btn_bg"])],
            bordercolor=[("active", p["accent"]), ("disabled", p["btn_bg"])],
            lightcolor=[("active", p["accent"]), ("disabled", p["btn_bg"])],
            darkcolor=[("active", p["accent"]), ("disabled", p["btn_bg"])],
            foreground=[("disabled", p["hint_fg"])],
        )
        style.configure(
            "Danger.TButton", background=p["danger"], foreground=p["danger_fg"], padding=6,
            borderwidth=0, relief="flat", focuscolor=p["danger"],
            bordercolor=p["danger"], lightcolor=p["danger"], darkcolor=p["danger"],
        )
        style.map(
            "Danger.TButton",
            background=[("active", p["danger"]), ("disabled", p["btn_bg"])],
            bordercolor=[("active", p["danger"]), ("disabled", p["btn_bg"])],
            lightcolor=[("active", p["danger"]), ("disabled", p["btn_bg"])],
            darkcolor=[("active", p["danger"]), ("disabled", p["btn_bg"])],
            foreground=[("disabled", p["hint_fg"])],
        )
        style.configure(
            "TLabelframe", background=p["card_bg"], foreground=p["fg"], relief="flat",
            borderwidth=1, bordercolor=p["border"], lightcolor=p["border"], darkcolor=p["border"],
        )
        style.configure("TLabelframe.Label", background=p["card_bg"], foreground=p["fg"], font=("Segoe UI", 10, "bold"))
        style.configure(
            "TCheckbutton", background=p["bg"], foreground=p["fg"],
            indicatorbackground=p["entry_bg"], indicatorforeground=p["accent_fg"],
            indicatorrelief="flat", focuscolor=p["bg"],
            bordercolor=p["bg"], lightcolor=p["bg"], darkcolor=p["bg"],
        )
        style.map(
            "TCheckbutton",
            indicatorbackground=[("selected", p["accent"]), ("!selected", p["entry_bg"])],
            background=[("active", p["bg"])],
        )
        style.configure(
            "TEntry", fieldbackground=p["entry_bg"], foreground=p["fg"], insertcolor=p["fg"],
            bordercolor=p["border"], lightcolor=p["entry_bg"], darkcolor=p["entry_bg"],
        )
        style.configure(
            "TCombobox", fieldbackground=p["entry_bg"], background=p["btn_bg"], foreground=p["fg"],
            selectbackground=p["entry_bg"], selectforeground=p["fg"], arrowcolor=p["fg"],
            bordercolor=p["border"], lightcolor=p["entry_bg"], darkcolor=p["entry_bg"],
            insertcolor=p["fg"], padding=4,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", p["entry_bg"]), ("disabled", p["btn_bg"])],
            selectbackground=[("readonly", p["entry_bg"])],
            selectforeground=[("readonly", p["fg"])],
            foreground=[("readonly", p["fg"]), ("disabled", p["hint_fg"])],
            background=[("readonly", p["btn_bg"]), ("active", p["select_bg"])],
            arrowcolor=[("disabled", p["hint_fg"])],
        )
        self.option_add("*TCombobox*Listbox.background", p["widget_bg"])
        self.option_add("*TCombobox*Listbox.foreground", p["widget_fg"])
        self.option_add("*TCombobox*Listbox.selectBackground", p["select_bg"])
        self.option_add("*TCombobox*Listbox.selectForeground", p["select_fg"])
        style.configure("TScrollbar", background=p["btn_bg"], troughcolor=p["bg"], bordercolor=p["bg"], arrowcolor=p["fg"])
        style.configure("TProgressbar", background=p["accent"], troughcolor=p["bg"], bordercolor=p["bg"])
        style.configure("Hint.TLabel", background=p["card_bg"], foreground=p["hint_fg"])
        style.configure("HintRoot.TLabel", background=p["bg"], foreground=p["hint_fg"])
        self.configure(background=p["bg"])
        self._header_frame.configure(background=p["bg"])
        for w in self._header_frame.winfo_children():
            self._recolor_plain_tree(w, p["bg"], p["fg"])
        self._title_label.configure(background=p["bg"], foreground=p["fg"])
        self._subtitle_label.configure(background=p["bg"], foreground=p["hint_fg"])

        self.log.configure(
            background=p["widget_bg"], foreground=p["widget_fg"],
            insertbackground=p["widget_fg"], selectbackground=p["select_bg"],
            selectforeground=p["select_fg"], highlightbackground=p["btn_bg"],
            highlightcolor=p["btn_bg"],
        )
        self.library_listbox.configure(
            background=p["widget_bg"], foreground=p["widget_fg"],
            selectbackground=p["select_bg"], selectforeground=p["select_fg"],
            highlightbackground=p["btn_bg"], highlightcolor=p["btn_bg"],
        )
        self.dump_listbox.configure(
            background=p["widget_bg"], foreground=p["widget_fg"],
            selectbackground=p["select_bg"], selectforeground=p["select_fg"],
            highlightbackground=p["btn_bg"], highlightcolor=p["btn_bg"],
        )
        self.library_details.configure(
            background=p["details_bg"], foreground=p["widget_fg"],
            insertbackground=p["widget_fg"], highlightbackground=p["btn_bg"],
            highlightcolor=p["btn_bg"],
        )
        # hint labels that sit directly on the window background (not inside
        # a card-colored LabelFrame) need the root bg, not the card bg
        self.watch_status_label.configure(style="HintRoot.TLabel")
        self._set_status(self.status_var_text, self._status_ok)
        self._set_type_badge(self._last_card_type)
        fg = {True: p["status_ok"], False: p["status_bad"], None: p["fg"]}[self._result_ok]
        bg = {True: p["pill_ok_bg"], False: p["pill_bad_bg"], None: p["bg"]}[self._result_ok]
        self.result_label.configure(foreground=fg, background=bg)

    def _recolor_plain_tree(self, widget, bg, fg) -> None:
        try:
            widget.configure(background=bg)
        except tk.TclError:
            pass
        for child in widget.winfo_children():
            self._recolor_plain_tree(child, bg, fg)

    def _log(self, text: str) -> None:
        clean = text.rstrip(chr(10))
        stamp = time.strftime("%H:%M:%S")
        self.log.configure(state="normal")
        self.log.insert("end", f"[{stamp}] {clean}\n")
        self.log.see("end")
        self.log.configure(state="disabled")
        FILE_LOGGER.info(clean)

    def _remember_uid(self, uid: str | None) -> None:
        if uid:
            self._last_uid = uid
            self.copy_uid_btn.configure(state="normal")

    def _copy_to_clipboard(self, text: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)

    # ---- actions ------------------------------------------------------------

    def _run_async(self, fn) -> None:
        if self._busy:
            return
        self._busy = True
        self._set_buttons_enabled(False)
        self.progress.pack(fill="x", padx=16, pady=(0, 4))
        self.progress.start(12)

        def runner():
            try:
                fn()
            finally:
                self._busy = False

                def done():
                    self.progress.stop()
                    self.progress.pack_forget()
                    self._set_buttons_enabled(True)

                self.after(0, done)

        threading.Thread(target=runner, daemon=True).start()

    def _set_buttons_enabled(self, enabled: bool) -> None:
        connected = self._reader is not None and self._reader.is_open
        watching = self.watch_var.get()
        batching = self.batch_var.get()
        # While Live Watch or Batch Clone is running, lock out manual actions
        # that would fight it for the device -- Disconnect stays available as
        # an escape hatch (it stops them first).
        active = enabled and connected and not watching and not batching
        self.connect_btn.configure(state=("disabled" if connected or not enabled else "normal"))
        self.disconnect_btn.configure(state=("normal" if connected and enabled else "disabled"))
        self.read_btn.configure(state=("normal" if active else "disabled"))
        self.copy_uid_btn.configure(state=("normal" if enabled and self._last_uid else "disabled"))
        self.clone_read_btn.configure(state=("normal" if active else "disabled"))
        can_write = active and self._cloned_block0 is not None
        self.clone_write_btn.configure(state=("normal" if can_write else "disabled"))
        self.reset_uid_btn.configure(state=("normal" if active else "disabled"))
        self.erase_btn.configure(state=("normal" if active else "disabled"))
        self.write_custom_uid_btn.configure(state=("normal" if active else "disabled"))
        self.lib_save_btn.configure(state=("normal" if active else "disabled"))
        has_selection = bool(self.library_listbox.curselection())
        self.lib_restore_btn.configure(state=("normal" if active and has_selection else "disabled"))
        self.lib_rename_btn.configure(state=("normal" if enabled and has_selection else "disabled"))
        self.lib_copy_btn.configure(state=("normal" if enabled and has_selection else "disabled"))
        self.lib_delete_btn.configure(state=("normal" if enabled and has_selection else "disabled"))
        self.watch_check.configure(state=("normal" if connected and enabled and not batching else "disabled"))
        can_batch = connected and enabled and not watching and self._cloned_block0 is not None
        self.batch_check.configure(state=("normal" if can_batch or batching else "disabled"))
        self.dump_read_btn.configure(state=("normal" if active else "disabled"))
        self.dump_restore_btn.configure(state=("normal" if active and self._full_dump else "disabled"))
        self.dump_save_lib_btn.configure(state=("normal" if enabled and self._full_dump else "disabled"))
        self.editor_read_btn.configure(state=("normal" if active else "disabled"))
        self.editor_write_btn.configure(state=("normal" if active else "disabled"))

    def on_connect(self) -> None:
        def work():
            try:
                reader = NfcReader()
                reader.open()
                alive = reader.ping(0x5A)
                fw = reader.get_firmware_info()
                self._reader = reader
                self.after(0, lambda: self._set_status("Connected", ok=True))
                self.after(0, lambda: self._log(f"Connected. Ping OK: {alive}. Firmware: {fw}"))
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_status("Not connected", ok=False))
                self.after(0, lambda: self._log(f"Connect failed: {e}"))

        self._run_async(work)

    def on_disconnect(self) -> None:
        if self.watch_var.get():
            self.watch_var.set(False)
            self._stop_watch()
        if self.batch_var.get():
            self.batch_var.set(False)
            self._stop_batch()
        if self._reader is not None:
            self._reader.close()
            self._reader = None
        self._set_status("Not connected", ok=None)
        self._log("Disconnected.")
        self._set_buttons_enabled(True)

    def on_copy_last_uid(self) -> None:
        if self._last_uid:
            self._copy_to_clipboard(self._last_uid)
            self._log(f"Copied UID {self._last_uid} to clipboard.")

    def on_donate(self) -> None:
        webbrowser.open(DONATE_URL)
        self._log("Opened the donate page in your browser.")

    # ---- update checking --------------------------------------------------------

    def _check_updates_on_startup(self) -> None:
        def work():
            info = check_for_update()
            if info and info["is_newer"]:
                self.after(0, lambda: self._show_update_available(info))
            elif info:
                self.after(0, lambda: self._log(f"Up to date (v{APP_VERSION})."))
            # a failed check (info is None) stays silent on startup -- no internet
            # or GitHub unreachable shouldn't nag the user every launch

        threading.Thread(target=work, daemon=True).start()

    def _show_update_available(self, info: dict) -> None:
        self._update_info = info
        self.update_btn.configure(text=f"⬆ Update Available ({info['tag']})")
        self.update_btn.pack(side="top", anchor="e", pady=(6, 0))
        self._log(f"A newer version is available: {info['tag']} -- {info['url']}")

    def on_check_updates(self) -> None:
        def work():
            info = check_for_update()
            if info is None:
                self.after(0, lambda: messagebox.showwarning(
                    "Check for Updates",
                    "Couldn't check for updates -- no internet connection, or GitHub is unreachable.",
                ))
            elif info["is_newer"]:
                self.after(0, lambda: self._show_update_available(info))
                self.after(0, lambda: messagebox.showinfo(
                    "Update Available",
                    f"A newer version is available: {info['tag']} (you have v{APP_VERSION}).\n\n"
                    "Click the \"Update Available\" button, top right, to open the download page.",
                ))
            else:
                self.after(0, lambda: messagebox.showinfo(
                    "Check for Updates", f"You're up to date (v{APP_VERSION})."
                ))

        self._log("Checking for updates...")
        threading.Thread(target=work, daemon=True).start()

    def on_open_update(self) -> None:
        info = self._update_info or {}
        installer_url = info.get("installer_url")
        if installer_url and getattr(sys, "frozen", False):
            if messagebox.askyesno(
                "Update Available",
                f"Download and install {info.get('tag', 'the update')} now? "
                "The installer will open once downloaded; this app will close "
                "so it can be replaced.",
            ):
                self._download_and_run_installer(installer_url)
                return
        url = info.get("url", RELEASES_PAGE_URL)
        webbrowser.open(url)
        self._log("Opened the update download page in your browser.")

    def _download_and_run_installer(self, installer_url: str) -> None:
        def work():
            try:
                dest = os.path.join(tempfile.gettempdir(), "NFC-Reader-Tool-Setup.exe")
                self.after(0, lambda: self._log(f"Downloading update to {dest}..."))

                def progress(done, total):
                    if total:
                        pct = int(done * 100 / total)
                        self.after(0, lambda: self.dump_status_var.set(f"Downloading update... {pct}%"))

                download_file(installer_url, dest, on_progress=progress)
                self.after(0, lambda: self._log("Download complete. Launching installer..."))
                subprocess.Popen([dest])
                self.after(300, self._on_window_close)
            except Exception as e:
                self.after(0, lambda: self._set_result(f"Update download failed: {e}", ok=False))

        threading.Thread(target=work, daemon=True).start()

    # ---- live watch -----------------------------------------------------------

    def on_toggle_watch(self) -> None:
        if self.watch_var.get():
            self._start_watch()
        else:
            self._stop_watch()

    def _start_watch(self) -> None:
        reader = self._reader
        if reader is None:
            self.watch_var.set(False)
            return
        self._watch_stop.clear()
        self._set_buttons_enabled(True)  # re-evaluate with watching=True -> locks others
        self.watch_status_var.set("Live Watch: waiting for a card...")
        self._log("Live Watch started.")

        def loop():
            last_uid = None
            while not self._watch_stop.is_set():
                try:
                    raw = reader.get_card_info()
                except NfcDeviceError:
                    raw = None
                if raw:
                    info = parse_card_info(raw)
                    uid = info.get("uid")
                    if uid and uid != last_uid:
                        last_uid = uid
                        self.after(0, lambda uid=uid, t=info.get("type_guess", "?"): (
                            self._remember_uid(uid),
                            self._set_type_badge(t),
                            self.watch_status_var.set(f"Live Watch: card present -- UID {uid} ({t})"),
                            self._log(f"[Live Watch] Card detected: UID {uid} ({t})"),
                            self._tray.notify("Card detected", f"UID {uid} ({t})"),
                        ))
                else:
                    if last_uid is not None:
                        last_uid = None
                        self.after(0, lambda: (
                            self.watch_status_var.set("Live Watch: waiting for a card..."),
                            self._log("[Live Watch] Card removed."),
                        ))
                self._watch_stop.wait(0.6)

        self._watch_thread = threading.Thread(target=loop, daemon=True)
        self._watch_thread.start()

    def _stop_watch(self) -> None:
        self._watch_stop.set()
        self.watch_status_var.set("")
        self._set_buttons_enabled(True)
        if self._watch_thread is not None:
            self._log("Live Watch stopped.")
        self._watch_thread = None

    # ---- single-card read -----------------------------------------------------

    def on_read(self) -> None:
        reader = self._reader
        if reader is None:
            return

        def work():
            try:
                self.after(0, lambda: self._log("Checking for a card on the reader..."))
                raw = reader.get_card_info()
                if raw is None:
                    self.after(0, lambda: self._set_result(
                        "No card detected. Place a tag/card on the reader and try again.", ok=False
                    ))
                    return
                info = parse_card_info(raw)
                uid = info.get("uid", "?")
                type_guess = info.get("type_guess", "?")
                self.after(0, lambda: self._remember_uid(uid))
                self.after(0, lambda: self._set_type_badge(type_guess))
                self.after(0, lambda: self._log(f"Raw card-info bytes: {info['raw']}"))

                sector = reader.read_sector0_default_key()
                if sector is None:
                    self.after(0, lambda: self._set_result(
                        f"Card detected: UID {uid} ({type_guess}). Sector 0 needs a non-default key.", ok=True
                    ))
                else:
                    self.after(0, lambda: self._set_result(f"Card detected: UID {uid} ({type_guess})", ok=True))
                    self.after(0, lambda: self._log("Sector 0 (default key), 4 blocks of 16 bytes:"))
                    for i in range(0, len(sector), 16):
                        block = sector[i : i + 16]
                        idx = i // 16
                        self.after(0, lambda idx=idx, block=block: self._log(f"  block {idx}: {block.hex()}"))
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_result(f"Error: {e}", ok=False))

        self._run_async(work)

    # ---- clone ------------------------------------------------------------

    def on_clone_read(self) -> None:
        reader = self._reader
        if reader is None:
            return

        def work():
            try:
                self.after(0, lambda: self._log("Reading source card's block 0..."))
                block = reader.read_block0()
                if block is None:
                    self.after(0, lambda: self._set_result(
                        "Could not read block 0. Make sure a card is on the "
                        "reader and that it uses the default key.", ok=False
                    ))
                    return
                self._cloned_block0 = block
                uid = block[:4][::-1].hex().upper()
                hexstr = block.hex()
                self.after(0, lambda: self._remember_uid(uid))
                self.after(0, lambda: self._log(f"Stored block 0 bytes: {hexstr}"))
                if block[0:2] != b"\xff\x00":
                    self.after(0, lambda: self._set_result(
                        f"Source read: UID {uid}. NOTE: clone won't be exact -- "
                        "this reader forces UID bytes 0-1 to FF 00.", ok=True
                    ))
                else:
                    self.after(0, lambda: self._set_result(f"Source read: UID {uid}", ok=True))
                self.after(0, lambda: self.clone_status_var.set(
                    f"Source read: UID {uid}. Now place a blank card and click step 2."
                ))
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_result(f"Error: {e}", ok=False))

        self._run_async(work)

    def on_clone_write(self) -> None:
        reader = self._reader
        block = self._cloned_block0
        if reader is None or block is None:
            return
        uid = block[:4][::-1].hex().upper()
        msg = f"Write the stored UID ({uid}) onto the card now on the reader?"
        if block[0:2] != b"\xff\x00":
            msg += (
                "\n\nNote: the result will not exactly match this UID -- this "
                "reader always forces the first two bytes to FF 00."
            )
        if not messagebox.askyesno("Confirm write", msg):
            return

        def work():
            try:
                self.after(0, lambda: self._log("Writing block 0 to the card on the reader..."))
                ok = reader.write_block0(block)
                if not ok:
                    self.after(0, lambda: self._set_result(
                        "Write FAILED. The card may not be a rewritable magic "
                        "card, or it needs a different key.", ok=False
                    ))
                    self.after(0, lambda: self.clone_status_var.set("Write failed."))
                    return

                readback = reader.read_block0()
                if readback == block:
                    self.after(0, lambda: self._set_result(f"Clone verified OK -- UID {uid}", ok=True))
                    self.after(0, lambda: self.clone_status_var.set("Clone verified OK."))
                else:
                    self.after(0, lambda: self._set_result(
                        "Write succeeded but readback did not match exactly. "
                        f"Card now reads: {readback.hex() if readback else 'None'}", ok=False
                    ))
                    self.after(0, lambda: self.clone_status_var.set("Write succeeded but verification mismatched."))
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_result(f"Error: {e}", ok=False))

        self._run_async(work)

    def on_reset_uid(self) -> None:
        reader = self._reader
        if reader is None:
            return
        if not messagebox.askyesno(
            "Confirm reset",
            "Give the card on the reader a fresh random UID? This overwrites "
            "its current identity and cannot be undone unless you saved it first."
        ):
            return

        def work():
            try:
                self.after(0, lambda: self._log("Resetting card to a fresh blank UID..."))
                new_block = reader.reset_to_blank_uid()
                if new_block is None:
                    self.after(0, lambda: self._set_result(
                        "Reset failed. The card may not be a rewritable magic "
                        "card, or no card is present.", ok=False
                    ))
                    self.after(0, lambda: self.clone_status_var.set("Reset failed."))
                    return
                uid = new_block[:4][::-1].hex().upper()
                self.after(0, lambda: self._remember_uid(uid))
                self.after(0, lambda: self._log(f"New block 0: {new_block.hex()}"))
                self.after(0, lambda: self._set_result(f"Card reset to new UID {uid}", ok=True))
                self.after(0, lambda: self.clone_status_var.set(f"Card reset to new UID {uid}."))
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_result(f"Error: {e}", ok=False))

        self._run_async(work)

    def on_erase_card(self) -> None:
        reader = self._reader
        if reader is None:
            return
        typed = simpledialog.askstring(
            "Confirm erase",
            "This will PERMANENTLY wipe all data and reset every sector key on "
            "the card now on the reader. This cannot be undone unless you saved "
            "it to the library first.\n\nType ERASE to confirm:",
            parent=self,
        )
        if typed != "ERASE":
            if typed is not None:
                messagebox.showinfo("Cancelled", "Erase cancelled -- you must type ERASE exactly.")
            return

        def work():
            try:
                self.after(0, lambda: self._log("Erasing card (16 sectors, MIFARE Classic 1K)..."))

                def progress(sector, ok):
                    self.after(0, lambda sector=sector, ok=ok: self._log(
                        f"  sector {sector:>2}: {'OK' if ok else 'FAILED'}"
                    ))

                result = reader.erase_mifare_classic_1k(progress=progress)
                if result["ok"]:
                    self.after(0, lambda: self._set_result(
                        f"Card erased: all {len(result['sectors_ok'])} sectors verified blank.", ok=True
                    ))
                    self.after(0, lambda: self.erase_status_var.set("Erase complete -- all sectors verified."))
                else:
                    failed = result["sectors_failed"]
                    self.after(0, lambda: self._set_result(
                        f"Erase PARTIALLY failed -- sectors {failed} did not verify. "
                        "The card may be in a mixed state.", ok=False
                    ))
                    self.after(0, lambda: self.erase_status_var.set(f"Erase incomplete: sectors {failed} failed."))
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_result(f"Error: {e}", ok=False))

        self._run_async(work)

    def on_write_custom_uid(self) -> None:
        reader = self._reader
        if reader is None:
            return
        text = self.custom_uid_var.get().strip().replace(" ", "")
        try:
            uid_bytes = bytes.fromhex(text)
        except ValueError:
            messagebox.showerror("Invalid UID", "Enter the UID as hex, e.g. FF001234 (4 bytes).")
            return
        if len(uid_bytes) != 4:
            messagebox.showerror("Invalid UID", "UID must be exactly 4 bytes (8 hex characters).")
            return
        msg = f"Write UID {uid_bytes.hex().upper()} to the card on the reader now?"
        if uid_bytes[0:2] != b"\xff\x00":
            msg = (
                "This reader always forces the first two UID bytes to FF 00. "
                f"The UID actually written will be FF 00 {uid_bytes[2]:02X} {uid_bytes[3]:02X}, "
                f"not {uid_bytes.hex().upper()}. Write it anyway?"
            )
        if not messagebox.askyesno("Confirm write", msg):
            return

        def work():
            try:
                current = reader.read_block0()
                if current is None:
                    self.after(0, lambda: self._set_result("No card detected on the reader.", ok=False))
                    return
                bcc = 0
                for b in uid_bytes:
                    bcc ^= b
                new_block = uid_bytes + bytes([bcc]) + current[5:8] + current[8:16]
                ok = reader.write_block0(new_block)
                if not ok:
                    self.after(0, lambda: self._set_result("Write custom UID FAILED.", ok=False))
                    return
                readback = reader.read_block0()
                readback_uid = readback[:4][::-1].hex().upper() if readback else None
                self.after(0, lambda: self._remember_uid(readback_uid))
                self.after(0, lambda: self._set_result(f"UID written: {readback_uid}", ok=True))
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_result(f"Error: {e}", ok=False))

        self._run_async(work)

    # ---- batch clone mode -----------------------------------------------------

    def on_toggle_batch(self) -> None:
        if self.batch_var.get():
            self._start_batch()
        else:
            self._stop_batch()

    def _start_batch(self) -> None:
        reader = self._reader
        block = self._cloned_block0
        if reader is None or block is None:
            self.batch_var.set(False)
            return
        self._batch_stop.clear()
        self._set_buttons_enabled(True)
        self.batch_status_var.set("Batch mode: remove the source card, then place a blank card...")
        self._log("Batch Clone Mode started.")

        def loop():
            count = 0
            last_uid = None
            while not self._batch_stop.is_set():
                try:
                    current = reader.read_block0()
                except NfcDeviceError:
                    current = None
                if current is None:
                    self._batch_stop.wait(0.5)
                    continue
                uid = current[:4][::-1].hex().upper()
                if uid == last_uid:
                    self._batch_stop.wait(0.5)
                    continue
                if current == block:
                    # This is the source card (or one already cloned) -- wait
                    # for it to be swapped for a different, blank one.
                    last_uid = uid
                    self._batch_stop.wait(0.5)
                    continue
                last_uid = uid
                ok = reader.write_block0(block)
                readback = reader.read_block0() if ok else None
                if ok and readback == block:
                    count += 1
                    self.after(0, lambda c=count, u=uid: (
                        self.batch_status_var.set(f"Batch mode: {c} card(s) cloned. Place the next blank card..."),
                        self._log(f"[Batch] Cloned card (was UID {u}) -- #{c} done."),
                    ))
                else:
                    self.after(0, lambda u=uid: self._log(f"[Batch] Write failed on card UID {u} -- skipping."))
                self._batch_stop.wait(1.0)

        self._batch_thread = threading.Thread(target=loop, daemon=True)
        self._batch_thread.start()

    def _stop_batch(self) -> None:
        self._batch_stop.set()
        self.batch_status_var.set("")
        self._set_buttons_enabled(True)
        if self._batch_thread is not None:
            self._log("Batch Clone Mode stopped.")
        self._batch_thread = None

    # ---- full card dump / restore / block editor -------------------------------

    def on_dump_read(self) -> None:
        reader = self._reader
        if reader is None:
            return

        def work():
            try:
                self.after(0, lambda: self._log("Reading full card dump (16 sectors)..."))

                def progress(sector, ok, key):
                    keytxt = key.hex().upper() if key else "?"
                    self.after(0, lambda sector=sector, ok=ok, keytxt=keytxt: self._log(
                        f"  sector {sector:>2}: {'OK' if ok else 'FAILED'} (key {keytxt})"
                    ))

                result = reader.dump_card_1k(progress=progress)
                self._full_dump = result["sectors"]
                self.after(0, self._refresh_dump_list)
                if result["ok"]:
                    self.after(0, lambda: self._set_result(f"Full dump read: all {len(result['sectors'])} sectors.", ok=True))
                    self.after(0, lambda: self.dump_status_var.set("Dump complete -- all sectors read."))
                else:
                    failed = result["sectors_failed"]
                    self.after(0, lambda: self._set_result(
                        f"Dump partial -- sectors {failed} could not be read (unknown key).", ok=False
                    ))
                    self.after(0, lambda: self.dump_status_var.set(f"Dump incomplete: sectors {failed} failed."))
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_result(f"Error: {e}", ok=False))

        self._run_async(work)

    def _refresh_dump_list(self) -> None:
        self.dump_listbox.delete(0, "end")
        if not self._full_dump:
            return
        for sector in sorted(self._full_dump):
            info = self._full_dump[sector]
            keytxt = info["key"].hex().upper() if info["key"] else "unknown"
            self.dump_listbox.insert("end", f"Sector {sector:>2}  --  key {keytxt}")
        self._set_buttons_enabled(not self._busy)

    def on_dump_restore(self) -> None:
        reader = self._reader
        if reader is None or not self._full_dump:
            return
        if not messagebox.askyesno(
            "Confirm restore",
            f"Write all {len(self._full_dump)} saved sectors to the card now on the reader? "
            "This overwrites its current data and keys.",
        ):
            return

        def work():
            try:
                self.after(0, lambda: self._log("Restoring full dump to card..."))

                def progress(sector, ok):
                    self.after(0, lambda sector=sector, ok=ok: self._log(
                        f"  sector {sector:>2}: {'OK' if ok else 'FAILED'}"
                    ))

                result = reader.restore_card_1k(self._full_dump, progress=progress)
                if result["ok"]:
                    self.after(0, lambda: self._set_result("Full dump restored and verified.", ok=True))
                else:
                    failed = result["sectors_failed"]
                    self.after(0, lambda: self._set_result(f"Restore PARTIALLY failed -- sectors {failed}.", ok=False))
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_result(f"Error: {e}", ok=False))

        self._run_async(work)

    def on_dump_save_to_library(self) -> None:
        if not self._full_dump:
            return
        name = simpledialog.askstring("Save Dump to Library", "Name this card:", parent=self)
        if not name:
            return
        block0 = self._full_dump.get(0, {}).get("blocks", bytes(16))[:16]
        uid = block0[:4][::-1].hex().upper()
        card_library.add_entry(name, uid, block0, full_dump=self._full_dump)
        self._log(f"Saved full dump as '{name}' (UID {uid}) to the card library.")
        self._refresh_library_list()

    def on_editor_read(self) -> None:
        reader = self._reader
        if reader is None:
            return
        try:
            block_num = int(self.editor_block_var.get())
            key = bytes.fromhex(self.editor_key_var.get().strip())
            if len(key) != 6:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid input", "Block # must be an integer and key must be 6 hex bytes.")
            return
        keytype = 2 if self.editor_keytype_var.get().startswith("2") else 1

        def work():
            try:
                data = reader._read_blocks(block_num, 1, key_a=key, key_b=key, keytype=keytype)
                if data is None:
                    self.after(0, lambda: self._set_result(f"Could not read block {block_num}.", ok=False))
                    return
                self.after(0, lambda: self.editor_hex_var.set(data.hex().upper()))
                self.after(0, lambda: self._set_result(f"Read block {block_num}: {data.hex().upper()}", ok=True))
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_result(f"Error: {e}", ok=False))

        self._run_async(work)

    def on_editor_write(self) -> None:
        reader = self._reader
        if reader is None:
            return
        try:
            block_num = int(self.editor_block_var.get())
            key = bytes.fromhex(self.editor_key_var.get().strip())
            data = bytes.fromhex(self.editor_hex_var.get().strip())
            if len(key) != 6 or len(data) != 16:
                raise ValueError
        except ValueError:
            messagebox.showerror(
                "Invalid input", "Block # must be an integer, key must be 6 hex bytes, data must be 16 hex bytes."
            )
            return
        keytype = 2 if self.editor_keytype_var.get().startswith("2") else 1
        if not messagebox.askyesno(
            "Confirm write", f"Write {data.hex().upper()} to block {block_num} on the card now on the reader?"
        ):
            return

        def work():
            try:
                status = reader._write_blocks(block_num, data, key_a=key, key_b=key, keytype=keytype)
                time.sleep(0.05)
                readback = reader._read_blocks(block_num, 1, key_a=key, key_b=key, keytype=keytype)
                if readback == data:
                    self.after(0, lambda: self._set_result(f"Block {block_num} written and verified.", ok=True))
                else:
                    self.after(0, lambda: self._set_result(
                        f"Write sent (status {status.hex()}) but verification did not match.", ok=False
                    ))
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_result(f"Error: {e}", ok=False))

        self._run_async(work)

    # ---- settings / language / tray --------------------------------------------

    def on_change_language(self, event=None) -> None:
        display = self.lang_display_var.get()
        code = next((c for c in self._lang_codes if i18n.LANGUAGES[c] == display), "en")
        i18n.set_language(code)
        self._settings["language"] = i18n.get_language()
        app_settings.save_settings(self._settings)
        messagebox.showinfo(
            "Language changed",
            "The language will fully apply the next time you start the app "
            "(some labels are set once at startup).",
        )

    def on_open_settings(self) -> None:
        win = tk.Toplevel(self)
        win.title("Settings")
        win.resizable(False, False)
        win.transient(self)

        vid, pid = device_config.get_current()
        frm = ttk.Frame(win, padding=14)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text="USB Vendor ID (hex):").grid(row=0, column=0, sticky="w", pady=4)
        vid_var = tk.StringVar(value=f"{vid:04X}")
        ttk.Entry(frm, textvariable=vid_var, width=10).grid(row=0, column=1, sticky="w")

        ttk.Label(frm, text="USB Product ID (hex):").grid(row=1, column=0, sticky="w", pady=4)
        pid_var = tk.StringVar(value=f"{pid:04X}")
        ttk.Entry(frm, textvariable=pid_var, width=10).grid(row=1, column=1, sticky="w")

        tray_var = tk.BooleanVar(value=bool(self._settings.get("minimize_to_tray", False)))
        tray_check = ttk.Checkbutton(frm, text="Minimize to system tray instead of taskbar", variable=tray_var)
        tray_check.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        if not app_tray.TRAY_AVAILABLE:
            tray_check.configure(state="disabled")
            ttk.Label(frm, text="(tray support not available in this build)", style="Hint.TLabel").grid(
                row=3, column=0, columnspan=2, sticky="w"
            )

        ttk.Label(
            frm, style="Hint.TLabel", wraplength=320, justify="left",
            text="Changing the VID/PID requires reconnecting (and usually restarting the app) to take effect.",
        ).grid(row=4, column=0, columnspan=2, sticky="w", pady=(10, 0))

        def save_and_close():
            try:
                new_vid = int(vid_var.get(), 16)
                new_pid = int(pid_var.get(), 16)
            except ValueError:
                messagebox.showerror("Invalid input", "VID/PID must be hex, e.g. 0483.")
                return
            device_config.save_vid_pid(new_vid, new_pid)
            self._settings["minimize_to_tray"] = tray_var.get()
            app_settings.save_settings(self._settings)
            if tray_var.get() and app_tray.TRAY_AVAILABLE:
                self._tray.start()
            else:
                self._tray.stop()
            self._log("Settings saved.")
            win.destroy()

        btns = ttk.Frame(frm)
        btns.grid(row=5, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(btns, text="Cancel", command=win.destroy).pack(side="left", padx=(0, 6))
        ttk.Button(btns, text="Save", style="Accent.TButton", command=save_and_close).pack(side="left")

    def _on_unmap(self, event=None) -> None:
        if (
            event is not None and event.widget is self
            and str(self.state()) == "iconic"
            and self._settings.get("minimize_to_tray")
            and app_tray.TRAY_AVAILABLE
        ):
            self.withdraw()
            if self._tray._icon is None:
                self._tray.start()

    def _tray_show(self) -> None:
        self.after(0, lambda: (self.deiconify(), self.lift(), self.focus_force()))

    def _tray_quit(self) -> None:
        self.after(0, self._on_window_close)

    # ---- library ------------------------------------------------------------

    def _refresh_library_list(self) -> None:
        self._library = card_library.load_library()
        self.library_listbox.delete(0, "end")
        for entry in self._library:
            self.library_listbox.insert(
                "end", f"{entry['name']}  --  UID {entry['uid']}  --  saved {entry['saved_at']}"
            )
        self.library_details.configure(state="normal")
        self.library_details.delete("1.0", "end")
        self.library_details.configure(state="disabled")
        self._set_buttons_enabled(not self._busy)

    def on_library_select(self, event=None) -> None:
        self._set_buttons_enabled(not self._busy)
        sel = self.library_listbox.curselection()
        self.library_details.configure(state="normal")
        self.library_details.delete("1.0", "end")
        if not sel:
            self.library_details.configure(state="disabled")
            return
        entry = self._library[sel[0]]
        lines = [
            f"Name:      {entry['name']}",
            f"UID:       {entry['uid']}",
            f"Saved:     {entry['saved_at']}",
            f"Block 0:   {entry['block0_hex']}",
        ]
        if entry.get("sector0_hex"):
            sector = bytes.fromhex(entry["sector0_hex"])
            lines.append("Sector 0 (reference only, not restorable):")
            for i in range(0, len(sector), 16):
                lines.append(f"  block {i // 16}: {sector[i:i+16].hex()}")
        else:
            lines.append("Sector 0: not captured (wasn't readable with the default key at save time).")
        self.library_details.insert("1.0", "\n".join(lines))
        self.library_details.configure(state="disabled")

    def on_library_save(self) -> None:
        reader = self._reader
        if reader is None:
            return
        name = simpledialog.askstring("Save Card", "Name this card (e.g. \"Front door fob\"):", parent=self)
        if not name:
            return

        def work():
            try:
                self.after(0, lambda: self._log(f"Reading card to save as '{name}'..."))
                block = reader.read_block0()
                if block is None:
                    self.after(0, lambda: self._set_result(
                        "No card detected. Place a card on the reader and try again.", ok=False
                    ))
                    return
                uid = block[:4][::-1].hex().upper()
                sector0 = reader.read_sector0_default_key()
                full_dump = None
                if self.lib_save_full_var.get():
                    self.after(0, lambda: self._log("Reading full card dump to include in this save..."))
                    result = reader.dump_card_1k()
                    full_dump = result["sectors"]
                card_library.add_entry(name, uid, block, sector0, full_dump=full_dump)
                self.after(0, lambda: self._remember_uid(uid))
                self.after(0, lambda: self._set_result(f"Saved '{name}' (UID {uid}) to the card library.", ok=True))
                self.after(0, self._refresh_library_list)
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_result(f"Error: {e}", ok=False))

        self._run_async(work)

    def on_library_restore(self) -> None:
        reader = self._reader
        sel = self.library_listbox.curselection()
        if reader is None or not sel:
            return
        entry = self._library[sel[0]]
        block = card_library.get_block0(entry)
        msg = f"Restore '{entry['name']}' (UID {entry['uid']}) onto the card now on the reader?"
        if block[0:2] != b"\xff\x00":
            msg += (
                "\n\nNote: this will not be an exact UID match -- this reader "
                "always forces the first two UID bytes to FF 00."
            )
        if not messagebox.askyesno("Confirm restore", msg):
            return

        def work():
            try:
                self.after(0, lambda: self._log(f"Restoring '{entry['name']}' to the card on the reader..."))
                ok = reader.write_block0(block)
                if not ok:
                    self.after(0, lambda: self._set_result("Restore FAILED. Is this a rewritable magic card?", ok=False))
                    return
                if entry.get("full_dump"):
                    self.after(0, lambda: self._log("Also restoring the full saved dump (all sectors)..."))
                    dump = card_library.dump_from_json(entry["full_dump"])
                    result = reader.restore_card_1k(dump)
                    if not result["ok"]:
                        self.after(0, lambda r=result: self._log(
                            f"Full-dump restore: sectors {r['sectors_failed']} did not verify."
                        ))
                readback = reader.read_block0()
                if readback == block:
                    self.after(0, lambda: self._remember_uid(entry["uid"]))
                    self.after(0, lambda: self._set_result(f"Restored and verified: '{entry['name']}'", ok=True))
                else:
                    readback_uid = readback[:4][::-1].hex().upper() if readback else None
                    self.after(0, lambda: self._remember_uid(readback_uid))
                    self.after(0, lambda: self._set_result(
                        "Write succeeded but did not match exactly. "
                        f"Card now reads: {readback.hex() if readback else '?'}", ok=False
                    ))
            except NfcDeviceError as e:
                self.after(0, lambda: self._set_result(f"Error: {e}", ok=False))

        self._run_async(work)

    def on_library_rename(self) -> None:
        sel = self.library_listbox.curselection()
        if not sel:
            return
        entry = self._library[sel[0]]
        new_name = simpledialog.askstring(
            "Rename Card", "New name:", initialvalue=entry["name"], parent=self
        )
        if not new_name or new_name == entry["name"]:
            return
        card_library.rename_entry(sel[0], new_name)
        self._log(f"Renamed '{entry['name']}' to '{new_name}'.")
        self._refresh_library_list()

    def on_library_copy_uid(self) -> None:
        sel = self.library_listbox.curselection()
        if not sel:
            return
        entry = self._library[sel[0]]
        self._copy_to_clipboard(entry["uid"])
        self._log(f"Copied UID {entry['uid']} ('{entry['name']}') to clipboard.")

    def on_library_delete(self) -> None:
        sel = self.library_listbox.curselection()
        if not sel:
            return
        entry = self._library[sel[0]]
        if not messagebox.askyesno("Delete", f"Remove '{entry['name']}' from the library?"):
            return
        card_library.delete_entry(sel[0])
        self._refresh_library_list()
        self._log(f"Deleted '{entry['name']}' from the library.")

    def on_library_export(self) -> None:
        if not self._library:
            messagebox.showinfo("Export Library", "The library is empty -- nothing to export.")
            return
        dest = filedialog.asksaveasfilename(
            title="Export Card Library",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            initialfile="card_library_export.json",
        )
        if not dest:
            return
        count = card_library.export_library(dest)
        self._log(f"Exported {count} card(s) to {dest}")
        messagebox.showinfo("Export Library", f"Exported {count} card(s) to:\n{dest}")

    def on_library_import(self) -> None:
        src = filedialog.askopenfilename(
            title="Import Card Library",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not src:
            return
        count = card_library.import_library(src)
        if count:
            self._log(f"Imported {count} card(s) from {src}")
            self._refresh_library_list()
        else:
            messagebox.showwarning("Import Library", "No valid cards were found in that file.")

    def on_library_export_csv(self) -> None:
        if not self._library:
            messagebox.showinfo("Export CSV", "The library is empty -- nothing to export.")
            return
        dest = filedialog.asksaveasfilename(
            title="Export Library as CSV",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialfile="card_library.csv",
        )
        if not dest:
            return
        count = card_library.export_csv(dest)
        self._log(f"Exported {count} card(s) to {dest}")
        messagebox.showinfo("Export CSV", f"Exported {count} card(s) to:\n{dest}")

    def on_library_print_labels(self) -> None:
        html = card_library.render_labels_html(title="NFC Reader Tool -- Card Library")
        dest = os.path.join(
            os.environ.get("TEMP", "."), "nfc_reader_tool_labels.html"
        )
        with open(dest, "w", encoding="utf-8") as f:
            f.write(html)
        webbrowser.open(f"file://{dest}")
        self._log(f"Opened a print-friendly label sheet: {dest}")

    def on_clear(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _on_window_close(self) -> None:
        try:
            self._settings["dark_mode"] = self.dark_mode_var.get()
            self._settings["geometry"] = self.geometry()
            app_settings.save_settings(self._settings)
        except Exception:
            pass
        self.destroy()

    def destroy(self) -> None:
        self._watch_stop.set()
        self._batch_stop.set()
        self._tray.stop()
        if self._reader is not None:
            self._reader.close()
        super().destroy()


def main() -> None:
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
