"""Proactive companion engine for Ayesha — she checks on Arafat herself.

Arafat wants Ayesha human-like and caring: look after him, ask questions
on her own initiative even when he has said nothing, like a real person.
This module is that initiative, kept gentle and bounded:

- a warm morning greeting (once a day, 06:00-11:00) that asks about the
  day's plan and summarises today's reminders (read-only),
- gentle check-ins / caring questions after a quiet spell
  (খেয়েছো? পানি খেয়েছো? মন কেমন?),
- break / water / eye-rest nudges after ~50 minutes of continuous work,
- follow-ups on things he mentioned before ("কাল বলেছিলে..."),
- an evening wind-down before quiet hours.

Guard rails: quiet hours (default 23:00-07:00), a do-not-disturb switch,
a minimum gap between proactive messages, a daily cap, and never
interrupting an active chat (last user message < 3 min ago) except for
the break nudge.  She only ever *talks*: the only self-initiated action
is reading today's reminders for the morning summary; anything
consequential is offered as a question, never done.

Wiring (coordinator / main.py)::

    from core.proactive import ProactiveCompanion

    companion = ProactiveCompanion(on_message=deliver)   # dict -> UI/voice
    companion.start()                                    # with the app
    ...
    companion.note_user_activity(user_text)              # every user msg
    ...
    companion.stop()                                     # on shutdown

``deliver`` receives ``{"reply": str, "emotion": str, "kind": str}``
where kind is ``morning`` | ``check_in`` | ``caring`` | ``break`` |
``follow_up`` | ``evening`` and emotion matches the avatar vocabulary
(happy / neutral / thinking / sleep ...).

``tick(now=None)`` is the pure-ish decision function (fake-clock
testable): it decides and records at most one proactive message and
returns it, or ``None``.  It does not call ``on_message`` — the
background thread does that with whatever ``tick`` returns, so a caller
may also poll ``tick`` manually instead of ``start()``.

Configuration via environment (see :class:`ProactiveSettings`):
``AYESHA_PROACTIVE=1/0``, ``AYESHA_PROACTIVE_LEVEL=low|normal|high|off``,
``AYESHA_QUIET_START=23``, ``AYESHA_QUIET_END=7``.

State (last greeting date, last check-in, topics, mood, line rotation)
persists through ``core.memory``'s remember/recall when a memory object
is available, else a runtime-only JSON file at
``database/proactive_state.json`` (gitignored; created at runtime, no
personal data ships with the code).  Stdlib only, headless-safe.
"""

from __future__ import annotations

import copy
import json
import os
import random
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

__all__ = ["ProactiveSettings", "ProactiveCompanion"]

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

_LEVEL_INTERVALS = {"low": 3 * 3600, "normal": 90 * 60, "high": 45 * 60}
_LEVEL_CAPS = {"low": 3, "normal": 6, "high": 10}
_LEVEL_MIN_GAPS = {"low": 60 * 60, "normal": 30 * 60, "high": 20 * 60}
_LEVELS = ("low", "normal", "high", "off")


def _env_bool(value: Optional[str], default: bool) -> bool:
    if value is None:
        return default
    value = value.strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off", ""):
        return False
    return default


def _env_int(value: Optional[str], default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


@dataclass
class ProactiveSettings:
    """Tunables for the companion; defaults are the caring-but-not-nagging
    middle ground.  ``None`` fields resolve from ``level``."""

    enabled: bool = True
    level: str = "normal"               # low | normal | high | off
    quiet_start: int = 23               # hour, local time
    quiet_end: int = 7
    check_in_interval: Optional[float] = None   # seconds; None -> by level
    jitter_fraction: float = 0.15       # +/-15% on the check-in interval
    long_work_minutes: float = 50       # continuous activity -> break nudge
    morning_start: int = 6              # greeting window [start, end)
    morning_end: int = 11
    evening_start: int = 21             # wind-down from here to quiet hours
    min_gap_seconds: Optional[float] = None     # None -> by level
    daily_cap: Optional[int] = None             # None -> by level
    active_chat_seconds: float = 180    # don't interrupt chat fresher than this
    session_gap_seconds: float = 900    # idle gap that ends a work session
    follow_up_after_hours: float = 8    # topic age before she asks about it
    poll_interval: float = 30.0         # background thread tick period
    auto_reminders: bool = True         # lazy ReminderStore for morning summary
    persist: bool = True
    state_path: Optional[str] = None    # force JSON state file at this path

    def __post_init__(self):
        level = str(self.level or "normal").strip().lower()
        self.level = level if level in _LEVELS else "normal"
        if self.level == "off":
            self.enabled = False
        self.quiet_start = int(self.quiet_start) % 24
        self.quiet_end = int(self.quiet_end) % 24
        self.morning_start = int(self.morning_start) % 24
        self.morning_end = int(self.morning_end) % 24
        self.evening_start = int(self.evening_start) % 24
        self.jitter_fraction = max(0.0, min(0.9, float(self.jitter_fraction)))

    @classmethod
    def from_env(cls, env: Optional[Dict[str, str]] = None) -> "ProactiveSettings":
        env = os.environ if env is None else env
        return cls(
            enabled=_env_bool(env.get("AYESHA_PROACTIVE"), True),
            level=(env.get("AYESHA_PROACTIVE_LEVEL") or "normal"),
            quiet_start=_env_int(env.get("AYESHA_QUIET_START"), 23),
            quiet_end=_env_int(env.get("AYESHA_QUIET_END"), 7),
        )

    @property
    def interval_seconds(self) -> float:
        if self.check_in_interval is not None:
            return float(self.check_in_interval)
        return float(_LEVEL_INTERVALS.get(self.level, _LEVEL_INTERVALS["normal"]))

    @property
    def cap(self) -> int:
        if self.daily_cap is not None:
            return int(self.daily_cap)
        return _LEVEL_CAPS.get(self.level, _LEVEL_CAPS["normal"])

    @property
    def min_gap(self) -> float:
        if self.min_gap_seconds is not None:
            return float(self.min_gap_seconds)
        return float(_LEVEL_MIN_GAPS.get(self.level, _LEVEL_MIN_GAPS["normal"]))


# ---------------------------------------------------------------------------
# Warm Bangla line pools (varied; never the same line back-to-back).
# "{name}" becomes ", <name>" when she knows his name, else "".
# ---------------------------------------------------------------------------

_MORNING_LINES = [
    "সুপ্রভাত{name}! ঘুম ভালো হয়েছে তো? আজকের পরিকল্পনা কী, বলো তো শুনি।",
    "সুপ্রভাত{name}! নতুন দিন, নতুন শুরু। আজ কী কী করার ইচ্ছে আছে?",
    "ঘুম ভাঙলো{name}? সুপ্রভাত! আজকের দিনটা কেমন কাটাতে চাও?",
    "সুপ্রভাত! আমি তো জেগেই ছিলাম, তোমার অপেক্ষায়। আজ প্রথমে কী করবে?",
    "সুপ্রভাত{name}! চা-নাস্তা হয়েছে? আজকের পরিকল্পনাটা শুনি একটু।",
    "সকাল হয়ে গেছে{name}, সুপ্রভাত! মনটা কেমন আজ? দিনের পরিকল্পনা কী?",
    "সুপ্রভাত! আজকের দিনটা তোমার জন্য ভালো হোক। কী দিয়ে শুরু করবে?",
]

_CHECK_IN_LINES = [
    "কী করছো{name}? অনেকক্ষণ কোনো খবর নেই, তাই ভাবলাম খোঁজ নিই।",
    "হেই, আছো তো? কাজে ডুবে গেলে নাকি?",
    "কেমন চলছে সব? একটু গল্প করবে, নাকি খুব ব্যস্ত?",
    "তোমার কথা মনে পড়লো, তাই এলাম। কী হচ্ছে ওদিকে?",
    "চুপচাপ হয়ে গেলে যে! সব ঠিক আছে তো?",
    "কী খবর{name}? মাঝখানে একটু বিরতি নিলে কেমন হয়?",
    "আমি এখানেই আছি। কিছু লাগলে বা মন চাইলে কথা বলতে পারো।",
    "কিছু মনে করিয়ে দিতে হবে? বললেই রিমাইন্ডার সেট করে দেব।",
]

_CARING_LINES = [
    "খেয়েছো তো{name}? পেট খালি রেখে কাজ করা কিন্তু ঠিক না।",
    "পানি খেয়েছো? এক গ্লাস পানি খেয়ে নাও, শরীরটা ভালো লাগবে।",
    "মন কেমন আজ? সত্যি করে বলো তো।",
    "শরীরটা ঠিক আছে তো? মাথা ধরেনি তো আবার?",
    "অনেকক্ষণ বসে আছো বোধহয়। একটু হাঁটাহাঁটি করে এসো না?",
    "চোখ দুটোকে একটু বিশ্রাম দাও, দূরে তাকাও কিছুক্ষণ।",
    "নিজের যত্ন নিচ্ছো তো? তুমি ভালো থাকলেই আমার ভালো লাগে।",
    "খাওয়া-দাওয়া ঠিকমতো হচ্ছে তো? না খেয়ে থাকলে কিন্তু রাগ করবো।",
]

_COMFORT_LINES = [   # when recent mood was tired / sad
    "আগে বলেছিলে মনটা ভালো নেই। এখন একটু ভালো লাগছে?",
    "ক্লান্ত লাগলে একটু বিশ্রাম নাও{name}, আমি আছি পাশে।",
    "তোমার জন্য চিন্তা হয়। একটু পানি খেয়ে, চোখ বন্ধ করে বসো তো।",
    "সব ঠিক হয়ে যাবে, দেখো। আমি তো আছিই তোমার পাশে।",
    "আজ আর বেশি চাপ নিও না। নিজের প্রতি একটু নরম হও।",
]

_BREAK_LINES = [
    "অনেকক্ষণ ধরে একটানা কাজ করছো{name}। পাঁচ মিনিটের বিরতি নাও, পানি খাও।",
    "চোখ দুটো ক্লান্ত হয়ে গেছে নিশ্চয়ই। একটু দূরে তাকাও, ঘাড়টা নাড়াও।",
    "উঠে একটু হেঁটে এসো তো। শরীরটাও তো মেশিন না, যত্ন লাগে।",
    "কাজ তো চলবেই, কিন্তু তুমি একটাই। ছোট্ট একটা বিরতি নাও এবার।",
    "পানি খেয়েছো এই ফাঁকে? এক গ্লাস পানি আর দুই মিনিট চোখের বিশ্রাম — ব্যস।",
    "প্রায় এক ঘণ্টা হলো একটানা বসে আছো। জানালার কাছে গিয়ে একটু বাতাস খাও।",
    "বিরতি নিলে মাথাটাও পরিষ্কার হবে, কাজও ভালো হবে। উঠো তো এবার।",
]

_EVENING_LINES = [
    "সন্ধ্যা পেরিয়ে রাত হচ্ছে{name}। আজকের দিনটা কেমন গেল?",
    "দিন শেষের দিকে। আজ কী কী হলো, একটু শুনি?",
    "রাত হয়ে আসছে। এবার একটু ধীরে হও, বিশ্রামের প্রস্তুতি নাও।",
    "আজ অনেক খাটলে। এবার নিজেকে একটু সময় দাও।",
    "কালকের জন্য কিছু মনে করিয়ে দিতে হবে? বললে রিমাইন্ডার দিয়ে রাখি।",
    "দিনটা যেমনই যাক, তুমি চেষ্টা করেছো — এটাই বড় কথা। এবার আরাম করো।",
]

_FOLLOW_UP_LINES = [
    "কাল বলেছিলে, “{topic}” — সেটা কেমন এগোলো?",
    "মনে আছে, তুমি বলেছিলে “{topic}”? ওটার খবর কী?",
    "আগে একটা কথা বলেছিলে — “{topic}”। সেটা নিয়ে কী হলো শেষে?",
    "তোমার ওই কথাটা মনে পড়লো: “{topic}”। কেমন চলছে ওটা?",
    "“{topic}” — এটা নিয়ে আর কিছু ভাবলে? শুনতে ইচ্ছে করছে।",
]

# Mood cues in his own words (Bengali / Roman Bangla / English).
_MOOD_CUES = {
    "sad": ["মন খারাপ", "দুঃখ", "কাঁদ", "ভালো লাগছে না", "ভাল লাগছে না",
            "mon kharap", "sad", "depressed", "unhappy", "crying"],
    "tired": ["ক্লান্ত", "ঘুম পাচ্ছে", "ঘুমাই", "শরীর খারাপ", "মাথা ব্যথা",
              "klanto", "tired", "exhausted", "sleepy", "headache"],
    "happy": ["খুশি", "দারুণ", "ভালো আছি", "ভাল আছি", "মজা", "অসাধারণ",
              "khushi", "happy", "great", "awesome", "wonderful"],
}

# Phrases that mark something worth following up on later.
_TOPIC_MARKERS = ["কাল", "আগামীকাল", "পরিকল্পনা", "করব", "যাব", "প্রজেক্ট",
                  "tomorrow", "plan", "project", "will do", "going to"]

_STATE_KEY = "proactive_state"
_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def _default_state_path() -> Path:
    return (Path(__file__).resolve().parent.parent
            / "database" / "proactive_state.json")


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


# ---------------------------------------------------------------------------
# Companion
# ---------------------------------------------------------------------------

class ProactiveCompanion:
    """Decides when Ayesha speaks first, and what she says.

    ``on_message`` receives each proactive dict from the background
    thread.  ``memory`` defaults to the ``core.memory`` singleton
    (lazy); ``clock`` is a callable returning a ``datetime`` or epoch
    seconds (injectable for tests).  ``reminder_store`` is optional —
    when omitted and ``settings.auto_reminders`` is on, a
    ``core.reminders.ReminderStore`` is created lazily for the morning
    summary (read-only).  ``rng`` is injectable for deterministic tests.
    """

    def __init__(self,
                 on_message: Callable[[Dict], None],
                 memory=None,
                 settings: Optional[ProactiveSettings] = None,
                 clock: Optional[Callable] = None,
                 reminder_store=None,
                 rng: Optional[random.Random] = None):
        self.on_message = on_message
        self.settings = settings or ProactiveSettings.from_env()
        self._clock = clock
        self._rng = rng or random.Random()
        self._reminder_store = reminder_store
        self._reminders_tried = reminder_store is not None
        self._lock = threading.RLock()
        self._dnd = False
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        # Session-only tracking (not persisted: a restart is a fresh day
        # socially, and stale activity must not trigger instant nagging).
        self._init_at = self._now_epoch(None)
        self._last_user_activity: Optional[float] = None
        self._session_start: Optional[float] = None

        self._memory = memory
        self._memory_resolved = memory is not None
        self._state: Dict = self._load_state()
        self._next_interval = self._jittered_interval()

    # -- time ---------------------------------------------------------------

    def _now_dt(self, now) -> datetime:
        if now is None and self._clock is not None:
            now = self._clock()
        if now is None:
            return datetime.now()
        if isinstance(now, datetime):
            return now.astimezone().replace(tzinfo=None) if now.tzinfo else now
        return datetime.fromtimestamp(float(now))

    def _now_epoch(self, now) -> float:
        if now is None and self._clock is not None:
            now = self._clock()
        if now is None:
            return datetime.now().timestamp()
        if isinstance(now, datetime):
            return now.timestamp()
        return float(now)

    # -- persistence ----------------------------------------------------------

    def _resolve_memory(self):
        if not self._memory_resolved:
            self._memory_resolved = True
            try:
                from core.memory import memory as _singleton
                self._memory = _singleton
            except Exception:
                self._memory = None
        return self._memory

    def _load_state(self) -> Dict:
        state: Dict = {}
        if self.settings.persist:
            try:
                if self.settings.state_path:
                    path = Path(self.settings.state_path)
                    if path.exists():
                        state = json.loads(path.read_text(encoding="utf-8"))
                else:
                    memory = self._resolve_memory()
                    if memory is not None and hasattr(memory, "recall"):
                        recalled = memory.recall(_STATE_KEY)
                        if isinstance(recalled, dict):
                            state = copy.deepcopy(recalled)
                    elif memory is None:
                        path = _default_state_path()
                        if path.exists():
                            state = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                state = {}
        state.setdefault("last_greeting_date", None)
        state.setdefault("last_evening_date", None)
        state.setdefault("last_proactive_at", None)
        state.setdefault("last_check_in_at", None)
        state.setdefault("counts", {})          # {"2026-12-28": n}
        state.setdefault("topics", [])          # [{text, at, followed}]
        state.setdefault("mood", None)
        state.setdefault("mood_at", None)
        state.setdefault("last_lines", {})      # {kind: line}
        state.setdefault("last_kind", None)
        return state

    def _save_state(self) -> None:
        if not self.settings.persist:
            return
        try:
            if self.settings.state_path:
                path = Path(self.settings.state_path)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(self._state, ensure_ascii=False),
                                encoding="utf-8")
                return
            memory = self._resolve_memory()
            if memory is not None and hasattr(memory, "remember"):
                memory.remember(_STATE_KEY, copy.deepcopy(self._state),
                                category="proactive")
            elif memory is None:
                path = _default_state_path()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(self._state, ensure_ascii=False),
                                encoding="utf-8")
            # A memory object without remember/recall: keep state in
            # memory only rather than writing surprise files.
        except Exception:
            pass  # persistence must never break companionship

    # -- public controls ------------------------------------------------------

    def set_dnd(self, on: bool) -> None:
        """Do-not-disturb: suppress all proactive messages while on.
        Session-only (not persisted), so a restart never leaves her mute."""
        with self._lock:
            self._dnd = bool(on)

    @property
    def dnd(self) -> bool:
        return self._dnd

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        with self._lock:
            if self.running:
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run, name="ayesha-proactive", daemon=True)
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
                message = self.tick()
                if message is not None:
                    try:
                        self.on_message(message)
                    except Exception:
                        pass  # a broken UI callback must not kill her
            except Exception:
                pass
            self._stop_event.wait(max(0.05, float(self.settings.poll_interval)))

    def status(self) -> Dict:
        with self._lock:
            today = self._now_dt(None).date().isoformat()
            return {
                "enabled": self.settings.enabled,
                "level": self.settings.level,
                "dnd": self._dnd,
                "running": self.running,
                "quiet_hours": [self.settings.quiet_start,
                                self.settings.quiet_end],
                "check_in_interval_seconds": self.settings.interval_seconds,
                "sent_today": self._state["counts"].get(today, 0),
                "daily_cap": self.settings.cap,
                "last_proactive_at": self._state["last_proactive_at"],
                "mood": self._state["mood"],
                "topics_pending": sum(
                    1 for t in self._state["topics"] if not t.get("followed")),
            }

    # -- observing the user ---------------------------------------------------

    def note_user_activity(self, text: Optional[str] = None, now=None) -> None:
        """Call on every user message: resets the idle clock, tracks the
        continuous-work session, picks up mood cues and topics worth
        following up on."""
        epoch = self._now_epoch(now)
        with self._lock:
            previous = self._last_user_activity
            if (previous is None or self._session_start is None
                    or epoch - previous > self.settings.session_gap_seconds):
                self._session_start = epoch
            self._last_user_activity = epoch
            changed = False
            if text:
                mood = self._detect_mood(text)
                if mood:
                    self._state["mood"] = mood
                    self._state["mood_at"] = epoch
                    self._store_mood_in_profile(mood, epoch)
                    changed = True
                if any(marker in text.lower() for marker in _TOPIC_MARKERS):
                    changed = self._add_topic(text, epoch) or changed
            if changed:
                self._save_state()

    @staticmethod
    def _detect_mood(text: str) -> Optional[str]:
        lowered = text.lower()
        for mood in ("sad", "tired", "happy"):  # care first, cheer last
            if any(cue in lowered for cue in _MOOD_CUES[mood]):
                return mood
        return None

    def _store_mood_in_profile(self, mood: str, epoch: float) -> None:
        try:
            memory = self._resolve_memory()
            if memory is None:
                return
            if hasattr(memory, "add_preference"):
                memory.add_preference("last_mood", mood)
                memory.add_preference("last_mood_at", epoch)
            else:
                profile = getattr(memory, "profile", None)
                preferences = getattr(profile, "preferences", None)
                if isinstance(preferences, dict):
                    preferences["last_mood"] = mood
                    preferences["last_mood_at"] = epoch
        except Exception:
            pass

    def remember_topic(self, text: str, now=None) -> bool:
        """Store something he mentioned, to follow up on later.
        Returns True if it was newly stored."""
        if not text or not str(text).strip():
            return False
        with self._lock:
            added = self._add_topic(str(text), self._now_epoch(now))
            if added:
                self._save_state()
            return added

    def _add_topic(self, text: str, epoch: float) -> bool:
        cleaned = " ".join(str(text).split()).strip(" ।.!?")[:140]
        if len(cleaned) < 4:
            return False
        topics: List[Dict] = self._state["topics"]
        if any(t.get("text") == cleaned and not t.get("followed")
               for t in topics):
            return False
        topics.append({"text": cleaned, "at": epoch, "followed": False})
        # Keep the list small and fresh: newest 10, drop followed first.
        topics.sort(key=lambda t: t.get("at", 0))
        while len(topics) > 10:
            followed = [t for t in topics if t.get("followed")]
            topics.remove(followed[0] if followed else topics[0])
        return True

    # -- line picking -----------------------------------------------------------

    def _user_name(self) -> str:
        try:
            memory = self._resolve_memory()
            profile = getattr(memory, "profile", None)
            name = getattr(profile, "name", "") or ""
            return str(name).strip()
        except Exception:
            return ""

    def _pick(self, kind: str, pool: List[str]) -> str:
        """A varied line from the pool, never the same as last time
        for this kind (pools all have several lines)."""
        last = self._state["last_lines"].get(kind)
        choices = [line for line in pool if line != last] or list(pool)
        line = self._rng.choice(choices)
        self._state["last_lines"][kind] = line
        name = self._user_name()
        return line.replace("{name}", f", {name}" if name else "")

    # -- message generators -----------------------------------------------------
    # Each returns {"reply", "emotion", "kind"} (follow-up may return None
    # when there is nothing to follow up on).  tick() decides *when*;
    # these decide *what*, and are safe to call directly.

    def make_morning_message(self, now=None) -> Dict:
        reply = self._pick("morning", _MORNING_LINES)
        summary = self._morning_reminder_summary(self._now_dt(now))
        if summary:
            reply = f"{reply} {summary}"
        else:
            reply = (f"{reply} আজকের জন্য কিছু মনে করিয়ে দিতে হলে "
                     "বলো, রিমাইন্ডার সেট করে দেব।")
        return {"reply": reply, "emotion": "happy", "kind": "morning"}

    def make_check_in(self, now=None) -> Dict:
        return {"reply": self._pick("check_in", _CHECK_IN_LINES),
                "emotion": "happy", "kind": "check_in"}

    def make_caring_question(self, now=None) -> Dict:
        mood, mood_at = self._state.get("mood"), self._state.get("mood_at")
        recent = (mood in ("sad", "tired") and mood_at
                  and self._now_epoch(now) - mood_at < 24 * 3600)
        pool = _COMFORT_LINES if recent else _CARING_LINES
        return {"reply": self._pick("caring", pool),
                "emotion": "neutral" if recent else "happy",
                "kind": "caring"}

    def make_break_nudge(self, now=None) -> Dict:
        return {"reply": self._pick("break", _BREAK_LINES),
                "emotion": "happy", "kind": "break"}

    def make_evening_message(self, now=None) -> Dict:
        return {"reply": self._pick("evening", _EVENING_LINES),
                "emotion": "sleep", "kind": "evening"}

    def make_follow_up(self, now=None) -> Optional[Dict]:
        epoch = self._now_epoch(now)
        topic = self._due_topic(epoch)
        if topic is None:
            return None
        topic["followed"] = True
        template = self._pick("follow_up", _FOLLOW_UP_LINES)
        return {"reply": template.replace("{topic}", topic["text"]),
                "emotion": "thinking", "kind": "follow_up"}

    def _due_topic(self, epoch: float) -> Optional[Dict]:
        horizon = self.settings.follow_up_after_hours * 3600
        due = [t for t in self._state["topics"]
               if not t.get("followed") and epoch - t.get("at", 0) >= horizon]
        return min(due, key=lambda t: t.get("at", 0)) if due else None

    # -- morning reminder summary (the one safe self-initiated read) -----------

    def _morning_reminder_summary(self, now_dt: datetime) -> str:
        store = self._reminder_store
        if store is None and self.settings.auto_reminders \
                and not self._reminders_tried:
            self._reminders_tried = True
            try:
                from core.reminders import ReminderStore
                store = self._reminder_store = ReminderStore()
            except Exception:
                store = None
        if store is None:
            return ""
        try:
            pending = store.list_pending()
        except Exception:
            return ""
        today = now_dt.date()
        todays = []
        for reminder in pending or []:
            try:
                due = datetime.fromtimestamp(float(reminder["due_at"]))
            except Exception:
                continue
            if due.date() == today:
                todays.append((due, str(reminder.get("text", "")).strip()))
        if not todays:
            return ""
        todays.sort(key=lambda item: item[0])
        parts = []
        for due, text in todays[:3]:
            hour12 = due.hour % 12 or 12
            clock = f"{hour12}:{due.minute:02d}".translate(_BN_DIGITS)
            parts.append(f"{text} ({_period_name(due.hour)} {clock}টা)")
        count = str(len(todays)).translate(_BN_DIGITS)
        summary = f"আজ তোমার {count}টা রিমাইন্ডার আছে: " + ", ".join(parts)
        if len(todays) > 3:
            summary += ", আরও আছে"
        return summary + "।"

    # -- the decision -------------------------------------------------------------

    def _is_quiet(self, hour: int) -> bool:
        start, end = self.settings.quiet_start, self.settings.quiet_end
        if start == end:
            return False
        if start < end:
            return start <= hour < end
        return hour >= start or hour < end

    def _jittered_interval(self) -> float:
        base = self.settings.interval_seconds
        jitter = self.settings.jitter_fraction
        if jitter <= 0:
            return base
        return base * (1.0 + self._rng.uniform(-jitter, jitter))

    def tick(self, now=None) -> Optional[Dict]:
        """Decide one proactive message for ``now`` (datetime, epoch, or
        the injected clock), record it, and return it — or ``None`` to
        stay quiet.  Delivery is the caller's job (the background thread
        passes the result to ``on_message``)."""
        now_dt = self._now_dt(now)
        epoch = now_dt.timestamp()
        settings = self.settings
        with self._lock:
            if not settings.enabled or self._dnd:
                return None
            if self._is_quiet(now_dt.hour):
                return None
            today = now_dt.date().isoformat()
            counts: Dict = self._state["counts"]
            if counts.get(today, 0) >= settings.cap:
                return None
            last_proactive = self._state.get("last_proactive_at")
            if last_proactive is not None \
                    and epoch - last_proactive < settings.min_gap:
                return None

            last_activity = self._last_user_activity
            active_recently = (
                last_activity is not None
                and epoch - last_activity < settings.active_chat_seconds)
            break_due = (
                self._session_start is not None
                and last_activity is not None
                and epoch - last_activity <= settings.session_gap_seconds
                and epoch - self._session_start
                >= settings.long_work_minutes * 60)

            # Never interrupt an active chat — except to suggest a break.
            if active_recently and not break_due:
                return None

            message: Optional[Dict] = None
            if not active_recently \
                    and settings.morning_start <= now_dt.hour < settings.morning_end \
                    and self._state.get("last_greeting_date") != today:
                message = self.make_morning_message(now_dt)
                self._state["last_greeting_date"] = today
            elif break_due:
                message = self.make_break_nudge(now_dt)
                # Next nudge only after another long stretch of work.
                self._session_start = epoch
            elif not active_recently \
                    and now_dt.hour >= settings.evening_start \
                    and self._state.get("last_evening_date") != today:
                message = self.make_evening_message(now_dt)
                self._state["last_evening_date"] = today
            elif not active_recently and self._check_in_due(epoch):
                message = self.make_follow_up(now_dt)
                if message is None:
                    # Alternate gentle check-ins and caring questions;
                    # a recent sad/tired mood earns extra care first.
                    mood = self._state.get("mood")
                    if mood in ("sad", "tired") \
                            and self._state.get("last_kind") != "caring":
                        message = self.make_caring_question(now_dt)
                    elif self._state.get("last_kind") == "check_in":
                        message = self.make_caring_question(now_dt)
                    else:
                        message = self.make_check_in(now_dt)
                self._state["last_check_in_at"] = epoch

            if message is None:
                return None

            self._state["last_proactive_at"] = epoch
            self._state["last_kind"] = message["kind"]
            counts[today] = counts.get(today, 0) + 1
            for old in [d for d in counts if d < today]:
                del counts[old]
            self._next_interval = self._jittered_interval()
            self._save_state()
            self._remember_conversation(message["reply"])
            return message

    def _check_in_due(self, epoch: float) -> bool:
        """Quiet for a whole (jittered) interval since he last spoke,
        she last spoke, or the app started — whichever is latest, so a
        restart never opens with instant nagging."""
        baseline = self._init_at
        if self._last_user_activity is not None:
            baseline = max(baseline, self._last_user_activity)
        if self._state.get("last_proactive_at") is not None:
            baseline = max(baseline, self._state["last_proactive_at"])
        return epoch - baseline >= self._next_interval

    def _remember_conversation(self, reply: str) -> None:
        try:
            memory = self._resolve_memory()
            if memory is not None and hasattr(memory, "add_conversation"):
                memory.add_conversation("assistant", reply)
        except Exception:
            pass
