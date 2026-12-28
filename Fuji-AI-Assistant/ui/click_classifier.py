"""Headless click-sequence classifier for Ayesha's floating avatar.

Pure logic, no Tk / no display / no threads, so it can be unit-tested
with a fake clock (see ``tests/test_avatar_clicks.py``).  The GUI feeds
it one timestamp per *completed* click (press+release without dragging)
and polls it when :meth:`ClickClassifier.next_deadline` is reached.

Actions (plain strings, also available as :class:`ClickAction`):

===========  ==========================================================
``single``   one click, then quiet for ``single_delay``  -> pain reaction
``double``   two (or three) rapid clicks, then quiet     -> minimize
``close``    ``close_count`` (4) rapid clicks            -> close the app
===========  ==========================================================

Timing / conflict rules:

* A single click is *not* reported immediately.  It waits
  ``single_delay`` (~0.35 s) so a second click can turn it into a
  double-click instead of firing a pain reaction first.
* A double-click likewise waits ``double_delay`` (~0.45 s) after the
  second click, and a third click waits ``triple_delay`` (~0.50 s),
  so a rapid 4-click sequence can escalate to ``close`` before the
  window minimizes out from under the user's cursor.  A double-click
  therefore never fires one (let alone two) pain reactions, and a
  rapid sequence cancels any pending single/double action.
* ``close`` fires immediately on the 4th rapid click (a 5th click is
  unnecessary), provided the sequence spans at most ``rapid_window``
  (~1.5 s).  With the default delays the longest possible 4-click
  span is 0.35 + 0.45 + 0.50 = 1.30 s, inside the window.
* Three rapid clicks that stop there resolve to ``double``
  (minimize): the safe outcome if the user meant to minimize and
  over-clicked, or meant to close and stopped short.
* Clicks spaced further apart than the pending deadline are
  independent singles: feeding a click after a deadline first flushes
  the expired pending action, then starts a fresh sequence.  This
  holds even if the caller forgot to :meth:`poll` in between.
* :meth:`cancel` (dragging her, opening the right-click menu, ...)
  drops any pending sequence without emitting an action.

All timestamps are seconds from any monotonic clock; pass ``now``
explicitly for tests, or omit it to use :func:`time.monotonic`.
"""

from __future__ import annotations

import time
from enum import Enum

__all__ = ["ClickAction", "ClickClassifier"]


class ClickAction(str, Enum):
    SINGLE = "single"
    DOUBLE = "double"
    CLOSE = "close"


class ClickClassifier:
    """Classify rapid click sequences into single/double/close.

    ``on_action``: optional callable invoked with each action string
    as it is emitted (in addition to the list returned by
    :meth:`feed_click` / :meth:`poll`).  Exceptions from it propagate
    to the caller -- the GUI wraps its own callback.
    """

    def __init__(self, on_action=None, *, single_delay: float = 0.35,
                 double_delay: float = 0.45, triple_delay: float = 0.50,
                 close_count: int = 4, rapid_window: float = 1.5):
        if close_count < 2:
            raise ValueError("close_count must be at least 2")
        self.on_action = on_action
        self.single_delay = float(single_delay)
        self.double_delay = float(double_delay)
        self.triple_delay = float(triple_delay)
        self.close_count = int(close_count)
        self.rapid_window = float(rapid_window)
        self._clicks: list[float] = []      # timestamps of pending sequence

    # -- introspection ------------------------------------------------------
    @property
    def pending_count(self) -> int:
        """Clicks in the current unresolved sequence (0 = idle)."""
        return len(self._clicks)

    def _delay_for(self, count: int) -> float:
        if count <= 1:
            return self.single_delay
        if count == 2:
            return self.double_delay
        return self.triple_delay

    def next_deadline(self) -> float | None:
        """When the pending sequence resolves, or None if idle.

        The GUI schedules a timer for this moment and calls
        :meth:`poll` then; ``close`` needs no timer (it fires on the
        click itself).
        """
        if not self._clicks:
            return None
        return self._clicks[-1] + self._delay_for(len(self._clicks))

    # -- feeding ------------------------------------------------------------
    def _emit(self, action: ClickAction, out: list) -> None:
        out.append(action.value)
        if self.on_action is not None:
            self.on_action(action.value)

    def _resolve_pending(self, out: list) -> None:
        count = len(self._clicks)
        self._clicks = []
        if count == 1:
            self._emit(ClickAction.SINGLE, out)
        elif count >= 2:
            # 2 or 3 clicks that stopped: minimize (see module docstring).
            self._emit(ClickAction.DOUBLE, out)

    def feed_click(self, now: float | None = None) -> list[str]:
        """Register one completed click at ``now``; return new actions."""
        now = time.monotonic() if now is None else float(now)
        out: list[str] = []
        deadline = self.next_deadline()
        if deadline is not None and now >= deadline:
            # Previous sequence already expired: it stands on its own
            # (e.g. slow clicks are repeated singles), this click
            # starts a fresh sequence.
            self._resolve_pending(out)
        # Drop clicks too old to be part of a rapid close sequence.
        while self._clicks and now - self._clicks[0] > self.rapid_window:
            self._clicks.pop(0)
        self._clicks.append(now)
        if len(self._clicks) >= self.close_count:
            self._clicks = []
            self._emit(ClickAction.CLOSE, out)
        return out

    def poll(self, now: float | None = None) -> list[str]:
        """Resolve the pending sequence if its deadline has passed."""
        now = time.monotonic() if now is None else float(now)
        out: list[str] = []
        deadline = self.next_deadline()
        if deadline is not None and now >= deadline:
            self._resolve_pending(out)
        return out

    def cancel(self, now: float | None = None) -> list[str]:
        """Drop any pending sequence without emitting (drag, menu...).

        ``now`` is accepted (and ignored) so callers can pass their
        clock uniformly.  Always returns an empty list.
        """
        self._clicks = []
        return []

    # Friendly aliases.
    feed = feed_click
    reset = cancel
