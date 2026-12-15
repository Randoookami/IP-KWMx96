"""Standard read-only media transactions; all writers must cooperate."""
import os
import secrets

from media_image import fingerprint, open_image
from media_journal import classify, expected_path
from media_lifecycle import release_recorded
from media_recovery import gadget_snapshot, unit_snapshot
from media_runtime import GADGET_LOCK, lock, open_journal


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def operate(base, get_properties, command, action, name=None, *, kind="iso"):
    require(action in ("media-status", "insert", "eject"), "Unknown media operation")
    require((action == "insert") == (name is not None), "Insert requires an image name")
    with lock(GADGET_LOCK):
        unit = unit_snapshot(get_properties, command)
        require(unit[0] == ("active", "exited"), "Standard service not active; use recovery-status")
        invocation = unit[1]
        shape, binding, backing = gadget_snapshot(base)
        require(shape in ("optical", "disk") and binding == base["UDC"], "Bound media gadget required")
        mode = "cdrom" if shape == "optical" else "disk"
        expected_kind = "iso" if mode == "cdrom" else "img"
        with open_journal() as journal:
            require(journal is not None, "Runtime directory missing; controlled restart required")
            record = journal.read()
            lun = base["LUN"] / "file"

            def recheck(wanted_backing, wanted_record):
                require(unit_snapshot(get_properties, command) == unit, "Service changed during transaction")
                require(gadget_snapshot(base) == (shape, binding, wanted_backing),
                        "Gadget changed during transaction")
                require(journal.read() == wanted_record, "Journal changed during transaction")

            recheck(backing, record)
            state = classify(record, backing, invocation, kind=expected_kind)
            if action == "insert":
                require(kind == expected_kind, "Image type does not match media mode")
                require(state == "empty", "LUN or journal not empty; inspect recovery-status")
                import storage_manager as storage
                with lock(storage.LOCK, strict=True):
                    with storage.storage() as (root, identity, folders):
                        with open_image(storage, root, identity, folders, kind, name) as (fd, _):
                            info = os.fstat(fd)
                            pending = {"version": 1, "phase": "pending", "transaction": secrets.token_hex(16),
                                       "invocation": invocation, "kind": kind, "name": name,
                                       "device": info.st_dev, "inode": info.st_ino,
                                       "size": info.st_size, "mount_id": identity}
                            wanted = expected_path(pending)
                            recheck("", None)
                            journal.begin(pending, "")
                            # Any failure after begin leaves evidence. Never auto-adopt or force eject.
                            recheck("", pending)
                            require(storage.validate_root(root) == identity and storage.mount_id(fd) == identity,
                                    "Storage changed before attach")
                            require(fingerprint(os.fstat(fd)) == fingerprint(info) and
                                    os.readlink(f"/proc/self/fd/{fd}") == wanted,
                                    "Image changed before attach")
                            base["put"](lun, f"/proc/{os.getpid()}/fd/{fd}")
                            recheck(wanted, pending)
                            journal.mark_attached(pending, wanted, invocation)
                            backing, record = wanted, {**pending, "phase": "attached"}
                            recheck(backing, record)
            elif action == "eject":
                require(state in ("recorded", "empty"), "Unverified state; use recovery-status")
                if state == "recorded":
                    release_recorded(journal, invocation, lambda: base["read"](lun),
                                     lambda: base["put"](lun, ""), kind=expected_kind)
                    recheck("", record)
                    journal.clear_empty("")
                    backing, record = "", None
                    recheck(backing, record)
            state = classify(record, backing, invocation, kind=expected_kind)
            return {"ready": state in ("empty", "recorded"), "stage": "VM-07.2B.3",
                    "action": action, "mode": mode, "read_only": True,
                    "occupied": bool(backing), "journal_state": state,
                    "image": {"name": record["name"], "size_bytes": record["size"]}
                    if state == "recorded" else None,
                    "ownership_verified": False, "mutations_supported": True}
