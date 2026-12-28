# -*- coding: utf-8 -*-
"""voice/language.py — Bengali/English/mixed text detection.

Real script-based detection (Bengali block U+0980–U+09FF vs Latin),
used to pick STT/TTS language.  Keeps analyze()/status() for
core.voice_manager.
"""

from __future__ import annotations

__all__ = ["LanguageDetector", "language", "detect_language"]


def detect_language(text: str) -> str:
    """'bn' (Bengali), 'en' (English/Latin), 'mixed', or 'unknown'."""
    bengali = sum(1 for ch in text or "" if "\u0980" <= ch <= "\u09ff")
    latin = sum(1 for ch in text or "" if ch.isascii() and ch.isalpha())
    if bengali and latin:
        # A few Latin words inside Bengali (or vice versa) still count
        # as the dominant language unless the mix is substantial.
        minority = min(bengali, latin) / max(bengali, latin)
        if minority > 0.25:
            return "mixed"
        return "bn" if bengali > latin else "en"
    if bengali:
        return "bn"
    if latin:
        return "en"
    return "unknown"


class LanguageDetector:
    def __init__(self, preferred: str = "bn"):
        self.preferred = preferred
        self.last_detected = "unknown"

    def analyze(self, text: str) -> dict:
        detected = detect_language(text)
        self.last_detected = detected
        bengali = sum(1 for ch in text or "" if "\u0980" <= ch <= "\u09ff")
        latin = sum(1 for ch in text or "" if ch.isascii() and ch.isalpha())
        return {
            "language": detected,
            "stt_language": "bn-BD" if detected in ("bn", "mixed") else "en-US",
            "tts_voice": ("bn-BD-NabanitaNeural"
                          if detected in ("bn", "mixed")
                          else "en-US-AriaNeural"),
            "bengali_chars": bengali,
            "latin_chars": latin,
        }

    def status(self) -> dict:
        return {"module": "LanguageDetector", "preferred": self.preferred,
                "last_detected": self.last_detected}


#: Shared instance for `from voice.language import language`.
language = LanguageDetector()
