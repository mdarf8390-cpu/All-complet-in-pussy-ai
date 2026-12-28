# -*- coding: utf-8 -*-
"""v2.7.6: Claude-like UI + colourful named bubbles + PC only-my-voice
+ natural human speech (not broken/slow), GPU still low."""
import math
import os
import pathlib
import random
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def synth(f0, noise=0.0, seed=1, secs=2):
    random.seed(seed)
    out = []
    for i in range(int(16000 * secs)):
        t = i / 16000
        v = (0.35 * math.sin(2 * math.pi * f0 * t)
             + 0.18 * math.sin(2 * math.pi * 2 * f0 * t)
             + 0.09 * math.sin(2 * math.pi * 3 * f0 * t))
        v *= 0.7 + 0.3 * math.sin(4 * math.pi * t)
        v += random.uniform(-noise, noise)
        out.append(max(-32767, min(32767, int(v * 32767))))
    return struct.pack("<%dh" % len(out), *out)


class UiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main = (ROOT / "main.py").read_text(encoding="utf-8")

    def test_claude_like_sidebar_no_gradient(self):
        self.assertIn("SIDEBAR", self.main)
        self.assertIn("নতুন চ্যাট", self.main)
        self.assertIn("Georgia", self.main)          # serif greeting
        self.assertNotIn("_gradient_bar", self.main)  # no redraw/GPU
        self.assertIn("_hide_hero", self.main)
        self.assertIn("after(80, self._poll_queue)", self.main)

    def test_colourful_named_bubbles(self):
        self.assertIn("USER_BUBBLE", self.main)
        self.assertIn("AYESHA_BUBBLE", self.main)
        self.assertIn('"আরাফাত" if is_user', self.main)
        self.assertIn('"✨ আয়েশা"', self.main)
        self.assertIn("⧉ কপি", self.main)

    def test_all_previous_features_kept(self):
        for label in ("ফোন কানেক্ট করো", "মেমোরি", "আমার ছবি যোগ করো",
                      "ভাসমান আয়েশা", "সবসময় শোনা", "মাইক ON করো",
                      "আমার কণ্ঠ শেখাও", "শুধু আমার কণ্ঠ"):
            self.assertIn(label, self.main)


class OnlyMyVoiceTest(unittest.TestCase):
    def test_gate_wired_before_stt(self):
        stt = (ROOT / "voice/stt.py").read_text(encoding="utf-8")
        self.assertIn("_speaker_gate", stt)
        self.assertIn("last_speaker_rejected", stt)
        listener = (ROOT / "background_listener.py").read_text(
            encoding="utf-8")
        self.assertIn('"ignored"', listener)

    def test_verdict_owner_other_unknown(self):
        from voice import speaker
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "voiceprint.json")
            with patch.object(speaker, "_data_path", return_value=path):
                # not enrolled -> fail-open, never locks him out
                self.assertEqual(speaker.verdict(synth(230))[0], "unknown")
                self.assertTrue(speaker.enroll(synth(120)))
                self.assertTrue(speaker.only_mine())
                self.assertEqual(
                    speaker.verdict(synth(125, noise=0.08, seed=2))[0],
                    "owner")
                self.assertEqual(speaker.verdict(synth(230))[0], "other")
                # noise only -> unknown (fail-open), not a command
                self.assertEqual(
                    speaker.verdict(synth(0, noise=0.2, seed=4))[0],
                    "unknown")
                self.assertTrue(speaker.set_only_mine(False))
                self.assertEqual(speaker.verdict(synth(230))[0], "unknown")

    def test_stt_rejects_other_voice(self):
        from voice import speaker
        from voice.stt import SpeechToText
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "voiceprint.json")
            with patch.object(speaker, "_data_path", return_value=path):
                speaker.enroll(synth(120))
                engine = SpeechToText(engine="offline")
                out = engine._transcribe_pcm_with_retries(
                    synth(230), 16000, 0)
                self.assertEqual(out, "")
                self.assertTrue(engine.last_speaker_rejected)


class NaturalVoiceTest(unittest.TestCase):
    def test_whole_sentence_not_broken(self):
        from voice.tts import _split_chunks
        chunks = _split_chunks("হ্যালো! আমি আয়েশা। বলো, আজ কী করতে পারি?")
        self.assertEqual(len(chunks), 1)   # একটানা, ভাঙা নয়
        chunks = _split_chunks(
            "হ্যালো আরাফাত, আজ তোমার দিনটা কেমন যাচ্ছে বলো তো, আমি আছি।")
        self.assertEqual(len(chunks), 1)

    def test_prefetch_next_sentence(self):
        src = (ROOT / "voice/tts.py").read_text(encoding="utf-8")
        self.assertIn("ayesha-tts-prefetch", src)

    def test_voice_options_natural_rates(self):
        from voice.voices import list_voices
        voices = list_voices()
        female = [v for v in voices if v.gender == "female"]
        male = [v for v in voices if v.gender == "male"]
        self.assertGreaterEqual(len(female), 16)
        self.assertGreaterEqual(len(male), 2)
        for v in female:  # ধীর নয়, অতিরিক্ত চিকনও নয়
            self.assertGreaterEqual(v.rate_percent, 0, v.name_bn)
            self.assertLessEqual(v.pitch_hz, 38, v.name_bn)


if __name__ == "__main__":
    unittest.main()


class SelfHealHelpBoxTest(unittest.TestCase):
    def test_heal_broken_and_missing_settings(self):
        from core.self_heal import heal_settings
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "ayesha_settings.json").write_text("{ভাঙা", encoding="utf-8")
            fixed = heal_settings(root)
            self.assertTrue(fixed)
            data = __import__("json").loads(
                (root / "ayesha_settings.json").read_text(encoding="utf-8"))
            self.assertEqual(data["character_name"], "Ayesha")
            self.assertTrue(list(root.glob("*.bak-*")))  # ব্যাকআপ আছে
            data["character_name"] = "Neela"
            (root / "ayesha_settings.json").write_text(
                __import__("json").dumps(data), encoding="utf-8")
            heal_settings(root)  # তোমার মান ছোঁবে না
            again = __import__("json").loads(
                (root / "ayesha_settings.json").read_text(encoding="utf-8"))
            self.assertEqual(again["character_name"], "Neela")

    def test_help_box_apply_backup_rollback(self):
        from core.help_box import apply_edit, propose
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "demo.py").write_text('MSG = "হ্যালো"\n', encoding="utf-8")
            ok = apply_edit("demo.py", 'MSG = "হ্যালো"', 'MSG = "সালাম"',
                            root=root, test_runner=lambda r: (True, ""))
            self.assertTrue(ok["ok"], ok)
            self.assertIn("সালাম", (root / "demo.py").read_text(encoding="utf-8"))
            bad = apply_edit("demo.py", 'MSG = "সালাম"', 'MSG = "ভাঙা"',
                             root=root,
                             test_runner=lambda r: (False, "টেস্ট ফেল"))
            self.assertFalse(bad["ok"])
            self.assertIn("সালাম", (root / "demo.py").read_text(encoding="utf-8"))
            with self.assertRaises(Exception):  # বিপজ্জনক কোড বাতিল
                apply_edit("demo.py", 'MSG = "সালাম"',
                           'import os; os.system("x")', root=root)
            with self.assertRaises(Exception):  # সেটিংস ছোঁয়া যাবে না
                apply_edit("ayesha_settings.json", "a", "b", root=root)
            prop = propose("demo.py বদলাও", root=root, chat_fn=lambda p:
                           '{"file":"demo.py","find":"MSG = \\"সালাম\\"",'
                           '"replace":"MSG = \\"আসসালামু আলাইকুম\\"",'
                           '"summary":"শুভেচ্ছা বদল"}')
            self.assertTrue(prop["ok"], prop)
