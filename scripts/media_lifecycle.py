"""Guarded release of a previously committed read-only media transaction.

Caller holds the shared gadget lock, validates the gadget shape and supplies
live backing-file accessors. Trust model: all writers cooperate; arbitrary
manual/root ConfigFS writes can invalidate the journal's provenance.
"""
from media_journal import TOKEN, classify


def release_recorded(journal, invocation, read_backing, clear_backing, *, kind=None):
    """Normal eject only; leave journal cleanup to the caller after validation.

    A committed matching transaction is operational provenance, not a kernel
    inode attestation. Unknown/pending media is never adopted or ejected here.
    No SD lookup: the kernel holds its own backing-file reference.
    """
    backing = read_backing()
    if not backing:
        return False
    if not isinstance(invocation, str) or not TOKEN.fullmatch(invocation) or invocation == "0" * 32:
        raise RuntimeError("Missing service invocation for occupied LUN")
    record = journal.read() if journal is not None else None
    if classify(record, backing, invocation, kind=kind) != "recorded":
        raise RuntimeError("Unverified occupied LUN; refusing normal eject")
    if read_backing() != backing:
        raise RuntimeError("Backing changed before eject; inspect again")
    # Propagate kernel errors (including host-prevented removal). Never force.
    clear_backing()
    if read_backing():
        raise RuntimeError("LUN still occupied after normal eject")
    return True
