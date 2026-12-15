"""Shared opt-in gadget lock and protected volatile journal directory."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat
import time

from media_journal import Journal

GADGET_LOCK = "/run/lock/x96-kvm-virtual-media-lab.lock"
DIRECTORY = "x96-kvm-media"
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


@contextmanager
def lock(path, *, strict=False, wait_seconds=0):
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        mode = stat.S_IMODE(info.st_mode)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_nlink == 1
                and (mode == 0o600 if strict else not mode & 0o022), "Unsafe lock file")
        deadline = time.monotonic() + wait_seconds
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise
                time.sleep(min(0.05, remaining))
        named = os.stat(path, follow_symlinks=False)
        require((info.st_dev, info.st_ino) == (named.st_dev, named.st_ino), "Lock replaced")
        yield
    finally:
        os.close(fd)


@contextmanager
def open_journal(*, create=False, run_dir=Path("/run")):
    """Caller holds gadget lock. No creation during read-only inspection."""
    root = os.open(run_dir, DIR_FLAGS)
    try:
        info = os.fstat(root)
        require(info.st_uid == info.st_gid == 0 and not info.st_mode & 0o022,
                "Unsafe runtime parent directory")
        if create:
            try:
                os.mkdir(DIRECTORY, mode=0o700, dir_fd=root)
            except FileExistsError:
                pass
        try:
            fd = os.open(DIRECTORY, DIR_FLAGS, dir_fd=root)
        except FileNotFoundError:
            if create:
                raise
            yield None
            return
        try:
            journal = Journal(fd)
            named = os.stat(DIRECTORY, dir_fd=root, follow_symlinks=False)
            opened = os.fstat(fd)
            require((named.st_dev, named.st_ino) == (opened.st_dev, opened.st_ino),
                    "Journal directory replaced")
            yield journal
        finally:
            os.close(fd)
    finally:
        os.close(root)
