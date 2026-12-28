# -*- coding: utf-8 -*-
"""voice/hotword.py — hotword state delegating to voice.wake_word.

Text-level detection (see voice/offline_wake.py for local audio
detection).  Keeps the process()/status()/deactivate() API that
core.voice_manager uses.
"""

from __future__ import annotations

import logging
from typing import Iterable, Optional

from .wake_word import WakeWordDetector, strip_wake_word

logger = logging.getLogger("AYESHA_VOICE")

__all__ = ["HotwordDetector", "hotword"]


class HotwordDetector:
    def __init__(self, wake_words: Optional[Iterable[str]] = None):
        self._detector = WakeWordDetector(wake_words)

    @property
    def active(self) -> bool:
        return self._detector.active

    def process(self, text: str) -> dict:
        """Feed transcribed text; reports activation state and command."""
        event = self._detector.check(text)
        return {
            "event": event,  # "activated" | "deactivated" | None
            "active": self._detector.active,
            "command": strip_wake_word(text, self._detector.wake_words)
                       if event == "activated" else "",
        }

    def deactivate(self) -> None:
        self._detector.active = False

    def status(self) -> dict:
        return {"module": "HotwordDetector", "active": self.active,
                "wake_words": self._detector.wake_words or "default"}


#: Shared instance for `from voice.hotword import hotword`.
hotword = HotwordDetector()
