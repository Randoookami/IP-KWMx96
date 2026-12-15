"""VM-07.2B.2: transaction journal only; never writes USB ConfigFS.

Caller must hold the shared gadget lock for every operation. The caller owns
creation of the protected volatile directory and supplies fresh observations.
"""
import json
import os
from pathlib import PurePosixPath
import re
import secrets
import stat

NAME = "media.json"
LIMIT = 4096
TOKEN = re.compile(r"[0-9a-f]{32}")
IMAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,122}\.(iso|img)", re.ASCII | re.I)
KEYS = {"version", "phase", "transaction", "invocation", "kind", "name",
        "device", "inode", "size", "mount_id"}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def validate(record):
    require(type(record) is dict and set(record) == KEYS, "Invalid journal schema")
    require(type(record["version"]) is int and record["version"] == 1
            and record["phase"] in ("pending", "attached"), "Invalid journal version or phase")
    for key in ("transaction", "invocation"):
        require(isinstance(record[key], str) and TOKEN.fullmatch(record[key]), "Invalid journal token")
    kind, name = record["kind"], record["name"]
    require(kind in ("iso", "img") and isinstance(name, str) and IMAGE.fullmatch(name)
            and name.lower().endswith("." + kind), "Invalid journal image")
    for key in ("device", "inode", "size", "mount_id"):
        require(type(record[key]) is int and record[key] > 0, "Invalid journal identity")
    require(record["size"] % (2048 if kind == "iso" else 512) == 0, "Invalid journal image size")
    return record


def expected_path(record):
    validate(record)
    return str(PurePosixPath("/mnt/kvm-storage/media") / record["kind"] / record["name"])


def classify(record, backing, invocation, *, kind=None):
    """Classify observations, not kernel inode identity or permission to eject."""
    if record is not None:
        validate(record)
    if not backing:
        return "empty" if record is None else "stale-empty"
    if record is None:
        return "foreign"
    if ((kind is not None and record["kind"] != kind) or
            record["invocation"] != invocation or expected_path(record) != backing):
        return "uncertain"
    return "recorded" if record["phase"] == "attached" else "uncertain"


class Journal:
    def __init__(self, directory_fd):
        self.fd = directory_fd
        info = os.fstat(self.fd)
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == info.st_gid == 0
                and stat.S_IMODE(info.st_mode) == 0o700, "Unsafe journal directory")

    def read(self):
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        try:
            fd = os.open(NAME, flags, dir_fd=self.fd)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_uid == info.st_gid == 0
                    and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o600,
                    "Unsafe journal file")
            data = stream.read(LIMIT + 1)
            require(len(data) <= LIMIT, "Journal too large")
        return validate(json.loads(data))

    def _replace(self, previous, record):
        validate(record)
        require(self.read() == previous, "Journal changed; refusing update")
        data = (json.dumps(record, sort_keys=True) + "\n").encode()
        require(len(data) <= LIMIT, "Journal too large")
        temp = ".media-" + secrets.token_hex(16)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
        fd = os.open(temp, flags, 0o600, dir_fd=self.fd)
        try:
            with os.fdopen(fd, "wb") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, NAME, src_dir_fd=self.fd, dst_dir_fd=self.fd)
            os.fsync(self.fd)
        finally:
            try:
                os.unlink(temp, dir_fd=self.fd)
            except FileNotFoundError:
                pass

    def begin(self, record, backing):
        require(not backing and record.get("phase") == "pending", "Expected empty LUN and pending record")
        self._replace(None, record)

    def mark_attached(self, pending, backing, invocation):
        require(pending["phase"] == "pending" and pending["invocation"] == invocation
                and backing == expected_path(pending), "Attach observation mismatch")
        # Caller must have performed the successful synchronous procfd write;
        # this method cannot establish the kernel file identity on its own.
        self._replace(pending, {**pending, "phase": "attached"})

    def clear_empty(self, backing):
        require(not backing, "Cannot clear journal while LUN is occupied")
        if self.read() is not None:
            os.unlink(NAME, dir_fd=self.fd)
            os.fsync(self.fd)
