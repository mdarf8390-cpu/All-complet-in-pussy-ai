"""v2.8.9: understanding (best alternative, phrase repair, no
mangling) + faster reply/voice (no search block, deadlines,
first-sentence voice, TTS hedge)."""
import pathlib
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent


class Understanding(unittest.TestCase):
    def test_everyday_mishearing_repaired(self):
        from core.understanding import understand
        cases = {
            "শুনতে পাইতেছো": "শুনতে পাচ্ছো",
            "বুঝতে পারতেছো": "বুঝতে পারছো",
            "ভাল লাগতেছে না": "ভালো লাগছে না",
            "মন কারাপ": "মন খারাপ",
            "কেমুন আছো": "কেমন আছো",
            "ফেসবুখ খলো": "ফেসবুক খোলো",
        }
        for heard, meant in cases.items():
            self.assertIn(meant, understand(heard).corrected, heard)

    def test_correct_words_not_mangled(self):
        from core.understanding import understand
        # করে must not become করো; ক্রোমে keeps its suffix and
        # merely mentioning Chrome is not a command to open it.
        self.assertEqual(understand("দেরি করে রিপ্লাই দাও").corrected,
                         "দেরি করে রিপ্লাই দাও")
        self.assertIn("ক্রোমে",
                      understand("আমি ক্রোমে দেখছিলাম").corrected)
        self.assertEqual(understand("আমার নাম আরাফাত").corrected,
                         "আমার নাম আরাফাত")
        self.assertEqual(understand("স্ক্রিনশট নাও").corrected,
                         "স্ক্রিনশট নাও")

    def test_best_alternative_wins(self):
        from core.understanding import best_transcript
        # Garbled first guess vs the words he actually said.
        self.assertEqual(
            best_transcript(["কেমুন আছো তুমি", "কেমন আছো তুমি"]),
            "কেমন আছো তুমি")
        self.assertEqual(
            best_transcript(["গন বাজা", "গান বাজাও"]), "গান বাজাও")

    def test_context_fragment(self):
        from core.understanding import understand
        u = understand("খোলো", context=["ইউটিউব দেখব"])
        self.assertIn("ইউটিউব", u.corrected)


class FastReply(unittest.TestCase):
    def test_generic_question_does_not_block_on_search(self):
        from core.free_brain import _needs_search
        self.assertFalse(_needs_search("তুমি কেন এত দেরি করে উত্তর দাও"))
        self.assertFalse(_needs_search("আমার কথা কি তুমি বুঝতে পারছো"))
        self.assertTrue(_needs_search("আজকের খবর বলো"))
        self.assertTrue(_needs_search("ইন্টারনেটে দেখো এটা কী"))

    def test_free_brain_deadline(self):
        import core.free_brain as fb
        def slow(user, heard_as=""):
            time.sleep(3)
            return "দেরি উত্তর।"
        # All attempts hang: free_chat must give up by deadline,
        # not wait 12s per attempt.
        with mock.patch.object(fb, "_openai_compat",
                               side_effect=lambda *a, **k: slow(a[2])), \
             mock.patch.dict("os.environ",
                             {"AYESHA_FREE_BRAIN_DEADLINE": "0.4"}):
            start = time.monotonic()
            self.assertIsNone(fb.free_chat("কেমন আছো তুমি আজ"))
            self.assertLess(time.monotonic() - start, 2.0)

    def test_first_sentence_emitted_immediately(self):
        from core.assistant import AyeshaAssistant
        assistant = AyeshaAssistant()
        emitted = []
        class FakeBrain:
            def ask_stream(self, text, heard_as=""):
                yield "প্রথম বাক্য।"
                emitted.append("brain-second")
                yield "দ্বিতীয় বাক্য।"
        assistant._brain = FakeBrain()
        # reasoning says chat for plain talk
        result = assistant.process(
            "আজ মনটা কেমন যেন লাগছে",
            on_reply_sentence=emitted.append)
        # first sentence emitted BEFORE brain produced second
        self.assertEqual(emitted[0], "প্রথম বাক্য।")
        self.assertLess(emitted.index("প্রথম বাক্য।"),
                        emitted.index("brain-second"))
        self.assertIn("দ্বিতীয় বাক্য।", result["reply"])

    def test_speed_knobs(self):
        brain_src = (ROOT / "core/brain.py").read_text(encoding="utf-8")
        self.assertIn("stop_ollama.wait(0.25)", brain_src)
        self.assertIn("deadline = time.monotonic() + 8", brain_src)
        tts_src = (ROOT / "voice/tts.py").read_text(encoding="utf-8")
        self.assertIn("ayesha-tts-gtts", tts_src)  # hedge race
        stt_src = (ROOT / "voice/stt.py").read_text(encoding="utf-8")
        self.assertIn("show_all=True", stt_src)
        self.assertIn("_best_alternative", stt_src)


if __name__ == "__main__":
    unittest.main()
