"""Regression tests for the real CLI parser and dispatch; hardware is mocked."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import virtual_media_manager as vm


class CLITests(unittest.TestCase):
    def invoke(self, *argv, error=None):
        base = {"mock": True}
        output = io.StringIO()
        with patch.object(sys, "argv", ["virtual_media_manager.py", *argv]), \
             patch.object(vm.os, "geteuid", return_value=0), \
             patch.object(vm.runpy, "run_path", return_value=base) as load, \
             patch.object(vm, "status", return_value={"ready": True, "occupied": False}) as status, \
             patch.object(vm, "check_image", return_value={"ready": True, "attached": False},
                          side_effect=error) as image, redirect_stdout(output):
            code = vm.main()
        return code, json.loads(output.getvalue()), base, load, status, image

    def test_status_dispatch(self):
        code, data, base, load, status, image = self.invoke("status")
        self.assertEqual(code, 0)
        self.assertFalse(data["occupied"])
        load.assert_called_once()
        status.assert_called_once_with(base)
        image.assert_not_called()

    def test_check_image_dispatch_both_kinds(self):
        for kind in ("iso", "img"):
            with self.subTest(kind=kind):
                name = "vm-test." + kind
                code, data, base, load, status, image = self.invoke("check-image", kind, name)
                self.assertEqual(code, 0)
                self.assertFalse(data["attached"])
                load.assert_called_once()
                status.assert_not_called()
                image.assert_called_once_with(base, kind, name)

    def test_missing_or_extra_arguments_rejected_before_loading(self):
        for argv in (("check-image",), ("check-image", "iso"),
                     ("status", "iso"), ("status", "img", "vm-test.img")):
            with self.subTest(argv=argv):
                code, data, _, load, status, image = self.invoke(*argv)
                self.assertEqual(code, 2)
                self.assertFalse(data["ready"])
                load.assert_not_called()
                status.assert_not_called()
                image.assert_not_called()

    def test_invalid_kind_rejected_by_parser(self):
        with patch.object(sys, "argv", ["virtual_media_manager.py", "check-image", "zip", "test.zip"]), \
             patch.object(vm.runpy, "run_path") as load, redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                vm.main()
        self.assertEqual(raised.exception.code, 2)
        load.assert_not_called()

    def test_image_error_returns_json_and_exit_two(self):
        code, data, base, _, status, image = self.invoke(
            "check-image", "iso", "missing.iso", error=RuntimeError("Image missing"))
        self.assertEqual(code, 2)
        self.assertEqual(data, {"ready": False, "error": "Image missing"})
        status.assert_not_called()
        image.assert_called_once_with(base, "iso", "missing.iso")
