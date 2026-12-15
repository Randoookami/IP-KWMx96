"""Runtime journal, bounded locking and service integration with mocked USB."""
from contextlib import nullcontext, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import media_runtime as runtime
import virtual_media_manager as vm


@unittest.skipUnless(os.geteuid() == 0, "Runtime ownership checks require root")
class RuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_missing_directory_read_only_and_create(self):
        with runtime.open_journal(run_dir=self.root) as journal:
            self.assertIsNone(journal)
        path = self.root / runtime.DIRECTORY
        self.assertFalse(path.exists())
        with runtime.open_journal(run_dir=self.root, create=True) as journal:
            self.assertIsNone(journal.read())
        self.assertEqual(path.stat().st_mode & 0o777, 0o700)
        with runtime.open_journal(run_dir=self.root) as journal:
            self.assertIsNone(journal.read())

    def test_reject_runtime_symlink_and_permissions(self):
        path = self.root / runtime.DIRECTORY
        path.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(OSError), runtime.open_journal(run_dir=self.root):
            self.fail("Symlink accepted")
        path.unlink()
        path.mkdir(mode=0o755)
        with self.assertRaises(RuntimeError), runtime.open_journal(run_dir=self.root):
            self.fail("Unsafe directory accepted")

    def test_bounded_wait_timeout(self):
        path = self.root / "lock"
        with runtime.lock(path):
            start = time.monotonic()
            with self.assertRaises(BlockingIOError), runtime.lock(path, wait_seconds=0.1):
                self.fail("Unexpected lock acquisition")
            self.assertGreaterEqual(time.monotonic() - start, 0.09)

    def test_wait_acquires_after_release(self):
        path = self.root / "lock"
        held = threading.Event()
        release = threading.Event()
        def worker():
            with runtime.lock(path):
                held.set()
                release.wait(2)
        thread = threading.Thread(target=worker)
        thread.start()
        timer = threading.Timer(0.1, release.set)
        try:
            self.assertTrue(held.wait(1))
            timer.start()
            with runtime.lock(path, wait_seconds=1):
                self.assertTrue(release.is_set())
        finally:
            release.set()
            timer.cancel()
            thread.join(2)


class InspectionTests(unittest.TestCase):
    def inspect(self, backing="", journal=None, invocation="a" * 32, final=None):
        base = {"LUN": Path("/fake/lun"), "read": Mock(return_value=backing)}
        with patch.object(vm, "lock", return_value=nullcontext()), \
             patch.object(vm, "check_unit", side_effect=[{"InvocationID": invocation},
                          {"InvocationID": final if final is not None else invocation}]), \
             patch.object(vm, "validate_bound"), \
             patch.object(vm, "open_journal", return_value=nullcontext(journal)):
            return vm.journal_status(base)

    def test_missing_journal_and_empty(self):
        data = self.inspect()
        self.assertTrue(data["ready"])
        self.assertEqual(data["journal_state"], "empty")
        self.assertFalse(data["runtime_directory_present"])
        self.assertFalse(data["ownership_verified"])

    def test_foreign_is_not_ready(self):
        data = self.inspect("/other.iso")
        self.assertFalse(data["ready"])
        self.assertEqual(data["journal_state"], "foreign")
        self.assertTrue(data["occupied"])

    def test_changed_invocation_rejected(self):
        with self.assertRaises(RuntimeError):
            self.inspect(final="b" * 32)

    def test_cli_journal_status_dispatch(self):
        for ready in (True, False):
            with self.subTest(ready=ready), \
                 patch.object(sys, "argv", ["virtual_media_manager.py", "journal-status"]), \
                 patch.object(vm.os, "geteuid", return_value=0), \
                 patch.object(vm.runpy, "run_path", return_value={}), \
                 patch.object(vm, "journal_status", return_value={"ready": ready}) as inspect, \
                 redirect_stdout(io.StringIO()) as output:
                self.assertEqual(vm.main(), 0 if ready else 2)
                self.assertEqual(json.loads(output.getvalue()), {"ready": ready})
                inspect.assert_called_once_with({})


class ServiceTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "scripts/gadget-service.py"
        spec = importlib.util.spec_from_file_location("gadget_service_test", path)
        self.service = importlib.util.module_from_spec(spec)
        with patch("runpy.run_path", return_value={"MICE": []}):
            spec.loader.exec_module(self.service)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.service.G = Path(temp.name) / "gadget"
        self.service.MEDIA = self.service.G / "functions/media"
        self.service.MEDIA_LINK = self.service.G / "configs/media"

    def test_start_refuses_existing_record(self):
        journal = Mock()
        journal.read.return_value = {"phase": "pending"}
        with patch.object(runtime, "lock", return_value=nullcontext()) as lock, \
             patch.object(runtime, "open_journal", return_value=nullcontext(journal)), \
             patch.object(self.service, "start_media") as start:
            with self.assertRaises(RuntimeError):
                self.service.media_action("start")
            start.assert_not_called()
            lock.assert_called_once_with(runtime.GADGET_LOCK, wait_seconds=8)

    def test_start_empty_journal(self):
        journal = Mock()
        journal.read.return_value = None
        with patch.object(runtime, "lock", return_value=nullcontext()), \
             patch.object(runtime, "open_journal", return_value=nullcontext(journal)) as open_journal, \
             patch.object(self.service, "start_media") as start:
            self.service.media_action("start")
            open_journal.assert_called_once_with(create=True)
            start.assert_called_once_with()

    def test_failed_stop_never_clears_journal(self):
        with patch.object(runtime, "lock", return_value=nullcontext()), \
             patch.object(runtime, "open_journal") as open_journal, \
             patch.object(self.service, "stop_media", side_effect=RuntimeError("occupied")):
            with self.assertRaises(RuntimeError):
                self.service.media_action("stop")
            open_journal.assert_not_called()

    def test_successful_stop_clears_only_after_removal(self):
        journal = Mock()
        with patch.object(runtime, "lock", return_value=nullcontext()), \
             patch.object(runtime, "open_journal", return_value=nullcontext(journal)), \
             patch.object(self.service, "stop_media") as stop:
            self.service.media_action("stop")
            stop.assert_called_once_with()
            journal.clear_empty.assert_called_once_with("")
        self.service.MEDIA.mkdir(parents=True)
        with patch.object(runtime, "lock", return_value=nullcontext()), \
             patch.object(runtime, "open_journal") as open_journal, \
             patch.object(self.service, "stop_media"):
            with self.assertRaises(RuntimeError):
                self.service.media_action("stop")
            open_journal.assert_not_called()

    def test_legacy_dispatch_unchanged(self):
        for action in ("start", "stop"):
            with self.subTest(action=action), \
                 patch.object(sys, "argv", ["gadget-service.py", action]), \
                 patch.object(self.service.os, "geteuid", return_value=0), \
                 patch.object(self.service, action) as legacy, \
                 patch.object(self.service, "media_action") as media:
                self.service.main()
                legacy.assert_called_once_with()
                media.assert_not_called()

    def test_strict_empty_validation_default(self):
        service = self.service
        service.CFG = service.G / "configs/c.1"
        service.MEDIA = service.G / "functions" / service.MEDIA_NAME
        service.MEDIA_LINK = service.CFG / service.MEDIA_NAME
        service.LUN = service.MEDIA / "lun.0"
        service.ROLE = service.G / "role"
        service.FUNCTIONS = []
        service.DEVICE = {}
        service.STRINGS = {}
        service.LUN.mkdir(parents=True)
        (service.CFG / "strings/0x409").mkdir(parents=True)
        service.MEDIA_LINK.symlink_to(service.MEDIA)
        for path, value in ((service.ROLE, "device"), (service.G / "UDC", service.UDC),
                            (service.CFG / "bmAttributes", "0xc0"), (service.CFG / "MaxPower", "2"),
                            (service.CFG / "strings/0x409/configuration", "HID Keyboard"),
                            (service.LUN / "removable", "1"), (service.LUN / "cdrom", "1"),
                            (service.LUN / "ro", "1"), (service.LUN / "file", "/other.iso")):
            path.write_text(value)
        with self.assertRaisesRegex(RuntimeError, "Unexpected Mass Storage file"):
            service.validate(media=True)
        service.validate(media=True, require_empty=False)
        (service.LUN / "file").write_text("")
        service.validate(media=True)
        (service.LUN / "cdrom").write_text("0")
        self.assertEqual(service.media_mode(), "disk")
        with self.assertRaisesRegex(RuntimeError, "Unexpected Mass Storage cdrom"):
            service.validate(media=True)
        service.validate(media=True, mode="disk")
        (service.LUN / "ro").write_text("0")
        with self.assertRaisesRegex(RuntimeError, "Unexpected Mass Storage ro"):
            service.validate(media=True, mode="disk")
