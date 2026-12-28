# -*- coding: utf-8 -*-
"""voice/engine.py — one object wiring STT + TTS + wake word + language.

Delegates to the canonical modules (voice.stt/tts/wake_word/language);
kept for `from voice.engine import engine` imports.
"""

from __future__ import annotations

import logging
from typing import Optional

from .language import language as _language
from .stt import SpeechToText, SpeechUnavailableError
from .tts import TextToSpeech
from .wake_word import contains_wake_word, strip_wake_word

logger = logging.getLogger("AYESHA_VOICE")

__all__ = ["VoiceEngine", "engine"]


class VoiceEngine:
    def __init__(self, stt: Optional[SpeechToText] = None,
                 tts: Optional[TextToSpeech] = None):
        self.stt = stt or SpeechToText()
        self.tts = tts or TextToSpeech()
        self.language = _language
        self.running = False

    def start(self) -> bool:
        self.running = True
        return True

    def stop(self) -> bool:
        self.running = False
        self.tts.stop()
        return True

    def listen_once(self, timeout: float = 5,
                    phrase_time_limit: float = 10) -> str:
        """One phrase as text ("" on silence/unavailable, logged)."""
        try:
            return self.stt.listen_once(timeout, phrase_time_limit)
        except SpeechUnavailableError as exc:
            logger.warning("STT unavailable: %s", exc)
            return ""

    def speak(self, text: str, blocking: bool = False) -> bool:
        return self.tts.speak(text, blocking=blocking)

    def process_text(self, text: str) -> dict:
        """Analyse transcribed text: language, wake word, command."""
        addressed = contains_wake_word(text)
        return {
            "text": text,
            "language": self.language.analyze(text),
            "wake_word": addressed,
            "command": strip_wake_word(text) if addressed else "",
        }

    def status(self) -> dict:
        return {"module": "VoiceEngine", "running": self.running,
                "stt": self.stt.status(), "tts": self.tts.status()}


#: Shared instance for `from voice.engine import engine`.
engine = VoiceEngine()
