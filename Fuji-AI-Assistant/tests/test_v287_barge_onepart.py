# -*- coding: utf-8 -*-
"""v2.8.7: barge-in stops her, answer in ONE part, fast."""
import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
class T(unittest.TestCase):
    def test_one_clip(self):
        from voice.tts import _split_chunks
        t = " ".join(["আমি ভালো আছি, তুমি কেমন আছো বলো তো।"]*8)
        self.assertEqual(len(_split_chunks(t)), 1)
    def test_assistant_emits_once(self):
        src=(ROOT/"core/assistant.py").read_text()
        self.assertIn("ONE calm part", src)  # v2.8.9 first sentence fast, rest one part
        self.assertNotIn("len(buffer) >= 110", src)
    def test_speak_stream_joins(self):
        src=(ROOT/"voice/tts.py").read_text()
        self.assertIn('self.speak(" ".join(parts), on_start=on_start)', src)
    def test_barge_raw_fast(self):
        stt=(ROOT/"voice/stt.py").read_text(); main=(ROOT/"main.py").read_text()
        self.assertIn("raw_frames[-34:]", stt)
        self.assertIn("len(frames) % 4 == 0", stt)
        self.assertIn("echo_rms * 1.45", main)
    def test_barge_words_survive_echo(self):
        from voice import echo_guard as eg
        eg.reset_for_tests(); eg.register_spoken("আমি ভালো আছি তুমি কেমন আছো")
        rest = eg.strip_echo_words("আমি ভালো আছি ইউটিউব খোলো গান বাজাও")
        self.assertIn("ইউটিউব", rest); self.assertNotIn("ভালো", rest)
if __name__=="__main__": unittest.main()
