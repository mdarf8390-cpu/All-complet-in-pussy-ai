"""Multitasking task manager for Ayesha (background tasks + barge-in).

Arafat's scenario: give Ayesha a task to think/work on, then ask another
question meanwhile. She answers the new question while the background task
keeps running, and reports when it is done. Several background tasks queue
up, and her speech can be interrupted (barge-in) at any time.

This module is deliberately self-contained (stdlib only, no GUI/mic/network)
so the coordinator can wire it into the assistant:

* Long assistant work  -> ``TaskManager.submit(name_bn, fn, ...)`` and the
  conversation loop stays free to answer the next question immediately.
* ``on_complete(task_dict)`` fires on every terminal state
  (done / failed / cancelled); the coordinator turns it into a spoken
  notification + emotion via its ui_queue.
* Voice commands -> :func:`parse_task_command` ("কাজটা কতদূর?",
  "কাজটা বাতিল করো", "পেছনে কাজটা করো: ...", ...).
* Barge-in -> :class:`BargeIn`: when a new user utterance arrives while
  Ayesha is speaking, call ``barge_in.interrupt(tts)`` which calls the
  existing ``tts.stop()``.

Cooperative control: a task function may declare any of these keyword
parameters and they are injected automatically (detected via ``inspect``;
functions that declare none are called plainly):

* ``report_progress(percent, note_bn=None)`` — report 0-100 progress.
  Raises :class:`TaskCancelled` if cancellation was requested, and blocks
  while the task is paused, so progress-reporting tasks get pause/cancel
  for free.
* ``wait_if_paused()`` — block while paused; raises ``TaskCancelled`` if
  cancelled while waiting.
* ``is_cancelled()`` — poll the cancel flag without raising.

The same helpers exist as manager methods taking a task_id
(``manager.is_cancelled(task_id)``, ``manager.wait_if_paused(task_id)``)
for code that holds the manager instead of receiving the injected callable.
"""

from __future__ import annotations

import inspect
import re
import threading
import time

__all__ = ["TaskManager", "TaskCancelled", "BargeIn", "parse_task_command"]


class TaskCancelled(Exception):
    """Raised inside a task when cooperative cancellation is requested."""


_STATE_BN = {
    "queued": "সারিতে অপেক্ষা করছে",
    "running": "চলছে",
    "done": "শেষ হয়েছে",
    "failed": "ব্যর্থ হয়েছে",
    "cancelled": "বাতিল হয়েছে",
    "paused": "থামিয়ে রাখা আছে",
}

_TERMINAL = ("done", "failed", "cancelled")

_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def _bn_number(value) -> str:
    """Render a number with Bengali digits, for speech."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).translate(_BN_DIGITS)


class _Task:
    __slots__ = (
        "id", "name", "fn", "args", "kwargs", "state", "progress", "note",
        "result", "error", "started", "finished",
        "cancel_requested", "pause_requested", "is_running", "done_event",
    )

    def __init__(self, task_id, name, fn, args, kwargs):
        self.id = task_id
        self.name = name
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.state = "queued"
        self.progress = 0
        self.note = ""
        self.result = None
        self.error = None
        self.started = None
        self.finished = None
        self.cancel_requested = False
        self.pause_requested = False
        self.is_running = False  # a worker thread owns it (even if paused)
        self.done_event = threading.Event()

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "state": self.state,
            "progress": self.progress,
            "note": self.note,
            "result": self.result,
            "error": self.error,
            "started": self.started,
            "finished": self.finished,
        }


class TaskManager:
    """Run tasks in a background thread pool while conversation continues.

    ``on_complete(task_dict)`` is called (outside the internal lock, on a
    worker thread — or on the caller's thread for a queued task that is
    cancelled before starting) whenever a task reaches a terminal state:
    done, failed or cancelled. Exceptions in the callback are swallowed so
    a broken notification can never kill a worker.

    Task ids are small increasing integers (1, 2, 3, ...), easy to say and
    to refer to by voice.
    """

    def __init__(self, on_complete=None, max_workers=2):
        if max_workers < 1:
            raise ValueError("max_workers must be at least 1")
        self._on_complete = on_complete
        self._cond = threading.Condition()
        self._tasks = {}          # id -> _Task, insertion ordered
        self._next_id = 1
        self._shutdown = False
        self._workers = []
        for i in range(max_workers):
            worker = threading.Thread(
                target=self._worker_loop,
                name=f"ayesha-task-worker-{i + 1}",
                daemon=True,
            )
            worker.start()
            self._workers.append(worker)

    # ------------------------------------------------------------------ API

    def submit(self, name_bn, fn, *args, **kwargs) -> int:
        """Queue ``fn(*args, **kwargs)`` in the background; return task_id.

        Returns immediately even if every worker is busy (the task waits in
        state ``queued``), so the caller can answer the next question.
        """
        with self._cond:
            if self._shutdown:
                raise RuntimeError("TaskManager is shut down")
            task = _Task(self._next_id, str(name_bn), fn, args, kwargs)
            self._next_id += 1
            self._tasks[task.id] = task
            self._cond.notify_all()
            return task.id

    def status(self, task_id=None):
        """One task's status dict, or a list of all of them (oldest first).

        Keys: id, name, state (queued|running|done|failed|cancelled|paused),
        progress (0-100), note, result, error, started, finished
        (epoch seconds or None). Unknown task_id -> None.
        """
        with self._cond:
            if task_id is None:
                return [t.to_dict() for t in self._tasks.values()]
            task = self._tasks.get(task_id)
            return task.to_dict() if task is not None else None

    def status_text_bn(self) -> str:
        """Bengali summary for "কাজটা কতদূর?" — each task, state, progress."""
        tasks = self.status()
        if not tasks:
            return "এখন কোনো কাজ চলছে না।"
        lines = []
        for t in tasks:
            line = (
                f"{_bn_number(t['id'])} নম্বর কাজ, {t['name']}: "
                f"{_STATE_BN.get(t['state'], t['state'])}, "
                f"{_bn_number(t['progress'])} শতাংশ"
            )
            if t["note"]:
                line += f" ({t['note']})"
            lines.append(line + "।")
        return " ".join(lines)

    def cancel(self, task_id=None) -> dict:
        """Cancel a task. ``task_id=None`` targets the most recent active one.

        Queued (or paused-before-starting) tasks are removed at once.
        Running tasks get a cooperative cancel flag: ``report_progress`` /
        ``wait_if_paused`` raise :class:`TaskCancelled` inside them, and
        ``is_cancelled`` starts returning True. A running task that ignores
        the flag and returns anyway is still marked cancelled.
        """
        callback_task = None
        with self._cond:
            task = self._resolve(task_id, active_only=True)
            if task is None:
                return {"ok": False, "message": self._not_found_message(task_id)}
            if task.state in _TERMINAL:
                return {"ok": False,
                        "message": f"‘{task.name}’ কাজটা ইতিমধ্যে "
                                   f"{_STATE_BN[task.state]}।"}
            task.cancel_requested = True
            task.pause_requested = False  # wake a paused task so it can die
            if not task.is_running:
                task.state = "cancelled"
                task.finished = time.time()
                task.done_event.set()
                callback_task = task
                message = f"‘{task.name}’ কাজটা বাতিল করে দিলাম।"
            else:
                message = (f"‘{task.name}’ কাজটা বাতিল করার অনুরোধ "
                           f"পাঠিয়ে দিলাম।")
            self._cond.notify_all()
        if callback_task is not None:
            self._fire_on_complete(callback_task)
        return {"ok": True, "message": message}

    def pause(self, task_id=None) -> dict:
        """Pause a task. ``task_id=None`` targets the most recent active one.

        Queued tasks are held in the queue (workers skip them). Running
        tasks get a cooperative pause flag honoured by ``wait_if_paused``
        and ``report_progress``.
        """
        with self._cond:
            task = self._resolve(task_id, active_only=True)
            if task is None:
                return {"ok": False, "message": self._not_found_message(task_id)}
            if task.state in _TERMINAL:
                return {"ok": False,
                        "message": f"‘{task.name}’ কাজটা ইতিমধ্যে "
                                   f"{_STATE_BN[task.state]}।"}
            if task.state == "paused":
                return {"ok": False,
                        "message": f"‘{task.name}’ কাজটা ইতিমধ্যে থামিয়ে "
                                   f"রাখা আছে।"}
            task.pause_requested = True
            task.state = "paused"
            self._cond.notify_all()
            return {"ok": True,
                    "message": f"‘{task.name}’ কাজটা থামিয়ে রাখলাম।"}

    def resume(self, task_id=None) -> dict:
        """Resume a paused task. ``task_id=None`` targets the latest paused."""
        with self._cond:
            if task_id is None:
                paused = [t for t in self._tasks.values()
                          if t.state == "paused"]
                task = paused[-1] if paused else None
            else:
                task = self._tasks.get(task_id)
            if task is None:
                return {"ok": False, "message": self._not_found_message(task_id)}
            if task.state != "paused":
                return {"ok": False,
                        "message": f"‘{task.name}’ কাজটা থামিয়ে রাখা নেই, "
                                   f"তাই আবার শুরু করার কিছু নেই।"}
            task.pause_requested = False
            task.state = "running" if task.is_running else "queued"
            self._cond.notify_all()
            return {"ok": True,
                    "message": f"‘{task.name}’ কাজটা আবার শুরু করলাম।"}

    def wait(self, task_id, timeout=None):
        """Block until the task is terminal (or timeout); return its status.

        Mainly for tests. Unknown task_id -> None.
        """
        with self._cond:
            task = self._tasks.get(task_id)
        if task is None:
            return None
        task.done_event.wait(timeout)
        return self.status(task_id)

    def is_cancelled(self, task_id) -> bool:
        """True if cancellation was requested for this task."""
        with self._cond:
            task = self._tasks.get(task_id)
            return bool(task and task.cancel_requested)

    def wait_if_paused(self, task_id) -> None:
        """Block while the task is paused; raise TaskCancelled if cancelled."""
        with self._cond:
            task = self._tasks.get(task_id)
            if task is None:
                return
            self._wait_while_paused_locked(task)

    def shutdown(self, wait=False) -> None:
        """Stop accepting tasks; workers exit once the queue drains."""
        with self._cond:
            self._shutdown = True
            self._cond.notify_all()
        if wait:
            for worker in self._workers:
                worker.join()

    # ------------------------------------------------------------- internal

    def _resolve(self, task_id, active_only=False):
        if task_id is not None:
            return self._tasks.get(task_id)
        candidates = [t for t in self._tasks.values()
                      if not active_only or t.state not in _TERMINAL]
        return candidates[-1] if candidates else None

    def _not_found_message(self, task_id) -> str:
        if task_id is None:
            return "এখন কোনো কাজ চলছে না।"
        return f"{_bn_number(task_id)} নম্বর কাজটা খুঁজে পেলাম না।"

    def _wait_while_paused_locked(self, task) -> None:
        """Caller must hold the condition lock."""
        while task.pause_requested and not task.cancel_requested:
            self._cond.wait(timeout=0.1)
        if task.cancel_requested:
            raise TaskCancelled(task.name)

    def _make_report_progress(self, task):
        def report_progress(percent, note_bn=None, **kw):
            if note_bn is None:
                note_bn = kw.get("note")
            with self._cond:
                if task.cancel_requested:
                    raise TaskCancelled(task.name)
                self._wait_while_paused_locked(task)
                try:
                    value = float(percent)
                except (TypeError, ValueError):
                    value = task.progress
                task.progress = max(0, min(100, value))
                if isinstance(task.progress, float) and task.progress.is_integer():
                    task.progress = int(task.progress)
                if note_bn:
                    task.note = str(note_bn)
        return report_progress

    def _call_task_fn(self, task):
        kwargs = dict(task.kwargs)
        injected = {
            "report_progress": self._make_report_progress(task),
            "wait_if_paused": lambda: self.wait_if_paused(task.id),
            "is_cancelled": lambda: self.is_cancelled(task.id),
        }
        try:
            params = inspect.signature(task.fn).parameters
        except (TypeError, ValueError):
            params = {}
        for name, helper in injected.items():
            param = params.get(name)
            if param is not None and param.kind in (
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            ) and name not in kwargs:
                kwargs[name] = helper
        return task.fn(*task.args, **kwargs)

    def _worker_loop(self):
        while True:
            with self._cond:
                task = None
                while task is None:
                    for candidate in self._tasks.values():
                        if candidate.state == "queued":
                            task = candidate
                            break
                    if task is not None:
                        break
                    if self._shutdown:
                        return
                    self._cond.wait(timeout=0.5)
                task.state = "running"
                task.is_running = True
                task.started = time.time()
            result, error, cancelled = None, None, False
            try:
                result = self._call_task_fn(task)
            except TaskCancelled:
                cancelled = True
            except Exception as exc:  # task failure must not kill the worker
                error = f"{type(exc).__name__}: {exc}"
            with self._cond:
                task.is_running = False
                task.finished = time.time()
                if cancelled or task.cancel_requested:
                    task.state = "cancelled"
                    task.result = None
                    task.error = None
                elif error is not None:
                    task.state = "failed"
                    task.error = error
                else:
                    task.state = "done"
                    task.result = result
                    task.progress = 100
                task.done_event.set()
                self._cond.notify_all()
            self._fire_on_complete(task)

    def _fire_on_complete(self, task) -> None:
        if self._on_complete is None:
            return
        try:
            self._on_complete(task.to_dict())
        except Exception:
            pass  # a broken notification must never kill a worker/caller


# --------------------------------------------------------------------------
# Voice-command parsing
# --------------------------------------------------------------------------

_BACKGROUND_MARKERS = ("ব্যাকগ্রাউন্ডে", "পেছনে", "আড়ালে", "background")
_STATUS_PHRASES = (
    "কতদূর", "কী কী কাজ", "কি কি কাজ", "কোন কোন কাজ", "কাজের অবস্থা",
    "কাজ শেষ হয়েছে", "কাজ শেষ হলো", "কত শতাংশ", "task status",
    "kajta kotodur", "kaj kotodur", "ki ki kaj", "kon kon kaj",
)
_CANCEL_WORDS = ("বাতিল", "cancel", "batil")
_PAUSE_PHRASES = (
    "থামিয়ে রাখো", "থামিয়ে রাখ", "বিরতি দাও", "পজ করো", "পজ করে",
    "সাময়িকভাবে থামাও", "pause", "thamiye rakho",
)
_RESUME_PHRASES = (
    "আবার শুরু", "আবার চালু", "চালিয়ে যাও", "পুনরায় শুরু", "resume",
    "abar shuru", "abar chalu", "chaliye jao",
)


def _normalize(text) -> str:
    if not isinstance(text, str):
        return ""
    text = text.strip().lower()
    text = re.sub(r"[?।!.,]+$", "", text).strip()
    return re.sub(r"\s+", " ", text)


def _background_description(text: str) -> str:
    """Extract the actual job from a 'পেছনে/ব্যাকগ্রাউন্ডে ... করো' command."""
    # "পেছনে কাজটা করো: রিপোর্ট বানাও" — the job is after the colon.
    if ":" in text or "ঃ" in text:
        parts = re.split(r"[:ঃ]", text, maxsplit=1)
        head, tail = parts[0], parts[1] if len(parts) > 1 else ""
        if any(marker in head for marker in _BACKGROUND_MARKERS):
            return tail.strip(" ?।!.,")
    desc = text
    for marker in ("ব্যাকগ্রাউন্ডে", "পেছনে", "আড়ালে",
                   "background e", "background-e", "background",
                   "pechone", "pichone"):
        desc = desc.replace(marker, " ")
    desc = re.sub(r"\s+", " ", desc).strip(" ?।!.,")
    # Drop leading filler: "কাজটা করো রিপোর্ট বানাও" -> "রিপোর্ট বানাও".
    desc = re.sub(r"^(কাজটা|কাজটি|কাজ)\s+(করো|কর|করে দাও)\s+", "", desc)
    desc = re.sub(r"^(কাজটা|কাজটি|কাজ)\s+", "", desc) if desc.startswith(
        ("কাজটা ", "কাজটি ")) else desc
    return desc.strip(" ?।!.,")


def parse_task_command(text):
    """Parse a Bengali (or Roman Bangla) task-management voice command.

    Returns ``{"action": ..., "description_bn": ...}`` where action is one of
    ``status`` | ``cancel`` | ``pause`` | ``resume`` | ``background``, or
    None if the text is not a task command. ``description_bn`` carries the
    extracted job for ``background`` (possibly "" if none was spoken) and is
    "" for the other actions.

    Examples: "কাজটা কতদূর?", "কী কী কাজ চলছে", "কাজটা বাতিল করো",
    "কাজটা থামিয়ে রাখো", "আবার শুরু করো",
    "পেছনে কাজটা করো: রিপোর্ট বানাও", "ব্যাকগ্রাউন্ডে গান ডাউনলোড করো".
    """
    normalized = _normalize(text)
    if not normalized:
        return None

    # Background first: "ব্যাকগ্রাউন্ডে ... করো" must not be read as a plain
    # command, and its description may itself contain words like "শুরু".
    # Markers must stand as their own word so "পেছনের গল্পটা বলো" is safe.
    markers = _BACKGROUND_MARKERS + ("pechone", "pichone")
    if any(re.search(r"(?:^|\s)" + re.escape(marker) + r"(?:\s|:|$)",
                     normalized) for marker in markers):
        return {"action": "background",
                "description_bn": _background_description(normalized)}

    has_task_word = "কাজ" in normalized or "task" in normalized \
        or "kaj" in normalized

    # "ঢাকা কতদূর?" (how far is Dhaka) must not read as a task-status query:
    # কতদূর only counts with the task word, or in "কতদূর হলো/হয়েছে".
    if any(phrase in normalized for phrase in _STATUS_PHRASES) and \
            (has_task_word
             or normalized.startswith(("কতদূর হলো", "কতদূর হয়েছে",
                                       "কতদূর এগোলো"))):
        return {"action": "status", "description_bn": ""}

    if any(phrase in normalized for phrase in _PAUSE_PHRASES) and \
            (has_task_word or "থামিয়ে রাখ" in normalized
             or "thamiye rak" in normalized):
        return {"action": "pause", "description_bn": ""}

    if any(word in normalized for word in _CANCEL_WORDS) and \
            (has_task_word or normalized.startswith(("বাতিল", "cancel"))):
        return {"action": "cancel", "description_bn": ""}

    # "কাজটা বন্ধ করো" / "কাজটা থামিয়ে দাও" mean cancel, unlike
    # "থামিয়ে রাখো" (pause, handled above). Require the task word so
    # "গান বন্ধ করো" is not stolen.
    if has_task_word and ("বন্ধ কর" in normalized
                          or "থামিয়ে দাও" in normalized
                          or "bondho koro" in normalized):
        return {"action": "cancel", "description_bn": ""}

    if any(phrase in normalized for phrase in _RESUME_PHRASES):
        return {"action": "resume", "description_bn": ""}

    return None


# --------------------------------------------------------------------------
# Barge-in: interrupt Ayesha's speech the moment Arafat speaks
# --------------------------------------------------------------------------

class BargeIn:
    """Track whether Ayesha is speaking so a new utterance can interrupt her.

    Coordinator wiring: call ``note_speech_started()`` when TTS playback
    begins (and ``note_speech_finished()`` when it ends naturally). On every
    new user utterance from the listener, ``handle_utterance(text, tts)``
    stops the speech immediately if she was talking.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._speaking = False

    @property
    def is_speaking(self) -> bool:
        with self._lock:
            return self._speaking

    def note_speech_started(self) -> None:
        with self._lock:
            self._speaking = True

    def note_speech_finished(self) -> None:
        with self._lock:
            self._speaking = False

    def should_interrupt(self, user_text) -> bool:
        """Any new (non-empty) utterance while she is speaking interrupts."""
        if not isinstance(user_text, str) or not user_text.strip():
            return False
        return self.is_speaking

    def interrupt(self, tts=None) -> bool:
        """Stop current speech via ``tts.stop()`` if available.

        Returns True only if a ``stop()`` was actually called without error.
        The speaking flag is cleared either way: after an interrupt attempt
        she is no longer considered to be speaking.
        """
        with self._lock:
            self._speaking = False
        stop = getattr(tts, "stop", None)
        if not callable(stop):
            return False
        try:
            stop()
        except Exception:
            return False
        return True

    def handle_utterance(self, user_text, tts=None) -> bool:
        """One-liner for the listener: interrupt speech if needed.

        Returns True if speech was interrupted (``tts.stop()`` called).
        """
        if self.should_interrupt(user_text):
            return self.interrupt(tts)
        return False
