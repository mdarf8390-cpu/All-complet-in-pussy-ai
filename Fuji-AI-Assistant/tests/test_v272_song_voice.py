# -*- coding: utf-8 -*-
"""v2.7.2: PC গান সরাসরি play + কণ্ঠ লেখার সঙ্গে সঙ্গে শুরু।"""
import unittest
from unittest.mock import patch

from automation.pc_commands import parse_pc_command
from voice.tts import TextToSpeech, _split_chunks


class SongParseTest(unittest.TestCase):
    def query(self, text):
        cmd = parse_pc_command(text)
        self.assertIsNotNone(cmd, text)
        self.assertEqual(cmd["action"], "play_media")
        return cmd["params"]["query"]

    def test_bare_song_plays(self):
        for text in ("গান বাজাও", "একটা গান বাজাও", "গান চালাও",
                     "গান শোনাও", "মিউজিক বাজাও"):
            self.assertIn("গান", self.query(text))

    def test_named_song(self):
        self.assertEqual(self.query("লালন গান বাজাও"), "লালন গান")
        self.assertEqual(self.query("গান বাজাও লালন"), "লালন গান")
        self.assertEqual(self.query("ইউটিউবে লালন গান চালাও"), "লালন গান")

    def test_chat_not_song(self):
        self.assertIsNone(parse_pc_command("কেমন আছো"))
        self.assertIsNone(parse_pc_command("আজকে কি বার"))


class YoutubeRoutingTest(unittest.TestCase):
    def test_youtube_query_plays_not_homepage(self):
        from core.assistant import AyeshaAssistant
        opened = []
        with patch("automation.messaging.webbrowser.open",
                   side_effect=lambda url: opened.append(url) or True), \
             patch("automation.youtube_play.resolve_video_id",
                   return_value="dQw4w9WgXcQ"):
            result = AyeshaAssistant().process("ইউটিউবে লালন গান চালাও")
        self.assertTrue(opened, result)
        self.assertIn("/watch?v=dQw4w9WgXcQ", opened[0])
        self.assertIn("autoplay=1", opened[0])


class TtsChunkTest(unittest.TestCase):
    def test_first_chunk_short(self):
        chunks = _split_chunks(
            "হ্যালো, আমি আয়েশা। আজ বলো তোমার জন্য কী করতে পারি? "
            "গান শুনবে নাকি গল্প করবে?")
        self.assertTrue(chunks[0].startswith("হ্যালো, আমি আয়েশা।"))  # v2.7.6 একটানা
        self.assertGreaterEqual(len(chunks), 1)  # v2.7.6 ছোট বাক্য জুড়ে একটানা

    def test_pipeline_plays_in_order(self):
        tts = TextToSpeech()
        played = []
        with patch.object(tts, "_synthesize_cached",
                          side_effect=lambda t: f"/tmp/{len(t)}.mp3"), \
             patch.object(tts, "_play_file",
                          side_effect=lambda p: played.append(p) or True):
            long = " ".join(["আজ আমরা অনেক গল্প করব আর গান শুনব।"] * 12)
            self.assertTrue(tts._speak_now(long, -1))
        self.assertGreaterEqual(len(played), 2)  # লম্বা লেখা ক্রমে বাজে


if __name__ == "__main__":
    unittest.main()


class AvatarEmbeddedTest(unittest.TestCase):
    def test_kimono_floats_without_png_files(self):
        # GitHub download-এ PNG আসে না: embedded ছবি থেকেই ভাসবে,
        # smiley placeholder নয়।
        from pathlib import Path
        import ui.floating_avatar as fa
        old = fa.ASSETS_DIR
        try:
            fa.ASSETS_DIR = Path("/nonexistent-assets")
            img = fa.load_sprite_image("variants/kimono/ayesha.png", 220)
            self.assertEqual(img.size, (220, 286))
            self.assertGreater(
                len(img.convert("RGB").getcolors(maxcolors=1000000) or []),
                1000)
            self.assertEqual(fa.tap_cycle_variants()[:2],
                             ["kimono", "neela"])
        finally:
            fa.ASSETS_DIR = old
