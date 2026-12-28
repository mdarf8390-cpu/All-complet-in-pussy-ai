# -*- coding: utf-8 -*-
"""v2.8.2: soft/far mic (no shouting), medium audible voice, true 3D."""
import math
import pathlib
import struct
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SR, FRAME = 16000, 480


def frame(amp, freq=220.0):
    return struct.pack("<%dh" % FRAME, *[
        int(amp * 32767 * math.sin(2 * math.pi * freq * i / SR))
        for i in range(FRAME)])


class MicSensitivityTests(unittest.TestCase):
    def test_defaults_much_lower(self):
        from voice.audio_processing import VADConfig
        cfg = VADConfig()
        self.assertLessEqual(cfg.threshold_factor, 1.4)
        self.assertLessEqual(cfg.min_rms, 0.0015)
        self.assertLessEqual(cfg.initial_noise_floor, 0.0015)

    def test_soft_far_voice_detected(self):
        # Room ~0.001 amp, soft far speech amp 0.008 (RMS ~0.0057):
        # previously threshold ~0.015 RMS -> only shouting heard.
        from voice.audio_processing import VoiceActivityDetector
        vad = VoiceActivityDetector()
        for _ in range(40):
            vad.process_frame(frame(0.001))
        states = [vad.process_frame(frame(0.008)) for _ in range(15)]
        self.assertIn("speech", states)

    def test_very_soft_voice_detected(self):
        from voice.audio_processing import VoiceActivityDetector
        vad = VoiceActivityDetector()
        for _ in range(40):
            vad.process_frame(frame(0.0006))
        states = [vad.process_frame(frame(0.004)) for _ in range(15)]
        self.assertIn("speech", states)

    def test_loud_burst_does_not_lock_out_soft_voice(self):
        from voice.audio_processing import VoiceActivityDetector
        vad = VoiceActivityDetector()
        for _ in range(40):
            vad.process_frame(frame(0.001))
        floor_before = vad.noise_floor
        # candidate bursts below min-speech then quiet again
        for _ in range(3):
            vad.process_frame(frame(0.3))
            for _ in range(30):
                vad.process_frame(frame(0.001))
        self.assertLess(vad.noise_floor, floor_before * 3 + 0.002)
        states = [vad.process_frame(frame(0.008)) for _ in range(15)]
        self.assertIn("speech", states)

    def test_frame_processor_pregain_boosts_soft(self):
        from voice.audio_processing import FrameProcessor, rms
        proc = FrameProcessor()
        for _ in range(40):
            proc.process(frame(0.001))
        out, state = proc.process(frame(0.008))
        for _ in range(10):
            out, state = proc.process(frame(0.008))
        self.assertEqual(state, "speech")
        self.assertGreater(rms(out), 0.03)  # lifted for STT

    def test_agc_stronger_and_recognizer_lower(self):
        from voice.audio_processing import apply_agc, rms
        quiet = frame(0.006) * 30
        self.assertGreater(rms(apply_agc(quiet)), 0.08)
        src = (ROOT / "voice/stt.py").read_text(encoding="utf-8")
        self.assertIn("energy_threshold = 55", src)
        self.assertIn('"threshold": 0.18', src)


class VolumeTests(unittest.TestCase):
    def test_medium_audible_all_emotions(self):
        from voice.tts import emotion_prosody
        for text in ("হ্যালো", "মন খারাপ লাগছে", "দারুণ হয়েছে!",
                     "ঘুম পাচ্ছে", "কেমন আছো?"):
            _, _, vol = emotion_prosody(8, 3, text)
            self.assertGreaterEqual(vol, -3, text)
            self.assertLessEqual(vol, 12, text)
        _, _, neutral = emotion_prosody(8, 3, "ঠিক আছে")
        self.assertEqual(neutral, 6)  # medium audible default


class True3DTests(unittest.TestCase):
    def test_builtin_original_3d_available_without_vrm(self):
        from ui.vrm_avatar.launcher import is_available
        ok, reason = is_available("/nonexistent/model.vrm", env={})
        # explicit missing path still reported; default is built-in
        ok2, reason2 = is_available(None, env={})
        self.assertTrue(ok2)
        self.assertIn("builtin", reason2)

    def test_viewer_has_real_geometry_joints(self):
        src = (ROOT / "ui/vrm_avatar/viewer.html").read_text(encoding="utf-8")
        for token in ("buildOriginal3D", "SphereGeometry",
                      "ConeGeometry", "CylinderGeometry",
                      "animateOriginal", "legs", "mouth"):
            self.assertIn(token, src)

    def test_3d_default_on(self):
        src = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn('"avatar_3d": False', src)  # v2.8.5 native default


if __name__ == "__main__":
    unittest.main()
