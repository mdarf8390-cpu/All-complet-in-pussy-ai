# -*- coding: utf-8 -*-
"""Mic-pipeline robustness tests: AGC, gate, VAD, fuzzy wake, STT retries.

All headless: synthetic int16 PCM, no microphone, no network, no
optional packages required (NumPy path is exercised only if present).
"""
import math
import os
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SR = 16000
FRAME = 480  # 30 ms at 16 kHz


def sine_pcm(amplitude, seconds=1.0, freq=220.0):
    n = int(SR * seconds)
    return struct.pack("<%dh" % n, *[
        int(amplitude * 32767 * math.sin(2 * math.pi * freq * i / SR))
        for i in range(n)])


def frame_pcm(amplitude, freq=220.0):
    return sine_pcm(amplitude, FRAME / SR, freq)


class AudioProcessingTests(unittest.TestCase):
    def setUp(self):
        from voice import audio_processing as ap
        self.ap = ap

    def test_metering(self):
        quiet = sine_pcm(0.01)
        self.assertAlmostEqual(self.ap.rms(quiet), 0.01 / math.sqrt(2),
                               delta=0.001)
        self.assertAlmostEqual(self.ap.peak(quiet), 0.01, delta=0.001)
        self.assertEqual(self.ap.rms(b""), 0.0)
        self.assertEqual(self.ap.rms_dbfs(b"\x00\x00" * 100), float("-inf"))

    def test_agc_raises_quiet_signal(self):
        quiet = sine_pcm(0.02)  # RMS ~0.014, far below target 0.12
        boosted = self.ap.apply_agc(quiet)
        self.assertIsInstance(boosted, bytes)
        self.assertGreater(self.ap.rms(boosted), 0.08)
        self.assertLessEqual(self.ap.peak(boosted), 0.96)

    def test_agc_limiter_never_clips_loud_signal(self):
        loud = sine_pcm(0.99)
        out = self.ap.apply_agc(loud, target_rms=0.5)  # asks for more
        self.assertLessEqual(self.ap.peak(out), 0.96)

    def test_agc_leaves_silence_alone(self):
        silence = b"\x00\x00" * SR
        self.assertLess(self.ap.rms(self.ap.apply_agc(silence)), 0.001)

    def test_agc_sample_list_round_trip(self):
        samples = [int(300 * math.sin(i / 10.0)) for i in range(SR)]
        out = self.ap.apply_agc(samples)
        self.assertIsInstance(out[0], int)
        self.assertGreater(self.ap.rms(out), self.ap.rms(samples) * 3)

    def test_noise_gate_attenuates_quiet_keeps_loud(self):
        quiet_then_loud = sine_pcm(0.002, 0.5) + sine_pcm(0.3, 0.5)
        gated = self.ap.noise_gate(quiet_then_loud, threshold_rms=0.02)
        half = len(gated) // 2
        self.assertLess(self.ap.rms(gated[:half]),
                        self.ap.rms(quiet_then_loud[:half]) * 0.5)
        self.assertGreater(self.ap.rms(gated[half:]),
                           self.ap.rms(quiet_then_loud[half:]) * 0.7)

    def test_high_pass_removes_dc(self):
        dc = struct.pack("<%dh" % SR, *([8000] * SR))
        out = self.ap.high_pass_filter(dc)
        # After the initial transient the DC offset is gone.
        self.assertLess(abs(self.ap.rms(out[SR:])), 0.01)

    def test_trim_silence(self):
        clip = sine_pcm(0.0, 0.5) + sine_pcm(0.3, 0.5) + sine_pcm(0.0, 0.5)
        trimmed = self.ap.trim_silence(clip)
        self.assertLess(len(trimmed), len(clip))
        self.assertGreater(len(trimmed), len(sine_pcm(0.3, 0.5)) // 2)
        self.assertEqual(self.ap.trim_silence(sine_pcm(0.0, 0.5)), b"")

    def test_spectral_suppression_and_enhance(self):
        # Quiet speech-like tone buried in steady low noise.
        noisy = struct.pack("<%dh" % SR, *[
            int(32767 * (0.03 * math.sin(2 * math.pi * 220 * i / SR)
                         + 0.01 * math.sin(2 * math.pi * 60 * i / SR)))
            for i in range(SR)])
        suppressed = self.ap.suppress_noise(noisy)
        self.assertEqual(len(suppressed), len(noisy))
        enhanced = self.ap.enhance_pcm(noisy)
        self.assertTrue(enhanced)
        self.assertGreater(self.ap.rms(enhanced), self.ap.rms(noisy))
        self.assertLessEqual(self.ap.peak(enhanced), 0.99)

    def test_has_speech_energy(self):
        self.assertTrue(self.ap.has_speech_energy(sine_pcm(0.05, 0.2)))
        self.assertFalse(self.ap.has_speech_energy(sine_pcm(0.0005, 0.2)))
        self.assertFalse(self.ap.has_speech_energy(b""))


class VadTests(unittest.TestCase):
    def setUp(self):
        from voice.audio_processing import VoiceActivityDetector
        self.vad = VoiceActivityDetector()

    def feed(self, amplitude, frames):
        return [self.vad.process_frame(frame_pcm(amplitude))
                for _ in range(frames)]

    def test_silence_stays_silence(self):
        states = self.feed(0.001, 30)
        self.assertTrue(all(s == "silence" for s in states))
        self.assertFalse(self.vad.in_utterance)

    def test_speech_burst_detected_then_utterance_ends(self):
        self.feed(0.001, 20)                      # learn the room
        states = self.feed(0.15, 20)              # 600 ms of speech
        self.assertIn("speech", states)
        self.assertTrue(self.vad.in_utterance)
        states = self.feed(0.001, 70)             # 2.1 s silence (v2.7.5 endpoint 1.6s)
        self.assertIn("hangover", states)
        self.assertIn("utterance_end", states)
        self.assertFalse(self.vad.in_utterance)

    def test_quiet_speech_in_quiet_room(self):
        self.feed(0.0008, 30)
        states = self.feed(0.03, 15)              # quiet but clear
        self.assertIn("speech", states)

    def test_click_rejected_by_min_speech(self):
        self.feed(0.001, 20)
        states = self.feed(0.4, 2)                # 60 ms click
        states += self.feed(0.001, 15)
        self.assertNotIn("speech", states)
        self.assertFalse(self.vad.in_utterance)

    def test_noise_floor_adapts_to_noisy_room(self):
        self.feed(0.02, 100)                      # fan noise, 3 s
        floor = self.vad.noise_floor
        self.assertGreater(floor, 0.008)
        # Same fan level must not read as speech any more...
        self.assertNotIn("speech", self.feed(0.02, 10))
        # ...but real speech above it still does.
        self.assertIn("speech", self.feed(0.25, 15))

    def test_max_utterance_cap(self):
        from voice.audio_processing import VADConfig, VoiceActivityDetector
        vad = VoiceActivityDetector(config=VADConfig(max_utterance_s=1.0))
        states, events = [], []
        for _ in range(60):
            states.append(vad.process_frame(frame_pcm(0.15)))
            events.append(vad.last_event)
        self.assertIn("utterance_end", states)
        self.assertIn("max_duration", events)

    def test_env_config(self):
        from voice.audio_processing import VADConfig
        with mock.patch.dict(os.environ, {"AYESHA_VAD_MIN_RMS": "0.02",
                                          "AYESHA_VAD_HANGOVER_MS": "450"}):
            cfg = VADConfig.from_env()
        self.assertEqual(cfg.min_rms, 0.02)
        self.assertEqual(cfg.hangover_ms, 450.0)
        # Constructor overrides win over env/defaults.
        from voice.audio_processing import VoiceActivityDetector
        self.assertEqual(VoiceActivityDetector(min_rms=0.03).config.min_rms,
                         0.03)

    def test_reset(self):
        self.feed(0.15, 15)
        self.vad.reset()
        self.assertEqual(self.vad.state, "silence")
        self.assertFalse(self.vad.in_utterance)

    def test_noise_filter_wrapper_compat(self):
        from voice.noise_filter import VoiceActivityDetector as LegacyVAD
        vad = LegacyVAD()
        self.assertFalse(any(vad.process(frame_pcm(0.001))
                             for _ in range(5)))
        results = [vad.process(frame_pcm(0.2)) for _ in range(15)]
        self.assertTrue(any(results))
        self.assertIsInstance(vad.noise_floor_db, float)


class FuzzyWakeTests(unittest.TestCase):
    def setUp(self):
        from voice import wake_word
        self.ww = wake_word

    def test_levenshtein(self):
        self.assertEqual(self.ww.levenshtein("kitten", "sitting"), 3)
        self.assertEqual(self.ww.levenshtein("ayesha", "ayesha"), 0)
        self.assertEqual(self.ww.levenshtein("", "abc"), 3)
        self.assertEqual(self.ww.levenshtein("ayesha", "ayesa"), 1)

    def test_exact_and_compat_api(self):
        self.assertTrue(self.ww.contains_wake_word("আয়েশা, গান বাজাও।"))
        self.assertEqual(self.ww.strip_wake_word("আয়েশা, গান বাজাও।"),
                         "গান বাজাও")
        self.assertEqual(
            self.ww.strip_wake_word("hey ayesha open youtube"),
            "open youtube")
        self.assertEqual(self.ww.strip_wake_word("গান বাজাও আয়েশা"),
                         "গান বাজাও")
        self.assertEqual(self.ww.strip_wake_word("আয়েশা"), "")
        matched, conf, cmd = self.ww.fuzzy_match_wake_word("আয়েশা গান বাজাও")
        self.assertEqual((matched, conf, cmd), (True, 1.0, "গান বাজাও"))

    def test_known_variants(self):
        for text, command in [
                ("আইশা ইউটিউব খোলো", "ইউটিউব খোলো"),
                ("আয়সা গান বাজাও", "গান বাজাও"),
                ("আয়েশে শোনো", "শোনো"),
                ("হে আয়েশা কেমন আছো", "কেমন আছো"),
                ("aisha play music", "play music"),
                ("ayesa gan bajao", "gan bajao"),
                ("hey aisha open google", "open google")]:
            matched, conf, cmd = self.ww.fuzzy_match_wake_word(text)
            self.assertTrue(matched, text)
            self.assertGreaterEqual(conf, 0.85, text)
            self.assertEqual(cmd, command, text)

    def test_fuzzy_near_miss_medium_confidence(self):
        matched, conf, cmd = self.ww.fuzzy_match_wake_word("ayehsa gan bajao")
        self.assertTrue(matched)
        self.assertTrue(0.62 <= conf < 0.85)
        self.assertEqual(cmd, "gan bajao")
        self.assertTrue(self.ww.match_wake_word("ayehsa gan")["medium"])

    def test_non_wake_rejection(self):
        for text in ["আজ আবহাওয়া কেমন", "গান বাজাও", "ashes fall down",
                     "আমি আয়েশাকে দেখেছি", "আয়েশার গান শুনলাম",
                     "hello there friend", ""]:
            matched, conf, cmd = self.ww.fuzzy_match_wake_word(text)
            self.assertFalse(matched, text)
            self.assertEqual((conf, cmd), (0.0, ""), text)
            self.assertFalse(self.ww.contains_wake_word(text), text)

    def test_detector_confidence(self):
        detector = self.ww.WakeWordDetector()
        self.assertEqual(detector.check("আইশা গান বাজাও"), "activated")
        self.assertTrue(detector.is_active())
        self.assertGreater(detector.last_confidence, 0.8)


class SttRobustnessTests(unittest.TestCase):
    def test_cleanup_transcript(self):
        from voice.stt import cleanup_transcript
        self.assertEqual(cleanup_transcript("হুম, ইউটিউব খোলো"),
                         "ইউটিউব খোলো")
        self.assertEqual(cleanup_transcript("আচ্ছা, গান বাজাও ।"),
                         "গান বাজাও।")
        self.assertEqual(cleanup_transcript("আচ্ছা"), "আচ্ছা")  # real answer
        self.assertEqual(cleanup_transcript("  গান   বাজাও  "), "গান বাজাও")
        self.assertEqual(cleanup_transcript(""), "")

    def _offline_stt(self, transcripts, confidences=None):
        from voice.stt import SpeechToText
        stt = SpeechToText(engine="offline")
        calls = []

        def fake_transcribe(pcm, sample_rate, vad_filter=True):
            index = min(len(calls), len(transcripts) - 1)
            calls.append(index)
            if confidences:
                stt.last_confidence = confidences[index]
            return transcripts[index]

        stt._offline_backend = lambda: "whisper"
        stt._whisper_transcribe_pcm = fake_transcribe
        return stt, calls

    def test_retry_on_empty_when_energy_present(self):
        stt, calls = self._offline_stt(["", "গান বাজাও"])
        text = stt.transcribe_audio_bytes(sine_pcm(0.1, 0.5))
        self.assertEqual(text, "গান বাজাও")
        self.assertEqual(len(calls), 2)

    def test_no_retry_on_silence(self):
        stt, calls = self._offline_stt(["", "গান বাজাও"])
        text = stt.transcribe_audio_bytes(sine_pcm(0.0005, 0.5))
        self.assertEqual(text, "")
        self.assertEqual(len(calls), 1)  # silence: never retried

    def test_retry_on_low_confidence_keeps_best(self):
        stt, calls = self._offline_stt(
            ["গান", "গান বাজাও"], confidences=[0.1, 0.9])
        text = stt.transcribe_audio_bytes(sine_pcm(0.1, 0.5))
        self.assertEqual(text, "গান বাজাও")
        self.assertEqual(len(calls), 2)
        self.assertEqual(stt.last_confidence, 0.9)

    def test_max_one_retry_default(self):  # v2.8.4 faster hearing
        stt, calls = self._offline_stt(["", "", "", "দেরি হয়ে গেছে"])
        text = stt.transcribe_audio_bytes(sine_pcm(0.1, 0.5))
        self.assertEqual(text, "")
        self.assertEqual(len(calls), 2)  # 1 attempt + 1 retry (v2.8.4)

    def test_whisper_prompt_and_temperature(self):
        from voice.stt import WHISPER_INITIAL_PROMPT, SpeechToText
        stt = SpeechToText(engine="offline")
        captured = {}

        class Segment:
            text = "আয়েশা গান বাজাও"
            avg_logprob = -0.2
            no_speech_prob = 0.01

        class FakeModel:
            def transcribe(self, audio, **kwargs):
                captured.update(kwargs)
                return [Segment()], None

        stt._load_whisper = lambda: FakeModel()
        text = stt._whisper_transcribe_pcm(sine_pcm(0.1, 0.5), SR)
        self.assertEqual(text, "আয়েশা গান বাজাও")
        self.assertEqual(captured["temperature"], 0.0)
        self.assertEqual(captured["initial_prompt"], WHISPER_INITIAL_PROMPT)
        self.assertIn("আয়েশা", captured["initial_prompt"])
        self.assertIn("ইউটিউব", captured["initial_prompt"])
        self.assertGreater(stt.last_confidence, 0.5)

    def test_google_language_fallback_bn_bd_to_bn_in(self):
        from voice.stt import SpeechToText
        stt = SpeechToText(engine="google", language="bn-BD")

        class UnknownValueError(Exception):
            pass

        class RequestError(Exception):
            pass

        fake_sr = mock.Mock()
        fake_sr.UnknownValueError = UnknownValueError
        fake_sr.RequestError = RequestError
        stt._sr = lambda: fake_sr

        languages = []

        class Recognizer:
            def recognize_google(self, audio, language):
                languages.append(language)
                if language == "bn-BD":
                    raise UnknownValueError()
                return "গান বাজাও"

        text = stt._recognize_google(Recognizer(), object())
        self.assertEqual(text, "গান বাজাও")
        self.assertEqual(languages, ["bn-BD", "bn-IN"])


class BackgroundListenerTests(unittest.TestCase):
    def _listener(self):
        from background_listener import WakeWordListener
        commands, states = [], []
        listener = WakeWordListener(
            on_command=commands.append,
            on_state_change=lambda s, d: states.append((s, d)))
        return listener, commands, states

    def test_fuzzy_wake_delivers_command(self):
        listener, commands, _ = self._listener()
        self.assertEqual(listener.handle_text("আইশা ইউটিউব খোলো"),
                         "ইউটিউব খোলো")
        self.assertGreaterEqual(listener.last_wake_confidence, 0.85)
        self.assertIsNone(listener.handle_text("আজ আবহাওয়া কেমন"))

    def test_medium_confidence_wakes_but_is_marked(self):
        listener, commands, states = self._listener()
        command = listener.handle_text("ayehsa gan bajao")
        self.assertEqual(command, "gan bajao")
        self.assertTrue(listener.last_wake_medium)
        listener._deliver(command)
        self.assertEqual(commands, ["gan bajao"])  # command untouched
        self.assertIn("fuzzy wake", states[-1][1])  # state detail marked

    def test_frame_pipeline(self):
        listener, _, _ = self._listener()
        states = [listener.process_audio_frame(frame_pcm(0.001))[1]
                  for _ in range(5)]
        self.assertTrue(all(s == "silence" for s in states))
        states = [listener.process_audio_frame(frame_pcm(0.08))[1]
                  for _ in range(15)]
        self.assertIn("speech", states)


if __name__ == "__main__":
    unittest.main()
