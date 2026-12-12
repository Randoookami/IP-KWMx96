#!/usr/bin/env python3
"""Bench-only extension of the verified x96kvm keyboard gadget."""
import argparse
from pathlib import Path
import os
import sys
import time

ROOT = Path("/sys/kernel/config/usb_gadget")
G = ROOT / "x96kvm"
CFG = G / "configs/c.1"
UDC = "c9100000.usb"
ROLE = Path("/sys/class/usb_role/d0078080.usb-role-switch/role")
STATE = Path("/sys/class/udc") / UDC / "state"

# 4-byte relative mouse: buttons, signed dx, dy, wheel.
REL = bytes.fromhex("""
05 01 09 02 a1 01 09 01 a1 00
05 09 19 01 29 03 15 00 25 01 95 03 75 01 81 02
95 01 75 05 81 03
05 01 09 30 09 31 09 38 15 81 25 7f 75 08 95 03 81 06
c0 c0
""")
# 6-byte absolute mouse: buttons, little-endian X/Y (0..32767), signed wheel.
ABS = bytes.fromhex("""
05 01 09 02 a1 01 09 01 a1 00
05 09 19 01 29 03 15 00 25 01 95 03 75 01 81 02
95 01 75 05 81 03
05 01 09 30 09 31 15 00 26 ff 7f 75 10 95 02 81 02
09 38 15 81 25 7f 75 08 95 01 81 06
c0 c0
""")
MICE = (
    ("hid.rel", 1, 2, 4, REL),
    ("hid.abs", 0, 0, 6, ABS),
)

def read(path):
    return path.read_text().strip()

def put(path, value):
    path.write_text(str(value) + "\n")

def nodes():
    return {p.name for p in Path("/dev").glob("hidg[0-9]*")}

def preflight():
    if os.geteuid() != 0:
        raise RuntimeError("Run as root")
    if read(ROLE) != "device":
        raise RuntimeError("USB role must already be device; use documented procedure")
    if not (G / "functions/hid.usb0").is_dir() or not (CFG / "hid.usb0").is_symlink():
        raise RuntimeError("Expected original keyboard gadget not found")
    if read(G / "UDC") not in ("", UDC):
        raise RuntimeError("Unexpected UDC binding")
    allowed = {"hid.usb0", "hid.rel", "hid.abs"}
    if {p.name for p in (G / "functions").iterdir()} - allowed:
        raise RuntimeError("Unknown gadget functions: refusing changes")
    if {p.name for p in ROOT.iterdir()} != {"x96kvm"}:
        raise RuntimeError("Other gadget present: refusing to assume HID node mapping")
    if {p.name for p in CFG.iterdir() if p.is_symlink()} - allowed:
        raise RuntimeError("Unknown links in configuration")

def unbind():
    if read(G / "UDC"):
        put(G / "UDC", "")

def restore():
    unbind()
    for name, *_ in reversed(MICE):
        link = CFG / name
        if link.is_symlink():
            link.unlink()
        path = G / "functions" / name
        if path.exists():
            path.rmdir()
    put(G / "bcdDevice", "0x0100")
    put(G / "UDC", UDC)
    print("Original keyboard restored")

def add_mouse(name, subclass, protocol, length, descriptor):
    path = G / "functions" / name
    path.mkdir()
    put(path / "subclass", subclass)
    put(path / "protocol", protocol)
    put(path / "report_length", length)
    # Mouse functions only need interrupt IN; save OUT endpoints.
    if not (path / "no_out_endpoint").exists():
        raise RuntimeError("Kernel lacks no_out_endpoint")
    put(path / "no_out_endpoint", 1)
    (path / "report_desc").write_bytes(descriptor)
    (CFG / name).symlink_to(path)

def setup():
    if read(G / "UDC") != UDC or nodes() != {"hidg0"}:
        raise RuntimeError("Expected only bound /dev/hidg0 before setup")
    if {p.name for p in (G / "functions").iterdir()} != {"hid.usb0"}:
        raise RuntimeError("Composite or partial configuration exists; run rollback first")
    if read(G / "bcdDevice").lower() != "0x0100":
        raise RuntimeError("Unexpected device version; refusing to overwrite")
    try:
        unbind()
        for entry in MICE:
            add_mouse(*entry)
        put(G / "bcdDevice", "0x0200")
        put(G / "UDC", UDC)
        for _ in range(30):
            if nodes() == {"hidg0", "hidg1", "hidg2"}:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Expected HID nodes did not appear")
    except (Exception, KeyboardInterrupt):
        print("Setup failed; trying to restore original keyboard", file=sys.stderr)
        try:
            restore()
        except Exception as exc:
            print(f"Rollback failed: {exc}; leave cable unplugged", file=sys.stderr)
        raise
    print("Composite bound; expected node mapping (verify on bench):")
    print("hidg0 keyboard; hidg1 relative mouse; hidg2 absolute mouse")
    print("UDC state:", read(STATE))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("setup", "rollback", "status"))
    args = parser.parse_args()
    preflight()
    if args.action == "setup":
        setup()
    elif args.action == "rollback":
        restore()
    else:
        print("role:", read(ROLE))
        print("UDC:", read(G / "UDC"))
        print("state:", read(STATE))
        print("functions:", ", ".join(sorted(p.name for p in (G / "functions").iterdir())))
        print("nodes:", ", ".join(sorted(nodes())))

if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
