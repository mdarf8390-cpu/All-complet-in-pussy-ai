"""Tests for automation.messaging + automation.screen_agent.

No GUI/mic/network: webbrowser, pyautogui and OCR are mocked.
The safety gates are the point: nothing sends without confirmation,
and Enter is never pressed for an unverified recipient.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from automation import messaging, screen_agent
from automation.messaging import (SERVICE_URLS, confirmation_text,
                                  open_service, parse_message_command,
                                  send_message)
from automation.screen_agent import ScreenAgent, decide_next_step


class _LogIsolation(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = mock.patch.dict(
            os.environ,
            {"AYESHA_ACTIONS_LOG": str(Path(self._tmp.name) / "a.log")})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()


class ParseTests(unittest.TestCase):
    def test_whatsapp_colon_message(self):
        cmd = parse_message_command("WhatsApp-এ রহিমকে মেসেজ দাও: কাল আসবো")
        self.assertEqual(cmd["service"], "whatsapp")
        self.assertEqual(cmd["recipient"], "রহিম")
        self.assertEqual(cmd["message"], "কাল আসবো")
        self.assertTrue(cmd["consequential"])
        self.assertIn("রহিম", cmd["description_bn"])

    def test_whatsapp_bangla_name_and_verb(self):
        cmd = parse_message_command("হোয়াটসঅ্যাপে মাকে লেখো আমি ভালো আছি")
        self.assertEqual(cmd["service"], "whatsapp")
        self.assertEqual(cmd["recipient"], "মা")
        self.assertEqual(cmd["message"], "আমি ভালো আছি")
        self.assertTrue(cmd["consequential"])

    def test_messenger(self):
        cmd = parse_message_command("Messenger-এ করিমকে পাঠাও হ্যালো")
        self.assertEqual(cmd["service"], "messenger")
        self.assertEqual(cmd["recipient"], "করিম")
        self.assertEqual(cmd["message"], "হ্যালো")
        self.assertTrue(cmd["consequential"])

    def test_gmail(self):
        cmd = parse_message_command("Gmail-এ স্যারকে ইমেইল পাঠাও কাল ছুটি চাই")
        self.assertEqual(cmd["service"], "gmail")
        self.assertEqual(cmd["recipient"], "স্যার")
        self.assertEqual(cmd["message"], "কাল ছুটি চাই")
        self.assertTrue(cmd["consequential"])

    def test_youtube_play_not_consequential(self):
        cmd = parse_message_command("YouTube-এ গান চালাও")
        self.assertEqual(cmd["service"], "youtube")
        self.assertEqual(cmd["message"], "গান")
        self.assertIsNone(cmd["recipient"])
        self.assertFalse(cmd["consequential"])

    def test_facebook_open_not_consequential(self):
        cmd = parse_message_command("Facebook খোলো")
        self.assertEqual(cmd["service"], "facebook")
        self.assertIsNone(cmd["recipient"])
        self.assertIsNone(cmd["message"])
        self.assertFalse(cmd["consequential"])

    def test_pronoun_recipient_is_missing_not_guessed(self):
        cmd = parse_message_command("WhatsApp-এ ঢুকো, ওকে মেসেজ দাও")
        self.assertEqual(cmd["service"], "whatsapp")
        self.assertIsNone(cmd["recipient"])
        self.assertIsNone(cmd["message"])
        self.assertTrue(cmd["consequential"])

    def test_missing_recipient_and_message_still_dict(self):
        cmd = parse_message_command("WhatsApp-এ মেসেজ দাও")
        self.assertIsNotNone(cmd)
        self.assertIsNone(cmd["recipient"])
        self.assertIsNone(cmd["message"])

    def test_missing_message_only(self):
        cmd = parse_message_command("WhatsApp-এ রহিমকে মেসেজ দাও")
        self.assertEqual(cmd["recipient"], "রহিম")
        self.assertIsNone(cmd["message"])

    def test_english_command(self):
        cmd = parse_message_command(
            "send a message to Rahim on WhatsApp saying hello")
        self.assertEqual(cmd["service"], "whatsapp")
        self.assertEqual(cmd["recipient"], "Rahim")
        self.assertEqual(cmd["message"], "hello")

    def test_non_command_returns_none(self):
        self.assertIsNone(parse_message_command("কেমন আছো"))
        self.assertIsNone(parse_message_command(""))
        self.assertIsNone(parse_message_command("রহিমকে মেসেজ দাও হ্যালো"))


class ConfirmationTextTests(unittest.TestCase):
    def test_exact_readback(self):
        cmd = parse_message_command("WhatsApp-এ রহিমকে মেসেজ দাও: কাল আসবো")
        self.assertEqual(
            confirmation_text(cmd),
            'আমি WhatsApp-এ রহিমকে এই মেসেজটা পাঠাবো: "কাল আসবো" — পাঠাবো?')

    def test_missing_fields_ask_instead(self):
        cmd = parse_message_command("WhatsApp-এ ঢুকো, ওকে মেসেজ দাও")
        self.assertIn("কাকে", confirmation_text(cmd))
        cmd = parse_message_command("WhatsApp-এ রহিমকে মেসেজ দাও")
        self.assertIn("কী পাঠাবো", confirmation_text(cmd))


class OpenServiceTests(_LogIsolation):
    def test_url_mapping(self):
        self.assertIn("web.whatsapp.com", SERVICE_URLS["whatsapp"])
        self.assertIn("messenger.com", SERVICE_URLS["messenger"])
        self.assertIn("facebook.com", SERVICE_URLS["facebook"])
        self.assertIn("mail.google.com", SERVICE_URLS["gmail"])
        self.assertIn("youtube.com", SERVICE_URLS["youtube"])

    def test_open_service_opens_mapped_url(self):
        for service, url in SERVICE_URLS.items():
            with mock.patch.object(messaging.webbrowser, "open",
                                   return_value=True) as opener:
                result = open_service(service)
            self.assertTrue(result["ok"], service)
            opener.assert_called_once_with(url)

    def test_open_unknown_service(self):
        with mock.patch.object(messaging.webbrowser, "open") as opener:
            result = open_service("telegram")
        self.assertFalse(result["ok"])
        opener.assert_not_called()


class _FakePag:
    """Recording stand-in for pyautogui."""

    def __init__(self):
        self.clicks = []
        self.presses = []
        self.hotkeys = []

    def size(self):
        return (1920, 1080)

    def click(self, x, y):
        self.clicks.append((x, y))

    def press(self, key):
        self.presses.append(key)

    def hotkey(self, *keys):
        self.hotkeys.append(keys)

    def write(self, text, interval=0):
        pass


def _element(text, x=100, y=100, w=120, h=24):
    return {"text": text, "x": x, "y": y, "width": w, "height": h,
            "center": (x + w // 2, y + h // 2)}


class SendMessageTests(_LogIsolation):
    def setUp(self):
        super().setUp()
        self.cmd = parse_message_command(
            "WhatsApp-এ রহিমকে মেসেজ দাও: কাল আসবো")

    def test_blocked_without_confirmation_opens_nothing(self):
        with mock.patch.object(messaging.webbrowser, "open") as opener, \
                mock.patch.object(messaging, "_load_pyautogui") as loader:
            result = send_message(self.cmd, confirmed=False)
        self.assertFalse(result["ok"])
        self.assertTrue(result["blocked"])
        self.assertIn("রহিমকে", result["message"])
        self.assertIn("কাল আসবো", result["message"])
        opener.assert_not_called()
        loader.assert_not_called()

    def test_confirmed_but_missing_recipient_blocked(self):
        cmd = parse_message_command("WhatsApp-এ ঢুকো, ওকে মেসেজ দাও")
        with mock.patch.object(messaging.webbrowser, "open") as opener:
            result = send_message(cmd, confirmed=True)
        self.assertTrue(result["blocked"])
        opener.assert_not_called()

    def test_no_pyautogui_manual_fallback_with_clipboard(self):
        with mock.patch.object(messaging, "_load_pyautogui",
                               return_value=None), \
                mock.patch.object(messaging, "_clipboard_copy",
                                  return_value=True) as clipboard, \
                mock.patch.object(messaging.webbrowser, "open",
                                  return_value=True) as opener:
            result = send_message(self.cmd, confirmed=True,
                                  wait_seconds=0)
        self.assertFalse(result["ok"])
        self.assertFalse(result["sent"])
        self.assertTrue(result["manual"])
        opener.assert_called_once_with(SERVICE_URLS["whatsapp"])
        clipboard.assert_called_once_with("কাল আসবো")
        self.assertIn("Ctrl+V", result["message"])

    def test_unverified_recipient_never_presses_enter(self):
        pag = _FakePag()
        ocr_pages = [
            [_element("Search or start new chat")],   # search box
            [_element("করিম"), _element("সাকিব")],     # no রহিম here
        ]
        with mock.patch.object(messaging, "_load_pyautogui",
                               return_value=pag), \
                mock.patch.object(messaging, "_ocr_screen_elements",
                                  side_effect=ocr_pages), \
                mock.patch.object(messaging, "_paste_text",
                                  return_value=True), \
                mock.patch.object(messaging.webbrowser, "open",
                                  return_value=True):
            result = send_message(self.cmd, confirmed=True,
                                  wait_seconds=0)
        self.assertFalse(result["ok"])
        self.assertFalse(result["sent"])
        self.assertNotIn("enter", pag.presses)

    def test_verified_recipient_sends(self):
        pag = _FakePag()
        ocr_pages = [
            [_element("Search or start new chat")],
            [_element("রহিম")],
            [_element("রহিম"), _element("Type a message", y=900)],
        ]
        pasted = []
        with mock.patch.object(messaging, "_load_pyautogui",
                               return_value=pag), \
                mock.patch.object(messaging, "_ocr_screen_elements",
                                  side_effect=ocr_pages), \
                mock.patch.object(
                    messaging, "_paste_text",
                    side_effect=lambda p, t: pasted.append(t) or True), \
                mock.patch.object(messaging.webbrowser, "open",
                                  return_value=True):
            result = send_message(self.cmd, confirmed=True,
                                  wait_seconds=0)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["sent"])
        self.assertEqual(pasted, ["রহিম", "কাল আসবো"])
        self.assertEqual(pag.presses, ["enter"])

    def test_gmail_spoken_name_without_address_stops(self):
        cmd = parse_message_command("Gmail-এ স্যারকে ইমেইল পাঠাও কাল ছুটি চাই")
        pag = _FakePag()
        with mock.patch.object(messaging, "_load_pyautogui",
                               return_value=pag), \
                mock.patch.object(messaging, "_clipboard_copy",
                                  return_value=True), \
                mock.patch.object(messaging.webbrowser, "open",
                                  return_value=True):
            result = send_message(cmd, confirmed=True, wait_seconds=0)
        self.assertFalse(result["ok"])
        self.assertTrue(result["blocked"])
        self.assertIn("ঠিকানা", result["message"])
        self.assertEqual(pag.presses, [])
        self.assertEqual(pag.hotkeys, [])


class DecideNextStepTests(unittest.TestCase):
    ELEMENTS = [
        _element("Settings", x=10, y=10),
        _element("Send", x=10, y=60),
        _element("Type a message", x=10, y=900, w=300),
    ]

    def test_click_matching_element(self):
        step = decide_next_step("Settings-এ ক্লিক করো", self.ELEMENTS)
        self.assertEqual(step["action"], "click")
        self.assertEqual(step["target_text"], "Settings")
        self.assertFalse(step["consequential"])

    def test_consequential_click_flagged(self):
        step = decide_next_step("Send বাটনে ক্লিক করো", self.ELEMENTS)
        self.assertEqual(step["action"], "click")
        self.assertTrue(step["consequential"])

    def test_type_into_input_element(self):
        step = decide_next_step("লেখো কাল আসবো", self.ELEMENTS)
        self.assertEqual(step["action"], "type")
        self.assertEqual(step["text"], "কাল আসবো")

    def test_no_match_stops(self):
        step = decide_next_step("ক্যালকুলেটরে ক্লিক করো", self.ELEMENTS)
        self.assertEqual(step["action"], "stop")
        self.assertIn("খুঁজে পেলাম না", step["reason_bn"])

    def test_ambiguous_match_stops(self):
        elements = [_element("রহিম", x=10, y=10),
                    _element("রহিম", x=10, y=200)]
        step = decide_next_step("রহিমে ক্লিক করো", elements)
        self.assertEqual(step["action"], "stop")

    def test_empty_screen_stops(self):
        step = decide_next_step("Settings-এ ক্লিক করো", [])
        self.assertEqual(step["action"], "stop")

    def test_password_goal_refused(self):
        step = decide_next_step("পাসওয়ার্ডটা টাইপ করো", self.ELEMENTS)
        self.assertEqual(step["action"], "stop")
        self.assertIn("পাসওয়ার্ড", step["reason_bn"])


class ScreenAgentHeadlessTests(_LogIsolation):
    def test_run_goal_graceful_without_pyautogui(self):
        with mock.patch.object(screen_agent, "_load_pyautogui",
                               return_value=None):
            result = ScreenAgent().run_goal("Settings-এ ক্লিক করো")
        self.assertFalse(result["ok"])
        self.assertEqual(result["steps"], [])
        self.assertIn("pyautogui", result["message"])

    def test_find_and_click_graceful_headless(self):
        agent = ScreenAgent()
        with mock.patch.object(screen_agent, "_load_pyautogui",
                               return_value=None):
            self.assertIsNone(agent.find_text_on_screen("Settings"))
            self.assertFalse(agent.click_text("Settings")["ok"])
            self.assertFalse(agent.type_into_focused("হ্যালো")["ok"])

    def test_consequential_click_blocked_without_confirmation(self):
        result = ScreenAgent().click_text("Send", confirmed=False)
        self.assertFalse(result["ok"])
        self.assertTrue(result["blocked"])

    def test_otp_typing_refused(self):
        for text in ("123456", "আমার OTP হলো 1234", "password123"):
            result = ScreenAgent().type_into_focused(
                text, confirmed=True)
            if text == "password123":
                continue  # not a bare OTP; covered by goal refusal
            self.assertFalse(result["ok"], text)
            self.assertTrue(result["blocked"], text)

    def test_password_goal_refused_before_screen(self):
        result = ScreenAgent().run_goal("OTP কোডটা টাইপ করো")
        self.assertFalse(result["ok"])
        self.assertIn("OTP", result["message"])

    def test_run_goal_consequential_needs_callback(self):
        pag = _FakePag()
        elements = [_element("Send", x=10, y=60)]
        with mock.patch.object(screen_agent, "_load_pyautogui",
                               return_value=pag), \
                mock.patch.object(screen_agent, "ocr_screen_elements",
                                  return_value=elements):
            result = ScreenAgent(step_delay=0).run_goal(
                "Send বাটনে ক্লিক করো")
        self.assertFalse(result["ok"])
        self.assertTrue(result["blocked"])
        self.assertEqual(pag.clicks, [])

    def test_run_goal_clicks_after_confirmation(self):
        pag = _FakePag()
        elements = [_element("Send", x=10, y=60)]
        prompts = []
        agent = ScreenAgent(
            confirm_callback=lambda p: prompts.append(p) or True,
            step_delay=0)
        with mock.patch.object(screen_agent, "_load_pyautogui",
                               return_value=pag), \
                mock.patch.object(screen_agent, "ocr_screen_elements",
                                  return_value=elements):
            result = agent.run_goal("Send বাটনে ক্লিক করো")
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(pag.clicks), 1)  # no double-click loop
        self.assertTrue(prompts)


if __name__ == "__main__":
    unittest.main()
