#!/usr/bin/env python3
"""Bench-only mouse movement/buttons/wheel tests. No gadget reconfiguration."""
import argparse
import errno
import os
from pathlib import Path
import struct
import time

UDC = Path("/sys/class/udc/c9100000.usb")
G = Path("/sys/kernel/config/usb_gadget/x96kvm/functions")

def write_report(fd, report):
    deadline = time.monotonic() + 0.8
    while True:
        try:
            if os.write(fd, report) != len(report):
                raise RuntimeError("Short HID report write")
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise TimeoutError("HID endpoint did not accept report")
            time.sleep(0.002)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("relative", "absolute"))
    p.add_argument("test", choices=("smooth", "buttons", "wheel"))
    a = p.parse_args()
    relative = a.mode == "relative"
    if a.test == "smooth" and not relative:
        p.error("smooth compares relative movement only")
    if (UDC / "state").read_text().strip() != "configured":
        raise SystemExit("UDC is not configured")
    name, node, length = ("hid.rel", "/dev/hidg1", 4) if relative else ("hid.abs", "/dev/hidg2", 6)
    if int((G / name / "report_length").read_text()) != length:
        raise SystemExit("Unexpected HID report length")
    def report(buttons=0, dx=0, dy=0, wheel=0):
        if relative:
            return struct.pack("<Bbbb", buttons, dx, dy, wheel)
        return struct.pack("<BHHb", buttons, 16384, 16384, wheel)

    print(f"{a.mode} / {a.test}: focus the local mouse-test page. Starting in 3 seconds.", flush=True)
    time.sleep(3)
    fd = os.open(node, os.O_WRONLY | os.O_NONBLOCK)
    def send(**kw):
        write_report(fd, report(**kw))
    try:
        if a.test == "smooth":
            for dx, dy in ((4, 0), (0, 4), (-4, 0), (0, -4)):
                for _ in range(50):
                    send(dx=dx, dy=dy)
                    time.sleep(0.01)
        elif a.test == "buttons":
            send()
            time.sleep(0.5)
            for label, mask in (("left", 1), ("middle", 4), ("right", 2)):
                print(label, flush=True)
                send(buttons=mask)
                time.sleep(0.12)
                send()
                time.sleep(0.6)
        else:
            send()
            time.sleep(0.5)
            for step in (1, -1):
                for _ in range(3):
                    send(wheel=step)
                    time.sleep(0.15)
                time.sleep(0.5)
    finally:
        try:
            send()
        except (OSError, RuntimeError, TimeoutError) as exc:
            print(f"WARNING: neutral report failed: {exc}. Disconnect HID if a button remains held.", flush=True)
        finally:
            os.close(fd)
    print("Test complete", flush=True)

if __name__ == "__main__":
    main()
