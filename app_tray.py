"""Optional system tray icon: lets the window be minimized to the tray
instead of the taskbar, and can pop a notification when a card is detected
during Live Watch. Built on pystray + Pillow (both already a dependency for
the app's own .ico). Entirely optional -- if pystray/Pillow aren't
available for some reason, the app just skips tray support silently."""
from __future__ import annotations

import threading

try:
    import pystray
    from PIL import Image

    TRAY_AVAILABLE = True
except ImportError:
    TRAY_AVAILABLE = False


class AppTray:
    def __init__(self, icon_path: str, on_show, on_quit) -> None:
        self._icon = None
        self._icon_path = icon_path
        self._on_show = on_show
        self._on_quit = on_quit
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not TRAY_AVAILABLE or self._icon is not None:
            return
        try:
            image = Image.open(self._icon_path)
        except Exception:
            image = Image.new("RGB", (32, 32), "#2563eb")
        menu = pystray.Menu(
            pystray.MenuItem("Show", lambda: self._on_show(), default=True),
            pystray.MenuItem("Quit", lambda: self._on_quit()),
        )
        self._icon = pystray.Icon("nfc_reader_tool", image, "NFC Reader Tool", menu)
        self._thread = threading.Thread(target=self._icon.run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None

    def notify(self, title: str, message: str) -> None:
        if self._icon is not None:
            try:
                self._icon.notify(message, title)
            except Exception:
                pass
