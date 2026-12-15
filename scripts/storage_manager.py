#!/usr/bin/env python3
"""VM-06 storage inventory and guarded write probe. Linux only, no mount changes."""
import argparse
from contextlib import ExitStack, contextmanager
import fcntl
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys

MOUNT = Path("/mnt/kvm-storage")
FSTAB = Path("/etc/fstab")
LOCK = "/run/lock/x96-kvm-storage.lock"
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
KINDS = ("iso", "img")
UUID_RE = re.compile(r"[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}")
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,122}\.(iso|img)", re.ASCII | re.I)


class StorageError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise StorageError(message)


def configured_uuid():
    entries = []
    for line in FSTAB.read_text().splitlines():
        fields = line.split("#", 1)[0].split()
        if len(fields) >= 4 and fields[1] == str(MOUNT):
            entries.append(fields)
    require(len(entries) == 1, "Expected exactly one storage fstab entry")
    source, _, fstype, options, *_ = entries[0]
    require(fstype == "exfat" and source.startswith("UUID="),
            "Storage fstab entry must use exFAT UUID")
    uuid = source[5:]
    require(UUID_RE.fullmatch(uuid), "Invalid configured exFAT UUID")
    require("nofail" in options.split(","), "Storage must be optional at boot")
    return uuid


def mount_id(fd):
    for line in Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines():
        if line.startswith("mnt_id:"):
            return int(line.split()[1])
    raise StorageError("Cannot determine mount identity")


def mount_record(fd):
    identity = str(mount_id(fd))
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left, right = line.split(" - ", 1)
        fields = left.split()
        if fields[0] == identity:
            fs = right.split()
            require(fields[4] == str(MOUNT) and fields[3] == "/",
                    "Storage is not mounted at its dedicated mountpoint")
            require(fs[0] == "exfat", "Mounted storage is not exFAT")
            return fields[2], set(fields[5].split(",")), set(fs[2].split(","))
    raise StorageError("Storage mount is absent or detached")


def validate_root(fd):
    devno, vfs, superopts = mount_record(fd)
    require({"rw", "nosuid", "nodev", "noexec"} <= vfs and "rw" in superopts,
            "Storage is read-only or missing required mount flags")
    uuid = configured_uuid()
    device = Path("/dev/disk/by-uuid") / uuid
    require(device.exists(), "Configured SD card is absent")
    dev = device.stat()
    require(stat.S_ISBLK(dev.st_mode), "Configured UUID is not a block device")
    actual = f"{os.major(dev.st_rdev)}:{os.minor(dev.st_rdev)}"
    require(actual == devno and os.fstat(fd).st_dev == dev.st_rdev,
            "Mounted device does not match configured UUID")
    sysdev = (Path("/sys/dev/block") / actual).resolve(strict=True)
    require((sysdev / "partition").is_file() and
            (sysdev.parent / "device/type").read_text().strip() == "SD",
            "Mounted filesystem is not on an SD partition")
    return mount_id(fd)


def check_directory(fd, identity):
    info = os.fstat(fd)
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and info.st_gid == 0
            and stat.S_IMODE(info.st_mode) == 0o700,
            "Storage directory must be root:root mode 0700")
    require(mount_id(fd) == identity, "Unexpected nested filesystem")


@contextmanager
def storage():
    # Directory FDs pin the mounted filesystem. No operation creates a path
    # below the underlying eMMC mountpoint if the SD card is absent.
    with ExitStack() as stack:
        root = os.open(MOUNT, DIR_FLAGS)
        stack.callback(os.close, root)
        identity = validate_root(root)
        check_directory(root, identity)

        def subdir(parent, name):
            fd = os.open(name, DIR_FLAGS, dir_fd=parent)
            stack.callback(os.close, fd)
            check_directory(fd, identity)
            return fd

        media = subdir(root, "media")
        folders = {name: subdir(media, name) for name in (*KINDS, ".staging")}
        yield root, identity, folders


def capacity(root):
    info = os.fstatvfs(root)
    return {"total_bytes": info.f_blocks * info.f_frsize,
            "free_bytes": info.f_bavail * info.f_frsize}


def valid_name(name, kind):
    return kind in KINDS and bool(NAME_RE.fullmatch(name)) and name.lower().endswith("." + kind)


def inventory(folders, identity):
    result = []
    for kind in KINDS:
        fd = folders[kind]
        for name in sorted(os.listdir(fd), key=str.casefold):
            if not valid_name(name, kind):
                continue
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != 0:
                continue
            image = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                            dir_fd=fd)
            try:
                opened = os.fstat(image)
                require(stat.S_ISREG(opened.st_mode) and mount_id(image) == identity
                        and (opened.st_dev, opened.st_ino) == (info.st_dev, info.st_ino),
                        "Image changed during inventory")
                result.append({"name": name, "kind": kind, "size_bytes": opened.st_size})
            finally:
                os.close(image)
    return result


def probe(root, identity, folders):
    require(validate_root(root) == identity, "Storage changed before write")
    directory = folders[".staging"]
    check_directory(directory, identity)
    name = ".probe-" + secrets.token_hex(12)
    data = b"IP-KWMx96 storage manager write/read probe\n"
    fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "w+b") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.seek(0)
            require(stream.read() == data, "Storage probe readback mismatch")
    finally:
        os.unlink(name, dir_fd=directory)
    return "PASS"



def publish_noreplace(srcdir, src, dstdir, dst):
    # Linux renameat2: no fallback to a rename that could replace an image.
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    require(rename is not None, "renameat2 unavailable")
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                       ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(srcdir, os.fsencode(src), dstdir, os.fsencode(dst), 1) != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), dst)


def import_test(root, identity, folders, kind):
    """Only import our two fixed laboratory files; not a general upload API."""
    require(kind in KINDS, "Choose iso or img")
    name = "vm-test." + kind
    source_dir = Path("/var/lib/x96-kvm/media")
    require(source_dir.resolve(strict=True) == source_dir, "Unexpected source directory")
    staging, target = folders[".staging"], folders[kind]
    check_directory(staging, identity)
    check_directory(target, identity)
    try:
        os.stat(name, dir_fd=target, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        raise StorageError("Destination already exists; refusing overwrite")

    with ExitStack() as stack:
        source_root = os.open(source_dir, DIR_FLAGS)
        stack.callback(os.close, source_root)
        info = os.fstat(source_root)
        require(info.st_uid == 0 and info.st_gid == 0
                and stat.S_IMODE(info.st_mode) == 0o700, "Unsafe source directory")
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                     dir_fd=source_root)
        source = stack.enter_context(os.fdopen(fd, "rb"))
        before = os.fstat(source.fileno())
        size = before.st_size
        require(stat.S_ISREG(before.st_mode) and before.st_uid == 0
                and stat.S_IMODE(before.st_mode) == 0o400, "Invalid laboratory source")
        if kind == "iso":
            require(614400 <= size <= 16777216 and size % 2048 == 0, "Invalid lab ISO size")
            source.seek(16 * 2048)
            require(source.read(7) == b"\x01CD001\x01", "Missing ISO9660 descriptor")
        else:
            require(size == 67108864, "Invalid lab IMG size")
            source.seek(54)
            require(source.read(8) == b"FAT16   ", "Missing lab FAT16 marker")
            source.seek(510)
            require(source.read(2) == b"\x55\xaa", "Missing FAT boot sector signature")
        source.seek(0)
        require(capacity(root)["free_bytes"] >= size + 128 * 1024 * 1024,
                "Not enough free space (128 MiB reserve)")
        require(validate_root(root) == identity, "Storage changed before import")
        temp = ".import-" + secrets.token_hex(16) + ".part"
        fd = os.open(temp, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                     0o600, dir_fd=staging)
        published = False
        try:
            digest = hashlib.sha256()
            remaining = size
            with os.fdopen(fd, "w+b") as output:
                require(mount_id(output.fileno()) == identity, "Unexpected staging mount")
                while remaining:
                    chunk = source.read(min(1024 * 1024, remaining))
                    require(chunk, "Source ended prematurely")
                    require(output.write(chunk) == len(chunk), "Short image write")
                    digest.update(chunk)
                    remaining -= len(chunk)
                require(not source.read(1), "Source grew during copy")
                after = os.fstat(source.fileno())
                require((before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
                        (after.st_size, after.st_mtime_ns, after.st_ctime_ns),
                        "Source changed during copy")
                output.flush()
                os.fsync(output.fileno())
                require(os.fstat(output.fileno()).st_size == size, "Staged size mismatch")
                output.seek(0)
                require(hashlib.file_digest(output, "sha256").hexdigest() == digest.hexdigest(),
                        "Staged SHA-256 mismatch")
            require(validate_root(root) == identity, "Storage changed before publication")
            check_directory(target, identity)
            publish_noreplace(staging, temp, target, name)
            published = True
            os.fsync(target)
            os.fsync(staging)
            return {"name": name, "kind": kind, "size_bytes": size,
                    "sha256": digest.hexdigest(), "verified": True}
        finally:
            if not published:
                os.unlink(temp, dir_fd=staging)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "list", "probe", "import-test"))
    parser.add_argument("kind", nargs="?", choices=KINDS)
    args = parser.parse_args()
    try:
        require(os.geteuid() == 0, "Root required in laboratory version")
        require((args.action == "import-test") == (args.kind is not None),
                "Only import-test requires iso or img")
        lockfd = os.open(LOCK, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        with os.fdopen(lockfd, "w") as lock:
            info = os.fstat(lock.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_uid == 0
                    and stat.S_IMODE(info.st_mode) == 0o600, "Unsafe storage lock")
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with storage() as (root, identity, folders):
                result = {"ready": True, "filesystem": "exfat", **capacity(root)}
                if args.action == "list":
                    result["images"] = inventory(folders, identity)
                elif args.action == "probe":
                    result["write_probe"] = probe(root, identity, folders)
                elif args.action == "import-test":
                    result["imported"] = import_test(root, identity, folders, args.kind)
                    result.update(capacity(root))
                require(validate_root(root) == identity, "Storage changed during operation")
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, StorageError) as error:
        print(json.dumps({"ready": False, "error": str(error)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
