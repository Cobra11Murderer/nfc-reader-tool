"""
Low-level protocol driver for the "CYBDZKJ-BSJ / TCC-TSY-TBY" USB NFC reader/programmer
(sold as nfctools / NFC-X / NFC ultra, USB VID:PID 0483:4343).

This protocol was reverse-engineered entirely from USB captures of the
vendor's own Cyb_Nfctool.exe talking to the device (Wireshark + USBPcap) --
the vendor exe itself was never decompiled or executed by this tooling.
Implements: ping/info, card detection, reading a sector/block with a given
key, writing block 0 (UID), and a MIFARE Classic 1K erase/format routine.

Frame format (both directions), sent as 64-byte HID reports on interface 1
(usage page 0xFF00, report id 0):

    offset  size  meaning
    0       2     magic, always 55 00
    2       1     command byte
    3       1     reserved, always 00
    4       1     LEN = number of payload bytes that follow
    5       LEN   payload
    5+LEN   1     checksum       = (0xFF ^ XOR_of_payload_bytes) & 0xFF
    6+LEN   1     checksum_xor   = XOR_of_payload_bytes
    ...           zero padding out to 64 bytes

If LEN + 7 > 64, the payload spills into additional 64-byte reports with no
header -- just raw continuation bytes, followed eventually by the 2 checksum
bytes, then zero padding. This module hides that detail.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Optional

import hid

import device_config

VENDOR_ID, PRODUCT_ID = device_config.load_vid_pid(0x0483, 0x4343)
REPORT_LEN = 64

CMD_PING = 0x51
CMD_GET_INFO = 0x54
CMD_GET_CARD_INFO = 0x69
CMD_READ_SECTOR = 0x83
CMD_READ_BLOCK = 0x6C
CMD_WRITE_BLOCK = 0x6A

# Default MIFARE Classic factory key, used for both Key A and Key B unless a
# card is known to use a different key.
DEFAULT_KEY = bytes([0xFF] * 6)
ZERO_KEY = bytes([0x00] * 6)

# Exact 18-byte parameter blob the vendor app sends with CMD_READ_SECTOR to
# read a sector using the MIFARE Classic default factory key (FF FF FF FF FF FF
# for both Key A and Key B). Captured verbatim; the surrounding bytes' exact
# field meaning (sector index / key-type flags) was not needed to reuse it.
DEFAULT_KEY_READ_PARAMS = bytes.fromhex("0401ffffffff00000000ffffffff78563412")

# The industry-standard MIFARE Classic "transport configuration" sector
# trailer: Key A = FF FF FF FF FF FF, access bits + GPB = FF 07 80 69,
# Key B = FF FF FF FF FF FF. Confirmed by capturing the vendor app's own
# "Clear the card" button writing exactly this to every sector trailer.
DEFAULT_SECTOR_TRAILER = bytes.fromhex("ffffffffffff") + bytes.fromhex("ff078069") + bytes.fromhex("ffffffffffff")

MIFARE_1K_SECTOR_COUNT = 16
BLOCKS_PER_SECTOR = 4

# A small dictionary of MIFARE Classic keys seen in the wild (transport
# default plus several widely-published "common" keys used by access-control
# vendors). Tried in order when probing a sector whose key isn't known, so a
# card using one of these doesn't need its key supplied by hand. This is
# standard, publicly documented information about the MIFARE Classic format,
# not anything extracted from the vendor tool.
COMMON_KEYS = [
    DEFAULT_KEY,
    ZERO_KEY,
    bytes.fromhex("a0a1a2a3a4a5"),
    bytes.fromhex("b0b1b2b3b4b5"),
    bytes.fromhex("4d3a99c351dd"),
    bytes.fromhex("1a982c7e459a"),
    bytes.fromhex("aabbccddeeff"),
    bytes.fromhex("000000000000"),
    bytes.fromhex("d3f7d3f7d3f7"),
    bytes.fromhex("714c5c886e97"),
]


class NfcDeviceError(RuntimeError):
    pass


def _xor_all(data: bytes) -> int:
    x = 0
    for b in data:
        x ^= b
    return x


def build_frame(cmd: int, payload: bytes = b"") -> bytes:
    if len(payload) > 250:
        raise ValueError("payload too long")
    xo = _xor_all(payload)
    trailer = bytes([(0xFF ^ xo) & 0xFF, xo])
    body = bytes([0x55, 0x00, cmd, 0x00, len(payload)]) + payload + trailer
    return body


@dataclass
class Frame:
    cmd: int
    payload: bytes
    checksum_ok: bool


def _write_reports(d: "hid.device", body: bytes) -> None:
    # Report id 0 -> hidapi wants a leading 0x00 byte before the 64 data bytes.
    offset = 0
    first = True
    while offset < len(body) or first:
        chunk = body[offset : offset + REPORT_LEN]
        chunk = chunk + b"\x00" * (REPORT_LEN - len(chunk))
        d.write(b"\x00" + chunk)
        offset += REPORT_LEN
        first = False
        if offset >= len(body):
            break


def _read_reports(d: "hid.device", declared_len: int, timeout_s: float = 1.5) -> bytes:
    """Read however many 64-byte reports are needed to get declared_len payload
    bytes plus the 2 trailing checksum bytes, per the framing above."""
    needed_total = declared_len + 2  # payload + checksum pair
    collected = b""
    first = True
    deadline = time.time() + timeout_s
    while len(collected) < needed_total:
        if time.time() > deadline:
            raise NfcDeviceError(
                f"timed out waiting for device reply (got {len(collected)}/{needed_total} bytes)"
            )
        r = d.read(REPORT_LEN, timeout_ms=200)
        if not r:
            continue
        r = bytes(r)
        if first:
            # first report: 5-byte header then payload/trailer bytes
            collected += r[5:]
            first = False
        else:
            collected += r
    return collected[:needed_total]


class NfcReader:
    """Talks to the CYBDZKJ-BSJ reader. Use as a context manager."""

    def __init__(self) -> None:
        self._dev: Optional["hid.device"] = None

    def __enter__(self) -> "NfcReader":
        self.open()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def open(self) -> None:
        d = hid.device()
        try:
            d.open(VENDOR_ID, PRODUCT_ID)
        except OSError as e:
            raise NfcDeviceError(
                "Could not open the reader. Make sure it is plugged in, that "
                "no other program (including the vendor's own tool) has it "
                "open, and that it is not passed through to a VM."
            ) from e
        d.set_nonblocking(False)
        self._dev = d
        self._drain_stale_reports()

    def close(self) -> None:
        if self._dev is not None:
            try:
                self._dev.close()
            finally:
                self._dev = None

    @property
    def is_open(self) -> bool:
        return self._dev is not None

    def _drain_stale_reports(self, max_reports: int = 64) -> None:
        """Discards any reports already sitting in the OS's HID input queue
        before we send a new command. Without this, a leftover report from
        an earlier transaction (e.g. a duplicate/extra report the device
        sent, or a reply we didn't fully consume) can get picked up as the
        reply to a *later* command, silently desyncing every read after
        that point -- this was observed causing a write's "verify" read to
        return stale data and falsely report success."""
        assert self._dev is not None
        for _ in range(max_reports):
            # NOTE: timeout_ms=0 blocks forever on this hidapi binding, it is
            # NOT a non-blocking poll -- use a short positive timeout instead.
            r = self._dev.read(REPORT_LEN, timeout_ms=15)
            if not r:
                break

    def _transact(self, cmd: int, payload: bytes = b"", _retries: int = 2) -> Frame:
        if self._dev is None:
            raise NfcDeviceError("device not open")
        self._drain_stale_reports()
        frame = build_frame(cmd, payload)
        _write_reports(self._dev, frame)
        # First report of the reply always carries its own 5-byte header,
        # which tells us how many payload bytes to expect.
        first_report = bytes(self._dev.read(REPORT_LEN, timeout_ms=2000))
        if len(first_report) < 5 or first_report[0:2] != b"\x55\x00":
            raise NfcDeviceError(f"unexpected reply header: {first_report[:8].hex()}")
        reply_cmd = first_report[2]
        if reply_cmd != cmd:
            # We got a reply to a DIFFERENT command than the one we just
            # sent -- a desync, most likely a stale report that slipped in
            # after our drain. Drain again and retry the whole transaction
            # rather than silently returning the wrong data.
            if _retries > 0:
                self._drain_stale_reports()
                return self._transact(cmd, payload, _retries=_retries - 1)
            raise NfcDeviceError(
                f"reply desync: expected reply to cmd 0x{cmd:02x}, got 0x{reply_cmd:02x}"
            )
        reply_len = first_report[4]
        rest = first_report[5:]
        needed = reply_len + 2
        if len(rest) < needed:
            more = self._read_more(needed - len(rest))
            rest += more
        payload_out = rest[:reply_len]
        trailer = rest[reply_len : reply_len + 2]
        xo = _xor_all(payload_out)
        ok = trailer == bytes([(0xFF ^ xo) & 0xFF, xo])
        return Frame(cmd=reply_cmd, payload=payload_out, checksum_ok=ok)

    def _read_more(self, n: int, timeout_s: float = 1.5) -> bytes:
        assert self._dev is not None
        collected = b""
        deadline = time.time() + timeout_s
        while len(collected) < n:
            if time.time() > deadline:
                raise NfcDeviceError("timed out waiting for continuation data")
            r = self._dev.read(REPORT_LEN, timeout_ms=200)
            if r:
                collected += bytes(r)
        return collected[:n]

    # ---- high-level operations -------------------------------------------------

    def ping(self, value: int = 0x00) -> bool:
        """Sends one byte, expects it echoed back. Returns True if the device
        responded correctly (i.e. it is present and talking)."""
        reply = self._transact(CMD_PING, bytes([value & 0xFF]))
        return reply.checksum_ok and reply.payload == bytes([value & 0xFF])

    def get_firmware_info(self) -> str:
        reply = self._transact(CMD_GET_INFO, b"\x00")
        if not reply.checksum_ok:
            raise NfcDeviceError("bad checksum in get_firmware_info reply")
        text = reply.payload.split(b"\x00", 1)[0].decode("ascii", errors="replace")
        return text

    def get_card_info(self) -> Optional[bytes]:
        """Returns the raw card-info payload if a high-frequency card is on the
        reader, or None if no card is detected. Caller can parse the UID out
        of it with parse_card_info()."""
        reply = self._transact(CMD_GET_CARD_INFO, b"")
        if not reply.checksum_ok:
            raise NfcDeviceError("bad checksum in get_card_info reply")
        if not reply.payload or reply.payload[0] == 0:
            return None
        return reply.payload

    def read_sector0_default_key(self) -> Optional[bytes]:
        """Attempts to read the card's first sector (4 blocks, 64 bytes) using
        the MIFARE Classic default factory key FF FF FF FF FF FF for both Key A
        and Key B. Works only on cards that still use that default key (most
        blank/unconfigured MIFARE Classic cards). Returns None on failure."""
        reply = self._transact(CMD_READ_SECTOR, DEFAULT_KEY_READ_PARAMS)
        if not reply.checksum_ok:
            return None
        if len(reply.payload) < 16 or all(b == 0 for b in reply.payload):
            return None
        return reply.payload

    # ---- block-level read/write (used for UID/"card number" cloning) ----------

    def read_block0(self, key_a: bytes = DEFAULT_KEY, key_b: bytes = DEFAULT_KEY) -> Optional[bytes]:
        """Reads the raw 16 bytes of block 0 (UID + BCC + SAK + ATQA + the
        card's manufacturer bytes) using the given keys (default: the MIFARE
        Classic factory default FF FF FF FF FF FF for both). Returns None on
        failure (e.g. no card present, or wrong key)."""
        if len(key_a) != 6 or len(key_b) != 6:
            raise ValueError("keys must be 6 bytes each")
        payload = bytes([0x00, 0x01, 0x01]) + key_a + key_b
        reply = self._transact(CMD_READ_BLOCK, payload)
        if not reply.checksum_ok or len(reply.payload) < 4 + 16:
            return None
        status = reply.payload[:4]
        if status[-1] not in (0x00, 0x01):
            pass  # status meaning not fully confirmed; fall through to data check
        block = reply.payload[4:20]
        if all(b == 0 for b in block):
            return None
        return block

    def write_block0(
        self, new_block: bytes, key_a: bytes = DEFAULT_KEY, key_b: bytes = DEFAULT_KEY
    ) -> bool:
        """Writes 16 raw bytes to block 0 of the card currently on the reader.

        This is the operation the vendor tool calls "Write Card Number" / card
        duplication: it only succeeds on special rewritable "magic" cards
        (sold as UID / CUID / FUID / UFUID cards) whose block 0 is unlocked.
        A normal card's block 0 is locked in hardware and will reject this
        (silently -- the device ACKs the command either way, so success is
        judged here by reading the block back, never by the ACK alone).

        Different magic-card chips need different unlock methods. Confirmed
        on real hardware: some only accept keytype=1 with the given keys
        (and on at least one such chip, bytes 0-1 of the result always come
        out as FF 00 regardless of what was sent -- a firmware quirk, not a
        choice made here); others ignore keytype=1 entirely (ACK the command
        but genuinely write nothing) and only accept the keytype=2 backdoor
        method (all-zero keys, ignores the card's real current key), which
        on THAT chip writes bytes 0-1 faithfully with no forcing. This method
        tries the backdoor approach first, then falls back to the given keys,
        accepting whichever one actually changes bytes 2-15 (the region every
        chip seen so far writes faithfully either way).

        Use responsibly: only write cards you own or are authorized to copy.
        """
        if len(new_block) != 16:
            raise ValueError("new_block must be exactly 16 bytes")
        if len(key_a) != 6 or len(key_b) != 6:
            raise ValueError("keys must be 6 bytes each")
        attempts = [(ZERO_KEY, ZERO_KEY, 2), (key_a, key_b, 1)]
        for ka, kb, keytype in attempts:
            payload = bytes([0x00, 0x01, keytype]) + ka + kb + new_block
            reply = self._transact(CMD_WRITE_BLOCK, payload)
            if not reply.checksum_ok:
                continue
            time.sleep(0.1)
            verify = self.read_block0()
            if verify is not None and verify[2:16] == new_block[2:16]:
                return True
        return False

    def reset_to_blank_uid(self) -> Optional[bytes]:
        """Gives the card on the reader a fresh UID (always FF 00 xx xx --
        see make_blank_block0 for why), 'un-cloning' it.

        Only resets block 0 (UID/BCC/manufacturer bytes); it does not touch
        sector keys or data blocks -- see the tool's notes on why a full
        memory erase isn't implemented yet. Returns the new block-0 bytes on
        success, or None on failure.
        """
        current = self.read_block0()
        if current is None:
            return None
        new_block = make_blank_block0(current)
        if not self.write_block0(new_block):
            return None
        time.sleep(0.15)  # let the card/firmware settle before re-reading
        verify = self.read_block0()
        if verify != new_block:
            return None
        return verify

    # ---- multi-block read/write (used for erase/format) -----------------------

    def _read_blocks(
        self, start_block: int, count: int, key_a: bytes = ZERO_KEY, key_b: bytes = ZERO_KEY,
        keytype: int = 2,
    ) -> Optional[bytes]:
        """Reads `count` consecutive 16-byte blocks starting at start_block.
        Default keytype=2 with all-zero keys is the "backdoor" access mode
        captured from the vendor app's own Clear-card routine -- it ignores
        whatever key the sector actually has, unlike keytype=1 which needs
        the right key. Returns count*16 bytes, or None on failure."""
        payload = bytes([start_block & 0xFF, count & 0xFF, keytype & 0xFF]) + key_a + key_b
        reply = self._transact(CMD_READ_BLOCK, payload)
        want = 4 + count * 16
        if not reply.checksum_ok or len(reply.payload) < want:
            return None
        data = reply.payload[4:want]
        return data

    def _write_blocks(
        self, start_block: int, data: bytes, key_a: bytes = ZERO_KEY, key_b: bytes = ZERO_KEY,
        keytype: int = 2,
    ) -> bytes:
        """Writes `len(data)//16` consecutive blocks starting at start_block.
        Returns the raw 4-byte status the device replied with -- its exact
        meaning varies by block count (confirmed 00000000 = success for a
        single block, but 0000000f for a successful 4-block write), so
        callers should verify success by reading the data back rather than
        trusting this value."""
        if len(data) % 16 != 0:
            raise ValueError("data must be a whole number of 16-byte blocks")
        count = len(data) // 16
        payload = bytes([start_block & 0xFF, count & 0xFF, keytype & 0xFF]) + key_a + key_b + data
        reply = self._transact(CMD_WRITE_BLOCK, payload)
        return reply.payload

    def erase_mifare_classic_1k(self, progress=None) -> dict:
        """Resets a MIFARE Classic 1K card to its factory/blank state:
        zeroes every data block and restores every sector trailer to the
        standard default (DEFAULT_SECTOR_TRAILER), using the backdoor
        (keytype=2) access mode so it works regardless of the sectors'
        current keys. Block 0 (UID + manufacturer bytes) is left untouched --
        use reset_to_blank_uid() separately if you also want a new UID.

        Only MIFARE Classic 1K (16 sectors x 4 blocks) is supported; this
        will not correctly clear a 4K card's larger sectors (32+).

        `progress`, if given, is called as progress(sector_index, ok: bool)
        after each sector so a caller can show live progress.

        Returns {"ok": bool, "sectors_ok": [...], "sectors_failed": [...]}.
        Every sector is attempted even if an earlier one fails.
        """
        sectors_ok = []
        sectors_failed = []
        for sector in range(MIFARE_1K_SECTOR_COUNT):
            start_block = sector * BLOCKS_PER_SECTOR
            if sector == 0:
                current = self.read_block0()
                block0 = current if current is not None else bytes(16)
            else:
                block0 = bytes(16)
            new_data = block0 + bytes(16) + bytes(16) + DEFAULT_SECTOR_TRAILER
            self._write_blocks(start_block, new_data)
            time.sleep(0.05)
            readback = self._read_blocks(start_block, BLOCKS_PER_SECTOR)
            ok = readback == new_data
            (sectors_ok if ok else sectors_failed).append(sector)
            if progress is not None:
                progress(sector, ok)
        return {"ok": not sectors_failed, "sectors_ok": sectors_ok, "sectors_failed": sectors_failed}

    # ---- full-card dump / restore / key discovery ------------------------------

    def find_sector_key(self, sector: int, keys: list[bytes] | None = None) -> Optional[bytes]:
        """Tries each key in `keys` (default COMMON_KEYS) as Key A for the
        given sector's trailer block, authenticating with keytype=1 (normal
        access, unlike the keytype=2 backdoor used elsewhere in this module).
        Returns the first key that successfully reads the trailer block, or
        None if none of them worked."""
        keys = keys or COMMON_KEYS
        trailer_block = sector * BLOCKS_PER_SECTOR + (BLOCKS_PER_SECTOR - 1)
        for key in keys:
            data = self._read_blocks(trailer_block, 1, key_a=key, key_b=key, keytype=1)
            if data is not None and len(data) == 16:
                return key
        return None

    def dump_card_1k(self, keys: list[bytes] | None = None, progress=None) -> dict:
        """Reads every block of a MIFARE Classic 1K card (16 sectors x 4
        blocks = 64 blocks), trying the backdoor (keytype=2, all-zero keys)
        first for each sector and falling back to a key-dictionary search
        (find_sector_key) when that fails.

        `progress`, if given, is called as progress(sector_index, ok: bool,
        key_used: bytes | None) after each sector.

        Returns {"ok": bool, "sectors": {idx: {"blocks": bytes64, "key": bytes|None}},
        "sectors_failed": [...]}. A sector that could not be read at all is
        omitted from "sectors" and listed in "sectors_failed"."""
        sectors: dict[int, dict] = {}
        sectors_failed: list[int] = []
        for sector in range(MIFARE_1K_SECTOR_COUNT):
            start_block = sector * BLOCKS_PER_SECTOR
            data = self._read_blocks(start_block, BLOCKS_PER_SECTOR)
            key_used: Optional[bytes] = ZERO_KEY if data is not None else None
            if data is None:
                key_used = self.find_sector_key(sector)
                if key_used is not None:
                    data = self._read_blocks(start_block, BLOCKS_PER_SECTOR, key_a=key_used, key_b=key_used, keytype=1)
            ok = data is not None and len(data) == BLOCKS_PER_SECTOR * 16
            if ok:
                sectors[sector] = {"blocks": data, "key": key_used}
            else:
                sectors_failed.append(sector)
            if progress is not None:
                progress(sector, ok, key_used)
        return {"ok": not sectors_failed, "sectors": sectors, "sectors_failed": sectors_failed}

    def restore_card_1k(self, sectors: dict[int, dict], progress=None) -> dict:
        """Writes back a dump produced by dump_card_1k(). Block 0 (inside
        sector 0) is skipped if the destination card's UID differs, since a
        magic card's block 0 is written via write_block0() (which has its
        own keytype fallback/verification) -- this only restores sectors'
        data blocks and trailers. Returns the same shape as erase_mifare_classic_1k."""
        sectors_ok: list[int] = []
        sectors_failed: list[int] = []
        for sector in sorted(sectors):
            entry = sectors[sector]
            start_block = sector * BLOCKS_PER_SECTOR
            data = entry["blocks"]
            if sector == 0:
                current = self.read_block0()
                if current is not None:
                    data = current + data[16:]
            self._write_blocks(start_block, data)
            time.sleep(0.05)
            readback = self._read_blocks(start_block, BLOCKS_PER_SECTOR)
            ok = readback == data
            (sectors_ok if ok else sectors_failed).append(sector)
            if progress is not None:
                progress(sector, ok)
        return {"ok": not sectors_failed, "sectors_ok": sectors_ok, "sectors_failed": sectors_failed}


def make_blank_block0(current_block: bytes) -> bytes:
    """Builds a fresh block-0 for 'resetting' a card: a new UID with a
    correctly computed BCC, keeping the existing SAK/ATQA (card-type bytes)
    and zeroing the manufacturer bytes. SAK/ATQA are left alone rather than
    guessed, since they describe the physical chip and changing them could
    make the card misbehave in some readers.

    Note: on this reader+card combination, bytes 0-1 of block 0 are forced by
    the device's own firmware to FF 00 no matter what is written there -- a
    confirmed hardware/firmware limitation, not a choice made here. This
    function sets them to FF 00 itself so the intended and actual results
    agree, and randomizes only UID bytes 2-3 (giving 65536 possible fresh
    UIDs, still more than enough to 'un-clone' a card)."""
    if len(current_block) != 16:
        raise ValueError("current_block must be 16 bytes")
    sak_atqa = current_block[5:8]
    uid = bytes([0xFF, 0x00]) + os.urandom(2)
    bcc = 0
    for b in uid:
        bcc ^= b
    manufacturer = bytes(8)  # zeroed out
    return uid + bytes([bcc]) + sak_atqa + manufacturer


def parse_card_info(raw: bytes) -> dict:
    """Best-effort parse of the CMD_GET_CARD_INFO payload. Field widths beyond
    the UID were inferred from a single capture and may not be exact for every
    card type; treat 'type_guess' as informational only."""
    out: dict = {"raw": raw.hex()}
    if len(raw) >= 6:
        uid = raw[2:6]
        out["uid"] = uid[::-1].hex().upper()  # observed little-endian
    sak = None
    for b in raw:
        if b in (0x08, 0x18, 0x00, 0x20):
            sak = b
    if sak == 0x08:
        out["type_guess"] = "MIFARE Classic 1K (SAK 0x08)"
    elif sak == 0x18:
        out["type_guess"] = "MIFARE Classic 4K (SAK 0x18)"
    elif sak == 0x00:
        out["type_guess"] = "MIFARE Ultralight / NTAG (SAK 0x00)"
    else:
        out["type_guess"] = "Unknown (see raw bytes)"
    return out
