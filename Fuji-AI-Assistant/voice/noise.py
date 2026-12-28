# -*- coding: utf-8 -*-
"""voice/noise.py — noise/voice analysis delegating to voice.noise_filter.

Keeps analyze()/has_voice()/status() for core.voice_manager and the old
noise_test.py, backed by the real RMS/VAD helpers.
"""

from __future__ import annotations

from typing import Iterable

from . import noise_filter

__all__ = ["NoiseAnalyzer", "noise"]


class NoiseAnalyzer:
    def __init__(self, threshold_db: float = -45.0):
        self.threshold_db = threshold_db
        self._vad = noise_filter.VoiceActivityDetector()

    def analyze(self, samples: Iterable[float]) -> dict:
        samples = list(samples)
        level_db = noise_filter.dbfs(samples)
        return {
            "rms": noise_filter.rms(samples),
            "peak": noise_filter.peak(samples),
            "dbfs": level_db,
            "has_voice": noise_filter.is_speech(samples, self.threshold_db),
            "samples": len(samples),
        }

    def has_voice(self, samples: Iterable[float]) -> bool:
        return noise_filter.is_speech(list(samples), self.threshold_db)

    def status(self) -> dict:
        return {"module": "NoiseAnalyzer", "threshold_db": self.threshold_db,
                "noise_floor_db": self._vad.noise_floor_db}


#: Shared instance for `from voice.noise import noise`.
noise = NoiseAnalyzer()
