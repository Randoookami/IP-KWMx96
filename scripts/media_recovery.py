"""Explicit recovery of a failed or interrupted media lifecycle.

No service jobs are launched, no UDC writes, no forced eject. All callers
must cooperate with the gadget lock and refrain from concurrent service jobs.
"""
from contextlib import redirect_stdout
import io

from media_journal import TOKEN, classify
from media_lifecycle import release_recorded
from media_runtime import GADGET_LOCK, lock, open_journal


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def unit_snapshot(get_properties, command):
    props = get_properties()
    state = (props.get("ActiveState"), props.get("SubState"))
    require(state in (("active", "exited"), ("inactive", "dead"), ("failed", "failed")),
            "Service transition or unexpected state; recovery refused")
    require(props.get("NeedDaemonReload") == "no", "Pending daemon reload")
    require(props.get("Job") in ("", "0"), "Service job present or unknown")
    for action, key in (("start", "ExecStart"), ("stop", "ExecStop")):
        value = props.get(key, "")
        require(value.count("argv[]=") == 1 and
                f"argv[]={command} {action} --virtual-media ;" in value,
                "Standard Virtual Media opt-in is not effective")
    if state[0] == "active":
        require(props.get("Result") == "success", "Active unit result is not success")
    invocation = props.get("InvocationID", "")
    if not TOKEN.fullmatch(invocation) or invocation == "0" * 32:
        invocation = ""
    if state[0] == "active":
        require(bool(invocation), "Missing active service invocation identity")
    return state, invocation, props.get("Result")


def gadget_snapshot(base):
    names = {p.name for p in base["ROOT"].iterdir()}
    if not names:
        return "absent", "", ""
    require(names == {base["G"].name}, "Unexpected gadget set")
    if base["MEDIA"].exists():
        mode = base["media_mode"]()
        base["validate"](media=True, require_empty=False, mode=mode)
        shape = "optical" if mode == "cdrom" else "disk"
        backing = base["read"](base["LUN"] / "file")
    else:
        base["validate"]()
        shape, backing = "hid-only", ""
    binding = base["read"](base["G"] / "UDC")
    require(binding in ("", base["UDC"]), "Unexpected binding")
    if binding:
        with redirect_stdout(io.StringIO()):
            base["verify_nodes"]()
    return shape, binding, backing


def recover(base, get_properties, command, action):
    require(action in ("recovery-status", "recover-empty", "recover-eject"), "Unknown recovery action")
    with lock(GADGET_LOCK):
        unit = unit_snapshot(get_properties, command)
        shape, binding, backing = gadget_snapshot(base)
        state, invocation, _ = unit
        active = state[0] == "active"
        with open_journal() as journal:
            record = journal.read() if journal is not None else None
            kind = {"optical": "iso", "disk": "img"}.get(shape)
            classification = classify(record, backing, invocation, kind=kind)
            # Only validated shapes that the existing opt-in start can accept.
            compatible = (shape in ("optical", "disk") and (not active or bool(binding))) or (
                not active and shape in ("absent", "hid-only") and not binding)
            empty_allowed = compatible and not backing
            eject_allowed = (not active and shape in ("optical", "disk") and bool(invocation)
                             and classification == "recorded")

            def recheck(expected):
                require(unit_snapshot(get_properties, command) == unit,
                        "Service changed during recovery")
                require(gadget_snapshot(base) == expected, "Gadget changed during recovery")
                require((journal.read() if journal is not None else None) == record,
                        "Journal changed during recovery")

            recheck((shape, binding, backing))
            if action == "recover-eject":
                require(eject_allowed, "Normal recovery eject not authorized; use target-side eject")
                release_recorded(journal, invocation, lambda: base["read"](base["LUN"] / "file"),
                                 lambda: base["put"](base["LUN"] / "file", ""), kind=kind)
                recheck((shape, binding, ""))
                empty_allowed = compatible
            if action != "recovery-status":
                require(empty_allowed, "Validated empty gadget required for journal cleanup")
                if journal is not None:
                    journal.clear_empty("")
                record = None
                backing = ""
                classification = "empty"
                eject_allowed = False
            return {"ready": True, "stage": "VM-07.2B.2-recovery", "service_state": state[0],
                    "gadget_shape": shape, "bound": bool(binding), "occupied": bool(backing),
                    "journal_state": classification, "journal_present": record is not None,
                    "recover_empty_allowed": empty_allowed, "recover_eject_allowed": eject_allowed,
                    "action": action, "start_candidate": not active and empty_allowed and record is None,
                    "ownership_verified": False, "insert_supported": False}
