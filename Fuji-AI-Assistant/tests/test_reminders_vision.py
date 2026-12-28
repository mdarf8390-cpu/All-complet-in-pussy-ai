"""Tests for core.reminders + vision.screen_vision.

No GUI/mic/network: fixed ``now`` values, temp SQLite files, and mocks
for screenshot/OCR/Ollama.  Run:  python -m pytest tests/test_reminders_vision.py
(or unittest — both work).
"""
import os
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.reminders import (  # noqa: E402
    ReminderService,
    ReminderStore,
    format_reminder_list,
    is_reminder_query,
    parse_cancel_command,
    parse_reminder,
    parse_reminder_command,
)
from vision import screen_vision  # noqa: E402
from vision.screen_vision import (  # noqa: E402
    ScreenVisionError,
    describe_screen,
    is_screen_query,
    ocr_image,
)

# Fixed local "now": 2026-12-28 10:00.
NOW = datetime(2026, 12, 28, 10, 0, 0)
NOW_EPOCH = NOW.timestamp()


class ParseReminderTests(unittest.TestCase):
    def test_bengali_minutes_bengali_digits(self):
        text, due = parse_reminder(
            "১০ মিনিট পরে আমাকে ওষুধ খেতে মনে করিয়ে দিও", now=NOW_EPOCH)
        self.assertEqual(text, "ওষুধ খেতে")
        self.assertAlmostEqual(due, NOW_EPOCH + 10 * 60)

    def test_english_in_minutes(self):
        text, due = parse_reminder(
            "remind me in 10 minutes to take medicine", now=NOW_EPOCH)
        self.assertEqual(text, "take medicine")
        self.assertAlmostEqual(due, NOW_EPOCH + 600)

    def test_one_hour_bengali(self):
        text, due = parse_reminder(
            "1 ঘণ্টা পরে আমাকে পানি খেতে মনে করিয়ে দিও", now=NOW_EPOCH)
        self.assertEqual(text, "পানি খেতে")
        self.assertAlmostEqual(due, NOW_EPOCH + 3600)

    def test_half_hour_and_word_number(self):
        _, due = parse_reminder("আধা ঘণ্টা পরে মনে করিয়ে দিও", now=NOW_EPOCH)
        self.assertAlmostEqual(due, NOW_EPOCH + 1800)
        _, due = parse_reminder("দুই ঘণ্টা পরে মনে করিয়ে দিও", now=NOW_EPOCH)
        self.assertAlmostEqual(due, NOW_EPOCH + 7200)

    def test_tomorrow_morning_bengali(self):
        text, due = parse_reminder(
            "আগামীকাল সকাল ৯টায় ওষুধ খেতে মনে করিয়ে দিও", now=NOW_EPOCH)
        self.assertEqual(text, "ওষুধ খেতে")
        self.assertEqual(datetime.fromtimestamp(due),
                         datetime(2026, 12, 29, 9, 0))

    def test_tomorrow_9am_english(self):
        text, due = parse_reminder(
            "tomorrow at 9 am take medicine", now=NOW_EPOCH)
        self.assertEqual(text, "take medicine")
        self.assertEqual(datetime.fromtimestamp(due),
                         datetime(2026, 12, 29, 9, 0))

    def test_afternoon_today_then_tomorrow_if_past(self):
        _, due = parse_reminder(
            "বিকেল ৫টায় ওষুধ খেতে মনে করিয়ে দিও", now=NOW_EPOCH)
        self.assertEqual(datetime.fromtimestamp(due),
                         datetime(2026, 12, 28, 17, 0))
        evening = datetime(2026, 12, 28, 18, 0).timestamp()
        _, due = parse_reminder(
            "বিকেল ৫টায় ওষুধ খেতে মনে করিয়ে দিও", now=evening)
        self.assertEqual(datetime.fromtimestamp(due),
                         datetime(2026, 12, 29, 17, 0))

    def test_not_a_reminder(self):
        self.assertIsNone(parse_reminder("কেমন আছো", now=NOW_EPOCH))
        self.assertIsNone(parse_reminder("", now=NOW_EPOCH))
        self.assertIsNone(parse_reminder(
            "আমার রিমাইন্ডারগুলো দেখাও", now=NOW_EPOCH))
        self.assertIsNone(parse_reminder(
            "রিমাইন্ডার বাতিল করো ৩", now=NOW_EPOCH))


class ReminderCommandTests(unittest.TestCase):
    def test_list_queries(self):
        self.assertTrue(is_reminder_query("আমার রিমাইন্ডারগুলো দেখাও"))
        self.assertTrue(is_reminder_query("list reminders"))
        self.assertEqual(parse_reminder_command("list reminders"),
                         {"action": "list"})

    def test_cancel_by_id_and_text(self):
        self.assertEqual(parse_cancel_command("রিমাইন্ডার বাতিল করো ৩"), "3")
        self.assertEqual(parse_cancel_command("রিমাইন্ডার বাতিল করো ওষুধ"),
                         "ওষুধ")
        self.assertEqual(parse_cancel_command("cancel reminder 5"), "5")
        self.assertIsNone(parse_cancel_command("কেমন আছো"))
        self.assertEqual(
            parse_reminder_command("রিমাইন্ডার বাতিল করো ৩"),
            {"action": "cancel", "target": "3"})

    def test_add_command(self):
        command = parse_reminder_command(
            "৫ মিনিট পরে আমাকে চা খেতে মনে করিয়ে দিও", now=NOW_EPOCH)
        self.assertEqual(command["action"], "add")
        self.assertEqual(command["text"], "চা খেতে")
        self.assertAlmostEqual(command["due_at"], NOW_EPOCH + 300)


class ReminderStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "ayesha_memory.db")
        self.store = ReminderStore(db_path=self.db_path)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_add_list_cancel_fire(self):
        later = self.store.add("পরে", NOW_EPOCH + 3600)
        sooner = self.store.add("ওষুধ খাওয়া", NOW_EPOCH + 60)
        pending = self.store.list_pending()
        self.assertEqual([r["id"] for r in pending], [sooner, later])
        self.assertEqual(pending[0]["text"], "ওষুধ খাওয়া")
        self.assertEqual(pending[0]["status"], "pending")

        # Not due yet at NOW, due a minute later.
        self.assertEqual(self.store.due_now(now=NOW_EPOCH), [])
        due = self.store.due_now(now=NOW_EPOCH + 61)
        self.assertEqual([r["id"] for r in due], [sooner])

        # mark_fired wins exactly once.
        self.assertTrue(self.store.mark_fired(sooner))
        self.assertFalse(self.store.mark_fired(sooner))
        self.assertEqual([r["id"] for r in self.store.list_pending()],
                         [later])

        # Cancel by id.
        self.assertTrue(self.store.cancel(later))
        self.assertFalse(self.store.cancel(later))
        self.assertEqual(self.store.list_pending(), [])

    def test_cancel_by_text_and_bengali_digit_id(self):
        rid = self.store.add("ওষুধ খাওয়া", NOW_EPOCH + 60)
        self.assertTrue(self.store.cancel("ওষুধ"))
        self.assertEqual(self.store.list_pending(), [])
        rid2 = self.store.add("চা খাওয়া", NOW_EPOCH + 60)
        bengali_id = str(rid2).translate(str.maketrans("0123456789",
                                                        "০১২৩৪৫৬৭৮৯"))
        self.assertTrue(self.store.cancel(bengali_id))
        self.assertEqual(self.store.list_pending(), [])
        self.assertIsNotNone(self.store.get(rid))

    def test_survives_restart(self):
        rid = self.store.add("ওষুধ খাওয়া", NOW_EPOCH + 60)
        self.store.close()
        reopened = ReminderStore(db_path=self.db_path)
        try:
            pending = reopened.list_pending()
            self.assertEqual([r["id"] for r in pending], [rid])
            self.assertEqual(pending[0]["text"], "ওষুধ খাওয়া")
        finally:
            reopened.close()
            self.store = ReminderStore(db_path=self.db_path)

    def test_env_db_path(self):
        env_db = os.path.join(self.tmp.name, "env.db")
        with mock.patch.dict(os.environ,
                             {"AYESHA_DATABASE_FILE": env_db}):
            store = ReminderStore()
            try:
                self.assertEqual(store.db_path, env_db)
            finally:
                store.close()

    def test_format_list(self):
        self.assertIn("কোনো রিমাইন্ডার নেই",
                      format_reminder_list([], now=NOW_EPOCH))
        rid = self.store.add("ওষুধ খাওয়া",
                             datetime(2026, 12, 28, 17, 0).timestamp())
        rendered = format_reminder_list(self.store.list_pending(),
                                        now=NOW_EPOCH)
        self.assertIn("ওষুধ খাওয়া", rendered)
        self.assertIn("বিকেল ৫:০০টায়", rendered)
        self.assertIn(str(rid).translate(
            str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")), rendered)


class ReminderServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ReminderStore(
            db_path=os.path.join(self.tmp.name, "svc.db"))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_service_fires_callback_once(self):
        fired = []
        done = threading.Event()

        def on_due(reminder):
            fired.append(reminder)
            done.set()

        self.store.add("ওষুধ খাওয়া", time.time() - 1)  # already due
        self.store.add("পরে", time.time() + 3600)
        service = ReminderService(self.store, on_due, poll_interval=0.05)
        service.start()
        service.start()  # idempotent
        try:
            self.assertTrue(done.wait(timeout=3))
            time.sleep(0.2)  # several more polls: must not refire
        finally:
            service.stop()
        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0]["text"], "ওষুধ খাওয়া")
        self.assertEqual([r["text"] for r in self.store.list_pending()],
                         ["পরে"])

    def test_check_once_callback_error_still_marks_fired(self):
        self.store.add("ওষুধ", time.time() - 1)

        def boom(_reminder):
            raise RuntimeError("speaker exploded")

        service = ReminderService(self.store, boom)
        fired = service.check_once()
        self.assertEqual(len(fired), 1)
        self.assertEqual(service.check_once(), [])  # never refires
        self.assertEqual(self.store.list_pending(), [])


class ScreenQueryTests(unittest.TestCase):
    def test_screen_queries(self):
        for text in ("স্ক্রিনে কী আছে", "স্ক্রিন দেখো", "screen e ki ache",
                     "what is on my screen", "describe my screen",
                     "আমার স্ক্রিনে কী চলছে"):
            self.assertTrue(is_screen_query(text), text)

    def test_not_screen_queries(self):
        for text in ("কেমন আছো", "ইউটিউব খোলো", "", "screen"):
            self.assertFalse(is_screen_query(text), text)


class DescribeScreenPrivacyTests(unittest.TestCase):
    def setUp(self):
        # No vision model / keep-screenshots leaking in from the env.
        env = {k: v for k, v in os.environ.items()
               if k not in ("AYESHA_VISION_MODEL",
                            "AYESHA_KEEP_SCREENSHOTS")}
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_blocked_without_confirmation(self):
        with mock.patch.object(screen_vision, "capture_screenshot") as cap:
            result = describe_screen(confirm_callback=None)
        cap.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertEqual(result["text"], "")

    def test_blocked_when_declined(self):
        seen = []

        def decline(message):
            seen.append(message)
            return False

        with mock.patch.object(screen_vision, "capture_screenshot") as cap:
            result = describe_screen(confirm_callback=decline)
        cap.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertEqual(
            seen, ["স্ক্রিনের ছবি তুলে বিশ্লেষণ করতে চাও?"])

    def test_blocked_when_callback_raises(self):
        def boom(_message):
            raise RuntimeError("UI gone")

        with mock.patch.object(screen_vision, "capture_screenshot") as cap:
            result = describe_screen(confirm_callback=boom)
        cap.assert_not_called()
        self.assertFalse(result["ok"])

    def _fake_screenshot(self):
        fd, name = tempfile.mkstemp(prefix="ayesha_test_", suffix=".png")
        os.write(fd, b"\x89PNG fake")
        os.close(fd)
        self.addCleanup(lambda: Path(name).unlink(missing_ok=True))
        return Path(name)

    def test_approved_ocr_path_deletes_temp(self):
        shot = self._fake_screenshot()
        with mock.patch.object(screen_vision, "capture_screenshot",
                               return_value=shot), \
                mock.patch.object(screen_vision, "ocr_image",
                                  return_value="হ্যালো বিশ্ব"):
            result = describe_screen(confirm_callback=lambda _m: True)
        self.assertTrue(result["ok"])
        self.assertIn("হ্যালো বিশ্ব", result["text"])
        self.assertEqual(result["ocr_text"], "হ্যালো বিশ্ব")
        self.assertFalse(shot.exists())  # temp screenshot deleted
        self.assertIsNone(result["screenshot_path"])

    def test_keep_screenshots_env(self):
        shot = self._fake_screenshot()
        with mock.patch.dict(os.environ, {"AYESHA_KEEP_SCREENSHOTS": "1"}), \
                mock.patch.object(screen_vision, "capture_screenshot",
                                  return_value=shot), \
                mock.patch.object(screen_vision, "ocr_image",
                                  return_value="লেখা"):
            result = describe_screen(confirm_callback=lambda _m: True)
        self.assertTrue(result["ok"])
        self.assertTrue(shot.exists())
        self.assertEqual(result["screenshot_path"], str(shot))

    def test_vision_model_path_survives_ocr_failure(self):
        shot = self._fake_screenshot()
        with mock.patch.object(screen_vision, "capture_screenshot",
                               return_value=shot), \
                mock.patch.object(
                    screen_vision, "ocr_image",
                    side_effect=ScreenVisionError("no tesseract")), \
                mock.patch.object(screen_vision, "_ollama_describe",
                                  return_value="স্ক্রিনে একটি ব্রাউজার খোলা।") as describe:
            result = describe_screen(confirm_callback=lambda _m: True,
                                     vision_model="llava")
        self.assertTrue(result["ok"])
        self.assertIn("ব্রাউজার", result["text"])
        describe.assert_called_once()
        self.assertFalse(shot.exists())

    def test_ocr_failure_without_model_is_honest_error(self):
        shot = self._fake_screenshot()
        with mock.patch.object(screen_vision, "capture_screenshot",
                               return_value=shot), \
                mock.patch.object(
                    screen_vision, "ocr_image",
                    side_effect=ScreenVisionError("OCR পাওয়া যাচ্ছে না")):
            result = describe_screen(confirm_callback=lambda _m: True)
        self.assertFalse(result["ok"])
        self.assertIn("OCR", result["message"])
        self.assertFalse(shot.exists())


class OcrAndCaptureErrorTests(unittest.TestCase):
    def test_ocr_error_type_when_unavailable(self):
        try:
            import pytesseract  # noqa: F401
            has_pytesseract = True
        except ImportError:
            has_pytesseract = False
        if has_pytesseract and shutil.which("tesseract"):
            self.skipTest("tesseract available; OCR error path N/A")
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "x.png"
            image.write_bytes(b"\x89PNG fake")
            with self.assertRaises(ScreenVisionError) as ctx:
                ocr_image(image)
            self.assertIn("pytesseract", str(ctx.exception))

    def test_ocr_missing_file(self):
        with self.assertRaises(ScreenVisionError):
            ocr_image("/nonexistent/definitely-not-here.png")

    def test_capture_error_when_backends_fail(self):
        fake_pil = types.ModuleType("PIL")
        fake_grab = types.SimpleNamespace(
            grab=mock.Mock(side_effect=OSError("no display")))
        fake_pil.ImageGrab = fake_grab
        fake_pyautogui = types.ModuleType("pyautogui")
        fake_pyautogui.screenshot = mock.Mock(
            side_effect=RuntimeError("headless"))
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(sys.modules,
                                {"PIL": fake_pil,
                                 "pyautogui": fake_pyautogui}):
            with self.assertRaises(ScreenVisionError):
                screen_vision.capture_screenshot(
                    Path(tmp) / "shot.png")


if __name__ == "__main__":
    unittest.main()
