"""Reminder helpers — thin wrapper over ``core.reminders``.

``core.reminders`` is the canonical implementation (SQLite store,
Bengali parsing/formatting, polling service); this module only gives
the ``system`` package a stable, simple surface over it so system-level
code never duplicates reminder logic::

    from system import reminder
    reminder.add_reminder("ওষুধ খাওয়া", due_at=time.time() + 3600)
    print(reminder.list_reminders_text())
"""

from __future__ import annotations

import time
from typing import List, Optional, Union

_store = None


def get_store(db_path: Optional[str] = None):
    """Shared ``core.reminders.ReminderStore`` (created lazily)."""
    global _store
    if db_path is not None:
        from core.reminders import ReminderStore
        return ReminderStore(db_path)
    if _store is None:
        from core.reminders import ReminderStore
        _store = ReminderStore()
    return _store


def add_reminder(text: str, due_at: float, db_path: Optional[str] = None) -> int:
    """Add a reminder; returns its id."""
    return get_store(db_path).add(text, float(due_at))


def add_in(text: str, seconds: float, db_path: Optional[str] = None) -> int:
    """Add a reminder *seconds* from now; returns its id."""
    return add_reminder(text, time.time() + float(seconds), db_path=db_path)


def list_reminders(db_path: Optional[str] = None) -> List[dict]:
    return get_store(db_path).list_pending()


def list_reminders_text(db_path: Optional[str] = None) -> str:
    """Speakable Bengali list, e.g. 'তোমার ২টি রিমাইন্ডার আছে: ...'"""
    from core.reminders import format_reminder_list
    return format_reminder_list(list_reminders(db_path))


def cancel_reminder(target: Union[int, str],
                    db_path: Optional[str] = None) -> bool:
    return bool(get_store(db_path).cancel(target))


def parse_and_add(text: str, db_path: Optional[str] = None) -> Optional[dict]:
    """Parse a Bengali command ('৫ মিনিট পরে ওষুধ খেতে মনে করিয়ে দিও')
    and store it.  Returns ``{id, text, due_at}`` or None if the text
    is not a reminder command."""
    from core.reminders import parse_reminder_command
    command = parse_reminder_command(text)
    if not command or command.get("action") != "add":
        return None
    rid = add_reminder(command["text"], command["due_at"], db_path=db_path)
    return {"id": rid, "text": command["text"], "due_at": command["due_at"]}


__all__ = ["get_store", "add_reminder", "add_in", "list_reminders",
           "list_reminders_text", "cancel_reminder", "parse_and_add"]
