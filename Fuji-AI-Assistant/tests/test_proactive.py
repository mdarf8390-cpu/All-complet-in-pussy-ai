"""Tests for core.proactive — Ayesha's proactive companion engine.

No GUI/mic/network: fake clock, fake memory, fake reminder store.
Run:  python -m pytest tests/test_proactive.py   (or unittest).
"""
import os
import random
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.proactive import ProactiveCompanion, ProactiveSettings  # noqa: E402


class FakeClock:
    def __init__(self, start):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)
        return self.now


class FakeProfile:
    def __init__(self, name=""):
        self.name = name
        self.preferences = {}


class FakeMemory:
    """Mirrors the core.memory surface proactive uses."""

    def __init__(self, name=""):
        self.profile = FakeProfile(name)
        self.store = {}
        self.conversation = []

    def remember(self, key, value, category="general", importance=1, tags=None):
        self.store[key] = value

    def recall(self, key):
        return self.store.get(key)

    def add_preference(self, key, value):
        self.profile.preferences[key] = value

    def add_conversation(self, role, message):
        self.conversation.append((role, message))


class FakeReminderStore:
    def __init__(self, reminders):
        self.reminders = reminders

    def list_pending(self):
        return list(self.reminders)


def make_companion(clock, memory=None, settings=None, reminder_store=None):
    sent = []
    if settings is None:
        settings = ProactiveSettings(jitter_fraction=0, auto_reminders=False)
    companion = ProactiveCompanion(
        on_message=sent.append,
        memory=memory if memory is not None else FakeMemory(),
        settings=settings,
        clock=clock,
        reminder_store=reminder_store,
        rng=random.Random(42),
    )
    return companion, sent


# A Monday afternoon / morning baseline for most tests.
AFTERNOON = datetime(2026, 12, 28, 14, 0, 0)
MORNING = datetime(2026, 12, 28, 8, 0, 0)


class SettingsTests(unittest.TestCase):
    def test_defaults_from_empty_env(self):
        settings = ProactiveSettings.from_env({})
        self.assertTrue(settings.enabled)
        self.assertEqual(settings.level, "normal")
        self.assertEqual((settings.quiet_start, settings.quiet_end), (23, 7))
        self.assertEqual(settings.interval_seconds, 90 * 60)
        self.assertEqual(settings.long_work_minutes, 50)

    def test_env_overrides(self):
        settings = ProactiveSettings.from_env({
            "AYESHA_PROACTIVE": "0",
            "AYESHA_PROACTIVE_LEVEL": "high",
            "AYESHA_QUIET_START": "22",
            "AYESHA_QUIET_END": "6",
        })
        self.assertFalse(settings.enabled)
        self.assertEqual(settings.interval_seconds, 45 * 60)
        self.assertEqual((settings.quiet_start, settings.quiet_end), (22, 6))

    def test_level_intervals_and_off(self):
        self.assertEqual(
            ProactiveSettings(level="low").interval_seconds, 3 * 3600)
        self.assertEqual(
            ProactiveSettings(level="high").interval_seconds, 45 * 60)
        self.assertFalse(ProactiveSettings(level="off").enabled)
        # Junk level falls back to normal instead of crashing.
        self.assertEqual(ProactiveSettings(level="loud").level, "normal")


class QuietAndSuppressionTests(unittest.TestCase):
    def test_quiet_hours_suppress(self):
        for start in (datetime(2026, 12, 28, 23, 30),
                      datetime(2026, 12, 28, 3, 0),
                      datetime(2026, 12, 28, 6, 59)):
            clock = FakeClock(start - timedelta(hours=4))
            companion, _ = make_companion(clock)
            companion.note_user_activity("হ্যালো")
            clock.now = start  # long idle, but quiet hours win
            self.assertIsNone(companion.tick(), f"should be quiet at {start}")

    def test_dnd_suppresses_until_cleared(self):
        clock = FakeClock(MORNING)
        companion, _ = make_companion(clock)
        companion.set_dnd(True)
        self.assertIsNone(companion.tick())          # no morning greeting
        companion.set_dnd(False)
        message = companion.tick()
        self.assertEqual(message["kind"], "morning")

    def test_disabled_and_level_off_suppress(self):
        for settings in (ProactiveSettings(enabled=False, jitter_fraction=0),
                         ProactiveSettings(level="off", jitter_fraction=0)):
            clock = FakeClock(MORNING)
            companion, _ = make_companion(clock, settings=settings)
            self.assertIsNone(companion.tick())

    def test_active_chat_not_interrupted(self):
        clock = FakeClock(datetime(2026, 12, 28, 21, 30))
        companion, _ = make_companion(clock)
        companion.note_user_activity("আছি তো")
        clock.advance(minutes=2)
        self.assertIsNone(companion.tick())          # evening waits
        clock.advance(minutes=2)
        message = companion.tick()
        self.assertEqual(message["kind"], "evening")
        self.assertEqual(message["emotion"], "sleep")

    def test_daily_cap(self):
        settings = ProactiveSettings(jitter_fraction=0, auto_reminders=False,
                                     daily_cap=1)
        clock = FakeClock(MORNING)
        companion, _ = make_companion(clock, settings=settings)
        self.assertEqual(companion.tick()["kind"], "morning")
        clock.now = AFTERNOON + timedelta(hours=3)   # check-in long due
        self.assertIsNone(companion.tick())          # cap reached


class MorningTests(unittest.TestCase):
    def test_morning_greeting_once_per_day(self):
        clock = FakeClock(MORNING)
        companion, _ = make_companion(clock)
        message = companion.tick()
        self.assertEqual(message["kind"], "morning")
        self.assertEqual(message["emotion"], "happy")
        self.assertIn("সুপ্রভাত", message["reply"])
        clock.advance(minutes=20)
        self.assertIsNone(companion.tick())          # not again today
        clock.now = MORNING + timedelta(days=1)
        again = companion.tick()
        self.assertEqual(again["kind"], "morning")   # tomorrow, yes
        self.assertNotEqual(again["reply"], message["reply"])

    def test_morning_outside_window_no_greeting(self):
        clock = FakeClock(datetime(2026, 12, 28, 11, 30))
        companion, _ = make_companion(clock)
        message = companion.tick()                   # just started: idle 0
        self.assertIsNone(message)

    def test_morning_summary_lists_todays_reminders(self):
        due = datetime(2026, 12, 28, 17, 0).timestamp()
        tomorrow = datetime(2026, 12, 29, 9, 0).timestamp()
        store = FakeReminderStore([
            {"id": 1, "text": "ওষুধ খাওয়া", "due_at": due,
             "status": "pending"},
            {"id": 2, "text": "কালকের কাজ", "due_at": tomorrow,
             "status": "pending"},
        ])
        clock = FakeClock(MORNING)
        companion, _ = make_companion(clock, reminder_store=store)
        reply = companion.tick()["reply"]
        self.assertIn("ওষুধ খাওয়া", reply)
        self.assertIn("৫:০০", reply)
        self.assertNotIn("কালকের কাজ", reply)

    def test_morning_without_reminders_offers_one(self):
        clock = FakeClock(MORNING)
        companion, _ = make_companion(
            clock, reminder_store=FakeReminderStore([]))
        self.assertIn("রিমাইন্ডার", companion.tick()["reply"])


class CheckInTests(unittest.TestCase):
    def test_check_in_after_interval_not_before(self):
        clock = FakeClock(AFTERNOON)
        companion, _ = make_companion(clock)         # normal = 90 min
        companion.note_user_activity("কাজ করছি")
        clock.advance(minutes=89)
        self.assertIsNone(companion.tick())
        clock.advance(minutes=2)                     # 91 min idle
        message = companion.tick()
        self.assertIsNotNone(message)
        self.assertIn(message["kind"], ("check_in", "caring"))
        self.assertTrue(message["reply"])

    def test_min_gap_between_proactive_messages(self):
        clock = FakeClock(AFTERNOON)
        companion, _ = make_companion(clock)
        companion.note_user_activity("হ্যালো")
        clock.advance(minutes=91)
        self.assertIsNotNone(companion.tick())
        clock.advance(minutes=10)                    # inside 30-min min gap
        self.assertIsNone(companion.tick())

    def test_check_ins_alternate_with_caring_questions(self):
        clock = FakeClock(AFTERNOON)
        companion, _ = make_companion(clock)
        companion.note_user_activity("হ্যালো")
        kinds = []
        for _ in range(2):
            clock.advance(minutes=95)
            kinds.append(companion.tick()["kind"])
        self.assertEqual(kinds, ["check_in", "caring"])


class BreakNudgeTests(unittest.TestCase):
    def test_break_nudge_after_long_continuous_work(self):
        clock = FakeClock(AFTERNOON)
        companion, _ = make_companion(clock)
        for _ in range(4):                           # activity 14:00 .. 14:30
            companion.note_user_activity("কাজ চলছে")
            clock.advance(minutes=10)
        self.assertIsNone(companion.tick())          # 14:40, session 40 min
        companion.note_user_activity("কাজ চলছে")     # 14:40
        clock.advance(minutes=10)
        companion.note_user_activity("আরও কাজ")      # 14:50, still active
        message = companion.tick()
        self.assertEqual(message["kind"], "break")   # interrupts chat, ok
        self.assertIn("emotion", message)

    def test_no_break_nudge_after_idle_gap_resets_session(self):
        clock = FakeClock(AFTERNOON)
        companion, _ = make_companion(clock)
        companion.note_user_activity("কাজ শুরু")
        clock.advance(minutes=40)
        companion.note_user_activity("ফিরলাম")       # 40-min gap = break taken
        clock.advance(minutes=20)
        companion.note_user_activity("কাজ")
        self.assertIsNone(companion.tick())          # session only 20 min


class FollowUpAndMoodTests(unittest.TestCase):
    def test_follow_up_uses_stored_topic(self):
        clock = FakeClock(datetime(2026, 12, 27, 20, 0))
        companion, _ = make_companion(clock)
        self.assertTrue(companion.remember_topic("প্রজেক্টের ডেমো শেষ করব"))
        clock.now = MORNING
        self.assertEqual(companion.tick()["kind"], "morning")
        companion.note_user_activity("সকালের কাজ")   # 08:00 activity
        clock.now = AFTERNOON                        # idle 6h, topic 18h old
        message = companion.tick()
        self.assertEqual(message["kind"], "follow_up")
        self.assertIn("প্রজেক্টের ডেমো শেষ করব", message["reply"])
        # Followed up once: next due slot is a plain check-in/caring.
        clock.advance(minutes=95)
        self.assertIn(companion.tick()["kind"], ("check_in", "caring"))

    def test_topic_auto_captured_from_activity(self):
        clock = FakeClock(AFTERNOON)
        memory = FakeMemory()
        companion, _ = make_companion(clock, memory=memory)
        companion.note_user_activity("কাল সকালে বাজারে যাব")
        topics = memory.recall("proactive_state")["topics"]
        self.assertEqual(len(topics), 1)
        self.assertIn("বাজারে", topics[0]["text"])

    def test_mood_cues_stored_in_profile(self):
        clock = FakeClock(AFTERNOON)
        memory = FakeMemory()
        companion, _ = make_companion(clock, memory=memory)
        companion.note_user_activity("আজ খুব ক্লান্ত লাগছে")
        self.assertEqual(memory.profile.preferences["last_mood"], "tired")
        companion.note_user_activity("মন খারাপ আজ")
        self.assertEqual(memory.profile.preferences["last_mood"], "sad")
        companion.note_user_activity("আজ দারুণ লাগছে, খুব খুশি")
        self.assertEqual(memory.profile.preferences["last_mood"], "happy")


class VarietyTests(unittest.TestCase):
    def test_lines_vary_no_back_to_back_repeat(self):
        clock = FakeClock(AFTERNOON)
        companion, _ = make_companion(clock)
        for make in (companion.make_check_in, companion.make_caring_question,
                     companion.make_break_nudge, companion.make_evening_message,
                     companion.make_morning_message):
            lines = [make()["reply"] for _ in range(25)]
            for previous, current in zip(lines, lines[1:]):
                self.assertNotEqual(previous, current)
            self.assertGreater(len(set(lines)), 3)   # genuinely varied

    def test_name_personalises_lines(self):
        clock = FakeClock(MORNING)
        companion, _ = make_companion(clock, memory=FakeMemory(name="আরাফাত"))
        replies = [companion.make_morning_message()["reply"] for _ in range(10)]
        self.assertTrue(any("আরাফাত" in reply for reply in replies))
        self.assertTrue(all("{name}" not in reply for reply in replies))


class PersistenceAndThreadTests(unittest.TestCase):
    def test_state_survives_restart_via_memory(self):
        clock = FakeClock(MORNING)
        memory = FakeMemory()
        first, _ = make_companion(clock, memory=memory)
        self.assertEqual(first.tick()["kind"], "morning")
        clock.advance(minutes=45)
        second, _ = make_companion(clock, memory=memory)   # "restart"
        self.assertIsNone(second.tick())             # already greeted today

    def test_state_survives_restart_via_json_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "proactive_state.json")
            settings = ProactiveSettings(jitter_fraction=0,
                                         auto_reminders=False,
                                         state_path=path)
            clock = FakeClock(MORNING)
            first, _ = make_companion(clock, settings=settings)
            self.assertEqual(first.tick()["kind"], "morning")
            self.assertTrue(os.path.exists(path))
            clock.advance(minutes=45)
            second, _ = make_companion(clock, settings=settings)
            self.assertIsNone(second.tick())

    def test_thread_delivers_and_stops(self):
        settings = ProactiveSettings(jitter_fraction=0, auto_reminders=False,
                                     poll_interval=0.05)
        clock = FakeClock(MORNING)
        companion, sent = make_companion(clock, settings=settings)
        companion.start()
        companion.start()                            # idempotent
        try:
            deadline = time.time() + 3
            while not sent and time.time() < deadline:
                time.sleep(0.02)
        finally:
            companion.stop()
        self.assertFalse(companion.running)
        self.assertEqual(len(sent), 1)               # greeting, once
        self.assertEqual(sent[0]["kind"], "morning")

    def test_env_kill_switch(self):
        with mock.patch.dict(os.environ, {"AYESHA_PROACTIVE": "0"}):
            clock = FakeClock(MORNING)
            companion = ProactiveCompanion(
                on_message=lambda msg: None, memory=FakeMemory(),
                clock=clock, rng=random.Random(1))
            self.assertIsNone(companion.tick())


if __name__ == "__main__":
    unittest.main()
