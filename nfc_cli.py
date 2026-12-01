"""Quick command-line smoke test for nfc_protocol.py.

Usage:
    python nfc_cli.py info      -> ping + firmware version
    python nfc_cli.py read      -> read whatever card is on the reader right now
"""
import sys

from nfc_protocol import NfcReader, NfcDeviceError, parse_card_info


def main() -> int:
    action = sys.argv[1] if len(sys.argv) > 1 else "info"
    try:
        with NfcReader() as r:
            alive = r.ping(0x5A)
            print(f"Device present and responding: {alive}")
            fw = r.get_firmware_info()
            print(f"Firmware info string: {fw!r}")

            if action == "read":
                print("Checking for a card on the reader...")
                raw = r.get_card_info()
                if raw is None:
                    print("No card detected. Place a card/tag on the reader and retry.")
                    return 1
                info = parse_card_info(raw)
                print(f"UID: {info.get('uid', '?')}")
                print(f"Type guess: {info.get('type_guess', '?')}")
                print(f"Raw card-info bytes: {info['raw']}")

                sector = r.read_sector0_default_key()
                if sector is None:
                    print("Could not read sector 0 with the default factory key "
                          "(card may use a custom key, or isn't a MIFARE Classic card).")
                else:
                    print("Sector 0 (default key FFFFFFFFFFFF), 4 blocks of 16 bytes:")
                    for i in range(0, len(sector), 16):
                        block = sector[i : i + 16]
                        print(f"  block {i//16}: {block.hex()}")
    except NfcDeviceError as e:
        print(f"Error: {e}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
