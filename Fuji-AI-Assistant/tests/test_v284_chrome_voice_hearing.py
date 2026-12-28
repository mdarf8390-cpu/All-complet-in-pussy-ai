# -*- coding: utf-8 -*-
"""v2.8.4: Chrome must not open while talking; voice fast/continuous;
hearing fast; settings clean."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def src(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class TestNoChrome(unittest.TestCase):
    def test_avatar_never_opens_browser(self):
        self.assertNotIn("webbrowser.open", src("ui/vrm_avatar/launcher.py"))

    def test_tts_never_startfile_mp3(self):
        code = [l for l in src("voice/tts.py").splitlines()
                if "startfile" in l and not l.strip().startswith("#")]
        self.assertFalse(any("os.startfile(" in l for l in code))

    def test_mere_mention_does_not_open_chrome(self):
        from core.reasoning_engine import ReasoningEngine
        r = ReasoningEngine()
        self.assertEqual(r.analyze("আমি ক্রোমে দেখছিলাম").intent, "chat")
        self.assertEqual(r.analyze("আমার নাম আরাফাত").intent, "chat")
        self.assertEqual(r.analyze("ক্রোম খোলো").intent, "chrome")


class TestVoiceFastContinuous(unittest.TestCase):
    def test_one_clip_most_replies(self):
        from voice.tts import _split_chunks
        text = "আমি ভালো আছি। তুমি কেমন আছো? আজ কী করবে বলো তো।"
        self.assertEqual(len(_split_chunks(text)), 1)

    def test_synth_deduped_and_short_timeouts(self):
        t = src("voice/tts.py")
        self.assertIn("_synth_locks", t)
        self.assertIn("timeout=4", t)
        self.assertNotIn("timeout=20", t)


class TestHearingFast(unittest.TestCase):
    def test_google_parallel_race(self):
        t = src("voice/stt.py")
        self.assertIn("ThreadPoolExecutor(max_workers=2)", t)
        self.assertIn('AYESHA_STT_RETRIES", "1"', t)

    def test_end_silence_not_late(self):
        from voice.audio_processing import VADConfig
        self.assertLessEqual(VADConfig().end_silence_ms, 1100)


class TestSettingsClean(unittest.TestCase):
    def test_shipped_settings_clean(self):
        import json
        data = json.loads(src("ayesha_settings.json"))
        self.assertEqual(data["settings_version"], 285)
        self.assertTrue(data["listener_enabled"])
        self.assertNotIn("features", data)

    def test_save_writes_clean_keys(self):
        self.assertIn('"settings_version": 285', src("main.py"))


if __name__ == "__main__":
    unittest.main()
