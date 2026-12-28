"""Lip-sync helpers: audio amplitude / timed values -> mouth openness.

Headless and dependency-free.  The TTS side can either

* feed raw amplitude samples (``feed_amplitude`` / ``feed_pcm16``), or
* drive a simple timed "talking" oscillation (``start_talking``),

and the avatar reads a smoothed ``mouth_open`` in ``0..1`` plus which
talk sprite to show (``frame_index``: 0=closed/emotion sprite,
1=talk1, 2=talk2, 3=talk3).
"""

from __future__ import annotations

import math
import struct
import time


def amplitude_to_mouth(amplitude: float, floor: float = 0.02,
                       ceiling: float = 0.45) -> float:
    """Map a normalised amplitude (0..1) to mouth openness (0..1)."""
    a = abs(float(amplitude))
    if a <= floor:
        return 0.0
    # Slight curve so quiet speech still moves the mouth a little.
    return max(0.0, min(1.0, ((a - floor) / max(1e-6, ceiling - floor)) ** 0.7))


def mouth_to_frame(mouth_open: float) -> int:
    """Talk-sprite index for a mouth openness: 0 closed, 1..3 talk1..3."""
    v = max(0.0, min(1.0, float(mouth_open)))
    if v < 0.12:
        return 0
    if v < 0.42:
        return 1
    if v < 0.74:
        return 2
    return 3


class LipSync:
    """Smoothed mouth state.

    ``attack``/``release`` are per-update lerp factors: the mouth opens
    fast and closes a little slower, which looks natural at ~20-60 fps.
    """

    def __init__(self, attack: float = 0.55, release: float = 0.30):
        self.attack = attack
        self.release = release
        self._value = 0.0
        self._target = 0.0
        self._talking_since: float | None = None

    # -- inputs ------------------------------------------------------------
    def set_target(self, mouth_open: float) -> None:
        self._target = max(0.0, min(1.0, float(mouth_open)))

    def feed_amplitude(self, amplitude: float) -> float:
        self.set_target(amplitude_to_mouth(amplitude))
        return self.update()

    def feed_pcm16(self, data: bytes) -> float:
        """Feed a chunk of little-endian 16-bit PCM; uses its RMS level."""
        if len(data) < 2:
            return self.update()
        count = len(data) // 2
        samples = struct.unpack("<%dh" % count, data[: count * 2])
        rms = math.sqrt(sum(s * s for s in samples) / count) / 32768.0
        return self.feed_amplitude(rms)

    def start_talking(self) -> None:
        """Timed mode: oscillate the mouth until ``stop_talking``."""
        self._talking_since = time.monotonic()

    def stop_talking(self) -> None:
        self._talking_since = None
        self._target = 0.0

    @property
    def talking(self) -> bool:
        return self._talking_since is not None

    # -- output --------------------------------------------------------------
    def update(self, now: float | None = None) -> float:
        """Advance smoothing one step; returns current ``mouth_open``."""
        if self._talking_since is not None:
            t = (now if now is not None else time.monotonic()) \
                - self._talking_since
            # Two incommensurate sines -> irregular, speech-like flapping.
            self._target = max(0.08, min(1.0,
                                         0.55 + 0.38 * math.sin(t * 11.0)
                                         + 0.22 * math.sin(t * 23.7 + 1.3)))
        rate = self.attack if self._target > self._value else self.release
        self._value += (self._target - self._value) * rate
        if abs(self._value - self._target) < 0.004:
            self._value = self._target
        return self._value

    @property
    def mouth_open(self) -> float:
        return self._value

    @property
    def frame_index(self) -> int:
        return mouth_to_frame(self._value)

    def reset(self) -> None:
        self._value = self._target = 0.0
        self._talking_since = None


__all__ = ["LipSync", "amplitude_to_mouth", "mouth_to_frame"]
