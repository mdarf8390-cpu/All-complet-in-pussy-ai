"""Tests for automation.browser_control (no GUI/browser/network)."""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote_plus

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from automation import browser_control as bc


class FakeGui:
    def __init__(self):
        self.calls = []

    def hotkey(self, *keys):
        self.calls.append(("hotkey", keys))

    def press(self, key, presses=1):
        self.calls.append(("press", key, presses))

    def click(self, x, y):
        self.calls.append(("click", x, y))


class ParseTests(unittest.TestCase):
    def assertCmd(self, text, action, **params):
        cmd = bc.parse_browser_command(text)
        self.assertIsNotNone(cmd, text)
        self.assertEqual(cmd["action"], action, text)
        for key, value in params.items():
            self.assertEqual(cmd["params"].get(key), value, text)
        self.assertTrue(cmd["description_bn"], text)
        self.assertIsInstance(cmd["consequential"], bool, text)
        return cmd

    def test_required_examples(self):
        self.assertCmd("Chrome খোলো", "open_browser", browser="chrome")
        self.assertCmd("ক্রোম খোলো", "open_browser", browser="chrome")
        self.assertCmd("এটা search দাও: বাংলাদেশের রাজধানী", "search",
                       query="বাংলাদেশের রাজধানী")
        self.assertCmd("গুগলে আবহাওয়া খুঁজো", "search", query="আবহাওয়া")
        self.assertCmd("ইউটিউবে লালন গান চালাও", "youtube_search",
                       query="লালন গান")
        self.assertCmd("Facebook খোলো", "open_site", site="Facebook",
                       url="https://www.facebook.com")
        self.assertCmd("নতুন ট্যাব খোলো", "new_tab")
        cmd = self.assertCmd("ট্যাব বন্ধ করো", "close_tab")
        self.assertTrue(cmd["consequential"])
        self.assertCmd("পেছনে যাও", "back")
        self.assertCmd("নিচে স্ক্রল করো", "scroll_down")
        self.assertCmd("পেজটা পড়ে শোনাও", "read_page")

    def test_all_actions_parse(self):
        cases = [
            ("Edge খোলো", "open_browser"),
            ("ফায়ারফক্স খোলো", "open_browser"),
            ("ব্রাউজার খোলো", "open_browser"),
            ("search করো আজকের খবর", "search"),
            ("আবহাওয়া search করো", "search"),
            ("গুগলে খুঁজো ঢাকার আবহাওয়া", "search"),
            ("search for dhaka weather", "search"),
            ("ইউটিউবে গান খুঁজো", "youtube_search"),
            ("play lofi on youtube", "youtube_search"),
            ("Gmail খোলো", "open_site"),
            ("হোয়াটসঅ্যাপ খোলো", "open_site"),
            ("github খোলো", "open_site"),
            ("example.com খোলো", "open_site"),
            ("open example.com", "open_site"),
            ("example.com", "open_site"),
            ("close tab", "close_tab"),
            ("পরের পেজে যাও", "forward"),
            ("go forward", "forward"),
            ("পেজটা রিফ্রেশ করো", "reload"),
            ("উপরে স্ক্রল করো", "scroll_up"),
            ("একদম উপরে যাও", "scroll_top"),
            ("সাইন ইন লিংকে ক্লিক করো", "click_link"),
            ("click on sign in", "click_link"),
            ("জুম ইন করো", "zoom_in"),
            ("জুম আউট করো", "zoom_out"),
            ("পেজটা বুকমার্ক করো", "bookmark_page"),
            ("হিস্টোরি খোলো", "history"),
            ("ডাউনলোডস দেখাও", "downloads"),
        ]
        for text, action in cases:
            self.assertCmd(text, action)
        # Every catalogue action is reachable by parsing.
        parsed = {bc.parse_browser_command(t)["action"] for t, _ in cases}
        parsed |= {"back", "scroll_down", "read_page", "new_tab"}
        self.assertEqual(parsed, set(bc.ACTIONS))

    def test_params(self):
        self.assertCmd("Edge খোলো", "open_browser", browser="edge")
        self.assertCmd("ব্রাউজার খোলো", "open_browser", browser="default")
        self.assertCmd("হোয়াটসঅ্যাপ খোলো", "open_site",
                       url="https://web.whatsapp.com")
        self.assertCmd("example.com খোলো", "open_site",
                       url="https://example.com")
        self.assertCmd("সাইন ইন লিংকে ক্লিক করো", "click_link",
                       target="সাইন ইন")
        self.assertCmd("একটু নিচে স্ক্রল করো", "scroll_down", amount="small")
        self.assertCmd("ক্রোমে ফেসবুক খোলো", "open_site",
                       site="Facebook", browser="chrome")

    def test_bare_commands_need_input(self):
        self.assertCmd("এটা search দাও", "search", query=None)
        self.assertCmd("search দাও", "search", query=None)
        self.assertCmd("ইউটিউবে খুঁজো", "youtube_search", query=None)
        self.assertCmd("ক্লিক করো", "click_link", target=None)

    def test_non_browser_returns_none(self):
        for text in ["কেমন আছো", "নোটপ্যাড খোলো", "গান চালাও",
                     "ফাইলটা ডিলিট করো", "Chrome বন্ধ করো", "", "  ", None,
                     "আমি facebook ব্যবহার করি", "ডাউনলোড করো গানটা"]:
            self.assertIsNone(bc.parse_browser_command(text), repr(text))


class SequenceParseTests(unittest.TestCase):
    def test_required_sequence(self):
        steps = bc.parse_sequence("Chrome খোলো তারপর ইউটিউবে গান খুঁজো")
        self.assertEqual([s["action"] for s in steps],
                         ["open_browser", "youtube_search"])
        self.assertEqual(steps[1]["params"]["query"], "গান")

    def test_connectors_and_order(self):
        steps = bc.parse_sequence(
            "ক্রোম খোলো এরপর ফেসবুক খোলো and then নিচে স্ক্রল করো")
        self.assertEqual([s["action"] for s in steps],
                         ["open_browser", "open_site", "scroll_down"])
        steps = bc.parse_sequence("Chrome খোলো, ইউটিউবে গান খুঁজো, নিচে স্ক্রল করো")
        self.assertEqual([s["action"] for s in steps],
                         ["open_browser", "youtube_search", "scroll_down"])

    def test_single_returns_empty(self):
        self.assertEqual(bc.parse_sequence("Chrome খোলো"), [])
        self.assertEqual(bc.parse_sequence("কেমন আছো তারপর কী হলো"), [])
        # Comma inside a search query must not split.
        self.assertEqual(bc.parse_sequence("এটা search দাও: ঢাকা, বাংলাদেশ"), [])
        cmd = bc.parse_browser_command("এটা search দাও: ঢাকা, বাংলাদেশ")
        self.assertEqual(cmd["params"]["query"], "ঢাকা, বাংলাদেশ")

    def test_sequence_not_parsed_as_single(self):
        self.assertIsNone(
            bc.parse_browser_command("Chrome খোলো তারপর ইউটিউবে গান খুঁজো"))

    def test_pc_step_kept_as_unknown(self):
        steps = bc.parse_sequence("Chrome খোলো তারপর নোটপ্যাড খোলো")
        self.assertEqual([s["action"] for s in steps],
                         ["open_browser", "unknown"])
        self.assertEqual(steps[1]["params"]["text"], "নোটপ্যাড খোলো")


class ExecuteTests(unittest.TestCase):
    def test_close_tab_blocked_unconfirmed(self):
        gui = FakeGui()
        cmd = bc.parse_browser_command("ট্যাব বন্ধ করো")
        with mock.patch.object(bc, "_get_pyautogui", return_value=gui):
            result = bc.execute_browser_command(cmd)
            self.assertFalse(result["ok"])
            self.assertTrue(result["blocked"])
            self.assertEqual(gui.calls, [])
            result = bc.execute_browser_command(cmd, confirmed=True)
        self.assertTrue(result["ok"])
        self.assertEqual(gui.calls, [("hotkey", ("ctrl", "w"))])

    def test_search_url_building(self):
        cmd = bc.parse_browser_command("এটা search দাও: বাংলাদেশের রাজধানী")
        with mock.patch.object(bc.webbrowser, "open", return_value=True) as open_:
            result = bc.execute_browser_command(cmd)
        self.assertTrue(result["ok"])
        open_.assert_called_once_with(
            "https://www.google.com/search?q="
            + quote_plus("বাংলাদেশের রাজধানী"))

    def test_youtube_and_site_urls(self):
        # v2.7.2: search পেজ নয়, সরাসরি watch+autoplay
        with mock.patch.object(bc.webbrowser, "open", return_value=True) as open_, \
             mock.patch("automation.youtube_play.resolve_video_id",
                        return_value="dQw4w9WgXcQ"):
            bc.execute_browser_command(
                bc.parse_browser_command("ইউটিউবে লালন গান চালাও"))
            bc.execute_browser_command(
                bc.parse_browser_command("Facebook খোলো"))
        self.assertEqual(
            [c.args[0] for c in open_.call_args_list],
            ["https://www.youtube.com/watch?v=dQw4w9WgXcQ"
             "&autoplay=1&feature=share",
             "https://www.facebook.com"])

    def test_open_browser_executable_and_fallback(self):
        cmd = bc.parse_browser_command("Chrome খোলো")
        with mock.patch.object(bc, "_find_browser_executable",
                               return_value="/usr/bin/google-chrome"), \
                mock.patch.object(bc.subprocess, "Popen") as popen:
            result = bc.execute_browser_command(cmd)
        self.assertTrue(result["ok"])
        popen.assert_called_once_with(["/usr/bin/google-chrome"])

        with mock.patch.object(bc, "_find_browser_executable",
                               return_value=None), \
                mock.patch.object(bc.webbrowser, "open",
                                  return_value=True) as open_:
            result = bc.execute_browser_command(cmd)
        self.assertTrue(result["ok"])
        self.assertIn("ডিফল্ট ব্রাউজার", result["message"])
        open_.assert_called_once()

    def test_search_in_named_browser_uses_executable(self):
        cmd = bc.parse_browser_command("ক্রোমে গুগলে আবহাওয়া খুঁজো")
        self.assertEqual(cmd["params"]["browser"], "chrome")
        with mock.patch.object(bc, "_find_browser_executable",
                               return_value="/usr/bin/google-chrome"), \
                mock.patch.object(bc.subprocess, "Popen") as popen, \
                mock.patch.object(bc.webbrowser, "open") as open_:
            result = bc.execute_browser_command(cmd)
        self.assertTrue(result["ok"])
        popen.assert_called_once_with(
            ["/usr/bin/google-chrome",
             "https://www.google.com/search?q=" + quote_plus("আবহাওয়া")])
        open_.assert_not_called()

    def test_hotkeys_and_scroll(self):
        gui = FakeGui()
        with mock.patch.object(bc, "_get_pyautogui", return_value=gui):
            for text in ["নতুন ট্যাব খোলো", "পেছনে যাও", "নিচে স্ক্রল করো",
                         "একদম উপরে যাও", "জুম ইন করো", "হিস্টোরি খোলো"]:
                result = bc.execute_browser_command(
                    bc.parse_browser_command(text))
                self.assertTrue(result["ok"], text)
        self.assertEqual(gui.calls, [
            ("hotkey", ("ctrl", "t")),
            ("hotkey", ("alt", "left")),
            ("press", "pagedown", 1),
            ("hotkey", ("ctrl", "home")),
            ("hotkey", ("ctrl", "+")),
            ("hotkey", ("ctrl", "h")),
        ])

    def test_no_pyautogui_degrades_but_search_works(self):
        with mock.patch.object(bc, "_get_pyautogui", return_value=None):
            result = bc.execute_browser_command(
                bc.parse_browser_command("নিচে স্ক্রল করো"))
        self.assertFalse(result["ok"])
        self.assertIn("pyautogui", result["message"])
        with mock.patch.object(bc.webbrowser, "open", return_value=True):
            result = bc.execute_browser_command(
                bc.parse_browser_command("গুগলে আবহাওয়া খুঁজো"))
        self.assertTrue(result["ok"])

    def test_missing_query_needs_input(self):
        with mock.patch.object(bc.webbrowser, "open") as open_:
            result = bc.execute_browser_command(
                bc.parse_browser_command("এটা search দাও"))
        self.assertFalse(result["ok"])
        self.assertTrue(result["needs_input"])
        open_.assert_not_called()

    def test_status_callback_before_step(self):
        events = []
        with mock.patch.object(
                bc.webbrowser, "open",
                side_effect=lambda url: events.append("open") or True):
            bc.execute_browser_command(
                bc.parse_browser_command("গুগলে আবহাওয়া খুঁজো"),
                status_callback=lambda s: events.append(("status", s)))
        self.assertEqual(events[0][0], "status")
        self.assertIn("আবহাওয়া", events[0][1])
        self.assertEqual(events[1], "open")

    def test_read_page_and_click(self):
        with mock.patch.object(bc, "_ocr_read_screen",
                               return_value="আজকের খবর\nঢাকায় বৃষ্টি হবে"):
            result = bc.execute_browser_command(
                bc.parse_browser_command("পেজটা পড়ে শোনাও"))
        self.assertTrue(result["ok"])
        self.assertIn("ঢাকায় বৃষ্টি হবে", result["message"])

        gui = FakeGui()
        with mock.patch.object(bc, "_get_pyautogui", return_value=gui), \
                mock.patch.object(bc, "_ocr_find_text",
                                  return_value=(100, 50, "সাইন ইন")):
            result = bc.execute_browser_command(
                bc.parse_browser_command("সাইন ইন লিংকে ক্লিক করো"))
        self.assertTrue(result["ok"])
        self.assertEqual(gui.calls, [("click", 100, 50)])
        self.assertIn("সাইন ইন", result["message"])
        self.assertEqual(result["clicked"], "সাইন ইন")

    def test_click_not_found_and_ocr_unavailable(self):
        gui = FakeGui()
        with mock.patch.object(bc, "_get_pyautogui", return_value=gui), \
                mock.patch.object(bc, "_ocr_find_text", return_value=None):
            result = bc.execute_browser_command(
                bc.parse_browser_command("সাইন ইন লিংকে ক্লিক করো"))
        self.assertFalse(result["ok"])
        self.assertEqual(gui.calls, [])

        with mock.patch.object(bc, "_ocr_read_screen",
                               side_effect=bc._Unavailable("OCR নেই")):
            result = bc.execute_browser_command(
                bc.parse_browser_command("পেজটা পড়ে শোনাও"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["message"], "OCR নেই")

    def test_match_ocr_words(self):
        words = [
            {"text": "Home", "left": 0, "top": 0, "width": 40, "height": 10},
            {"text": "Sign", "left": 50, "top": 0, "width": 30, "height": 10},
            {"text": "in", "left": 85, "top": 0, "width": 15, "height": 10},
        ]
        self.assertEqual(bc._match_ocr_words(words, "sign in"),
                         (75, 5, "Sign in"))
        self.assertIsNone(bc._match_ocr_words(words, "checkout"))


class SequenceExecuteTests(unittest.TestCase):
    def test_status_order_and_success(self):
        steps = bc.parse_sequence("Chrome খোলো তারপর ইউটিউবে গান খুঁজো")
        statuses, opened = [], []
        with mock.patch.object(bc, "_find_browser_executable",
                               return_value=None), \
                mock.patch.object(
                    bc.webbrowser, "open",
                    side_effect=lambda url: opened.append(url) or True):
            result = bc.execute_sequence(
                steps, status_callback=statuses.append, step_delay=0)
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(result["results"]), 2)
        self.assertEqual(len(statuses), 2)
        self.assertIn("Chrome", statuses[0])
        self.assertIn("গান", statuses[1])
        self.assertEqual(len(opened), 2)

    def test_stops_on_blocked_step(self):
        steps = bc.parse_sequence(
            "গুগলে আবহাওয়া খুঁজো তারপর ট্যাব বন্ধ করো তারপর নিচে স্ক্রল করো")
        gui = FakeGui()
        with mock.patch.object(bc.webbrowser, "open", return_value=True), \
                mock.patch.object(bc, "_get_pyautogui", return_value=gui):
            result = bc.execute_sequence(steps, step_delay=0)
        self.assertFalse(result["ok"])
        self.assertTrue(result["blocked"])
        self.assertEqual(result["failed_step"], 2)
        self.assertEqual(len(result["results"]), 2)   # 3rd step never ran
        self.assertEqual(gui.calls, [])

    def test_stops_on_unknown_step(self):
        steps = bc.parse_sequence("Chrome খোলো তারপর আকাশে উড়ে যাও")
        fake_pc = types.ModuleType("automation.pc_commands")
        fake_pc.parse_pc_command = lambda text: None
        fake_pc.execute_pc_command = lambda cmd, confirmed=False: {"ok": True}
        with mock.patch.object(bc, "_find_browser_executable",
                               return_value=None), \
                mock.patch.object(bc.webbrowser, "open", return_value=True), \
                mock.patch.dict(sys.modules,
                                {"automation.pc_commands": fake_pc}):
            result = bc.execute_sequence(steps, step_delay=0)
        self.assertFalse(result["ok"])
        self.assertEqual(result["failed_step"], 2)
        self.assertIn("2 নম্বর ধাপে", result["message"])

    def test_unknown_step_delegates_to_pc(self):
        steps = bc.parse_sequence("Chrome খোলো তারপর নোটপ্যাড খোলো")
        seen = {}
        fake_pc = types.ModuleType("automation.pc_commands")
        fake_pc.parse_pc_command = lambda text: {"action": "open_app"}
        def fake_execute(cmd, confirmed=False):
            seen["confirmed"] = confirmed
            return {"ok": True, "message": "নোটপ্যাড খুললাম।"}
        fake_pc.execute_pc_command = fake_execute
        statuses = []
        with mock.patch.object(bc, "_find_browser_executable",
                               return_value=None), \
                mock.patch.object(bc.webbrowser, "open", return_value=True), \
                mock.patch.dict(sys.modules,
                                {"automation.pc_commands": fake_pc}):
            result = bc.execute_sequence(
                steps, status_callback=statuses.append, step_delay=0)
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(statuses), 2)


if __name__ == "__main__":
    unittest.main()
