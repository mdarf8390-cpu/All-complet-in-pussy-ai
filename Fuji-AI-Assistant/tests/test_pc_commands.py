"""Tests for automation/pc_commands.py (headless, no GUI/network).

Windows-only behaviour is exercised by mocking ``_is_windows`` and
subprocess; file operations run inside a temporary HOME; the action log
is written to a temporary cwd.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from automation import pc_commands as pc
from automation.pc_commands import ACTIONS, execute_pc_command, parse_pc_command


class ParseExamplesTests(unittest.TestCase):
    """Every example utterance from the spec must parse."""

    def assertAction(self, text, action, consequential=None):
        cmd = parse_pc_command(text)
        self.assertIsNotNone(cmd, text)
        self.assertEqual(cmd["action"], action, text)
        self.assertIn("params", cmd)
        self.assertTrue(cmd["description_bn"], text)
        if consequential is not None:
            self.assertEqual(cmd["consequential"], consequential, text)
        return cmd

    def test_spec_examples(self):
        self.assertAction("কম্পিউটার বন্ধ করো", "shutdown", True)
        self.assertAction("shutdown", "shutdown", True)
        self.assertAction("রিস্টার্ট করো", "restart", True)
        self.assertAction("লক করো", "lock", False)
        self.assertAction("ভলিউম বাড়াও", "volume_up", False)
        cmd = self.assertAction("ভলিউম ৫০ করো", "volume_set", False)
        self.assertEqual(cmd["params"]["level"], 50)  # Bangla digits
        self.assertAction("স্ক্রিনশট নাও", "screenshot", False)
        self.assertAction("নোটপ্যাড বন্ধ করো", "close_app", True)
        cmd = self.assertAction("ডেস্কটপে নতুন ফোল্ডার বানাও প্রজেক্ট",
                                "create_folder", False)
        self.assertEqual(cmd["params"], {"name": "প্রজেক্ট", "location": "desktop"})
        cmd = self.assertAction("ফাইল খুঁজো report", "search_files", False)
        self.assertEqual(cmd["params"]["query"], "report")
        cmd = self.assertAction("টাইপ করো হ্যালো", "type_text", True)
        self.assertEqual(cmd["params"]["text"], "হ্যালো")
        cmd = self.assertAction("কমান্ড চালাও: ipconfig", "run_command", True)
        self.assertEqual(cmd["params"]["command"], "ipconfig")
        self.assertIn("ipconfig", cmd["description_bn"])  # exact command shown
        self.assertAction("শাটডাউন বাতিল করো", "cancel_shutdown", False)
        self.assertAction("বাতিল করো", "cancel_shutdown", False)
        self.assertAction("cancel shutdown", "cancel_shutdown", False)

    def test_apps_and_websites(self):
        self.assertAction("ক্রোম খোলো", "open_app")
        self.assertAction("open chrome", "open_app")
        self.assertAction("open someapp", "open_app")  # any named app
        self.assertAction("ইউটিউব খোলো", "open_website")
        self.assertAction("open youtube.com", "open_website")
        self.assertAction("youtube.com", "open_website")
        self.assertAction("close chrome", "close_app", True)

    def test_files(self):
        self.assertAction("ডেস্কটপ ফোল্ডার খোলো", "open_folder")
        self.assertAction("ডাউনলোডস খোলো", "open_folder")
        self.assertAction("ফাইল খোলো report.pdf", "open_file")
        self.assertAction("নতুন ফাইল বানাও নোট.txt", "create_file")
        self.assertAction("rename old.txt to new.txt", "rename", True)
        self.assertAction("report.pdf ডেস্কটপে সরাও", "move", True)
        self.assertAction("copy a.txt to desktop", "copy", False)
        self.assertAction("report.pdf ডিলিট করো", "delete", True)
        self.assertAction("delete report.pdf", "delete", True)

    def test_volume_brightness(self):
        self.assertAction("ভলিউম কমাও", "volume_down")
        self.assertAction("volume 30", "volume_set")
        self.assertAction("মিউট করো", "mute")
        self.assertAction("আনমিউট করো", "mute")
        self.assertAction("ব্রাইটনেস বাড়াও", "brightness_up")
        self.assertAction("ব্রাইটনেস ৭০ করো", "brightness_set")

    def test_input_and_media(self):
        self.assertAction("এন্টার চাপো", "press_key")
        cmd = self.assertAction("ctrl+c", "press_key")
        self.assertEqual(cmd["params"]["keys"], ["ctrl", "c"])
        self.assertAction("কপি করো", "hotkey", False)
        self.assertAction("পেস্ট করো", "hotkey", False)
        self.assertAction("সেভ করো", "hotkey", False)
        self.assertAction("সব সিলেক্ট করো", "hotkey", False)
        self.assertAction("উইন্ডো বন্ধ করো", "hotkey", True)
        self.assertAction("উইন্ডো বদলাও", "hotkey", False)
        self.assertAction("ক্লিক করো", "mouse_click", True)
        self.assertAction("ডাবল ক্লিক করো", "mouse_click", True)
        self.assertAction("মাউস মাঝখানে নাও", "mouse_move", False)
        self.assertAction("গান চালাও লোফি", "play_media", False)
        self.assertAction("পরের গান", "play_media", False)
        self.assertAction("গান থামাও", "play_media", False)
        self.assertAction("গুগলে খুঁজো আজকের খবর", "search_web", False)

    def test_system(self):
        self.assertAction("স্লিপ মোডে যাও", "sleep", True)
        self.assertAction("ব্যাটারি কত আছে", "system_info", False)
        self.assertAction("রিসাইকেল বিন খালি করো", "empty_recycle_bin", True)
        self.assertAction("ওয়াইফাই চালু করো", "wifi_on", False)
        self.assertAction("ওয়াইফাই বন্ধ করো", "wifi_off", True)
        self.assertAction("ক্লিপবোর্ড পড়ো", "clipboard_read", False)
        self.assertAction("ক্লিপবোর্ডে লেখো হ্যালো", "clipboard_write", False)
        self.assertAction("run command dir", "run_command", True)

    def test_chat_does_not_trigger(self):
        for text in ("কেমন আছো", "দরজা খোলো", "কম্পিউটার বন্ধ করতে পারো?",
                     "আজকে আবহাওয়া খুব ভালো লাগছে তুমি কি মনে করো আমরা "
                     "বাইরে ঘুরতে যেতে পারি এখনই চলো যাই", "", "  "):
            self.assertIsNone(parse_pc_command(text), text)

    def test_actions_catalogue_complete(self):
        for action, meta in ACTIONS.items():
            self.assertIn(action, pc._HANDLERS)
            self.assertTrue(meta["description_bn"])
            self.assertIsInstance(meta["consequential"], bool)
        self.assertEqual(set(ACTIONS), set(pc._HANDLERS))


class ExecuteBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        (self.home / "Desktop").mkdir(parents=True)
        self.work = Path(self.tmp.name) / "work"
        self.work.mkdir()
        self._cwd = os.getcwd()
        os.chdir(self.work)
        self.addCleanup(os.chdir, self._cwd)
        env = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)


class ConfirmationGateTests(ExecuteBase):
    def test_consequential_blocked_without_confirmation(self):
        with mock.patch.object(pc.subprocess, "run") as run:
            result = execute_pc_command(parse_pc_command("কম্পিউটার বন্ধ করো"))
        self.assertFalse(result["ok"])
        self.assertTrue(result["blocked"])
        run.assert_not_called()

    def test_caller_cannot_downgrade_consequential(self):
        cmd = {"action": "shutdown", "params": {}, "consequential": False}
        result = execute_pc_command(cmd, confirmed=False)
        self.assertTrue(result["blocked"])

    def test_type_text_blocked_without_confirmation(self):
        result = execute_pc_command(parse_pc_command("টাইপ করো হ্যালো"))
        self.assertTrue(result["blocked"])

    def test_unknown_action_blocked(self):
        result = execute_pc_command({"action": "nope", "params": {}},
                                    confirmed=True)
        self.assertFalse(result["ok"])
        self.assertTrue(result["blocked"])


class PowerTests(ExecuteBase):
    def test_shutdown_on_linux_does_nothing(self):
        with mock.patch.object(pc, "_is_windows", return_value=False), \
                mock.patch.object(pc.subprocess, "run") as run:
            result = execute_pc_command(parse_pc_command("shutdown"),
                                        confirmed=True)
        self.assertFalse(result["ok"])
        self.assertIn("Windows", result["message"])
        run.assert_not_called()

    def test_shutdown_windows_countdown_and_cancel_hint(self):
        done = mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(pc, "_is_windows", return_value=True), \
                mock.patch.object(pc.subprocess, "run", return_value=done) as run:
            result = execute_pc_command(parse_pc_command("কম্পিউটার বন্ধ করো"),
                                        confirmed=True)
        self.assertTrue(result["ok"])
        args = run.call_args[0][0]
        self.assertEqual(args[:4], ["shutdown", "/s", "/t", "15"])
        self.assertIn("বাতিল", result["message"])

    def test_cancel_shutdown_windows(self):
        done = mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(pc, "_is_windows", return_value=True), \
                mock.patch.object(pc.subprocess, "run", return_value=done) as run:
            result = execute_pc_command(parse_pc_command("শাটডাউন বাতিল করো"))
        self.assertTrue(result["ok"])
        self.assertEqual(run.call_args[0][0], ["shutdown", "/a"])

    def test_lock_not_consequential(self):
        with mock.patch.object(pc, "_is_windows", return_value=True), \
                mock.patch.object(pc.subprocess, "Popen") as popen:
            result = execute_pc_command(parse_pc_command("লক করো"))
        self.assertTrue(result["ok"])
        popen.assert_called_once()


class RunCommandTests(ExecuteBase):
    def test_denylist_refused_even_confirmed(self):
        for command in ("format c:", r"del /s /q C:\\", "rm -rf /",
                        "diskpart clean", "bcdedit /delete {current}"):
            cmd = parse_pc_command(f"কমান্ড চালাও: {command}")
            with mock.patch.object(pc.subprocess, "run") as run:
                result = execute_pc_command(cmd, confirmed=True)
            self.assertFalse(result["ok"], command)
            self.assertTrue(result["blocked"], command)
            run.assert_not_called()

    def test_safe_command_runs_when_confirmed(self):
        cmd = parse_pc_command("কমান্ড চালাও: echo hello-ayesha")
        result = execute_pc_command(cmd, confirmed=True)
        self.assertTrue(result["ok"])
        self.assertIn("hello-ayesha", result["message"])


class FileOperationTests(ExecuteBase):
    def test_create_folder_and_file(self):
        result = execute_pc_command(
            parse_pc_command("ডেস্কটপে নতুন ফোল্ডার বানাও প্রজেক্ট"))
        self.assertTrue(result["ok"], result)
        self.assertTrue((self.home / "Desktop" / "প্রজেক্ট").is_dir())
        result = execute_pc_command(parse_pc_command("নতুন ফাইল বানাও নোট.txt"))
        self.assertTrue(result["ok"], result)
        self.assertTrue((self.home / "Desktop" / "নোট.txt").is_file())

    def test_rename_copy_move_delete_inside_home(self):
        src = self.home / "Desktop" / "a.txt"
        src.write_text("hi", encoding="utf-8")
        result = execute_pc_command(parse_pc_command("copy a.txt to desktop"))
        self.assertFalse(result["ok"])  # destination already exists
        result = execute_pc_command(
            {"action": "copy", "params": {"source": "a.txt",
                                          "destination": "b.txt"}})
        self.assertTrue(result["ok"], result)
        result = execute_pc_command(parse_pc_command("rename b.txt to c.txt"),
                                    confirmed=True)
        self.assertTrue(result["ok"], result)
        (self.home / "Documents").mkdir()
        result = execute_pc_command(
            {"action": "move", "params": {"source": "c.txt",
                                          "destination": "documents"}},
            confirmed=True)
        self.assertTrue(result["ok"], result)
        self.assertTrue((self.home / "Documents" / "c.txt").is_file())
        result = execute_pc_command(parse_pc_command("delete a.txt"),
                                    confirmed=True)
        self.assertTrue(result["ok"], result)
        self.assertFalse(src.exists())

    def test_delete_guard_outside_home_and_system(self):
        outside = Path(self.tmp.name) / "outside.txt"
        outside.write_text("keep", encoding="utf-8")
        for name in (str(outside), r"C:\Windows\System32", "/", str(self.home),
                     str(self.home / "Desktop")):
            cmd = {"action": "delete", "params": {"name": name},
                   "consequential": True}
            result = execute_pc_command(cmd, confirmed=True)
            self.assertFalse(result["ok"], name)
            self.assertTrue(result["blocked"], name)
        self.assertTrue(outside.exists())
        self.assertTrue((self.home / "Desktop").is_dir())

    def test_search_files(self):
        (self.home / "Desktop" / "my-report-2026.pdf").write_text("x")
        result = execute_pc_command(parse_pc_command("ফাইল খুঁজো report"))
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["results"]), 1)
        self.assertIn("my-report-2026.pdf", result["message"])


class AppAndWebTests(ExecuteBase):
    def test_open_app_windows_uses_start(self):
        with mock.patch.object(pc, "_is_windows", return_value=True), \
                mock.patch.object(pc.subprocess, "Popen") as popen:
            result = execute_pc_command(parse_pc_command("নোটপ্যাড খোলো"))
        self.assertTrue(result["ok"])
        self.assertEqual(popen.call_args[0][0],
                         ["cmd", "/c", "start", "", "notepad"])

    def test_close_app_windows_taskkill(self):
        done = mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(pc, "_is_windows", return_value=True), \
                mock.patch.object(pc.subprocess, "run", return_value=done) as run:
            result = execute_pc_command(parse_pc_command("নোটপ্যাড বন্ধ করো"),
                                        confirmed=True)
        self.assertTrue(result["ok"])
        self.assertEqual(run.call_args[0][0],
                         ["taskkill", "/IM", "notepad.exe"])

    def test_open_website_and_search_web(self):
        with mock.patch.object(pc.webbrowser, "open", return_value=True) as opn:
            result = execute_pc_command(parse_pc_command("ইউটিউব খোলো"))
            self.assertTrue(result["ok"])
            self.assertIn("youtube.com", opn.call_args[0][0])
            execute_pc_command(parse_pc_command("গুগলে খুঁজো আজকের খবর"))
            self.assertIn("google.com/search", opn.call_args[0][0])


class InputAndMediaTests(ExecuteBase):
    def fake_gui(self):
        gui = mock.Mock()
        gui.size.return_value = (1920, 1080)
        return gui

    def test_type_press_hotkey_mouse_with_pyautogui(self):
        gui = self.fake_gui()
        with mock.patch.object(pc, "_optional", return_value=gui):
            result = execute_pc_command(
                {"action": "type_text", "params": {"text": "hello"},
                 "consequential": True}, confirmed=True)
            self.assertTrue(result["ok"], result)
            gui.write.assert_called_once()
            execute_pc_command(parse_pc_command("এন্টার চাপো"))
            gui.press.assert_called_with("enter")
            execute_pc_command(parse_pc_command("কপি করো"))
            gui.hotkey.assert_called_with("ctrl", "c")
            execute_pc_command(parse_pc_command("ক্লিক করো"), confirmed=True)
            gui.click.assert_called_once()
            execute_pc_command(parse_pc_command("মাউস মাঝখানে নাও"))
            gui.moveTo.assert_called_once()
            self.assertEqual(gui.moveTo.call_args[0][:2], (960, 540))

    def test_missing_pyautogui_degrades_in_bengali(self):
        with mock.patch.object(pc, "_optional", return_value=None):
            result = execute_pc_command(parse_pc_command("কপি করো"))
        self.assertFalse(result["ok"])
        self.assertIn("pyautogui", result["message"])

    def test_screenshot_with_fake_pil_and_without(self):
        grab = mock.Mock()
        grab.grab.return_value = mock.Mock()
        with mock.patch.object(pc, "_optional", return_value=grab):
            result = execute_pc_command(parse_pc_command("স্ক্রিনশট নাও"))
        self.assertTrue(result["ok"], result)
        self.assertIn("Pictures", result["path"])
        grab.grab.return_value.save.assert_called_once()
        with mock.patch.object(pc, "_optional", return_value=None):
            result = execute_pc_command(parse_pc_command("স্ক্রিনশট নাও"))
        self.assertFalse(result["ok"])
        self.assertIn("Pillow", result["message"])

    def test_clipboard_with_fake_pyperclip(self):
        clip = mock.Mock()
        clip.paste.return_value = "হ্যালো"
        with mock.patch.object(pc, "_optional", return_value=clip):
            result = execute_pc_command(
                parse_pc_command("ক্লিপবোর্ডে লেখো হ্যালো"))
            self.assertTrue(result["ok"])
            clip.copy.assert_called_with("হ্যালো")
            result = execute_pc_command(parse_pc_command("ক্লিপবোর্ড পড়ো"))
            self.assertIn("হ্যালো", result["message"])


class SystemTests(ExecuteBase):
    def test_volume_windows_sendkeys(self):
        done = mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(pc, "_is_windows", return_value=True), \
                mock.patch.object(pc, "_optional", return_value=None), \
                mock.patch.object(pc.subprocess, "run", return_value=done) as run:
            result = execute_pc_command(parse_pc_command("ভলিউম বাড়াও"))
            self.assertTrue(result["ok"], result)
            script = run.call_args[0][0][-1]
            self.assertIn("[char]175", script)
            result = execute_pc_command(parse_pc_command("ভলিউম ৫০ করো"))
            self.assertTrue(result["ok"], result)

    def test_volume_unavailable_on_linux_without_pactl(self):
        with mock.patch.object(pc, "_is_windows", return_value=False), \
                mock.patch.object(pc, "_which", return_value=None):
            result = execute_pc_command(parse_pc_command("ভলিউম বাড়াও"))
        self.assertFalse(result["ok"])
        self.assertIn("Windows", result["message"])

    def test_brightness_and_wifi_and_recycle_windows(self):
        done = mock.Mock(returncode=0, stdout="50\n", stderr="")
        with mock.patch.object(pc, "_is_windows", return_value=True), \
                mock.patch.object(pc.subprocess, "run", return_value=done):
            self.assertTrue(execute_pc_command(
                parse_pc_command("ব্রাইটনেস বাড়াও"))["ok"])
            self.assertTrue(execute_pc_command(
                parse_pc_command("ওয়াইফাই বন্ধ করো"), confirmed=True)["ok"])
            self.assertTrue(execute_pc_command(
                parse_pc_command("রিসাইকেল বিন খালি করো"),
                confirmed=True)["ok"])

    def test_system_info(self):
        result = execute_pc_command(parse_pc_command("ব্যাটারি কত আছে"))
        self.assertTrue(result["ok"])
        self.assertIn("ডিস্ক", result["message"])


class LogTests(ExecuteBase):
    def test_log_written_for_executed_and_blocked(self):
        execute_pc_command(parse_pc_command("কম্পিউটার বন্ধ করো"))  # blocked
        execute_pc_command(parse_pc_command("কমান্ড চালাও: echo hi"),
                           confirmed=True)
        log = self.work / "ayesha_actions.log"
        self.assertTrue(log.is_file())
        entries = [json.loads(line) for line in
                   log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["action"], "shutdown")
        self.assertTrue(entries[0]["blocked"])
        self.assertFalse(entries[0]["confirmed"])
        self.assertEqual(entries[1]["action"], "run_command")
        self.assertTrue(entries[1]["ok"])
        self.assertIn("time", entries[1])


if __name__ == "__main__":
    unittest.main()
