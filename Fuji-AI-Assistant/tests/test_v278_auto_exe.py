# -*- coding: utf-8 -*-
"""v2.7.8: first run auto-builds Ayesha.exe, no bat hassle."""
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import exe_builder


def _fake_root(tmp):
    root = pathlib.Path(tmp)
    (root / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (root / "build_app.spec").write_text("# spec\n", encoding="utf-8")
    return root


class AutoExeTests(unittest.TestCase):
    def test_missing_exe_needs_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(exe_builder.needs_build(_fake_root(tmp)))

    def test_fresh_exe_no_rebuild_stale_rebuilds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _fake_root(tmp)
            (root / "Ayesha.exe").write_bytes(b"x" * 2_000_000)
            stamp = {"fingerprint": exe_builder.source_fingerprint(root)}
            (root / exe_builder.STAMP_NAME).write_text(
                json.dumps(stamp), encoding="utf-8")
            self.assertFalse(exe_builder.needs_build(root))
            (root / "main.py").write_text("print('new')\n",
                                          encoding="utf-8")
            self.assertTrue(exe_builder.needs_build(root))

    def test_settings_change_does_not_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _fake_root(tmp)
            before = exe_builder.source_fingerprint(root)
            (root / "ayesha_settings.json").write_text(
                '{"theme":"light"}', encoding="utf-8")
            self.assertEqual(before,
                             exe_builder.source_fingerprint(root))

    def test_disabled_by_env(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            root = _fake_root(tmp)
            os.environ["AYESHA_AUTO_EXE"] = "0"
            try:
                self.assertFalse(exe_builder.needs_build(root))
            finally:
                del os.environ["AYESHA_AUTO_EXE"]

    def test_main_and_bootstrap_hook_auto_build(self):
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        boot = (ROOT / "bootstrap.py").read_text(encoding="utf-8")
        self.assertIn("core.exe_builder", main)
        self.assertIn("Ayesha.exe তৈরি হয়ে গেছে", main)
        self.assertIn("needs_build", boot)
        self.assertIn("build_setup.bat আলাদা করে চালাতে হবে না", boot)

    def test_run_bat_prefers_exe(self):
        bat = (ROOT / "run.bat").read_text(encoding="utf-8")
        self.assertIn('if exist "%~dp0Ayesha.exe"', bat)
        build = (ROOT / "build_setup.bat").read_text(encoding="utf-8")
        self.assertIn("core.exe_builder", build)


if __name__ == "__main__":
    unittest.main()
