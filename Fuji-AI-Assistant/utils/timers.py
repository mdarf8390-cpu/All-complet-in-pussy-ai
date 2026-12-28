"""Timers: CountdownTimer, Stopwatch and an ``every()`` scheduler.

All threads are daemons, so a forgotten timer never keeps Ayesha (or a
test run) alive.  Callbacks that raise are logged, never propagated
into the timer thread.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, List, Optional

logger = logging.getLogger(__name__)


def _call_safely(callback: Optional[Callable], *args) -> None:
    if callback is None:
        return
    try:
        callback(*args)
    except Exception as exc:
        logger.warning("Timer callback failed: %s", exc)


class CountdownTimer:
    """One-shot countdown: ``CountdownTimer(60, on_finish).start()``."""

    def __init__(self, duration: float,
                 on_finish: Optional[Callable[[], None]] = None,
                 on_tick: Optional[Callable[[float], None]] = None,
                 tick_interval: float = 1.0):
        self.duration = max(0.0, float(duration))
        self.on_finish = on_finish
        self.on_tick = on_tick
        self.tick_interval = max(0.01, float(tick_interval))
        self._cancelled = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._deadline: Optional[float] = None
        self.finished = False

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def remaining(self) -> float:
        if self._deadline is None:
            return self.duration
        return max(0.0, self._deadline - time.monotonic())

    def start(self) -> "CountdownTimer":
        if self.is_running:
            return self
        self._cancelled.clear()
        self.finished = False
        self._deadline = time.monotonic() + self.duration
        self._thread = threading.Thread(
            target=self._run, name="ayesha-countdown", daemon=True)
        self._thread.start()
        return self

    def cancel(self) -> None:
        self._cancelled.set()

    stop = cancel

    def _run(self) -> None:
        while not self._cancelled.is_set():
            left = self.remaining()
            if left <= 0:
                break
            if self.on_tick is not None:
                _call_safely(self.on_tick, left)
            self._cancelled.wait(min(self.tick_interval, left))
        if not self._cancelled.is_set():
            self.finished = True
            _call_safely(self.on_finish)


class Stopwatch:
    """Start/stop elapsed timer with laps."""

    def __init__(self):
        self._start: Optional[float] = None
        self._accumulated = 0.0
        self._laps: List[float] = []

    @property
    def is_running(self) -> bool:
        return self._start is not None

    def start(self) -> "Stopwatch":
        if self._start is None:
            self._start = time.monotonic()
        return self

    def stop(self) -> float:
        if self._start is not None:
            self._accumulated += time.monotonic() - self._start
            self._start = None
        return self.elapsed()

    def reset(self) -> None:
        self._start = None
        self._accumulated = 0.0
        self._laps = []

    def elapsed(self) -> float:
        total = self._accumulated
        if self._start is not None:
            total += time.monotonic() - self._start
        return total

    def lap(self) -> float:
        value = self.elapsed()
        self._laps.append(value)
        return value

    @property
    def laps(self) -> List[float]:
        return list(self._laps)


class EveryScheduler:
    """Handle returned by :func:`every`; call ``stop()`` to end it."""

    def __init__(self, interval: float, func: Callable, *args, **kwargs):
        self.interval = max(0.01, float(interval))
        self._func, self._args, self._kwargs = func, args, kwargs
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.runs = 0

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> "EveryScheduler":
        if not self.is_running:
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._run, name="ayesha-every", daemon=True)
            self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self.runs += 1
            _call_safely(self._func, *self._args, **self._kwargs)


def every(interval: float, func: Callable, *args, **kwargs) -> EveryScheduler:
    """Call ``func(*args, **kwargs)`` every *interval* seconds.

    Returns the running scheduler; keep it to ``stop()`` later::

        job = every(60, check_reminders)
        ...
        job.stop()
    """
    return EveryScheduler(interval, func, *args, **kwargs).start()


__all__ = ["CountdownTimer", "Stopwatch", "EveryScheduler", "every"]
