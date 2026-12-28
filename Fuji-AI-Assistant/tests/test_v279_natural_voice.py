"""v2.7.9: natural human speech, visible female models, mic, barge-in."""
import pathlib
import unittest

from voice.tts import _clean_for_speech, _split_chunks, natural_pitch_rate
from voice.voices import DEFAULT_VOICE_KEY, female_voices, get_voice, list_voices
from voice.audio_processing import VADConfig

ROOT = pathlib.Path(__file__).resolve().parent.parent


class NaturalVoiceTests(unittest.TestCase):
    def test_default_is_natural(self):
        self.assertIn(DEFAULT_VOICE_KEY, ("natural_ayesha", "sweet_sensitive"))  # v2.8.0 মিষ্টি নরম ডিফল্ট
        opt = get_voice(DEFAULT_VOICE_KEY)
        self.assertIn((opt.pitch_hz, opt.rate_percent), [(6, 6), (8, 3)])

    def test_all_voices_human_range(self):
        for opt in list_voices():
            self.assertGreaterEqual(opt.pitch_hz, -10, opt.key)
            self.assertLessEqual(opt.pitch_hz, 16, opt.key)
            self.assertGreaterEqual(opt.rate_percent, 2, opt.key)
            self.assertLessEqual(opt.rate_percent, 12, opt.key)

    def test_female_models_many_and_first(self):
        females = female_voices()
        self.assertGreaterEqual(len(females), 16)
        self.assertTrue(all(o.gender == "female" for o in females))
        self.assertEqual(list_voices()[0].gender, "female")

    def test_clamp_old_extremes(self):
        self.assertEqual(natural_pitch_rate(35, -20), (16, 2))
        self.assertEqual(natural_pitch_rate(6, 6), (6, 6))

    def test_natural_pauses_and_landing(self):
        self.assertEqual(_clean_for_speech("আচ্ছা ঠিক আছে"),
                         "আচ্ছা, ঠিক আছে।")  # v2.8.0 আদুরে বিরতি
        self.assertIn(", ", _clean_for_speech("হুম... বলো তো"))
        self.assertTrue(_clean_for_speech("কেমন আছো?").endswith("?"))
        self.assertNotIn("\n", _clean_for_speech("- গান\n- গল্প"))

    def test_short_sentences_one_flow(self):
        chunks = _split_chunks("আচ্ছা। ঠিক আছে। এখনই করছি।")
        self.assertEqual(len(chunks), 1)

    def test_mic_more_sensitive(self):
        cfg = VADConfig()
        self.assertLessEqual(cfg.threshold_factor, 2.0)
        self.assertLessEqual(cfg.min_rms, 0.007)
        self.assertLessEqual(cfg.min_speech_ms, 180)
        self.assertGreaterEqual(cfg.end_silence_ms, 1000)  # v2.8.4: 1600 felt late

    def test_visible_rows_and_colorful_ui(self):
        src = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("female_voices()", src)
        self.assertIn("voice_row_btns", src)
        self.assertIn("RAINBOW", src)
        self.assertIn("_on_barge_in", src)
        self.assertIn("_is_own_echo", src)

    def test_echo_guard(self):
        import main as main_mod

        class FakeTTS:
            current_text = "আমি ভালো আছি, তুমি কেমন আছো?"
            last_spoken_text = ""
            last_spoken_at = 0

        app = object.__new__(main_mod.AyeshaApp)
        app.tts = FakeTTS()
        self.assertTrue(app._is_own_echo("আমি ভালো আছি তুমি কেমন আছো"))
        self.assertFalse(app._is_own_echo("গান বাজাও এখনই"))


    def test_offline_switch(self):
        import os
        from unittest.mock import patch
        with patch.dict(os.environ, {"AYESHA_OFFLINE": "1"}):
            from core.connectivity import is_offline, is_online
            self.assertTrue(is_offline())
            self.assertFalse(is_online())
            from core.free_brain import free_chat
            self.assertIsNone(free_chat("কেমন আছো"))


if __name__ == "__main__":
    unittest.main()
