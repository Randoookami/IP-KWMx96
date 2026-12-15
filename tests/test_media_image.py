"""Temporary-file tests; mock SD mount validation, no ConfigFS access."""
import fcntl
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import Mock
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from media_image import open_image


@unittest.skipUnless(os.geteuid() == 0, "Image ownership checks require root")
class ImageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.mount = Path(self.temp.name)
        self.folder = self.mount / "media" / "iso"
        self.folder.mkdir(parents=True)
        self.path = self.folder / "test.iso"
        self.path.write_bytes(bytes(2048))
        self.path.chmod(0o600)
        self.fd = os.open(self.folder, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.fd)
        self.storage = Mock(MOUNT=self.mount)
        self.storage.valid_name.side_effect = lambda name, kind: kind == "iso" and bool(re.fullmatch(r"[A-Za-z0-9_.-]+\.iso", name))
        self.storage.validate_root.return_value = 10
        self.storage.mount_id.return_value = 10

    def select(self, name="test.iso"):
        return open_image(self.storage, self.fd, 10, {"iso": self.fd}, "iso", name)

    def test_valid_descriptor_and_close(self):
        with self.select() as (fd, info):
            self.assertEqual(info["size_bytes"], 2048)
            self.assertEqual(fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE, os.O_RDONLY)
        with self.assertRaises(OSError):
            os.fstat(fd)

    def test_reject_traversal_and_wrong_case(self):
        for name in ("../test.iso", "TEST.iso", "/tmp/test.iso"):
            with self.subTest(name=name), self.assertRaises(RuntimeError), self.select(name):
                self.fail("Invalid name accepted")

    def test_reject_symlink(self):
        self.path.unlink()
        self.path.symlink_to("/etc/passwd")
        with self.assertRaises(OSError), self.select():
            self.fail("Symlink accepted")

    def test_reject_permissions_and_alignment(self):
        self.path.chmod(0o644)
        with self.assertRaises(RuntimeError), self.select():
            self.fail("Unsafe permissions accepted")
        self.path.chmod(0o600)
        self.path.write_bytes(b"bad")
        with self.assertRaises(RuntimeError), self.select():
            self.fail("Unaligned image accepted")

    def test_reject_mount_change(self):
        self.storage.validate_root.side_effect = [10, 11]
        with self.assertRaises(RuntimeError), self.select():
            self.fail("Mount change accepted")

    def test_reject_nested_mount(self):
        self.storage.mount_id.return_value = 11
        with self.assertRaises(RuntimeError), self.select():
            self.fail("Unexpected mount accepted")

    def test_reject_fifo_without_blocking(self):
        self.path.unlink()
        os.mkfifo(self.path, 0o600)
        with self.assertRaises(RuntimeError), self.select():
            self.fail("FIFO accepted")
