"""Journal tests in temporary directories; no real USB or SD operations."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from media_journal import Journal, classify, expected_path


@unittest.skipUnless(os.geteuid() == 0, "Journal ownership checks require root")
class JournalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.fd)
        self.journal = Journal(self.fd)
        self.record = {"version": 1, "phase": "pending", "transaction": "a" * 32,
                       "invocation": "b" * 32, "kind": "iso", "name": "test.iso",
                       "device": 1, "inode": 2, "size": 2048, "mount_id": 3}
        self.path = expected_path(self.record)
        self.invocation = self.record["invocation"]
        self.file = self.directory / "media.json"

    def test_transaction_roundtrip(self):
        self.assertIsNone(self.journal.read())
        self.journal.begin(self.record, "")
        self.assertEqual(self.journal.read(), self.record)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.journal.mark_attached(self.record, self.path, self.invocation)
        self.assertEqual(self.journal.read(), {**self.record, "phase": "attached"})
        self.journal.clear_empty("")
        self.assertIsNone(self.journal.read())

    def test_classification(self):
        attached = {**self.record, "phase": "attached"}
        for record, backing, invocation, wanted in (
            (None, "", self.invocation, "empty"),
            (self.record, "", self.invocation, "stale-empty"),
            (attached, "", self.invocation, "stale-empty"),
            (None, self.path, self.invocation, "foreign"),
            (self.record, self.path, self.invocation, "uncertain"),
            (attached, self.path, "c" * 32, "uncertain"),
            (attached, "/other.iso", self.invocation, "uncertain"),
            (attached, self.path, self.invocation, "recorded"),
        ):
            with self.subTest(wanted=wanted):
                self.assertEqual(classify(record, backing, invocation), wanted)

    def test_reject_occupied_or_duplicate_begin(self):
        with self.assertRaises(RuntimeError):
            self.journal.begin(self.record, self.path)
        self.journal.begin(self.record, "")
        with self.assertRaises(RuntimeError):
            self.journal.begin(self.record, "")
        self.assertEqual(self.journal.read(), self.record)

    def test_mismatched_attach_or_occupied_clear(self):
        self.journal.begin(self.record, "")
        for path, invocation in (("/other.iso", self.invocation), (self.path, "c" * 32)):
            with self.assertRaises(RuntimeError):
                self.journal.mark_attached(self.record, path, invocation)
        with self.assertRaises(RuntimeError):
            self.journal.clear_empty(self.path)
        self.assertEqual(self.journal.read(), self.record)

    def test_reject_invalid_record(self):
        for changes in ({"name": "../test.iso"}, {"size": 1}, {"inode": True}, {"phase": "other"}):
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                self.journal.begin({**self.record, **changes}, "")
        self.assertIsNone(self.journal.read())

    def test_reject_corruption_and_unsafe_file(self):
        self.file.write_text("not json")
        self.file.chmod(0o600)
        with self.assertRaises(ValueError):
            self.journal.read()
        self.file.unlink()
        self.file.symlink_to("/etc/passwd")
        with self.assertRaises(OSError):
            self.journal.read()
        self.file.unlink()
        self.journal.begin(self.record, "")
        self.file.chmod(0o644)
        with self.assertRaises(RuntimeError):
            self.journal.read()

    def test_failed_replace_preserves_pending(self):
        self.journal.begin(self.record, "")
        with patch("media_journal.os.replace", side_effect=OSError("simulated")):
            with self.assertRaises(OSError):
                self.journal.mark_attached(self.record, self.path, self.invocation)
        self.assertEqual(self.journal.read(), self.record)
        self.assertEqual(list(self.directory.iterdir()), [self.file])

    def test_unsafe_directory_rejected(self):
        self.directory.chmod(0o755)
        with self.assertRaises(RuntimeError):
            Journal(self.fd)
