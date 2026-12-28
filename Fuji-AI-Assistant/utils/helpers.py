"""Small pure helpers: Bengali digits, clamping, Bengali human time.

Everything here is dependency-free and headless-safe, and is shared by
the plugins / system modules instead of each re-implementing digit
conversion (core.reminders keeps its own copy for historical reasons;
the behaviour is identical).
"""

from __future__ import annotations

from typing import Union

_EN_DIGITS = "0123456789"
_BN_DIGITS = "০১২৩৪৫৬৭৮৯"
_EN_TO_BN = str.maketrans(_EN_DIGITS, _BN_DIGITS)
_BN_TO_EN = str.maketrans(_BN_DIGITS, _EN_DIGITS)


def to_bengali_digits(value) -> str:
    """``123`` / ``"৫০%"``-style input -> Bengali digits: ``"১২৩"``."""
    return str(value).translate(_EN_TO_BN)


def to_english_digits(value) -> str:
    """``"১২৩"`` -> ``"123"`` (non-digit characters pass through)."""
    return str(value).translate(_BN_TO_EN)


# Short aliases used by voice/plugin code.
bn_digits = to_bengali_digits
en_digits = to_english_digits


def clamp(value: Union[int, float], low: Union[int, float],
          high: Union[int, float]) -> Union[int, float]:
    """Clamp *value* into ``[low, high]`` (bounds may be given reversed)."""
    if low > high:
        low, high = high, low
    return max(low, min(high, value))


def human_time_bn(seconds: Union[int, float]) -> str:
    """Seconds -> speakable Bengali duration.

    >>> human_time_bn(45), human_time_bn(300), human_time_bn(5400)
    ('৪৫ সেকেন্ড', '৫ মিনিট', '১ ঘণ্টা ৩০ মিনিট')
    """
    total = int(round(abs(float(seconds))))
    if total < 60:
        return f"{to_bengali_digits(total)} সেকেন্ড"
    minutes, secs = divmod(total, 60)
    if minutes < 60:
        text = f"{to_bengali_digits(minutes)} মিনিট"
        if secs:
            text += f" {to_bengali_digits(secs)} সেকেন্ড"
        return text
    hours, mins = divmod(minutes, 60)
    if hours < 24:
        text = f"{to_bengali_digits(hours)} ঘণ্টা"
        if mins:
            text += f" {to_bengali_digits(mins)} মিনিট"
        return text
    days, hrs = divmod(hours, 24)
    text = f"{to_bengali_digits(days)} দিন"
    if hrs:
        text += f" {to_bengali_digits(hrs)} ঘণ্টা"
    return text


def period_name_bn(hour: int) -> str:
    """Bengali part-of-day name for a 0-23 hour (ভোর/সকাল/দুপুর/...)."""
    hour = int(hour) % 24
    if 4 <= hour < 6:
        return "ভোর"
    if 6 <= hour < 12:
        return "সকাল"
    if 12 <= hour < 15:
        return "দুপুর"
    if 15 <= hour < 18:
        return "বিকেল"
    if 18 <= hour < 20:
        return "সন্ধ্যা"
    return "রাত"


def truncate(text: str, limit: int = 200, suffix: str = "…") -> str:
    text = str(text or "")
    if limit <= 0 or len(text) <= limit:
        return text
    return text[: max(0, limit - len(suffix))].rstrip() + suffix


__all__ = [
    "to_bengali_digits", "to_english_digits", "bn_digits", "en_digits",
    "clamp", "human_time_bn", "period_name_bn", "truncate",
]
