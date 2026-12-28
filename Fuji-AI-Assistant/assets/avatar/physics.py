"""Simple motion math for the avatar: idle bobbing + spring smoothing.

Pure functions / small state objects, no GUI -- the floating window
applies the offsets these return.
"""

from __future__ import annotations

import math
import time


def bob_offset(t: float, amplitude: float = 4.0, period: float = 2.8) -> float:
    """Vertical idle bob (px) at time ``t`` seconds.  Gentle sine."""
    return amplitude * math.sin(2 * math.pi * t / period)


def sway_offset(t: float, amplitude: float = 2.0, period: float = 4.6) -> float:
    """Horizontal idle sway (px) at time ``t`` seconds."""
    return amplitude * math.sin(2 * math.pi * t / period + 0.7)


def breathing_scale(t: float, amount: float = 0.008,
                    period: float = 3.6) -> float:
    """Subtle scale factor (~1.0) simulating breathing."""
    return 1.0 + amount * math.sin(2 * math.pi * t / period)


class Spring:
    """Critically-damped-ish spring toward a target (for smooth motion).

    Use for e.g. easing the avatar to a new position or smoothing a
    head-tilt value.  ``step(dt)`` advances and returns the value.
    """

    def __init__(self, value: float = 0.0, stiffness: float = 90.0,
                 damping: float = 16.0):
        self.value = float(value)
        self.target = float(value)
        self.velocity = 0.0
        self.stiffness = stiffness
        self.damping = damping

    def set_target(self, target: float) -> None:
        self.target = float(target)

    def snap(self, value: float) -> None:
        self.value = self.target = float(value)
        self.velocity = 0.0

    def step(self, dt: float) -> float:
        dt = max(0.0, min(0.05, dt))          # clamp tab-switch jumps
        accel = (self.stiffness * (self.target - self.value)
                 - self.damping * self.velocity)
        self.velocity += accel * dt
        self.value += self.velocity * dt
        if abs(self.target - self.value) < 0.01 and abs(self.velocity) < 0.01:
            self.value, self.velocity = self.target, 0.0
        return self.value

    @property
    def settled(self) -> bool:
        return self.value == self.target and self.velocity == 0.0


class IdleMotion:
    """Combined idle offsets with its own clock (pause-aware)."""

    def __init__(self, bob_amplitude: float = 4.0, sway_amplitude: float = 2.0):
        self.bob_amplitude = bob_amplitude
        self.sway_amplitude = sway_amplitude
        self._t0 = time.monotonic()
        self._paused_total = 0.0
        self._paused_at: float | None = None

    def pause(self) -> None:
        if self._paused_at is None:
            self._paused_at = time.monotonic()

    def resume(self) -> None:
        if self._paused_at is not None:
            self._paused_total += time.monotonic() - self._paused_at
            self._paused_at = None

    def offsets(self, now: float | None = None) -> tuple[float, float]:
        """(dx, dy) pixel offsets for the current moment."""
        now = time.monotonic() if now is None else now
        if self._paused_at is not None:
            now = self._paused_at
        t = now - self._t0 - self._paused_total
        return (sway_offset(t, self.sway_amplitude),
                bob_offset(t, self.bob_amplitude))


__all__ = ["bob_offset", "sway_offset", "breathing_scale",
           "Spring", "IdleMotion"]
