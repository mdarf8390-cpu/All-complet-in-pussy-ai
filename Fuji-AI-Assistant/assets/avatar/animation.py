"""Tiny frame-cycler for sprite animation (headless, no GUI).

The GUI owns the timer (e.g. ``window.after``); this class only decides
*which* frame is current at a given time, so it is unit-testable.
"""

from __future__ import annotations

import time


class FrameCycler:
    """Cycle through ``frames`` at ``fps`` (optionally ping-pong)."""

    def __init__(self, frames, fps: float = 8.0, ping_pong: bool = False,
                 loop: bool = True):
        self.frames = list(frames)
        if not self.frames:
            raise ValueError("FrameCycler needs at least one frame")
        self.fps = max(0.1, float(fps))
        self.ping_pong = ping_pong
        self.loop = loop
        self._start = time.monotonic()
        self._paused_at: float | None = None

    def reset(self, now: float | None = None) -> None:
        self._start = time.monotonic() if now is None else now
        self._paused_at = None

    def pause(self, now: float | None = None) -> None:
        if self._paused_at is None:
            self._paused_at = time.monotonic() if now is None else now

    def resume(self, now: float | None = None) -> None:
        if self._paused_at is not None:
            now = time.monotonic() if now is None else now
            self._start += now - self._paused_at
            self._paused_at = None

    @property
    def paused(self) -> bool:
        return self._paused_at is not None

    def index_at(self, now: float | None = None) -> int:
        now = time.monotonic() if now is None else now
        if self._paused_at is not None:
            now = self._paused_at
        step = int(max(0.0, now - self._start) * self.fps)
        n = len(self.frames)
        if n == 1:
            return 0
        if self.ping_pong:
            period = 2 * n - 2
            pos = step % period if self.loop else min(step, period)
            return pos if pos < n else period - pos
        return step % n if self.loop else min(step, n - 1)

    def frame_at(self, now: float | None = None):
        return self.frames[self.index_at(now)]

    @property
    def current(self):
        return self.frame_at()


class BlinkTimer:
    """Decides when the avatar should show its blink sprite."""

    def __init__(self, interval: float = 3.2, duration: float = 0.14,
                 jitter: float = 1.4, rng=None):
        import random
        self.interval = interval
        self.duration = duration
        self.jitter = jitter
        self._rng = rng or random.Random()
        self._next = None      # monotonic time the next blink starts
        self._until = 0.0      # monotonic time current blink ends

    def _schedule(self, now: float) -> None:
        self._next = now + self.interval + self._rng.uniform(
            -self.jitter, self.jitter)

    def is_blinking(self, now: float | None = None) -> bool:
        return self.phase(now) == 2

    def phase(self, now: float | None = None) -> int:
        """0 = eyes open, 1 = half-closed (closing/opening), 2 = closed.

        A blink lasts ``duration`` for the closed part, with a short
        half-closed frame on each side so eyelids move smoothly.
        """
        now = time.monotonic() if now is None else now
        if self._next is None:
            self._schedule(now)
        if now >= self._next:
            self._until = now + self.duration
            self._schedule(now)
        half = 0.05
        if now < self._until:
            return 2
        if self._until and now < self._until + half:
            return 1
        # closing: just before the scheduled blink (next was rescheduled
        # above only when a blink fired, so check the upcoming one)
        if self._next is not None and self._next - half <= now < self._next:
            return 1
        return 0


__all__ = ["FrameCycler", "BlinkTimer"]
