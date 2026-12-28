# -*- coding: utf-8 -*-
"""voice/speech.py — backwards-compatible alias for voice.stt.

The real implementation lives in voice/stt.py; this keeps the old
`from voice.speech import SpeechRecognizer` imports working.
"""

from __future__ import annotations

import logging
from typing import Optional

from .stt import SpeechToText, SpeechUnavailableError

logger = logging.getLogger("AYESHA_VOICE")

__all__ = ["SpeechRecognizer"]


class SpeechRecognizer:
    """Old name, new engine: delegates to SpeechToText."""

    def __init__(self, engine: Optional[str] = None, language: str = "bn-BD"):
        self._stt = SpeechToText(engine=engine, language=language)

    @property
    def recognizer(self):
        """The underlying SpeechToText (legacy attribute name)."""
        return self._stt

    def listen(self, timeout: float = 5, phrase_time_limit: float = 10) -> str:
        """One phrase as text; "" on silence or unavailable STT (logged).
        New code should use SpeechToText.listen_once(), which raises
        SpeechUnavailableError so failures are visible."""
        try:
            return self._stt.listen_once(timeout, phrase_time_limit)
        except SpeechUnavailableError as exc:
            logger.warning("Speech recognition unavailable: %s", exc)
            return ""
