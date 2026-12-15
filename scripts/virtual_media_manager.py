#!/usr/bin/env python3
"""VM-07.2A: inspect the validated standard empty optical gadget; no media writes."""
import argparse
from contextlib import contextmanager, redirect_stdout
import fcntl
import io
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys

HERE = Path(__file__).resolve().parent
GADGET_LOCK = "/run/lock/x96-kvm-virtual-media-lab.lock"
UNIT = "x96-kvm-gadget.service"
COMMAND = "/usr/bin/python3 /opt/x96-kvm/scripts/gadget-service.py"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


@contextmanager
def lock(path, *, strict=False):
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        mode = stat.S_IMODE(info.st_mode)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_nlink == 1
                and (mode == 0o600 if strict else not mode & 0o022), "Unsafe lock file")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        named = os.stat(path, follow_symlinks=False)
        require((info.st_dev, info.st_ino) == (named.st_dev, named.st_ino), "Lock replaced")
        yield
    finally:
        os.close(fd)


def unit_properties():
    props = "ActiveState,SubState,Result,ExecStart,ExecStop,NeedDaemonReload"
    output = subprocess.run(["systemctl", "show", "--no-pager", "-p", props, UNIT],
                            check=True, capture_output=True, text=True, timeout=5).stdout
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def check_unit():
    props = unit_properties()
    require(all(props.get(k) == v for k, v in (
        ("ActiveState", "active"), ("SubState", "exited"), ("Result", "success"),
        ("NeedDaemonReload", "no"))), "Standard gadget service is not in a verified active state")
    for action, key in (("start", "ExecStart"), ("stop", "ExecStop")):
        value = props.get(key, "")
        require(value.count("argv[]=") == 1 and
                f"argv[]={COMMAND} {action} --virtual-media ;" in value,
                "Standard Virtual Media opt-in is not effective")


def storage_snapshot():
    import storage_manager as storage
    # Always acquire gadget lock first, storage lock second (same as lab insert-sd).
    # A missing/unavailable SD card must not invalidate the empty USB gadget.
    try:
        with lock(storage.LOCK, strict=True):
            with storage.storage() as (root, identity, _folders):
                result = {"ready": True, "filesystem": "exfat", **storage.capacity(root)}
                require(storage.validate_root(root) == identity, "Storage changed during inspection")
                return result
    except (OSError, RuntimeError, ValueError) as error:
        return {"ready": False, "error": str(error)}


def validate_empty(base):
    require({p.name for p in base["ROOT"].iterdir()} == {base["G"].name}, "Unexpected gadget set")
    base["validate"](media=True)  # Existing strict descriptor, link and empty LUN validation.
    require(base["read"](base["G"] / "UDC") == base["UDC"], "Gadget is not bound")
    # The existing verifier emits a human-readable line; preserve JSON-only stdout.
    with redirect_stdout(io.StringIO()):
        base["verify_nodes"]()


def status(base):
    with lock(GADGET_LOCK):
        check_unit()
        validate_empty(base)
        storage = storage_snapshot()
        check_unit()
        validate_empty(base)
        return {"ready": True, "stage": "VM-07.2A", "mode": "cdrom", "occupied": False,
                "removable": True, "read_only": True, "mutations_supported": False,
                "udc": {"state": base["read"](base["U"] / "state"),
                        "speed": base["read"](base["U"] / "current_speed"),
                        "physical_connection_verified": False}, "storage": storage}


def check_image(base, kind, name):
    import storage_manager as storage
    from media_image import open_image

    with lock(GADGET_LOCK):
        check_unit()
        validate_empty(base)
        with lock(storage.LOCK, strict=True):
            with storage.storage() as (root, identity, folders):
                with open_image(storage, root, identity, folders, kind, name) as (_, info):
                    check_unit()
                    validate_empty(base)
                    require(storage.validate_root(root) == identity, "Storage changed during inspection")
                    return {"ready": True, "stage": "VM-07.2B.1", "image": info,
                            "content_verified": False, "attached": False,
                            "mutations_supported": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "check-image"))
    parser.add_argument("kind", nargs="?", choices=("iso", "img"))
    parser.add_argument("name", nargs="?")
    args = parser.parse_args()
    try:
        require(os.geteuid() == 0, "Root required")
        require((args.action == "status" and args.kind is None and args.name is None) or
                (args.action == "check-image" and args.kind is not None and args.name is not None),
                "Use status or check-image KIND NAME")
        base = runpy.run_path(str(HERE / "gadget-service.py"))
        result = status(base) if args.action == "status" else check_image(base, args.kind, args.name)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({"ready": False, "error": str(error)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
