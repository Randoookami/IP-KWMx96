"""Read-only selection of an image on validated, pinned SD storage."""
from contextlib import contextmanager
import os
import stat


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def fingerprint(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@contextmanager
def open_image(storage, root, identity, folders, kind, name):
    """Caller holds gadget then storage lock and keeps storage context open.

    Yield the pinned read-only fd and metadata. This does not attach media.
    """
    require(storage.valid_name(name, kind), "Invalid image name or type")
    require(storage.validate_root(root) == identity, "Storage changed before image selection")
    folder = folders[kind]
    storage.check_directory(folder, identity)
    # exFAT is case-insensitive: require the actual directory entry spelling.
    require(name in os.listdir(folder), "Image not found with exact name")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    fd = os.open(name, flags, dir_fd=folder)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_gid == 0
                and not (info.st_mode & 0o077), "Unsafe image file")
        require(storage.mount_id(fd) == identity, "Image is on an unexpected mount")
        block = 2048 if kind == "iso" else 512
        require(info.st_size > 0 and info.st_size % block == 0, "Invalid image size/alignment")
        require(storage.validate_root(root) == identity, "Storage changed during image selection")
        storage.check_directory(folder, identity)
        named = os.stat(name, dir_fd=folder, follow_symlinks=False)
        require(fingerprint(info) == fingerprint(named) == fingerprint(os.fstat(fd)),
                "Image changed during selection")
        expected = storage.MOUNT / "media" / kind / name
        require(os.readlink(f"/proc/self/fd/{fd}") == str(expected), "Unexpected resolved image path")
        yield fd, {"name": name, "kind": kind, "size_bytes": info.st_size,
                   "block_size": block, "descriptor_read_only": True}
    finally:
        os.close(fd)
