# -*- coding: utf-8 -*-
"""v2.7.4: instant voice — parallel brain, first words, pre-cache, exe icon."""
import os
import pathlib
import time
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parent.parent


class InstantVoiceTest(unittest.TestCase):
    def test_first_chunk_small(self):
        from voice.tts import _split_chunks
        chunks = _split_chunks(
            "হ্যালো আরাফাত, আজ তোমার দিনটা কেমন যাচ্ছে বলো তো, "
            "আমি তোমার জন্য অনেক কিছু করতে পারি।")
        self.assertLessEqual(len(chunks[0]), 170)  # v2.7.6 পুরো বাক্য, ভাঙা নয়

    def test_hedged_synth_fast_fallback_wins(self):
        from voice.tts import TextToSpeech
        tts = TextToSpeech()

        async def slow_edge(text, path):
            time.sleep(2)
            with open(path, "wb") as fh:
                fh.write(b"x" * 500)

        def fast_gtts(text, path):
            with open(path, "wb") as fh:
                fh.write(b"y" * 500)

        with patch.object(tts, "_edge_synthesize", side_effect=slow_edge), \
             patch.object(tts, "_synthesize_gtts", side_effect=fast_gtts):
            start = time.time()
            path = tts._synthesize_cached("পরীক্ষা দ্রুত কণ্ঠ ২৭৪")
            elapsed = time.time() - start
        self.assertTrue(path and os.path.getsize(path) > 200)
        self.assertLess(elapsed, 1.8)

    def test_prewarm_synthesizes_chunks(self):
        from voice.tts import TextToSpeech, _split_chunks
        tts = TextToSpeech()
        seen = []
        with patch.object(tts, "_synthesize_cached",
                          side_effect=lambda c: seen.append(c)):
            tts.prewarm(["হ্যালো! আমি আয়েশা। বলো, আজ কী করতে পারি?"])
            time.sleep(0.5)
        self.assertEqual(
            sorted(seen),
            sorted(_split_chunks("হ্যালো! আমি আয়েশা। বলো, আজ কী করতে পারি?")))

    def test_free_brain_parallel_first_wins(self):
        import core.free_brain as fb
        calls = []

        def slow(*a, **k):
            calls.append("slow")
            time.sleep(2)
            return "ধীর উত্তর এটা।"

        def fast(*a, **k):
            calls.append("fast")
            return "দ্রুত উত্তর এটা।"

        # first provider slow, a later one fast: parallel race must
        # return fast without waiting for slow to finish first.
        seq = [slow, fast, fast, fast, fast]
        with patch.object(fb, "_openai_compat",
                          side_effect=lambda *a, **k: seq.pop(0)()), \
             patch.dict(os.environ, {}, clear=True):
            start = time.time()
            reply = fb.free_chat("কেমন আছো বলো তো")
            elapsed = time.time() - start
        self.assertIn("দ্রুত", reply)
        self.assertLess(elapsed, 1.8)

    def test_exe_icon_and_phone_remote_kept(self):
        self.assertTrue((ROOT / "ayesha.ico").stat().st_size > 1000)
        spec = (ROOT / "build_app.spec").read_text(encoding="utf-8")
        self.assertIn("icon='ayesha.ico'", spec)
        self.assertIn("remote/static", spec)
        bat = (ROOT / "build_setup.bat").read_text(encoding="utf-8")
        # v2.7.8: shortcut/icon logic moved to core.exe_builder
        # (auto-build on first run); bat delegates to it.
        self.assertIn("core.exe_builder", bat)
        builder = (ROOT / "core" / "exe_builder.py").read_text(
            encoding="utf-8")
        self.assertIn("IconLocation", builder)
        self.assertIn("Desktop", builder)
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("RemoteServer", main)  # phone controls PC kept


if __name__ == "__main__":
    unittest.main()


class MouthSyncTest(unittest.TestCase):
    def test_mouth_starts_only_at_playback(self):
        from voice.tts import TextToSpeech
        tts = TextToSpeech()
        order = []
        with patch.object(tts, "_synthesize_cached",
                          side_effect=lambda c: order.append("synth") or "/tmp/x.mp3"), \
             patch.object(tts, "_play_file",
                          side_effect=lambda p: order.append("play") or True):
            self.assertTrue(tts._speak_now(
                "হ্যালো।", -1, on_start=lambda: order.append("mouth")))
        self.assertEqual(order, ["synth", "mouth", "play"])
