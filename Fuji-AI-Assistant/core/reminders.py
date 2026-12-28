"""Reminders for Ayesha — Bengali/English parsing + SQLite store + service.

Self-contained (stdlib only) so the coordinator can wire it into
``core.assistant`` / ``main`` without new dependencies::

    from core.reminders import (
        ReminderStore, ReminderService, parse_reminder,
        parse_reminder_command, is_reminder_query, format_reminder_list,
    )

    store = ReminderStore()                 # database/ayesha_memory.db
    parsed = parse_reminder("১০ মিনিট পরে আমাকে ওষুধ খেতে মনে করিয়ে দিও")
    if parsed:
        text, due_at = parsed               # due_at = epoch seconds
        rid = store.add(text, due_at)

    service = ReminderService(store, on_due=lambda r: speak(r["text"]))
    service.start()                          # background thread, ~5s poll
    ...
    service.stop()

Reminder dict shape everywhere: ``{"id", "text", "due_at", "created_at",
"status", "fired_at"}`` where ``due_at``/``created_at``/``fired_at`` are
epoch seconds (float) and ``status`` is ``pending`` | ``fired`` |
``cancelled``.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Tuple, Union

__all__ = [
    "ReminderStore",
    "ReminderService",
    "parse_reminder",
    "parse_reminder_command",
    "parse_cancel_command",
    "is_reminder_query",
    "is_reminder_list_query",
    "format_reminder_list",
    "to_bengali_digits",
]

# ---------------------------------------------------------------------------
# Bengali digits / number words
# ---------------------------------------------------------------------------

_BN_TO_EN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_EN_TO_BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def to_bengali_digits(value) -> str:
    """``123`` -> ``'১২৩'`` (for speaking/showing times in Bengali)."""
    return str(value).translate(_EN_TO_BN)


def _normalize_digits(text: str) -> str:
    # 1:1 codepoint translation, so match spans on the normalized text
    # line up exactly with the original text (reminder wording is kept
    # in the user's own script/digits).
    return text.translate(_BN_TO_EN)


_WORD_NUMBERS = {
    "আধা": 0.5, "আধ": 0.5, "half": 0.5,
    "এক": 1, "দুই": 2, "তিন": 3, "চার": 4, "পাঁচ": 5,
    "ছয়": 6, "সাত": 7, "আট": 8, "নয়": 9, "দশ": 10,
    "পনেরো": 15, "পনের": 15, "বিশ": 20, "ত্রিশ": 30,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "fifteen": 15, "twenty": 20, "thirty": 30, "an": 1, "a": 1,
}

# Longest alternatives first so e.g. পনেরো wins over পাঁচ-prefix issues.
_NUM = (
    r"(?:\d+(?:\.\d+)?|"
    + "|".join(sorted(_WORD_NUMBERS, key=len, reverse=True))
    + r")"
)

_UNIT_SECONDS = [
    (r"সেকেন্ড|seconds?|secs?", 1),
    (r"মিনিট|minutes?|mins?|minit", 60),
    (r"ঘণ্টা|ঘন্টা|hours?|hrs?|ghonta", 3600),
    (r"দিন|days?", 86400),
]
_UNIT = r"(?:" + "|".join(u for u, _ in _UNIT_SECONDS) + r")"


def _num_value(token: str) -> float:
    token = token.strip().lower()
    if token in _WORD_NUMBERS:
        return float(_WORD_NUMBERS[token])
    return float(token)


def _unit_seconds(unit: str) -> int:
    unit = unit.strip().lower()
    for pattern, seconds in _UNIT_SECONDS:
        if re.fullmatch(pattern, unit, re.IGNORECASE):
            return seconds
    return 60


def _now_epoch(now) -> float:
    if now is None:
        return time.time()
    if isinstance(now, datetime):
        return now.timestamp()
    return float(now)


# ---------------------------------------------------------------------------
# Reminder text cleanup
# ---------------------------------------------------------------------------

_CLEANUP_PATTERNS = [
    r"মনে\s*করিয়ে\s*(?:দিও|দিয়ো|দাও|দিবে|দিবা|দিস|দিতে\s*হবে)?",
    r"মনে\s*করিয়ে\s*দেওয়ার\s*জন্য",
    r"রিমাইন্ডার\s*(?:দিও|দিয়ো|দাও|সেট\s*করো|দিতে\s*হবে)?",
    r"\bremind\s+me\b",
    r"\bset\s+(?:a\s+)?reminder\b",
    r"\bplease\b",
    r"অনুগ্রহ\s*করে",
    r"আমাকে",
    r"আমায়",
]


def _clean_reminder_text(text: str) -> str:
    cleaned = text
    for pattern in _CLEANUP_PATTERNS:
        cleaned = re.sub(pattern, " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" \t,;:।.!?-–—")
    # Leading connectors left behind by e.g. "remind me in 10 minutes TO x"
    cleaned = re.sub(r"^(?:to|for|that|যে|জন্য)\s+", "", cleaned,
                     flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+(?:to|for)$", "", cleaned, flags=re.IGNORECASE)
    # Wake name at the start: "আয়েশা, ..." / "ayesha ..."
    cleaned = re.sub(
        r"^(?:আয়েশা(?![\u0980-\u09ff])|ayesha\b)[,\s]*", "", cleaned,
        flags=re.IGNORECASE)
    return cleaned.strip(" \t,;:।.!?-–—") or "রিমাইন্ডার"


def _remove_span(original: str, match: "re.Match") -> str:
    return (original[: match.start()] + " " + original[match.end():]).strip()


# ---------------------------------------------------------------------------
# List / cancel commands
# ---------------------------------------------------------------------------

_LIST_PATTERNS = [
    r"রিমাইন্ডার(?:গুলো|গুলি|সমূহ)?\s*(?:দেখাও|দেখা|বলো|শোনাও)",
    r"(?:আমার\s*)?রিমাইন্ডার\s*(?:কী\s*কী|কি\s*কি|কয়টা|কয়টি)\s*আছে",
    r"কী\s*কী\s*রিমাইন্ডার\s*আছে",
    r"\b(?:list|show|display)\s+(?:my\s+)?reminders?\b",
    r"\bwhat\s+reminders?\s+do\s+i\s+have\b",
    r"\bmy\s+reminders?\b",
]

_CANCEL_PATTERNS = [
    # রিমাইন্ডার বাতিল করো <target> / রিমাইন্ডার মুছে ফেলো <target>
    r"রিমাইন্ডার\s*(?:বাতিল|মুছে|ডিলিট|ক্যানসেল)\s*(?:করো|কর|ফেলো|করে\s*দাও)?\s*[:\-]?\s*(?P<target>.*)$",
    # <target> রিমাইন্ডার(টা) বাতিল করো   /  ৩ নম্বর রিমাইন্ডার বাতিল করো
    r"^(?P<target>.+?)\s*(?:নম্বর\s*)?রিমাইন্ডার(?:টা|টি)?\s*(?:বাতিল|মুছে|ডিলিট|ক্যানসেল)\s*(?:করো|কর|ফেলো)?\s*$",
    # cancel/delete/remove reminder <target>
    r"\b(?:cancel|delete|remove)\s+(?:the\s+)?reminder\s*[:#\-]?\s*(?P<target>.*)$",
    # cancel reminder number 3
    r"\b(?:cancel|delete|remove)\s+reminder\s+(?:number\s+|no\.?\s*)?(?P<target>\d+)\b",
]


def is_reminder_list_query(text: str) -> bool:
    """True for 'আমার রিমাইন্ডারগুলো দেখাও', 'list reminders', ..."""
    if not text:
        return False
    normalized = _normalize_digits(text.strip())
    return any(re.search(p, normalized, re.IGNORECASE)
               for p in _LIST_PATTERNS)


def parse_cancel_command(text: str) -> Optional[str]:
    """Return the cancel target (id as digit-string, or free text).

    ``'রিমাইন্ডার বাতিল করো ৩'`` -> ``'3'``;
    ``'রিমাইন্ডার বাতিল করো ওষুধ'`` -> ``'ওষুধ'``;
    ``None`` when the text is not a cancel command.  An empty-string
    target means "cancel" was said with nothing specified.
    """
    if not text:
        return None
    normalized = _normalize_digits(text.strip())
    for pattern in _CANCEL_PATTERNS:
        match = re.search(pattern, normalized, re.IGNORECASE)
        if match:
            target = (match.group("target") or "").strip(" \t,;:।.!?-–—#")
            target = re.sub(r"^(?:নম্বর|number|no\.?)\s*", "", target,
                            flags=re.IGNORECASE)
            return target
    return None


def is_reminder_query(text: str) -> bool:
    """True for list/cancel reminder commands (not for creating one)."""
    return is_reminder_list_query(text) or parse_cancel_command(text) is not None


# ---------------------------------------------------------------------------
# parse_reminder
# ---------------------------------------------------------------------------

_RELATIVE_PATTERNS = [
    # ১০ মিনিট পরে / 1 ঘণ্টা পরে / আধা ঘণ্টা পরে / 10 minutes later
    # (no \b after পরে: the vowel sign ে is not a \w char in Python,
    # so \b would backtrack and match only পর, leaving a stray ে)
    re.compile(
        rf"(?P<amt>{_NUM})\s*(?P<unit>{_UNIT})\s*"
        r"(?:পরে|পর(?![\u0980-\u09ff])|later\b|pore\b|por\b)",
        re.IGNORECASE),
    # remind me in 10 minutes to ... / after 2 hours ...
    re.compile(
        rf"\b(?:in|after)\s+(?P<amt>{_NUM})\s*(?P<unit>{_UNIT})\b",
        re.IGNORECASE),
    # roman Bangla: 10 minute pore ...
    re.compile(
        rf"(?P<amt>{_NUM})\s*(?P<unit>minute|minit|ghonta|hour)s?\s*(?:pore|por)\b",
        re.IGNORECASE),
]

_DAY = r"(?P<day>আগামীকাল|আগামিকাল|কালকে|কাল|আজকে|আজ|tomorrow|today)"
_PERIOD = r"(?P<period>ভোর|সকাল|দুপুর|বিকেল|বিকাল|সন্ধ্যা|সন্ধ্যে|রাত)"
# ৯টায় / ৯:৩০টায় / ৯টা বেজে ৩০ মিনিটে / ৯টা
_TIME_BN = (
    r"(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*টা(?:য়|য়|তে)?"
    r"(?:\s*বেজে\s*(?P<m2>\d{1,2})\s*মিনিটে?)?"
)
# 9 am / 9:30 pm / 9am
_TIME_EN = r"(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?P<ampm>a\.?m\.?|p\.?m\.?)"

_ABSOLUTE_PATTERNS = [
    # আগামীকাল সকাল ৯টায় Y / আগামীকাল ৯টায় Y / আজ বিকেল ৫টায় Y
    (re.compile(rf"\b{_DAY}\s*(?:{_PERIOD}\s*)?{_TIME_BN}", re.IGNORECASE),
     "day"),
    # tomorrow at 9 am Y / today 5 pm Y
    (re.compile(rf"\b{_DAY}\s*(?:at\s*)?{_TIME_EN}", re.IGNORECASE), "day"),
    # বিকেল ৫টায় Y  (today, or tomorrow if already past)
    (re.compile(rf"\b{_PERIOD}\s*{_TIME_BN}", re.IGNORECASE), "bare"),
]

# Gated patterns: only count as reminders when reminder wording is present,
# so plain statements like "মিটিং ৫টায়" are not hijacked.
_GATED_PATTERNS = [
    (re.compile(rf"(?:\bat\s*)?{_TIME_EN}", re.IGNORECASE), "bare"),
    (re.compile(rf"{_TIME_BN}", re.IGNORECASE), "bare"),
]
_REMINDER_WORDS = re.compile(
    r"মনে\s*করিয়ে|রিমাইন্ডার|\bremind\b|\breminder\b", re.IGNORECASE)


def _hour24(hour: int, period: Optional[str], ampm: Optional[str]) -> int:
    if ampm:
        ampm = ampm.lower().replace(".", "")
        if ampm == "pm" and hour != 12:
            return hour + 12
        if ampm == "am" and hour == 12:
            return 0
        return hour
    if period in ("বিকেল", "বিকাল", "সন্ধ্যা", "সন্ধ্যে"):
        return hour + 12 if hour < 12 else hour
    if period == "রাত":
        if hour == 12:
            return 0
        return hour + 12 if hour < 12 else hour
    if period == "দুপুর":
        return 12 if hour == 12 else hour + 12
    if period in ("সকাল", "ভোর"):
        return 0 if hour == 12 else hour
    return hour


def _day_offset(day: Optional[str]) -> Optional[int]:
    if day is None:
        return None
    if day in ("আগামীকাল", "আগামিকাল", "কালকে", "কাল") or \
            day.lower() == "tomorrow":
        return 1
    return 0  # আজ / আজকে / today


def parse_reminder(text: str, now=None) -> Optional[Tuple[str, float]]:
    """Parse a reminder request -> ``(reminder_text, due_at_epoch)``.

    Understands (Bengali digits ০-৯ everywhere):

    - ``'১০ মিনিট পরে আমাকে ওষুধ খেতে মনে করিয়ে দিও'``
    - ``'1 ঘণ্টা পরে ...'``, ``'আধা ঘণ্টা পরে ...'``, ``'দুই ঘণ্টা পরে ...'``
    - ``'remind me in 10 minutes to take medicine'``
    - ``'আগামীকাল সকাল ৯টায় ওষুধ খেতে মনে করিয়ে দিও'``
    - ``'tomorrow at 9 am take medicine'``
    - ``'বিকেল ৫টায় ওষুধ খেতে মনে করিয়ে দিও'`` (today; tomorrow if past)

    ``now`` may be epoch seconds or a ``datetime`` (defaults to now).
    Returns ``None`` when the text is not a reminder request (including
    list/cancel commands — see :func:`parse_reminder_command`).
    """
    if not text or not text.strip():
        return None
    if is_reminder_query(text):
        return None

    original = text.strip()
    normalized = _normalize_digits(original)
    now_epoch = _now_epoch(now)

    # --- relative: X মিনিট/ঘণ্টা পরে, in X minutes -----------------------
    for pattern in _RELATIVE_PATTERNS:
        match = pattern.search(normalized)
        if match:
            delta = _num_value(match.group("amt")) * \
                _unit_seconds(match.group("unit"))
            if delta <= 0:
                continue
            reminder_text = _clean_reminder_text(
                _remove_span(original, match))
            return reminder_text, now_epoch + delta

    # --- absolute: [day] [period] time -----------------------------------
    patterns = list(_ABSOLUTE_PATTERNS)
    if _REMINDER_WORDS.search(normalized):
        patterns += _GATED_PATTERNS

    now_dt = datetime.fromtimestamp(now_epoch)
    for pattern, kind in patterns:
        match = pattern.search(normalized)
        if not match:
            continue
        groups = match.groupdict()
        hour = int(groups["h"])
        minute = int(groups.get("m") or groups.get("m2") or 0)
        if hour > 23 or minute > 59:
            continue
        hour = _hour24(hour, groups.get("period"), groups.get("ampm"))
        if hour > 23:
            continue
        offset = _day_offset(groups.get("day"))
        due_dt = (now_dt + timedelta(days=offset or 0)).replace(
            hour=hour, minute=minute, second=0, microsecond=0)
        if kind == "bare" and due_dt.timestamp() <= now_epoch:
            due_dt += timedelta(days=1)
        reminder_text = _clean_reminder_text(_remove_span(original, match))
        return reminder_text, due_dt.timestamp()

    return None


def parse_reminder_command(text: str, now=None) -> Optional[dict]:
    """One entry point for the assistant: classify a reminder utterance.

    Returns ``{"action": "add", "text": ..., "due_at": ...}``,
    ``{"action": "list"}``, ``{"action": "cancel", "target": ...}``
    or ``None`` if it is not reminder-related at all.
    """
    if not text or not text.strip():
        return None
    if is_reminder_list_query(text):
        return {"action": "list"}
    target = parse_cancel_command(text)
    if target is not None:
        return {"action": "cancel", "target": target}
    parsed = parse_reminder(text, now=now)
    if parsed:
        reminder_text, due_at = parsed
        return {"action": "add", "text": reminder_text, "due_at": due_at}
    return None


# ---------------------------------------------------------------------------
# Store (SQLite, file-backed -> survives restart)
# ---------------------------------------------------------------------------

def _default_db_path() -> str:
    env_path = os.environ.get("AYESHA_DATABASE_FILE")
    if env_path:
        return env_path
    try:
        import config  # project-root config.py, when importable
        if getattr(config, "DATABASE_FILE", None):
            return str(config.DATABASE_FILE)
    except Exception:
        pass
    return str(Path(__file__).resolve().parent.parent
               / "database" / "ayesha_memory.db")


class ReminderStore:
    """SQLite-backed reminder storage (own ``reminders`` table).

    Lives in the same database file as the rest of Ayesha's memory
    (``config.DATABASE_FILE`` / ``AYESHA_DATABASE_FILE`` /
    ``database/ayesha_memory.db``) unless ``db_path`` is given.
    Thread-safe: one connection guarded by a lock.
    """

    def __init__(self, db_path: Optional[Union[str, Path]] = None):
        self.db_path = str(db_path) if db_path else _default_db_path()
        parent = Path(self.db_path).expanduser().parent
        if str(parent):
            parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    due_at REAL NOT NULL,
                    created_at REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    fired_at REAL
                )
                """)
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_reminders_due "
                "ON reminders(status, due_at)")
            self._conn.commit()

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "text": row["text"],
            "due_at": row["due_at"],
            "created_at": row["created_at"],
            "status": row["status"],
            "fired_at": row["fired_at"],
        }

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- CRUD --------------------------------------------------------------
    def add(self, text: str, due_at: float) -> int:
        """Add a reminder; returns its id."""
        if not text or not str(text).strip():
            raise ValueError("reminder text must not be empty")
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO reminders (text, due_at, created_at, status) "
                "VALUES (?, ?, ?, 'pending')",
                (str(text).strip(), float(due_at), time.time()))
            self._conn.commit()
            return int(cursor.lastrowid)

    def get(self, reminder_id: int) -> Optional[dict]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM reminders WHERE id = ?",
                (int(reminder_id),)).fetchone()
        return self._row_to_dict(row) if row else None

    def list_pending(self) -> List[dict]:
        """All pending reminders, soonest first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM reminders WHERE status = 'pending' "
                "ORDER BY due_at ASC, id ASC").fetchall()
        return [self._row_to_dict(r) for r in rows]

    def due_now(self, now=None) -> List[dict]:
        """Pending reminders whose time has come (does not mark them)."""
        now_epoch = _now_epoch(now)
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM reminders WHERE status = 'pending' "
                "AND due_at <= ? ORDER BY due_at ASC, id ASC",
                (now_epoch,)).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def mark_fired(self, reminder_id: int, when=None) -> bool:
        """pending -> fired.  True only for the caller that wins the
        transition, so a reminder can never fire twice."""
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE reminders SET status = 'fired', fired_at = ? "
                "WHERE id = ? AND status = 'pending'",
                (_now_epoch(when), int(reminder_id)))
            self._conn.commit()
            return cursor.rowcount > 0

    def cancel(self, target: Union[int, str]) -> bool:
        """Cancel by id (``3`` / ``'৩'`` / ``'3'``) or by text substring
        (earliest matching pending reminder).  True if one was cancelled."""
        if target is None:
            return False
        target_str = _normalize_digits(str(target)).strip()
        if not target_str:
            return False
        with self._lock:
            if target_str.isdigit():
                cursor = self._conn.execute(
                    "UPDATE reminders SET status = 'cancelled' "
                    "WHERE id = ? AND status = 'pending'",
                    (int(target_str),))
            else:
                row = self._conn.execute(
                    "SELECT id FROM reminders WHERE status = 'pending' "
                    "AND text LIKE ? ORDER BY due_at ASC, id ASC LIMIT 1",
                    (f"%{target_str}%",)).fetchone()
                if row is None:
                    return False
                cursor = self._conn.execute(
                    "UPDATE reminders SET status = 'cancelled' "
                    "WHERE id = ? AND status = 'pending'", (row["id"],))
            self._conn.commit()
            return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Background service
# ---------------------------------------------------------------------------

class ReminderService:
    """Polls the store and fires ``on_due(reminder_dict)`` once per
    due reminder.  ``start()``/``stop()`` are idempotent and thread-safe;
    a failing callback never kills the polling thread (the reminder is
    already marked fired, so it will not repeat)."""

    def __init__(self, store: ReminderStore,
                 on_due: Callable[[dict], None],
                 poll_interval: float = 5.0):
        self.store = store
        self.on_due = on_due
        self.poll_interval = max(0.05, float(poll_interval))
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        with self._lock:
            if self.running:
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run, name="ayesha-reminders", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=timeout)
        with self._lock:
            if self._thread is thread:
                self._thread = None

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.check_once()
            except Exception:
                pass  # keep polling; store errors are transient here
            self._stop_event.wait(self.poll_interval)

    def check_once(self, now=None) -> List[dict]:
        """Fire every currently-due reminder once; returns those fired.
        Also useful directly in tests / a manual main-loop tick."""
        fired = []
        for reminder in self.store.due_now(now=now):
            # Claim first: only the winning transition fires the callback.
            if not self.store.mark_fired(reminder["id"], when=now):
                continue
            reminder = dict(reminder, status="fired")
            fired.append(reminder)
            try:
                self.on_due(reminder)
            except Exception:
                pass  # already marked fired; never refire / crash thread
        return fired


# ---------------------------------------------------------------------------
# Bengali formatting
# ---------------------------------------------------------------------------

def _period_name(hour: int) -> str:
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


def _format_due(due_at: float, now_epoch: float) -> str:
    due_dt = datetime.fromtimestamp(due_at)
    now_dt = datetime.fromtimestamp(now_epoch)
    if due_dt.date() == now_dt.date():
        day_label = "আজ"
    elif due_dt.date() == (now_dt + timedelta(days=1)).date():
        day_label = "আগামীকাল"
    else:
        day_label = due_dt.strftime("%d-%m-%Y").translate(_EN_TO_BN)
    hour12 = due_dt.hour % 12 or 12
    clock = f"{hour12}:{due_dt.minute:02d}".translate(_EN_TO_BN)
    return f"{day_label} {_period_name(due_dt.hour)} {clock}টায়"


def _format_relative(due_at: float, now_epoch: float) -> str:
    seconds = due_at - now_epoch
    if seconds <= 0:
        return "সময় হয়ে গেছে"
    minutes = int(round(seconds / 60))
    if minutes < 1:
        return "এক মিনিটেরও কম সময়ে"
    if minutes < 60:
        return f"আর {to_bengali_digits(minutes)} মিনিট পরে"
    hours, mins = divmod(minutes, 60)
    if hours < 24:
        text = f"আর {to_bengali_digits(hours)} ঘণ্টা"
        if mins:
            text += f" {to_bengali_digits(mins)} মিনিট"
        return text + " পরে"
    days = hours // 24
    return f"আর {to_bengali_digits(days)} দিন পরে"


def format_reminder_list(reminders: Iterable[dict], now=None) -> str:
    """Bengali, speakable list, e.g.::

        তোমার ২টি রিমাইন্ডার আছে:
        ১. [#৩] ওষুধ খাওয়া — আজ বিকেল ৫:০০টায় (আর ২ ঘণ্টা পরে)
    """
    reminders = list(reminders)
    if not reminders:
        return "তোমার কোনো রিমাইন্ডার নেই।"
    now_epoch = _now_epoch(now)
    lines = [f"তোমার {to_bengali_digits(len(reminders))}টি রিমাইন্ডার আছে:"]
    for index, reminder in enumerate(reminders, start=1):
        lines.append(
            f"{to_bengali_digits(index)}. "
            f"[#{to_bengali_digits(reminder['id'])}] {reminder['text']} — "
            f"{_format_due(reminder['due_at'], now_epoch)} "
            f"({_format_relative(reminder['due_at'], now_epoch)})")
    return "\n".join(lines)
