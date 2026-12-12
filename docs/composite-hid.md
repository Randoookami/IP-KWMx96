# v0.2 — USB Composite HID (experimental)

Status: implementation candidate; physical mouse tests and combined video/HID test pending. Keep main unchanged until validated. No Mass Storage yet; test the controller's endpoint capacity first.

## Baseline

With the original gadget and both cables connected, run scripts/start-video.sh, open the stream via SSH tunnel, then in another SSH session verify:

~~~bash
cat /sys/class/udc/c9100000.usb/state
cat /sys/class/udc/c9100000.usb/current_speed
lsusb -t
curl -fsS http://127.0.0.1:8080/state | python3 -m json.tool
timeout 15s python3 scripts/test-keyboard.py
~~~

Focus Notepad within 3 seconds. Record video FPS during typing, disconnects and complete text. Do not claim a pass without the physical test.

## Extend original gadget

Unplug ONLY the HID cable from the target PC before setup. Leave capture card, HDMI and Ethernet connected. Keep video running. Do not reboot or change DTB. Stop any program writing to /dev/hidg* first.

~~~bash
python3 scripts/composite-hid.py status
python3 scripts/composite-hid.py setup
ls -l /dev/hidg*
lsusb -t
dmesg | tail -n 40
~~~

The script retains the original keyboard function, unbinds UDC temporarily, adds relative and absolute mouse functions, then binds again. It attempts rollback on setup error. It expects exactly one gadget and the original keyboard at hidg0. The provisional mapping (based on allocation order) is hidg0 keyboard, hidg1 relative, hidg2 absolute. Confirm by actual tests; do not assume mapping on other systems.

| Function | Report | Protocol |
|---|---|---|
| hid.usb0 | 8-byte keyboard | Boot Keyboard |
| hid.rel | 4 bytes: buttons, dx, dy, wheel | Boot Mouse subclass / protocol |
| hid.abs | 6 bytes: buttons, X LE16, Y LE16, wheel | HID report protocol; no boot subclass |

Both mice set no_out_endpoint=1 to avoid allocating unnecessary interrupt OUT endpoints. Relative X/Y and wheel are signed -127..127; absolute X/Y unsigned 0..32767. Relative mouse includes a wheel as the fourth byte; BIOS/UEFI compatibility still requires physical testing. The original experimental VID/PID is retained; bcdDevice changes to 0x0200. Not a production USB identity.

## Tests

Reconnect the already verified HID cable. Check UDC state configured. Run each test separately, observing the test PC or live stream:

~~~bash
timeout 15s python3 scripts/test-keyboard.py
timeout 15s python3 scripts/test-mouse.py relative
timeout 15s python3 scripts/test-mouse.py absolute
curl -fsS http://127.0.0.1:8080/state | python3 -m json.tool
dmesg | tail -n 40
~~~

Relative: pointer travels around a square, subject to OS acceleration and screen edges. Absolute: center, four positions, center; multi-monitor mapping depends on OS. No clicks or scroll are sent by these tests. Verify keyboard remains functional, video remains online, no USB reset/disconnect of capture device. Record whether mapping is correct, then test buttons and wheel separately before release.

## Rollback

Disconnect HID cable, then:

~~~bash
python3 scripts/composite-hid.py rollback
ls -l /dev/hidg*
~~~

Reconnect and repeat baseline keyboard test. Do not run old cleanup-hid.sh against a composite gadget; it only knows the original keyboard. If rollback fails, preserve logs and reboot with HID cable disconnected; recreate original keyboard via scripts/test-hid.sh after boot. No persistent changes are made.

References: [Linux HID Gadget](https://docs.kernel.org/usb/gadget_hid.html), [Linux f_hid driver](https://github.com/torvalds/linux/blob/master/drivers/usb/gadget/function/f_hid.c).
