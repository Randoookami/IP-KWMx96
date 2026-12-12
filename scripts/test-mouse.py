#!/usr/bin/env python3
"""Movement-only HID test on an authorized test PC; no clicks."""
import argparse
from pathlib import Path
import struct
import time

STATE = Path("/sys/class/udc/c9100000.usb/state")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("mode", choices=("relative", "absolute"))
args = parser.parse_args()

if STATE.read_text().strip() != "configured":
    raise SystemExit("UDC not configured: check USB connection")
print("Move focus to the test PC. Starting in 3 seconds.", flush=True)
time.sleep(3)
if args.mode == "relative":
    with open("/dev/hidg1", "wb", buffering=0) as hid:
        for dx, dy in [(20, 0)] * 10 + [(0, 20)] * 10 + [(-20, 0)] * 10 + [(0, -20)] * 10:
            hid.write(struct.pack("<Bbbb", 0, dx, dy, 0))
            time.sleep(0.05)
        hid.write(bytes(4))
else:
    with open("/dev/hidg2", "wb", buffering=0) as hid:
        for x, y in [(16384, 16384), (8192, 8192), (24576, 8192),
                     (24576, 24576), (8192, 24576), (16384, 16384)]:
            hid.write(struct.pack("<BHHb", 0, x, y, 0))
            time.sleep(0.6)
print("Movement test complete")
