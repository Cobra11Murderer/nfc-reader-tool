# NFC Reader Tool

[![Donate](https://img.shields.io/badge/Donate-PayPal-blue.svg?logo=paypal)](https://www.paypal.com/donate/?business=XVM2FPJGKNFW6&no_recurring=0&item_name=Thank+you+for+your+support.+This+will+inspire+me+to+continue+working+to+add+more+programs+and+features&currency_code=USD)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A clean, English, straightforward Windows GUI for a cheap Chinese USB NFC
reader/programmer (sold as **nfctools** / **NFC-X** / **NFC ultra**, USB
`VID_0483:PID_4343`, manufacturer string `CYBDZKJ-BSJ`). The vendor's own
software is Chinese-only and packed with Enigma Protector, so its USB
protocol was reverse-engineered from scratch by capturing real traffic
between that app and the device (Wireshark + USBPcap) — **the vendor
executable itself was never decompiled or run by any code in this repo.**

![Read & Clone tab, dark mode](screenshots/shot_dark_readclone.png)

## Features

- **Read** a card's UID, a SAK/ATQA-based type guess, and (with the default
  factory key) a full sector-0 dump.
- **Clone a UID** from a source card onto a blank/writable "magic" card
  (UID / CUID / FUID / UFUID) — normal cards reject the write, which is
  itself a safety backstop against writing cards you shouldn't.
- **Reset a card to a fresh blank UID**, or **write a specific UID** by hand.
- **Erase / format** a MIFARE Classic 1K card: zeroes every data block and
  resets every sector key back to the industry-standard default
  (`FF FF FF FF FF FF`), using backdoor access so it works regardless of
  the card's current keys. Requires typing `ERASE` to confirm.
- **Card library**: save/restore/rename/delete named card identities to a
  local file, with export/import for backup or moving to another PC.
- **Live Watch**: a background loop that logs a card's UID the moment it's
  placed on or removed from the reader, no clicking required.
- Tabbed UI (Read & Clone / Card Library / Log), dark mode, a persistent
  result banner, confirm-before-write dialogs on every destructive action,
  and a timestamped log.

| Card Library tab | Light mode |
|---|---|
| ![Card library](screenshots/shot_dark_library.png) | ![Light mode](screenshots/shot_light_readclone.png) |

## ⚠️ Use responsibly

Cloning or erasing a card only works on cards *designed* to be rewritten
(blank "magic" cards). The same capability that lets you duplicate your own
key fob also works on someone else's access credential — **only read,
clone, or erase cards you own or have explicit permission to copy.**
Duplicating an access-control credential you aren't authorized to copy
(a building fob, a transit pass, etc.) may be illegal where you live.

## Requirements

- Windows, with the reader plugged in (shows up as a composite USB device:
  a decoy mass-storage drive + a vendor HID interface).
- To run from source: Python 3.11+, `pip install -r requirements.txt`.
- To just use it: grab the built `.exe` (see **Build** below) — no Python
  needed.

## Running from source

```bash
pip install -r requirements.txt
python nfc_gui.py
```

A command-line smoke test is also included:

```bash
python nfc_cli.py info   # ping + firmware version
python nfc_cli.py read   # read whatever card is on the reader
```

## Install

Grab the latest from [**Releases**](../../releases/latest):
- **`NFC-Reader-Tool-Setup.exe`** — a proper installer (Start Menu + optional
  desktop shortcut, clean uninstall, no admin rights needed).
- **`NFC Reader Tool.exe`** — the bare portable build, no installation.

## Build it yourself

**Portable .exe:**
```bash
pyinstaller --onefile --windowed --name "NFC Reader Tool" --icon app_icon.ico --add-data "app_icon.ico;." --distpath dist --workpath build nfc_gui.py
```

Produces a single ~11 MB `dist/NFC Reader Tool.exe` with no Python
dependency — `hidapi`'s compiled extension ships self-contained, no extra
DLL needed. The exe creates `card_library.json` and `app_settings.json`
next to itself the first time those features are used, so keep it in a
writable folder.

**Installer** (needs the portable .exe built first, and
[Inno Setup](https://jrsoftware.org/isinfo.php)):
```bash
ISCC.exe installer.iss
```
Produces `installer_output/NFC-Reader-Tool-Setup.exe`.

## The reverse-engineered protocol

64-byte HID reports (usage page `0xFF00`), same framing both directions:

```
55 00 | CMD(1) | 00 | LEN(1) | <LEN bytes payload> | checksum(2) | zero padding
checksum = [ (0xFF ^ XOR_of_payload), XOR_of_payload ]
```

Payloads longer than ~59 bytes spill into additional 64-byte reports with
no new header — just raw continuation bytes.

| Command | Meaning |
|---|---|
| `0x51` | Ping / echo |
| `0x54` | Get firmware info (returns ASCII, e.g. `H00S07`) |
| `0x69` | Get card info (UID + type bytes) |
| `0x83` | Read a MIFARE sector (fixed default-key param blob) |
| `0x6C` | Read block(s) — `[startBlock][count][keytype] + KeyA(6) + KeyB(6)` |
| `0x6A` | Write block(s) — same header + `count*16` bytes of new data |

Two `keytype` values are real and behave very differently depending on the
physical card's chip:

- `keytype=1` + a real key (this tool defaults to `FF FF FF FF FF FF`) —
  "normal" authenticated access.
- `keytype=2` + **all-zero keys** — a backdoor mode that ignores whatever
  key the sector actually has. Captured straight from the vendor app's own
  "Clear the card" button.

Different magic cards need different methods: one tested card only accepted
`keytype=1` (and forced the result's first two UID bytes to `FF 00` no
matter what was sent); another ACK'd `keytype=1` writes without changing
anything, and only actually wrote data via `keytype=2`. `write_block0()`
tries the backdoor method first and falls back automatically, verifying
success by reading the block back rather than trusting the device's ACK
(which was seen lying about a no-op write).

See `nfc_protocol.py` for the full annotated implementation.

## Known limitations

- Only MIFARE Classic / magic-card UID flows are implemented. NTAG,
  Ultralight, and 125 kHz LF cards (all mentioned in the vendor's manual)
  are untouched — no tag of those types was available to capture against.
- Erase/format only supports MIFARE Classic **1K** (16 sectors × 4 blocks).
  4K cards' larger sectors (32+, 16 blocks each) aren't handled.
- Writing arbitrary data blocks outside of block 0 or the erase routine is
  unverified — reading non-zero block indices returned synthetic/echoed
  data rather than real memory in earlier testing on at least one card.

## Project layout

```
nfc_protocol.py   Low-level HID protocol driver (reads, writes, erase)
nfc_gui.py        Tkinter GUI
card_library.py   JSON-backed save/restore/export/import of card identities
app_settings.py   Persisted dark-mode + window-geometry settings
nfc_cli.py        Minimal CLI smoke test
app_icon.ico       App icon (generated with Pillow)
screenshots/      README screenshots
```
