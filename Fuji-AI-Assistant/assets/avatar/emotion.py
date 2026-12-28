"""Emotion state for Ayesha's avatar (headless logic, no GUI).

Canonical emotion names match ``ui.floating_avatar.Emotion`` and the
sprite files in ``assets/images/<emotion>.png``::

    neutral, happy, thinking, angry, sad, confused, excited, love

Older code used moods like ``normal`` / ``caring`` / ``playful_angry``;
those are accepted as aliases so existing callers keep working.
"""

from __future__ import annotations

import random
import time
from enum import Enum


class Emotion(str, Enum):
    NEUTRAL = "neutral"
    HAPPY = "happy"
    THINKING = "thinking"
    ANGRY = "angry"
    SAD = "sad"
    CONFUSED = "confused"
    EXCITED = "excited"
    LOVE = "love"


ALIASES = {
    "normal": Emotion.NEUTRAL,
    "caring": Emotion.SAD,
    "playful_angry": Emotion.ANGRY,
    "sleep": Emotion.NEUTRAL,
    "cheerful": Emotion.HAPPY,
    "joy": Emotion.HAPPY,
    "worried": Emotion.CONFUSED,
}

# Bengali/English keyword hints -> emotion (checked in order).
_KEYWORDS: list[tuple[Emotion, tuple[str, ...]]] = [
    (Emotion.HAPPY, ("ভালো", "ধন্যবাদ", "দারুণ", "thank", "nice", "great",
                     "happy", "খুশি")),
    (Emotion.SAD, ("খারাপ", "মন খারাপ", "দুঃখ", "sad", "কষ্ট")),
    (Emotion.ANGRY, ("ভুলে গেছি", "অনেক দেরি", "রাগ", "angry")),
    (Emotion.THINKING, ("ভাব", "কেন", "কীভাবে", "how", "why", "think")),
    (Emotion.LOVE, ("ভালোবাসা", "love", "প্রিয়")),
    (Emotion.EXCITED, ("ওয়াও", "wow", "অসাধারণ", "excited")),
    (Emotion.CONFUSED, ("বুঝলাম না", "confused", "কি বললে")),
]

_REPLIES: dict[Emotion, list[str]] = {
    Emotion.HAPPY: ["এটা শুনে আমার ভালো লাগলো 😊", "দারুণ! 😄"],
    Emotion.SAD: ["সব ঠিক হয়ে যাবে, আমি আছি 💙", "নিজের যত্ন নিও 😊"],
    Emotion.ANGRY: ["আবার একই কাজ করলে কিন্তু আমি একটু অভিমান করবো 😤😄",
                    "আমাকে ভুলে গেলে নাকি? 😒"],
    Emotion.NEUTRAL: ["বুঝতে পারছি 😊"],
    Emotion.THINKING: ["একটু ভাবছি… 🤔"],
    Emotion.CONFUSED: ["হুম, ঠিক বুঝলাম না — আরেকবার বলবে? 😅"],
    Emotion.EXCITED: ["ওয়াও! এটা তো দারুণ! ✨"],
    Emotion.LOVE: ["তুমি খুব মিষ্টি! 💖"],
}


def normalize_emotion(value) -> Emotion:
    """Coerce a string / Emotion / None to a canonical :class:`Emotion`.

    Unknown values fall back to NEUTRAL instead of raising, so a stray
    mood string from the brain can never crash the avatar.
    """
    if isinstance(value, Emotion):
        return value
    if value is None:
        return Emotion.NEUTRAL
    key = str(getattr(value, "value", value)).strip().lower()
    if key in ALIASES:
        return ALIASES[key]
    try:
        return Emotion(key)
    except ValueError:
        return Emotion.NEUTRAL


class EmotionManager:
    """Current emotion with optional auto-decay back to neutral."""

    def __init__(self, decay_seconds: float = 12.0):
        self._emotion = Emotion.NEUTRAL
        self._since = time.monotonic()
        self.decay_seconds = decay_seconds
        self._listeners = []

    @property
    def current(self) -> Emotion:
        if (self._emotion is not Emotion.NEUTRAL
                and self.decay_seconds > 0
                and time.monotonic() - self._since > self.decay_seconds):
            self._emotion = Emotion.NEUTRAL
        return self._emotion

    def set(self, emotion) -> Emotion:
        new = normalize_emotion(emotion)
        changed = new is not self._emotion
        self._emotion = new
        self._since = time.monotonic()
        if changed:
            for fn in list(self._listeners):
                try:
                    fn(new)
                except Exception:
                    pass
        return new

    # Backwards-compatible names (old AyeshaEmotion API).
    def set_mood(self, mood) -> Emotion:
        return self.set(mood)

    def get_mood(self) -> str:
        return self.current.value

    def on_change(self, fn) -> None:
        self._listeners.append(fn)

    def analyze_message(self, message: str) -> Emotion:
        """Guess an emotion from user text and adopt it."""
        msg = (message or "").lower()
        for emotion, words in _KEYWORDS:
            if any(word in msg for word in words):
                return self.set(emotion)
        return self.set(Emotion.NEUTRAL)


# Old class name kept for compatibility.
AyeshaEmotion = EmotionManager


def emotion_reply(mood) -> str:
    """A short canned Bengali reply matching the mood."""
    replies = _REPLIES.get(normalize_emotion(mood), _REPLIES[Emotion.NEUTRAL])
    return random.choice(replies)


__all__ = ["Emotion", "EmotionManager", "AyeshaEmotion",
           "normalize_emotion", "emotion_reply", "ALIASES"]
