# -*- coding: utf-8 -*-
"""v2.8.6: self-echo loop dead + instant reply at speech end."""
import time
import unittest

from voice import echo_guard


class EchoGuardTest(unittest.TestCase):
    def setUp(self):
        echo_guard.reset_for_tests()

    def test_own_sentence_is_echo(self):
        echo_guard.register_spoken("তোমার নাম আরাফাত।")
        echo_guard.speaking_finished("তোমার নাম আরাফাত।")
        self.assertTrue(echo_guard.is_echo("তোমার নাম আরাফাত"))

    def test_misheard_echo(self):
        echo_guard.speaking_finished(
            "শুনতেছি, বলো। তুমি আমার বাংলা পার্সোনাল অ্যাসিস্ট্যান্ট।")
        self.assertTrue(echo_guard.is_echo("সুনতেছি বলো"))
        self.assertTrue(echo_guard.is_echo(
            "তুমি আমার বাংলা পারসোনাল এসিস্ট্যান্ট"))

    def test_multi_sentence_late_transcript(self):
        echo_guard.speaking_finished(
            "আমি ভালো আছি। তুমি কেমন আছো? আজ গান শুনবে?")
        late = time.time() + 7  # STT transcript arrives late
        self.assertTrue(echo_guard.is_echo("আমি ভালো আছি", now=late))
        self.assertTrue(echo_guard.is_echo("আজ গান শুনবে", now=late))

    def test_his_different_words_not_echo(self):
        echo_guard.speaking_finished("তোমার নাম আরাফাত।")
        self.assertFalse(echo_guard.is_echo("ইউটিউব খোলো"))
        self.assertFalse(echo_guard.is_echo("গান বাজাও"))
        self.assertFalse(echo_guard.is_echo("স্ক্রিনশট নাও"))

    def test_old_speech_not_echo_forever(self):
        echo_guard.register_spoken("আমি ভালো আছি",
                                   when=time.time() - 60)
        self.assertFalse(echo_guard.is_echo("আমি ভালো আছি"))

    def test_tts_registers_spoken(self):
        from voice.tts import TextToSpeech
        tts = TextToSpeech()
        tts.speak("হ্যালো আরাফাত, আমি আয়েশা।")
        self.assertTrue(echo_guard.is_echo("হ্যালো আরাফাত আমি আয়েশা"))
        tts.stop()


class InstantReplyTest(unittest.TestCase):
    def test_vad_turn_ends_fast(self):
        from voice.audio_processing import VADConfig
        cfg = VADConfig()
        self.assertLessEqual(cfg.end_silence_ms, 600)
        self.assertLessEqual(cfg.hangover_ms, 400)

    def test_google_race_does_not_wait_for_loser(self):
        import inspect
        from voice import stt
        src = inspect.getsource(stt.SpeechToText._recognize_google)
        self.assertIn("cancel_futures=True", src)
        self.assertIn("wait=False", src)

    def test_recognizer_pause_fast(self):
        from voice.stt import SpeechToText

        class R:
            pass
        r = R()
        SpeechToText._tune_recognizer(r)
        self.assertLessEqual(r.pause_threshold, 0.8)


if __name__ == "__main__":
    unittest.main()
