# -*- coding: utf-8 -*-
"""voice — Ayesha's ears and mouth.

Canonical modules: stt (SpeechToText), tts (TextToSpeech),
wake_word (contains_wake_word/strip_wake_word/fuzzy_match_wake_word),
offline_wake (local wake-word detection), audio_processing (mic
pipeline: AGC, noise suppression, adaptive VAD), noise_filter
(backwards-compatible VAD/gating helpers).
Everything imports headless with no optional dependencies installed.
"""

from .audio_processing import FrameProcessor, VoiceActivityDetector, enhance_pcm
from .stt import SpeechToText, SpeechUnavailableError
from .tts import TextToSpeech
from .wake_word import (
    WAKE_VARIANTS,
    WAKE_WORDS,
    contains_wake_word,
    fuzzy_match_wake_word,
    strip_wake_word,
)

__all__ = [
    "SpeechToText", "SpeechUnavailableError", "TextToSpeech",
    "WAKE_WORDS", "WAKE_VARIANTS", "contains_wake_word",
    "strip_wake_word", "fuzzy_match_wake_word",
    "VoiceActivityDetector", "FrameProcessor", "enhance_pcm",
]
