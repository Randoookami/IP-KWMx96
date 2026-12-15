"""Guarded eject policy and service stop ordering; no live USB/SD writes."""
from contextlib import nullcontext
import errno
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import media_runtime
from media_lifecycle import release_recorded

INVOCATION = "b" * 32
BACKING = "/mnt/kvm-storage/media/iso/test.iso"
RECORD = {"version": 1, "phase": "attached", "transaction": "a" * 32,
          "invocation": INVOCATION, "kind": "iso", "name": "test.iso",
          "device": 1, "inode": 2, "size": 2048, "mount_id": 3}


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.journal = Mock()
        self.journal.read.return_value = RECORD.copy()
        self.clear = Mock()

    def test_empty_is_noop(self):
        self.assertFalse(release_recorded(None, "", lambda: "", self.clear))
        self.clear.assert_not_called()

    def test_committed_release_does_not_clear_journal(self):
        read = Mock(side_effect=[BACKING, BACKING, ""])
        self.assertTrue(release_recorded(self.journal, INVOCATION, read, self.clear))
        self.clear.assert_called_once_with()
        self.journal.clear_empty.assert_not_called()

    def test_foreign_pending_mismatch_and_invalid_invocation_rejected(self):
        for record, invocation, backing in (
            (None, INVOCATION, BACKING),
            ({**RECORD, "phase": "pending"}, INVOCATION, BACKING),
            (RECORD, "c" * 32, BACKING),
            (RECORD, INVOCATION, "/other.iso"),
            (RECORD, "", BACKING),
            (RECORD, "0" * 32, BACKING),
        ):
            with self.subTest(record=record, invocation=invocation, backing=backing):
                self.journal.read.return_value = record
                with self.assertRaises(RuntimeError):
                    release_recorded(self.journal, invocation, lambda: backing, self.clear)
        self.clear.assert_not_called()
        self.journal.clear_empty.assert_not_called()

    def test_wrong_kind_refuses_release(self):
        with self.assertRaises(RuntimeError):
            release_recorded(self.journal, INVOCATION, lambda: BACKING, self.clear, kind="img")
        self.clear.assert_not_called()

    def test_backing_change_before_write(self):
        read = Mock(side_effect=[BACKING, "/other.iso"])
        with self.assertRaises(RuntimeError):
            release_recorded(self.journal, INVOCATION, read, self.clear)
        self.clear.assert_not_called()

    def test_host_prevents_removal(self):
        self.clear.side_effect = OSError(errno.EBUSY, "host prevented removal")
        with self.assertRaises(OSError) as caught:
            release_recorded(self.journal, INVOCATION, lambda: BACKING, self.clear)
        self.assertEqual(caught.exception.errno, errno.EBUSY)
        self.clear.assert_called_once_with()
        self.journal.clear_empty.assert_not_called()

    def test_nonempty_readback(self):
        with self.assertRaises(RuntimeError):
            release_recorded(self.journal, INVOCATION, lambda: BACKING, self.clear)
        self.clear.assert_called_once_with()
        self.journal.clear_empty.assert_not_called()


class StopOrderingTests(unittest.TestCase):
    def setUp(self):
        script = Path(__file__).resolve().parents[1] / "scripts/gadget-service.py"
        spec = importlib.util.spec_from_file_location("gadget_stop_test", script)
        self.service = importlib.util.module_from_spec(spec)
        with patch("runpy.run_path", return_value={"MICE": []}):
            spec.loader.exec_module(self.service)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        s = self.service
        s.ROOT = Path(temp.name)
        s.G = s.ROOT / "x96kvm"
        s.MEDIA = s.G / "functions/mass_storage.media"
        s.LUN = s.MEDIA / "lun.0"
        s.MEDIA_LINK = s.G / "configs/c.1/mass_storage.media"
        s.LUN.mkdir(parents=True)
        s.MEDIA_LINK.parent.mkdir(parents=True)
        s.MEDIA_LINK.symlink_to(s.MEDIA)
        self.file = s.LUN / "file"
        self.file.write_text(BACKING)
        (s.LUN / "cdrom").write_text("1")
        (s.G / "UDC").write_text(s.UDC)
        self.journal = Mock()
        self.journal.read.return_value = RECORD.copy()

    def run_stop(self, failure=False):
        s = self.service
        events = []
        def validate(media=False, *, require_empty=True, mode="cdrom"):
            if media and require_empty:
                self.assertEqual(s.read(self.file), "")
            events.append("validate")
        original = s.put
        def put(path, value):
            if path == self.file:
                events.append("eject")
                if failure:
                    raise OSError(errno.EBUSY, "host prevented removal")
                original(path, value)
            else:
                self.assertEqual(s.read(self.file), "")
                events.append("unbind")
                original(path, value)
        # Emulate ConfigFS removal without treating attribute files as children.
        original_rmdir = Path.rmdir
        def rmdir(path):
            if path == s.MEDIA:
                self.file.unlink()
                (s.LUN / "cdrom").unlink()
                original_rmdir(s.LUN)
                events.append("remove")
            original_rmdir(path)
        with patch.object(s, "validate", side_effect=validate), \
             patch.object(s, "put", side_effect=put), \
             patch.object(Path, "rmdir", rmdir), \
             patch.object(media_runtime, "open_journal", return_value=nullcontext(self.journal)), \
             patch.dict(os.environ, {"INVOCATION_ID": INVOCATION}):
            if failure:
                with self.assertRaises(OSError):
                    s.stop_media()
            else:
                s.stop_media()
        return events

    def test_eject_before_unbind_and_remove(self):
        self.assertEqual(self.run_stop(), ["validate", "eject", "validate", "unbind", "remove", "validate"])
        self.assertFalse(self.service.MEDIA.exists())
        self.journal.clear_empty.assert_not_called()

    def test_refused_eject_preserves_binding_and_function(self):
        self.assertEqual(self.run_stop(failure=True), ["validate", "eject"])
        self.assertEqual(self.service.read(self.service.G / "UDC"), self.service.UDC)
        self.assertEqual(self.service.read(self.file), BACKING)
        self.assertTrue(self.service.MEDIA_LINK.is_symlink())
        self.journal.clear_empty.assert_not_called()
