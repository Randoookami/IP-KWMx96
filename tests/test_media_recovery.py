"""Recovery policies with mocked systemd and ConfigFS; no real USB writes."""
from contextlib import nullcontext, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import media_recovery as recovery
import virtual_media_manager as vm

INV = "b" * 32
PATH = "/mnt/kvm-storage/media/iso/test.iso"
RECORD = {"version": 1, "phase": "attached", "transaction": "a" * 32,
          "invocation": INV, "kind": "iso", "name": "test.iso",
          "device": 1, "inode": 2, "size": 2048, "mount_id": 3}


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.props = {"ActiveState": "failed", "SubState": "failed", "Result": "exit-code",
                      "NeedDaemonReload": "no", "Job": "0", "InvocationID": INV,
                      "ExecStart": f"argv[]={vm.COMMAND} start --virtual-media ;",
                      "ExecStop": f"argv[]={vm.COMMAND} stop --virtual-media ;"}
        self.journal = Mock()
        self.journal.read.return_value = RECORD.copy()
        self.base = {"LUN": Path("/fake/lun"), "read": Mock(return_value=PATH), "put": Mock()}
        self.gadget = ("optical", "udc", "")

    def run_recovery(self, action, snapshots=None, props=None):
        with patch.object(recovery, "lock", return_value=nullcontext()), \
             patch.object(recovery, "open_journal", return_value=nullcontext(self.journal)), \
             patch.object(recovery, "gadget_snapshot", side_effect=snapshots,
                          return_value=self.gadget):
            return recovery.recover(self.base, props or (lambda: self.props), vm.COMMAND, action)

    def test_inspect_stale_empty_without_write(self):
        result = self.run_recovery("recovery-status")
        self.assertEqual(result["journal_state"], "stale-empty")
        self.assertTrue(result["recover_empty_allowed"])
        self.journal.clear_empty.assert_not_called()
        self.base["put"].assert_not_called()

    def test_clear_after_host_eject_even_without_invocation(self):
        self.props["InvocationID"] = "0" * 32
        result = self.run_recovery("recover-empty")
        self.assertEqual(result["journal_state"], "empty")
        self.assertTrue(result["start_candidate"])
        self.journal.clear_empty.assert_called_once_with("")
        self.base["put"].assert_not_called()

    def test_empty_recovery_refuses_occupied(self):
        self.gadget = ("optical", "udc", PATH)
        with self.assertRaises(RuntimeError):
            self.run_recovery("recover-empty")
        self.journal.clear_empty.assert_not_called()
        self.base["put"].assert_not_called()

    def test_recover_eject_requires_committed_matching_invocation(self):
        self.gadget = ("optical", "udc", PATH)
        for record, invocation in ((None, INV), ({**RECORD, "phase": "pending"}, INV),
                                   (RECORD, ""), (RECORD, "c" * 32)):
            with self.subTest(record=record, invocation=invocation):
                self.journal.read.return_value = record
                self.props["InvocationID"] = invocation
                with self.assertRaises(RuntimeError):
                    self.run_recovery("recover-eject")
        self.base["put"].assert_not_called()
        self.journal.clear_empty.assert_not_called()

    def test_recover_eject_committed(self):
        occupied = ("optical", "udc", PATH)
        self.base["read"].side_effect = [PATH, PATH, ""]
        result = self.run_recovery("recover-eject", [occupied, occupied, self.gadget])
        self.base["put"].assert_called_once_with(self.base["LUN"] / "file", "")
        self.journal.clear_empty.assert_called_once_with("")
        self.assertFalse(result["occupied"])

    def test_disk_recovery_releases_matching_kind(self):
        backing = "/mnt/kvm-storage/media/img/test.img"
        self.journal.read.return_value = {**RECORD, "kind": "img", "name": "test.img"}
        self.gadget = ("disk", "udc", "")
        occupied = ("disk", "udc", backing)
        self.base["read"].side_effect = [backing, backing, ""]
        result = self.run_recovery("recover-eject", [occupied, occupied, self.gadget])
        self.assertEqual(result["gadget_shape"], "disk")
        self.assertTrue(result["start_candidate"])
        self.journal.clear_empty.assert_called_once_with("")

    def test_disk_recovery_refuses_optical_record(self):
        self.gadget = ("disk", "udc", PATH)
        self.assertEqual(self.run_recovery("recovery-status")["journal_state"], "uncertain")
        with self.assertRaises(RuntimeError):
            self.run_recovery("recover-eject")
        self.base["put"].assert_not_called()
        self.journal.clear_empty.assert_not_called()

    def test_eject_failure_preserves_journal(self):
        self.gadget = ("optical", "udc", PATH)
        self.base["put"].side_effect = OSError("busy")
        with self.assertRaises(OSError):
            self.run_recovery("recover-eject")
        self.journal.clear_empty.assert_not_called()

    def test_service_transition_or_job_refused(self):
        for changed in ({"ActiveState": "deactivating"}, {"Job": "12"}, {"Job": None},
                        {"NeedDaemonReload": "yes"}, {"ExecStart": "legacy"}):
            with self.subTest(changed=changed), self.assertRaises(RuntimeError):
                self.run_recovery("recover-empty", props=lambda: {**self.props, **changed})
        self.journal.clear_empty.assert_not_called()

    def test_service_or_gadget_change_refuses_cleanup(self):
        get_props = Mock(side_effect=[self.props, {**self.props, "InvocationID": "c" * 32}])
        with self.assertRaises(RuntimeError):
            self.run_recovery("recover-empty", props=get_props)
        with self.assertRaises(RuntimeError):
            self.run_recovery("recover-empty", [self.gadget, ("optical", "udc", PATH)])
        self.journal.clear_empty.assert_not_called()

    def test_active_eject_refused_and_legacy_bound_not_compatible(self):
        self.props.update(ActiveState="active", SubState="exited", Result="success")
        self.gadget = ("optical", "udc", PATH)
        with self.assertRaises(RuntimeError):
            self.run_recovery("recover-eject")
        self.props.update(ActiveState="inactive", SubState="dead")
        self.gadget = ("hid-only", "udc", "")
        with self.assertRaises(RuntimeError):
            self.run_recovery("recover-empty")
        self.journal.clear_empty.assert_not_called()

    def test_cli_recovery_dispatch_and_confirmation(self):
        for argv, accepted in ((["recovery-status"], True), (["recover-empty"], True),
                               (["recover-eject", "--target-idle"], True),
                               (["recover-eject"], False), (["status", "--target-idle"], False)):
            with self.subTest(argv=argv), patch.object(sys, "argv", ["vm", *argv]), \
                 patch.object(vm.os, "geteuid", return_value=0), \
                 patch.object(vm.runpy, "run_path", return_value={}), \
                 patch.object(recovery, "recover", return_value={"ready": True}) as call, \
                 redirect_stdout(io.StringIO()) as output:
                self.assertEqual(vm.main(), 0 if accepted else 2)
                self.assertEqual(json.loads(output.getvalue())["ready"], accepted)
                self.assertEqual(call.call_count, int(accepted))


class GadgetSnapshotTests(unittest.TestCase):
    def test_absent_foreign_and_optical_shape(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gadget = root / "x96kvm"
            media = gadget / "functions/mass_storage.media"
            lun = media / "lun.0"
            base = {"ROOT": root, "G": gadget, "MEDIA": media, "LUN": lun,
                    "UDC": "udc", "read": lambda p: p.read_text(),
                    "validate": Mock(), "verify_nodes": Mock(), "media_mode": lambda: "cdrom"}
            self.assertEqual(recovery.gadget_snapshot(base), ("absent", "", ""))
            foreign = root / "other"
            foreign.mkdir()
            with self.assertRaises(RuntimeError):
                recovery.gadget_snapshot(base)
            foreign.rmdir()
            lun.mkdir(parents=True)
            (gadget / "UDC").write_text("udc")
            (lun / "file").write_text(PATH)
            self.assertEqual(recovery.gadget_snapshot(base), ("optical", "udc", PATH))
            base["validate"].assert_called_once_with(media=True, require_empty=False, mode="cdrom")
            base["verify_nodes"].assert_called_once_with()
