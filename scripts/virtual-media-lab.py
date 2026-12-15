#!/usr/bin/env python3
"""Temporary VM-02 test; normal systemd units must be stopped before start/stop."""
import argparse
import fcntl
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys

BASE = runpy.run_path(str(Path(__file__).resolve().with_name('gadget-service.py')))
G, CFG, U, UDC = (BASE[k] for k in ('G', 'CFG', 'U', 'UDC'))
read, put, check = (BASE[k] for k in ('read', 'put', 'check'))
NAME = 'mass_storage.media'
F = G / 'functions' / NAME
LINK = CFG / NAME
LUN = F / 'lun.0'
IMAGE = Path('/var/lib/x96-kvm/media/vm-test.img')
ISO = IMAGE.with_suffix('.iso')
HID = {name for name, *_ in BASE['FUNCTIONS']}
UNITS = ('x96-kvm-web.service', 'x96-kvm-video.service', 'x96-kvm-gadget.service',
         'x96-kvm-lab-web.service', 'x96-kvm-lab-video.service')


def image_check(image=IMAGE):
    check(image in (IMAGE, ISO), 'Unknown laboratory image')
    check(image.resolve(strict=True) == image, 'Unexpected image path')
    info = image.lstat()
    size_ok = (info.st_size == 67108864 if image == IMAGE else
               614400 <= info.st_size <= 16777216 and info.st_size % 2048 == 0)
    check(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and size_ok
          and stat.S_IMODE(info.st_mode) == 0o400, 'Invalid test image')
    if image == ISO:
        with image.open('rb') as stream:
            stream.seek(16 * 2048)
            check(stream.read(7) == b'\x01CD001\x01', 'Missing ISO9660 primary descriptor')
    info = image.parent.stat()
    check(info.st_uid == 0 and stat.S_IMODE(info.st_mode) == 0o700, 'Invalid media directory')


def idle():
    for unit in UNITS:
        if unit.startswith('x96-kvm-lab-'):
            loaded = subprocess.run(['systemctl', 'list-units', '--all', '--plain',
                                     '--no-legend', '--no-pager', unit], check=True,
                                    text=True, stdout=subprocess.PIPE)
            if not loaded.stdout.strip():
                continue
        result = subprocess.run(['systemctl', 'show', '-p', 'ActiveState', '--value', unit],
                                check=True, text=True, stdout=subprocess.PIPE)
        check(result.stdout.strip() == 'inactive', f'{unit} is not inactive')


def shape():
    check({p.name for p in BASE['ROOT'].iterdir()} == {G.name}, 'Unexpected gadget set')
    check(read(BASE['ROLE']) == 'device', 'Unexpected role')
    check(read(G / 'UDC') in ('', UDC), 'Unexpected UDC')
    check({p.name for p in (G / 'configs').iterdir()} == {'c.1'}, 'Unexpected configurations')
    funcs = {p.name for p in (G / 'functions').iterdir()}
    links = {p.name for p in CFG.iterdir() if p.is_symlink()}
    check(funcs in (HID, HID | {NAME}), 'Unexpected functions')
    check(links in (HID, HID | {NAME}), 'Unexpected links')
    for name in links:
        check((CFG / name).resolve() == (G / 'functions' / name).resolve(), 'Unexpected link target')


def preflight():
    shape()
    BASE['validate']()
    image_check()
    BASE['verify_nodes']()
    check(read(G / 'UDC') == UDC, 'Expected working bound HID gadget')
    print('Preflight PASS; no gadget changes')


def remove_media():
    shape()
    if read(G / 'UDC'):
        put(G / 'UDC', '')
    if LINK.is_symlink():
        LINK.unlink()
    if F.exists():
        # Removing the function drops the default LUN and closes its backing file.
        F.rmdir()
    BASE['validate']()
    print('Baseline HID configuration validated, UDC unbound; start standard services separately')


def start(cdrom=False):
    idle()
    shape()
    BASE['validate']()
    image = ISO if cdrom else IMAGE
    image_check(image)
    check(not read(G / 'UDC'), 'Expected unbound UDC; stop standard gadget first')
    subprocess.run(['modprobe', 'usb_f_mass_storage'], check=True)
    F.mkdir()
    try:
        for attr, value in (('removable', 1), ('cdrom', int(cdrom)), ('ro', 1), ('file', image)):
            put(LUN / attr, value)
        for attr, value in (('removable', '1'), ('cdrom', str(int(cdrom))), ('ro', '1'), ('file', str(image))):
            check(read(LUN / attr) == value, f'LUN {attr} mismatch')
        LINK.symlink_to(F)
        put(G / 'UDC', UDC)
        BASE['verify_nodes']()
        print('Lab bind PASS; attach target to test enumeration')
        status()
    except BaseException:
        print('Lab setup failed; attempting rollback', file=sys.stderr)
        try:
            remove_media()
        except Exception as error:
            print(f'Rollback failed: {error}; use controlled reboot with OTG disconnected', file=sys.stderr)
        raise


def change_medium(insert):
    # Operator must unmount the target's test filesystem and stop all media I/O first.
    # Standard services must remain inactive; transient laboratory services may run.
    for unit in UNITS[:3]:
        result = subprocess.run(['systemctl', 'show', '-p', 'ActiveState', '--value', unit],
                                check=True, text=True, stdout=subprocess.PIPE)
        check(result.stdout.strip() == 'inactive', f'{unit} is not inactive')
    shape()
    check(F.is_dir() and LINK.is_symlink(), 'Laboratory Mass Storage is missing')
    check(read(G / 'UDC') == UDC and read(U / 'state') == 'configured',
          'Expected configured laboratory gadget')
    for attr, value in (('removable', '1'), ('ro', '1')):
        check(read(LUN / attr) == value, f'Unexpected LUN {attr}')
    mode = read(LUN / 'cdrom')
    check(mode in ('0', '1'), 'Unexpected CD-ROM flag')
    image = ISO if mode == '1' else IMAGE
    BASE['verify_nodes']()
    current = read(LUN / 'file')
    check(current in ('', str(image)), 'Unexpected backing file; refusing to modify')
    if insert:
        image_check(image)
        check(not current, 'Medium already present; eject first')
        put(LUN / 'file', image)
        expected = str(image)
    else:
        expected = ''
        if current:
            # A newline is an actual ConfigFS write; a zero-byte write is not.
            # Do not use forced_eject if the host has prevented removal.
            put(LUN / 'file', '')
    check(read(LUN / 'file') == expected, 'Backing file readback mismatch')
    check(read(LUN / 'ro') == '1', 'Read-only flag changed unexpectedly')
    check(read(LUN / 'cdrom') == mode, 'CD-ROM flag changed unexpectedly')
    check(read(G / 'UDC') == UDC and read(U / 'state') == 'configured',
          'USB link state changed during medium operation')
    BASE['verify_nodes']()
    print('Medium inserted' if insert else 'Medium ejected')
    status()


def status():
    shape()
    print('UDC:', read(G / 'UDC') or 'unbound')
    print('State:', read(U / 'state'))
    print('Speed:', read(U / 'current_speed'))
    print('Functions:', ', '.join(sorted(p.name for p in (G / 'functions').iterdir())))
    if F.exists():
        for attr in ('removable', 'cdrom', 'ro', 'file'):
            print(f'{attr}: {read(LUN / attr)}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('preflight', 'start', 'start-iso', 'stop', 'status', 'eject', 'insert'))
    args = parser.parse_args()
    check(os.geteuid() == 0, 'Root required')
    with open('/run/lock/x96-kvm-virtual-media-lab.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == 'stop':
            idle()
            remove_media()
        elif args.action == 'start-iso':
            start(cdrom=True)
        elif args.action in ('eject', 'insert'):
            change_medium(args.action == 'insert')
        else:
            {'preflight': preflight, 'start': start, 'status': status}[args.action]()


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print('ERROR:', error, file=sys.stderr)
        sys.exit(1)
