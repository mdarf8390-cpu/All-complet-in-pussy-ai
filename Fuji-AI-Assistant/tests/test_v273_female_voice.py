# -*- coding: utf-8 -*-
"""v2.7.3: মেয়েলি কণ্ঠ ফেরত + emoji-র নাম কখনো বলবে না।"""
import asyncio
import os
import tempfile
import unittest
from unittest.mock import patch

from voice.tts import TextToSpeech, _clean_for_speech


class EmojiStripTest(unittest.TestCase):
    def test_emoji_name_never_spoken(self):
        self.assertEqual(
            _clean_for_speech("হ্যালো 😁 আমি আয়েশা 🎙️✨"),
            "হ্যালো আমি আয়েশা।")  # v2.7.9 natural landing
        self.assertEqual(_clean_for_speech("😀😀"), "")
        self.assertEqual(
            _clean_for_speech("ভালো আছি :smile: ❤️"), "ভালো আছি।")
        self.assertEqual(
            _clean_for_speech("**গান** বাজাও 🎵"), "গান বাজাও।")

    def test_exact_text_kept(self):
        text = "আজ সোমবার। তুমি কেমন আছো?"
        self.assertEqual(_clean_for_speech(text), text)


class FemaleVoiceTest(unittest.TestCase):
    def test_edge_synthesize_exists_and_uses_female(self):
        tts = TextToSpeech()
        seen = []

        class FakeCommunicate:
            def __init__(self, text, voice, rate=None, pitch=None):
                seen.append((text, voice))

            async def save(self, path):
                with open(path, "wb") as fh:
                    fh.write(b"x" * 500)

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.mp3")
            with patch.dict("sys.modules",
                            {"edge_tts": type("M", (), {
                                "Communicate": FakeCommunicate})}):
                asyncio.run(tts._edge_synthesize("হ্যালো 😁", path))
            self.assertTrue(os.path.getsize(path) > 200)
        self.assertEqual(seen[0], ("হ্যালো।", "bn-BD-NabanitaNeural"))

    def test_playback_failure_reaches_fallback(self):
        tts = TextToSpeech()
        with patch.object(tts, "_synthesize_cached",
                          return_value="/tmp/x.mp3"), \
             patch.object(tts, "_play_file", return_value=False), \
             patch.object(tts, "_speak_pyttsx3",
                          return_value=True) as fallback:
            self.assertTrue(tts._speak_now("হ্যালো।", -1))
        fallback.assert_called_once()

    def test_synth_failure_uses_gtts_fallback(self):
        tts = TextToSpeech()

        def fake_gtts(text, path):
            with open(path, "wb") as fh:
                fh.write(b"x" * 500)

        with patch.object(tts, "_edge_synthesize",
                          side_effect=RuntimeError("no edge")), \
             patch.object(tts, "_synthesize_gtts",
                          side_effect=fake_gtts):
            path = tts._synthesize_cached("পরীক্ষা কণ্ঠ ২৭৩")
        self.assertTrue(path and os.path.getsize(path) > 200)


if __name__ == "__main__":
    unittest.main()
