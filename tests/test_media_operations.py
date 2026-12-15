"""Exercise transaction ordering with real temporary journal and mocked USB/SD."""
from contextlib import nullcontext, redirect_stdout
import errno
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import media_operations as ops
from media_journal import Journal
import virtual_media_manager as vm

INV = "b" * 32
PATH = "/mnt/kvm-storage/media/iso/test.iso"


@unittest.skipUnless(os.geteuid() == 0, "Journal requires root")
class OperationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.fd = os.open(temp.name, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.fd)
        self.journal = Journal(self.fd)
        self.file = Path(temp.name) / "image"
        self.file.write_bytes(bytes(2048))
        self.image = os.open(self.file, os.O_RDONLY)
        self.addCleanup(os.close, self.image)
        self.backing = ""
        self.shape = "optical"
        self.expected = PATH
        self.unit = (("active", "exited"), INV, "success")
        self.base = {"UDC": "udc", "LUN": Path("/fake/lun"),
                     "read": lambda _: self.backing, "put": Mock(side_effect=self.write)}
        self.storage = Mock(LOCK="storage-lock")
        self.storage.storage.return_value = nullcontext((1, 3, {}))
        self.storage.validate_root.return_value = 3
        self.storage.mount_id.return_value = 3
        self.selection = Mock(return_value=nullcontext((self.image, {})))
        for obj, attr, kwargs in (
            (ops, "lock", {"side_effect": lambda *a, **k: nullcontext()}),
            (ops, "unit_snapshot", {"side_effect": lambda *a: self.unit}),
            (ops, "gadget_snapshot", {"side_effect": lambda _: (self.shape, "udc", self.backing)}),
            (ops, "open_journal", {"return_value": nullcontext(self.journal)}),
            (ops, "open_image", {"new": self.selection}),
            (ops.os, "readlink", {"side_effect": lambda _: self.expected}),
        ):
            p = patch.object(obj, attr, **kwargs)
            p.start()
            self.addCleanup(p.stop)
        p = patch.dict(sys.modules, {"storage_manager": self.storage})
        p.start()
        self.addCleanup(p.stop)

    def write(self, path, value):
        self.assertEqual(path, self.base["LUN"] / "file")
        if value:
            self.assertEqual(self.journal.read()["phase"], "pending")
            self.assertEqual(value, f"/proc/{os.getpid()}/fd/{self.image}")
            self.backing = self.expected
        else:
            self.assertEqual(self.journal.read()["phase"], "attached")
            self.backing = ""

    def run_op(self, action, name=None, *, kind="iso"):
        return ops.operate(self.base, lambda: {}, vm.COMMAND, action, name, kind=kind)

    def insert(self):
        return self.run_op("insert", "test.iso")

    def test_roundtrip_and_status(self):
        self.assertEqual(self.run_op("media-status")["journal_state"], "empty")
        result = self.insert()
        self.assertTrue(result["occupied"])
        self.assertEqual(self.journal.read()["phase"], "attached")
        self.assertEqual(self.run_op("media-status")["image"]["name"], "test.iso")
        self.assertFalse(self.run_op("eject")["occupied"])
        self.assertIsNone(self.journal.read())
        self.assertEqual(self.base["put"].call_count, 2)
        self.assertTrue(self.run_op("eject")["ready"])
        self.assertEqual(self.base["put"].call_count, 2)

    def test_disk_roundtrip(self):
        self.shape = "disk"
        self.expected = "/mnt/kvm-storage/media/img/test.img"
        result = self.run_op("insert", "test.img", kind="img")
        self.assertEqual(result["mode"], "disk")
        self.assertTrue(result["occupied"])
        self.assertEqual(self.journal.read()["kind"], "img")
        self.selection.assert_called_once_with(self.storage, 1, 3, {}, "img", "test.img")
        self.assertEqual(self.run_op("media-status")["journal_state"], "recorded")
        self.assertFalse(self.run_op("eject")["occupied"])
        self.assertIsNone(self.journal.read())

    def test_kind_mismatch_rejected_before_storage(self):
        for shape, kind in (("optical", "img"), ("disk", "iso")):
            self.shape = shape
            with self.assertRaisesRegex(RuntimeError, "Image type does not match"):
                self.run_op("insert", "test." + kind, kind=kind)
        self.selection.assert_not_called()
        self.base["put"].assert_not_called()
        self.assertIsNone(self.journal.read())

    def test_mode_mismatch_record_not_ejected(self):
        self.insert()
        self.shape = "disk"
        self.assertEqual(self.run_op("media-status")["journal_state"], "uncertain")
        with self.assertRaises(RuntimeError):
            self.run_op("eject")
        self.assertEqual(self.base["put"].call_count, 1)
        self.assertEqual(self.journal.read()["kind"], "iso")

    def test_no_replace_and_no_foreign_eject(self):
        self.backing = PATH
        for action, name in (("insert", "test.iso"), ("eject", None)):
            with self.assertRaises(RuntimeError):
                self.run_op(action, name)
        self.assertFalse(self.run_op("media-status")["ready"])
        self.base["put"].assert_not_called()

    def test_failed_attach_retains_pending(self):
        self.base["put"].side_effect = OSError("attach failed")
        with self.assertRaises(OSError):
            self.insert()
        self.assertEqual(self.journal.read()["phase"], "pending")
        self.assertEqual(self.run_op("media-status")["journal_state"], "stale-empty")

    def test_failed_commit_retains_pending_occupied(self):
        with patch.object(self.journal, "mark_attached", side_effect=OSError("commit failed")):
            with self.assertRaises(OSError):
                self.insert()
        self.assertEqual(self.run_op("media-status")["journal_state"], "uncertain")
        with self.assertRaises(RuntimeError):
            self.run_op("eject")
        self.assertEqual(self.base["put"].call_count, 1)

    def test_busy_preserves_record(self):
        self.insert()
        self.base["put"].side_effect = OSError(errno.EBUSY, "busy")
        with self.assertRaises(OSError):
            self.run_op("eject")
        self.assertEqual(self.journal.read()["phase"], "attached")
        self.assertEqual(self.backing, PATH)

    def test_storage_change_before_attach(self):
        self.storage.validate_root.return_value = 4
        with self.assertRaises(RuntimeError):
            self.insert()
        self.base["put"].assert_not_called()
        self.assertEqual(self.journal.read()["phase"], "pending")

    def test_inactive_and_missing_runtime_refused(self):
        self.unit = (("failed", "failed"), INV, "exit-code")
        with self.assertRaises(RuntimeError):
            self.insert()
        self.unit = (("active", "exited"), INV, "success")
        with patch.object(ops, "open_journal", return_value=nullcontext(None)):
            with self.assertRaises(RuntimeError):
                self.insert()
        self.base["put"].assert_not_called()

    def test_host_eject_leaves_stale_record(self):
        self.insert()
        self.backing = ""
        self.assertEqual(self.run_op("media-status")["journal_state"], "stale-empty")
        with self.assertRaises(RuntimeError):
            self.insert()
        self.assertEqual(self.base["put"].call_count, 1)


class CLIOperationTests(unittest.TestCase):
    def test_dispatch_and_rejection(self):
        for argv, accepted in ((["media-status"], True), (["insert", "iso", "test.iso"], True),
                               (["eject", "--target-idle"], True), (["eject"], False),
                               (["insert", "img", "test.img"], True), (["insert", "iso"], False),
                               (["insert", "iso", "test.iso", "--target-idle"], False)):
            with self.subTest(argv=argv), patch.object(sys, "argv", ["vm", *argv]), \
                 patch.object(vm.os, "geteuid", return_value=0), \
                 patch.object(vm.runpy, "run_path", return_value={}) as load, \
                 patch.object(ops, "operate", return_value={"ready": True}) as call, \
                 redirect_stdout(io.StringIO()) as output:
                self.assertEqual(vm.main(), 0 if accepted else 2)
                self.assertEqual(json.loads(output.getvalue())["ready"], accepted)
                self.assertEqual(call.call_count, int(accepted))
                self.assertEqual(load.call_count, int(accepted))
