# -*- coding: utf-8 -*-
"""voice/voice.py — thin VoiceAssistant combining STT + TTS + wake word.

Replaces the old import-time infinite listen loop.  For the always-on
background listener use background_listener.WakeWordListener; this is
the simple one-shot helper.
"""

from __future__ import annotations

import logging
from typing import Callable, Optional

from .stt import SpeechToText, SpeechUnavailableError
from .tts import TextToSpeech
from .wake_word import contains_wake_word, strip_wake_word

logger = logging.getLogger("AYESHA_VOICE")

__all__ = ["VoiceAssistant"]


class VoiceAssistant:
    def __init__(self, stt: Optional[SpeechToText] = None,
                 tts: Optional[TextToSpeech] = None):
        self.stt = stt or SpeechToText()
        self.tts = tts or TextToSpeech()
        self.active = False

    def listen(self, timeout: float = 5, phrase_time_limit: float = 10) -> str:
        """One phrase as text ("" on silence/unavailable, logged)."""
        try:
            return self.stt.listen_once(timeout, phrase_time_limit)
        except SpeechUnavailableError as exc:
            logger.warning("STT unavailable: %s", exc)
            return ""

    def speak(self, text: str, blocking: bool = False) -> bool:
        return self.tts.speak(text, blocking=blocking)

    def listen_for_command(self, timeout: float = 5) -> Optional[str]:
        """Listen until Ayesha is addressed; return the command.

        Returns None on timeout/silence.  A bare wake word triggers one
        follow-up listen for the actual command."""
        text = self.listen(timeout=timeout)
        if not text or not contains_wake_word(text):
            return None
        self.active = True
        command = strip_wake_word(text)
        if not command:
            command = self.listen(timeout=8)
        return command or None

    def run_once(self, on_command: Callable[[str], Optional[str]]) -> bool:
        """Listen for one command, pass it to on_command, speak any reply."""
        command = self.listen_for_command()
        if not command:
            return False
        reply = on_command(command)
        if reply:
            self.speak(reply)
        return True
