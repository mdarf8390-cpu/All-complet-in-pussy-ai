# -*- coding: utf-8 -*-
"""v2.8.3: Stonic-style cinematic stage + Bangla/English mixed."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class MixedLanguageTests(unittest.TestCase):
    def norm(self, t):
        from core.mixed_language import normalize_mixed
        return normalize_mixed(t)

    def test_roman_bangla(self):
        self.assertEqual(self.norm("Ayesha gan bajao please"),
                         "আয়েশা গান বাজাও")
        self.assertEqual(self.norm("kemon acho tumi"), "কেমন আছো তুমি")
        self.assertEqual(self.norm("amar mon kharap"), "আমার মন খারাপ")

    def test_bangla_english_mixed(self):
        out = self.norm("আয়েশা, YouTube-এ একটা song play করো")
        self.assertIn("youtube", out)
        self.assertIn("গান", out)
        self.assertIn("চালাও", out)
        self.assertEqual(self.norm("volume বাড়াও"), "ভলিউম বাড়াও")
        out = self.norm("Chrome খোলো আর volume up করো")
        self.assertIn("chrome", out)
        self.assertIn("ভলিউম বাড়াও", out)

    def test_english_commands(self):
        self.assertEqual(self.norm("open Chrome"), "খোলো chrome")
        self.assertEqual(self.norm("what time is it"), "সময় কত")
        self.assertIn("গান", self.norm("play a song"))

    def test_unknown_words_preserved(self):
        # song/person names survive untouched
        self.assertIn("lalon", self.norm("play lalon song"))
        self.assertIn("Rahim", self.norm("Rahim ke call koro"))

    def test_pure_bangla_untouched(self):
        self.assertEqual(self.norm("আজকে কি বার"), "আজকে কি বার")
        self.assertEqual(self.norm("গান বাজাও"), "গান বাজাও")

    def test_cinematic_command_words(self):
        self.assertIn("সিনেমাটিক", self.norm("cinematic mode on koro"))

    def test_wired_into_assistant_and_brains(self):
        assistant = (ROOT / "core/assistant.py").read_text("utf-8")
        self.assertIn("normalize_mixed", assistant)
        brain = (ROOT / "core/brain.py").read_text("utf-8")
        self.assertIn("বাংলা-ইংরেজি মিলিয়ে", brain)
        free = (ROOT / "core/free_brain.py").read_text("utf-8")
        self.assertIn("Banglish", free)
        stt = (ROOT / "voice/stt.py").read_text("utf-8")
        self.assertIn("gan bajao please", stt)      # whisper prompt
        self.assertIn('"en-US"', stt)               # google fallback


class CinematicTests(unittest.TestCase):
    def test_state_machine(self):
        from ui.cinematic import CinematicState
        st = CinematicState()
        self.assertEqual(st.state, "idle")
        for name in ("listening", "thinking", "speaking", "idle"):
            st.set_state(name)
            frame = st.tick(0.05)
            self.assertEqual(frame["state"], name)
            self.assertTrue(frame["particles"])
            self.assertEqual(len(frame["wave"]), 28)
            self.assertEqual(frame["nodes"],
                             ("MEMORY", "SKILLS", "CHARACTER",
                              "SETTINGS"))
        st.set_state("bogus")          # unknown ignored
        self.assertEqual(st.state, "idle")

    def test_level_pulses_and_decays(self):
        from ui.cinematic import CinematicState
        st = CinematicState()
        st.set_state("speaking")
        st.set_level(0.9)
        f1 = st.tick(0.05)
        self.assertGreater(f1["level"], 0.5)
        for _ in range(30):
            f = st.tick(0.05)
        self.assertLess(f["level"], 0.05)

    def test_thinking_spins_faster_than_idle(self):
        from ui.cinematic import CinematicState
        idle, think = CinematicState(), CinematicState()
        think.set_state("thinking")
        for _ in range(20):
            fi, ft = idle.tick(0.05), think.tick(0.05)
        self.assertGreater(ft["rotation"], fi["rotation"])

    def test_wired_into_main(self):
        main = (ROOT / "main.py").read_text("utf-8")
        self.assertIn("CinematicStage", main)
        self.assertIn("সিনেমাটিক মোড (Stonic স্টাইল)", main)
        self.assertIn('"cinematic": True', main)
        self.assertIn('_cinematic("speaking"', main)
        self.assertIn('_cinematic("thinking")', main)
        self.assertIn("v2.8.3", main)


if __name__ == "__main__":
    unittest.main()
