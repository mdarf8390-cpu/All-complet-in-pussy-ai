"""Calendar plugin: today's date and the current time in Bengali.

    আজ কত তারিখ?   -> আজ সোমবার, ২৮ ডিসেম্বর ২০২৬।
    এখন কয়টা বাজে? -> এখন দুপুর ২:১০টা।
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from utils.helpers import period_name_bn, to_bengali_digits

WEEKDAYS_BN = ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার",
               "শুক্রবার", "শনিবার", "রবিবার"]  # Monday = 0
MONTHS_BN = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন",
             "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"]

_DATE_WORDS = ("তারিখ", "কত তারিখ", "আজ কী বার", "আজ কি বার", "date",
               "today", "কী বার", "কি বার")
_TIME_WORDS = ("কয়টা বাজে", "কয়টা বাজে", "সময় কত", "সময় কত", "time",
               "কটা বাজে")


def today_bn(now: Optional[datetime] = None) -> str:
    now = now or datetime.now()
    return (f"আজ {WEEKDAYS_BN[now.weekday()]}, "
            f"{to_bengali_digits(now.day)} {MONTHS_BN[now.month - 1]} "
            f"{to_bengali_digits(now.year)}।")


def now_bn(now: Optional[datetime] = None) -> str:
    now = now or datetime.now()
    hour12 = now.hour % 12 or 12
    clock = f"{hour12}:{now.minute:02d}"
    return f"এখন {period_name_bn(now.hour)} {to_bengali_digits(clock)}টা।"


def date_time_bn(now: Optional[datetime] = None) -> str:
    now = now or datetime.now()
    return f"{today_bn(now)} {now_bn(now)}"


class CalendarPlugin:
    name = "calendar"
    description_bn = "আজকের তারিখ ও সময় বাংলায়"

    def can_handle(self, text: str) -> bool:
        lowered = str(text or "").lower()
        return any(w in lowered for w in _DATE_WORDS + _TIME_WORDS)

    def handle(self, text: str) -> str:
        lowered = str(text or "").lower()
        wants_date = any(w in lowered for w in _DATE_WORDS)
        wants_time = any(w in lowered for w in _TIME_WORDS)
        if wants_date and wants_time:
            return date_time_bn()
        if wants_time:
            return now_bn()
        return today_bn()


calendar_plugin = CalendarPlugin()

__all__ = ["CalendarPlugin", "calendar_plugin", "today_bn", "now_bn",
           "date_time_bn", "WEEKDAYS_BN", "MONTHS_BN"]
