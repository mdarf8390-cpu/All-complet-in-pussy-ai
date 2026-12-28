# -*- coding: utf-8 -*-
"""v2.7.7: big visible mic + always listening + text box kept +
side settings control panel (voice change, icons) + always screen
monitor toggle (low GPU) + click/type exactly where told."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class MicPanelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main = (ROOT / "main.py").read_text(encoding="utf-8")
        cls.config = (ROOT / "config.py").read_text(encoding="utf-8")

    def test_big_mic_voice_bar_and_text_box(self):
        self.assertIn("BIG voice bar", self.main)
        self.assertIn("height=68", self.main)
        self.assertIn("মাইক ON করো — কথা বলো", self.main)
        self.assertIn("voice_hint", self.main)
        # text box stays
        self.assertIn("self.entry = ctk.CTkEntry", self.main)
        self.assertIn("এখানে লিখে বলো", self.main)
        self.assertIn("➤ পাঠাও", self.main)

    def test_always_listening_default(self):
        self.assertIn('_env_bool("AYESHA_LISTENER_ENABLED", True)',
                      self.config)
        self.assertIn("_set_listener(True, conversation=True)",
                      self.main)
        import main as M
        self.assertTrue(M.load_settings()["listener_enabled"])

    def test_side_settings_panel_all_settings_icons(self):
        for label in ("⚙️  সেটিংস কন্ট্রোল প্যানেল",
                      "CTkScrollableFrame", "🎤  ভয়েস ও মাইক",
                      "🗣️  আয়েশার কণ্ঠ বদলাও", "voice_choice",
                      "▶️ শুনে দেখো", "🔀 পরের কণ্ঠ",
                      "👧  ভাসমান আয়েশা", "👗 ক্যারেক্টার বেছে নাও",
                      "👁️  স্ক্রিন মনিটর", "👁️ সবসময় স্ক্রিন দেখা",
                      "📱  ফোন কানেক্ট করো", "🧠  মেমোরি",
                      "🛠️  হেল্প বক্স", "mic_btn_side"):
            self.assertIn(label, self.main)

    def test_settings_persist(self):
        for key in ('data["listener_enabled"]', 'data["screen_monitor"]',
                    'data["voice_enabled"]', 'data["floating_avatar"]',
                    'data["proactive"]', 'data["character_size"]'):
            self.assertIn(key, self.main)


class ScreenMonitorTest(unittest.TestCase):
    def test_parse_click_type_exactly_where_told(self):
        from vision.screen_monitor import parse_screen_command as P
        self.assertEqual(P("Send-এ ক্লিক করো")["target"], "Send")
        self.assertEqual(P("মাঝখানে ক্লিক করো")["zone"], "মাঝখান")
        self.assertEqual(P("500 300-এ ক্লিক করো")["coords"], (500, 300))
        c = P("সার্চ বাক্সে লিখো: লালন গান")
        self.assertEqual((c["target"], c["text"]),
                         ("সার্চ বাক্স", "লালন গান"))
        self.assertIsNone(P("এখানে লিখো হ্যালো")["target"])
        self.assertTrue(P("লিখো: হ্যালো পাঠাও")["send"])
        self.assertIsNone(P("কেমন আছো"))
        self.assertIsNone(P("গান বাজাও"))

    def test_find_unique_never_guesses(self):
        from vision.screen_monitor import find_unique
        els = [{"text": "Send", "center": (1, 2)},
               {"text": "Send now", "center": (3, 4)}]
        self.assertEqual(find_unique(els, "Send")[0]["center"], (1, 2))
        self.assertIsNone(find_unique(els, "Sen")[0])  # ambiguous
        self.assertIsNone(find_unique(els, "Nope")[0])

    def test_low_gpu_design(self):
        src = (ROOT / "vision" / "screen_monitor.py").read_text(
            encoding="utf-8")
        self.assertIn("320", src)               # tiny thumbnail
        self.assertIn("ocr_min_gap", src)       # OCR rarely
        self.assertIn("_hamming", src)          # only on change
        self.assertNotIn("cuda", src.lower())
        from vision.screen_monitor import ScreenMonitor
        mon = ScreenMonitor()
        self.assertGreaterEqual(mon.interval, 1.0)
        self.assertGreaterEqual(mon.ocr_min_gap, 5.0)


if __name__ == "__main__":
    unittest.main()
