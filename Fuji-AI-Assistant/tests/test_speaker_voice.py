# -*- coding: utf-8 -*-
"""v2.6: শুধু মালিকের কণ্ঠ — ভারী নয়েজেও নিজের কণ্ঠ, অন্যেরটা নয়।"""
import math
import random
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from voice.speaker import features, similarity  # noqa: E402
from voice.voices import list_voices  # noqa: E402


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


class TestSpeaker(unittest.TestCase):
    def test_owner_in_noise_vs_other_voice(self):
        base = features(synth(120))
        self.assertIsNotNone(base)
        same = features(synth(125, noise=0.08, seed=2))
        other = features(synth(230))
        self.assertIsNotNone(same)
        self.assertIsNotNone(other)
        self.assertGreater(similarity(base[0], same[0]), 0.30)
        self.assertLess(similarity(base[0], other[0]),
                        similarity(base[0], same[0]))

    def test_noise_only_has_no_voiceprint(self):
        self.assertIsNone(features(synth(0, noise=0.2, seed=4)))

    def test_many_female_voices(self):
        female = [v for v in list_voices() if v.gender == "female"]
        self.assertGreaterEqual(len(female), 12)


if __name__ == "__main__":
    unittest.main()
