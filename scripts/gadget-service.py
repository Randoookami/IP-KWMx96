#!/usr/bin/env python3
"""Prepare the validated X96 composite configuration; no bootloader changes."""
import argparse
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = Path("/sys/kernel/config/usb_gadget")
G = ROOT / "x96kvm"
CFG = G / "configs/c.1"
MEDIA_NAME = "mass_storage.media"
MEDIA = G / "functions" / MEDIA_NAME
MEDIA_LINK = CFG / MEDIA_NAME
LUN = MEDIA / "lun.0"
ROLE = Path("/sys/class/usb_role/d0078080.usb-role-switch/role")
UDC = "c9100000.usb"
U = Path("/sys/class/udc") / UDC
VIDEO = Path("/dev/v4l/by-id/usb-MACROSILICON_USB2_Video_20260129-video-index0")
KEY = bytes.fromhex("""
05 01 09 06 a1 01 05 07 19 e0 29 e7 15 00 25 01
75 01 95 08 81 02 95 01 75 08 81 03 95 05 75 01
05 08 19 01 29 05 91 02 95 01 75 03 91 03 95 06
75 08 15 00 25 65 05 07 19 00 29 65 81 00 c0
""")
MICE = runpy.run_path(str(HERE / "composite-hid.py"))["MICE"]
FUNCTIONS = [("hid.usb0", 1, 1, 8, KEY, 0)] + [
    (name, sub, proto, length, desc, 1) for name, sub, proto, length, desc in MICE
]
DEVICE = {"idVendor": "0x1d6b", "idProduct": "0x0104",
          "bcdUSB": "0x0200", "bcdDevice": "0x0200"}
STRINGS = {"serialnumber": "X96KVM001", "manufacturer": "DIY IP-KVM",
           "product": "X96 Mini Keyboard"}

def read(p):
    return p.read_text().strip()

def put(p, value):
    p.write_text(str(value) + "\n")

def wait_for(test, message, seconds=5):
    end = time.monotonic() + seconds
    while not test():
        if time.monotonic() >= end:
            raise RuntimeError(message)
        time.sleep(0.1)

def check(condition, message):
    if not condition:
        raise RuntimeError(message)

def prepare():
    wait_for(lambda: ROLE.exists() and U.exists(), "USB controller not available", 10)
    subprocess.run(["modprobe", "libcomposite"], check=True)
    subprocess.run(["modprobe", "usb_f_hid"], check=True)
    if subprocess.run(["mountpoint", "-q", "/sys/kernel/config"]).returncode:
        subprocess.run(["mount", "-t", "configfs", "none", "/sys/kernel/config"], check=True)
    wait_for(ROOT.is_dir, "USB Gadget ConfigFS missing")
    check(not ({p.name for p in ROOT.iterdir()} - {G.name}),
          "Other USB gadget present; no changes made")

def media_mode():
    flag = read(LUN / "cdrom")
    check(flag in ("0", "1"), "Unexpected Mass Storage cdrom")
    return "cdrom" if flag == "1" else "disk"


def validate(media=False, *, require_empty=True, mode="cdrom"):
    check(mode in ("cdrom", "disk"), "Invalid media mode")
    check(read(ROLE) == "device", "Unexpected USB role")
    check(read(G / "UDC") in ("", UDC), "Unexpected UDC binding")
    check({p.name for p in (G / "configs").iterdir()} == {"c.1"},
          "Unexpected configurations")
    names = {name for name, *_ in FUNCTIONS}
    if media:
        names.add(MEDIA_NAME)
    check({p.name for p in (G / "functions").iterdir()} == names,
          "Unexpected functions; refusing to overwrite")
    check({p.name for p in CFG.iterdir() if p.is_symlink()} == names,
          "Unexpected configuration links")
    for attr, val in DEVICE.items():
        check(int(read(G / attr), 0) == int(val, 0), "Unexpected " + attr)
    for attr, val in STRINGS.items():
        check(read(G / "strings/0x409" / attr) == val, "Unexpected string " + attr)
    check(int(read(CFG / "bmAttributes"), 0) == 0xc0, "Unexpected power attributes")
    check(int(read(CFG / "MaxPower")) == 2, "Unexpected MaxPower")
    check(read(CFG / "strings/0x409/configuration") == "HID Keyboard",
          "Unexpected configuration string")
    for name, sub, proto, length, desc, no_out in FUNCTIONS:
        f = G / "functions" / name
        check((CFG / name).resolve() == f.resolve(), "Invalid link: " + name)
        for attr, val in (("subclass", sub), ("protocol", proto),
                          ("report_length", length), ("no_out_endpoint", no_out)):
            check(int(read(f / attr)) == val, f"{name}: unexpected {attr}")
        check((f / "report_desc").read_bytes() == desc, "Descriptor mismatch: " + name)
    if media:
        check(MEDIA_LINK.resolve() == MEDIA.resolve(), "Invalid Mass Storage link")
        for attr, expected in (("removable", "1"), ("cdrom", "1" if mode == "cdrom" else "0"), ("ro", "1")):
            check(read(LUN / attr) == expected, "Unexpected Mass Storage " + attr)
        if require_empty:
            check(read(LUN / "file") == "", "Unexpected Mass Storage file")
        check({p.name for p in MEDIA.iterdir() if p.is_dir()} == {"lun.0"}, "Unexpected LUN set")

def verify_nodes():
    for i, (name, *_) in enumerate(FUNCTIONS):
        node = Path("/dev") / f"hidg{i}"
        dev = G / "functions" / name / "dev"
        check(dev.exists(), f"{name}: cannot verify HID device number (missing dev attribute)")
        expected = tuple(map(int, read(dev).split(":")))
        wait_for(node.exists, f"{node} missing")
        info = node.stat()
        check(stat.S_ISCHR(info.st_mode), f"{node} is not a character device")
        actual = (os.major(info.st_rdev), os.minor(info.st_rdev))
        check(actual == expected, f"Incorrect HID mapping for {name}: {actual} != {expected}")
    check({p.name for p in Path("/dev").glob("hidg[0-9]*")} == {"hidg0", "hidg1", "hidg2"},
          "Unexpected HID nodes")
    print("Verified: hidg0 keyboard, hidg1 relative, hidg2 absolute", flush=True)

def create():
    check(not list(Path("/dev").glob("hidg[0-9]*")), "HID nodes already exist")
    had_video = VIDEO.exists()
    if read(ROLE) != "device":
        check(read(ROLE) == "host", "Unknown USB role; refusing role change")
        put(ROLE, "device")
        wait_for(lambda: read(ROLE) == "device", "USB role did not switch")
        if had_video:
            wait_for(VIDEO.exists, "Capture card disappeared after role change")
    G.mkdir()
    for attr, val in DEVICE.items():
        put(G / attr, val)
    strings = G / "strings/0x409"
    strings.mkdir()
    for attr, val in STRINGS.items():
        put(strings / attr, val)
    CFG.mkdir()
    (CFG / "strings/0x409").mkdir()
    put(CFG / "strings/0x409/configuration", "HID Keyboard")
    put(CFG / "bmAttributes", "0xc0")
    put(CFG / "MaxPower", 2)
    for name, sub, proto, length, desc, no_out in FUNCTIONS:
        f = G / "functions" / name
        f.mkdir()
        for attr, val in (("subclass", sub), ("protocol", proto),
                          ("report_length", length), ("no_out_endpoint", no_out)):
            put(f / attr, val)
        (f / "report_desc").write_bytes(desc)
        (CFG / name).symlink_to(f)

def start():
    prepare()
    if not G.exists():
        print("Creating composite gadget", flush=True)
        create()
    validate()
    new_binding = not read(G / "UDC")
    if new_binding:
        put(G / "UDC", UDC)
    try:
        verify_nodes()
    except Exception:
        if new_binding:
            put(G / "UDC", "")
        raise
    if not new_binding:
        print("Existing verified gadget retained without re-enumeration", flush=True)
    print("UDC state:", read(U / "state"), flush=True)

def stop():
    if not G.exists():
        return
    validate()
    if read(G / "UDC"):
        put(G / "UDC", "")
        print("UDC unbound; configuration retained for restart", flush=True)

def start_media():
    """Standard empty media gadget; fresh creation defaults to CD-ROM."""
    prepare()
    if not G.exists():
        print("Creating composite gadget", flush=True)
        create()
    if MEDIA.exists():
        mode = media_mode()
        validate(media=True, mode=mode)
        start_binding = not read(G / "UDC")
        if start_binding:
            put(G / "UDC", UDC)
        try:
            verify_nodes()
        except Exception:
            if start_binding:
                put(G / "UDC", "")
            raise
        print(f"Empty {mode} gadget ready; UDC state:", read(U / "state"), flush=True)
        return

    validate()
    check(not read(G / "UDC"), "Stop legacy gadget before enabling Virtual Media")
    subprocess.run(["modprobe", "usb_f_mass_storage"], check=True)
    MEDIA.mkdir()
    try:
        for attr, value in (("removable", 1), ("cdrom", 1), ("ro", 1)):
            put(LUN / attr, value)
        check(not read(LUN / "file"), "Expected empty LUN")
        MEDIA_LINK.symlink_to(MEDIA)
        validate(media=True)
        put(G / "UDC", UDC)
        verify_nodes()
    except Exception:
        # Only undo the function created by this invocation.
        if read(G / "UDC") == UDC:
            put(G / "UDC", "")
        if MEDIA_LINK.is_symlink():
            MEDIA_LINK.unlink()
        MEDIA.rmdir()
        validate()
        raise
    print("Empty CD-ROM gadget ready; UDC state:", read(U / "state"), flush=True)


def stop_media():
    if not G.exists():
        return
    if not MEDIA.exists():
        stop()
        return
    mode = media_mode()
    validate(media=True, require_empty=False, mode=mode)
    if read(LUN / "file"):
        from media_lifecycle import release_recorded
        from media_runtime import open_journal

        check({p.name for p in ROOT.iterdir()} == {G.name}, "Unexpected gadget set")
        with open_journal() as journal:
            release_recorded(journal, os.environ.get("INVOCATION_ID", ""),
                             lambda: read(LUN / "file"), lambda: put(LUN / "file", ""),
                             kind="iso" if mode == "cdrom" else "img")
    # Never unbind or remove the function until the LUN is verified empty.
    validate(media=True, mode=mode)
    if read(G / "UDC"):
        put(G / "UDC", "")
    MEDIA_LINK.unlink()
    MEDIA.rmdir()
    validate()
    print("Virtual Media removed; baseline HID retained unbound", flush=True)


def media_action(action):
    from media_runtime import GADGET_LOCK, lock, open_journal

    # Bounded wait for a cooperating status/selection operation. No indefinite
    # wait inside the 15-second systemd stop timeout; contention can still fail.
    with lock(GADGET_LOCK, wait_seconds=8):
        if action == "start":
            with open_journal(create=True) as journal:
                check(journal.read() is None, "Existing media journal; inspect before start")
                start_media()
        else:
            stop_media()  # Refuses unknown media; releases only a committed transaction.
            check(not MEDIA.exists() and not MEDIA_LINK.exists() and not MEDIA_LINK.is_symlink(),
                  "Mass Storage not fully removed; journal retained")
            if G.exists():
                check(not read(G / "UDC"), "UDC still bound; journal retained")
            with open_journal() as journal:
                if journal is not None:
                    journal.clear_empty("")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("start", "stop"))
    p.add_argument("--virtual-media", action="store_true", help="Opt-in empty CD-ROM LUN")
    a = p.parse_args()
    check(os.geteuid() == 0, "Root required")
    if a.virtual_media:
        media_action(a.action)
        return
    if a.action == "start":
        start()
    else:
        stop()

if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
        print("ERROR:", e, file=sys.stderr)
        sys.exit(1)
