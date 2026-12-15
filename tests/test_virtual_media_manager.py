"""Host-side VM-07.2A tests: no real ConfigFS, systemd or storage access."""
from contextlib import nullcontext
import fcntl
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import virtual_media_manager as vm


class CoreTests(unittest.TestCase):
    def properties(self):
        return {"ActiveState": "active", "SubState": "exited", "Result": "success",
                "NeedDaemonReload": "no", "ExecStart": f"argv[]={vm.COMMAND} start --virtual-media ;",
                "ExecStop": f"argv[]={vm.COMMAND} stop --virtual-media ;"}

    def test_effective_opt_in(self):
        with patch.object(vm, "unit_properties", return_value=self.properties()):
            vm.check_unit()

    def test_reject_inactive_legacy_reload_and_multiple_commands(self):
        for key, value in (("ActiveState", "inactive"), ("NeedDaemonReload", "yes"),
                           ("Result", "exit-code"), ("ExecStart", f"argv[]={vm.COMMAND} start ;"),
                           ("ExecStop", self.properties()["ExecStop"] * 2)):
            with self.subTest(key=key, value=value):
                props = self.properties()
                props[key] = value
                with patch.object(vm, "unit_properties", return_value=props):
                    with self.assertRaises(RuntimeError):
                        vm.check_unit()

    def test_status_without_storage_and_no_physical_claim(self):
        base = {"U": Path("/fake/udc"), "read": Mock(side_effect=["configured", "high-speed"])}
        with patch.object(vm, "lock", return_value=nullcontext()), \
             patch.object(vm, "check_unit") as unit, \
             patch.object(vm, "validate_empty", return_value="cdrom") as validate, \
             patch.object(vm, "storage_snapshot", return_value={"ready": False}):
            result = vm.status(base)
        self.assertTrue(result["ready"])
        self.assertFalse(result["storage"]["ready"])
        self.assertFalse(result["udc"]["physical_connection_verified"])
        self.assertFalse(result["mutations_supported"])
        self.assertEqual(unit.call_count, 2)
        self.assertEqual(validate.call_count, 2)

    def test_disk_status_and_mode_change(self):
        base = {"U": Path("/fake/udc"), "read": Mock(side_effect=["configured", "high-speed"])}
        with patch.object(vm, "lock", return_value=nullcontext()), \
             patch.object(vm, "check_unit"), \
             patch.object(vm, "validate_empty", return_value="disk"), \
             patch.object(vm, "storage_snapshot", return_value={"ready": True}):
            self.assertEqual(vm.status(base)["mode"], "disk")
        with patch.object(vm, "lock", return_value=nullcontext()), \
             patch.object(vm, "check_unit"), \
             patch.object(vm, "validate_empty", side_effect=["disk", "cdrom"]), \
             patch.object(vm, "storage_snapshot", return_value={"ready": True}):
            with self.assertRaisesRegex(RuntimeError, "Media mode changed"):
                vm.status(base)

    def test_invalid_gadget_never_inspects_storage(self):
        with patch.object(vm, "lock", return_value=nullcontext()), \
             patch.object(vm, "check_unit"), \
             patch.object(vm, "validate_empty", side_effect=RuntimeError("nonempty")), \
             patch.object(vm, "storage_snapshot") as storage:
            with self.assertRaises(RuntimeError):
                vm.status({})
        storage.assert_not_called()

    @unittest.skipUnless(os.geteuid() == 0, "Lock ownership checks require root")
    def test_lock_contention_and_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "lock"
            with vm.lock(path, strict=True):
                with self.assertRaises(BlockingIOError):
                    with vm.lock(path, strict=True):
                        self.fail("Unexpected concurrent lock")
            with vm.lock(path, strict=True):
                self.assertTrue(path.is_file())

    @unittest.skipUnless(os.geteuid() == 0, "Lock ownership checks require root")
    def test_lock_rejects_symlink_and_unsafe_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "lock"
            target = Path(directory) / "target"
            target.touch(mode=0o600)
            path.symlink_to(target)
            with self.assertRaises(OSError):
                with vm.lock(path):
                    self.fail("Symlink accepted")
            path.unlink()
            path.touch(mode=0o600)
            path.chmod(0o666)
            with self.assertRaises(RuntimeError):
                with vm.lock(path):
                    self.fail("Unsafe mode accepted")


if __name__ == "__main__":
    unittest.main()
