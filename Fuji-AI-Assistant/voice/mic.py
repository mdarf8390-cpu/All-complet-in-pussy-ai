# -*- coding: utf-8 -*-
"""voice/mic.py — microphone helpers delegating to voice.stt.

Replaces the old script that started an infinite listen loop at import
time.  Importing this module touches no microphone.
"""

from __future__ import annotations

import logging
from typing import List, Optional

from .stt import SpeechToText, SpeechUnavailableError

logger = logging.getLogger("AYESHA_VOICE")

__all__ = ["listen", "list_microphones"]


def listen(timeout: float = 5, phrase_time_limit: float = 10,
           engine: Optional[str] = None, language: str = "bn-BD") -> str:
    """Listen for one phrase and return its text ("" if none/unavailable)."""
    try:
        return SpeechToText(engine=engine, language=language).listen_once(
            timeout, phrase_time_limit)
    except SpeechUnavailableError as exc:
        logger.warning("Microphone/STT unavailable: %s", exc)
        return ""


def list_microphones() -> List[str]:
    """Names of available input devices ([] if PyAudio is missing)."""
    try:
        import pyaudio
    except ImportError:
        logger.warning("PyAudio not installed: pip install PyAudio")
        return []
    pa = pyaudio.PyAudio()
    try:
        names = []
        for index in range(pa.get_device_count()):
            info = pa.get_device_info_by_index(index)
            if info.get("maxInputChannels", 0) > 0:
                names.append(str(info.get("name", index)))
        return names
    finally:
        pa.terminate()
