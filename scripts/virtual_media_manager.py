#!/usr/bin/env python3
"""Inspect and manage the standard read-only media gadget."""
import argparse
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

from media_journal import TOKEN, classify
from media_runtime import GADGET_LOCK, lock, open_journal

HERE = Path(__file__).resolve().parent
UNIT = "x96-kvm-gadget.service"
COMMAND = "/usr/bin/python3 /opt/x96-kvm/scripts/gadget-service.py"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def unit_properties():
    props = "ActiveState,SubState,Result,ExecStart,ExecStop,NeedDaemonReload,InvocationID,Job"
    output = subprocess.run(["systemctl", "show", "--all", "--no-pager", "-p", props, UNIT],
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
    return props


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


def validate_bound(base, *, require_empty=True):
    require({p.name for p in base["ROOT"].iterdir()} == {base["G"].name}, "Unexpected gadget set")
    mode = base["media_mode"]()
    base["validate"](media=True, require_empty=require_empty, mode=mode)
    require(base["read"](base["G"] / "UDC") == base["UDC"], "Gadget is not bound")
    # The existing verifier emits a human-readable line; preserve JSON-only stdout.
    with redirect_stdout(io.StringIO()):
        base["verify_nodes"]()
    return mode


def validate_empty(base):
    return validate_bound(base)


def status(base):
    with lock(GADGET_LOCK):
        check_unit()
        mode = validate_empty(base)
        storage = storage_snapshot()
        check_unit()
        require(validate_empty(base) == mode, "Media mode changed during inspection")
        return {"ready": True, "stage": "VM-07.2A", "mode": mode, "occupied": False,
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


def journal_status(base):
    with lock(GADGET_LOCK):
        invocation = check_unit().get("InvocationID", "")
        require(TOKEN.fullmatch(invocation) and invocation != "0" * 32,
                "Missing active service invocation identity")
        mode = validate_bound(base, require_empty=False)
        backing = base["read"](base["LUN"] / "file")
        with open_journal() as journal:
            record = journal.read() if journal is not None else None
            state = classify(record, backing, invocation, kind="iso" if mode == "cdrom" else "img")
            require(validate_bound(base, require_empty=False) == mode, "Media mode changed during inspection")
            require(base["read"](base["LUN"] / "file") == backing,
                    "Backing changed during journal inspection")
            require(check_unit().get("InvocationID") == invocation,
                    "Service invocation changed during inspection")
            return {"ready": state == "empty", "stage": "VM-07.2B.2",
                    "journal_state": state, "journal_present": record is not None,
                    "runtime_directory_present": journal is not None,
                    "occupied": bool(backing), "ownership_verified": False,
                    "mutations_supported": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "check-image", "journal-status", "recovery-status", "recover-empty", "recover-eject", "media-status", "insert", "eject"))
    parser.add_argument("kind", nargs="?", choices=("iso", "img"))
    parser.add_argument("name", nargs="?")
    parser.add_argument("--target-idle", action="store_true", help="Confirm target media I/O has stopped")
    args = parser.parse_args()
    try:
        require(os.geteuid() == 0, "Root required")
        require((args.action in ("status", "journal-status", "recovery-status", "recover-empty", "recover-eject", "media-status", "eject") and args.kind is None and args.name is None) or
                (args.action == "check-image" and args.kind is not None and args.name is not None) or
                (args.action == "insert" and args.kind in ("iso", "img") and args.name is not None),
                "Use a status/recovery command, check-image KIND NAME, insert KIND NAME or eject")
        require(args.target_idle == (args.action in ("recover-eject", "eject")),
                "Eject and recover-eject require --target-idle; other commands do not")
        base = runpy.run_path(str(HERE / "gadget-service.py"))
        if args.action == "status":
            result = status(base)
        elif args.action == "journal-status":
            result = journal_status(base)
        elif args.action == "check-image":
            result = check_image(base, args.kind, args.name)
        elif args.action in ("media-status", "insert", "eject"):
            from media_operations import operate
            result = operate(base, unit_properties, COMMAND, args.action, args.name, kind=args.kind or "iso")
        else:
            from media_recovery import recover
            result = recover(base, unit_properties, COMMAND, args.action)
        print(json.dumps(result, indent=2))
        return 0 if result["ready"] else 2
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({"ready": False, "error": str(error)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
