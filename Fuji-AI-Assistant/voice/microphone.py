# -*- coding: utf-8 -*-
"""voice/microphone.py — microphone state + sample buffer.

Keeps the API core.voice_manager and the old tests use
(start/stop/status/add_sample/get_buffer/clear_buffer) with real
behaviour: a bounded in-memory buffer of recent samples plus device
listing via voice.mic.  Actual recording/transcription is voice.stt's
job; this module never opens the mic by itself.
"""

from __future__ import annotations

import logging
import threading
from collections import deque
from typing import List

logger = logging.getLogger("AYESHA_VOICE")

__all__ = ["Microphone", "microphone"]


class Microphone:
    def __init__(self, buffer_seconds: float = 10.0, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self._buffer = deque(maxlen=int(buffer_seconds * sample_rate))
        self._lock = threading.Lock()
        self.running = False

    def start(self) -> bool:
        self.running = True
        return True

    def stop(self) -> bool:
        self.running = False
        return True

    def add_sample(self, sample) -> None:
        """Append one sample, or an iterable of samples, to the buffer."""
        with self._lock:
            if isinstance(sample, (int, float)):
                self._buffer.append(float(sample))
            else:
                self._buffer.extend(float(s) for s in sample)

    def get_buffer(self) -> List[float]:
        with self._lock:
            return list(self._buffer)

    def clear_buffer(self) -> None:
        with self._lock:
            self._buffer.clear()

    def list_devices(self) -> List[str]:
        from .mic import list_microphones
        return list_microphones()

    def status(self) -> dict:
        with self._lock:
            buffered = len(self._buffer)
        return {"module": "Microphone", "running": self.running,
                "sample_rate": self.sample_rate,
                "buffered_samples": buffered,
                "buffered_seconds": round(buffered / self.sample_rate, 2)}


#: Shared instance for `from voice.microphone import microphone`.
microphone = Microphone()
