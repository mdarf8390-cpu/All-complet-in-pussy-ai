"""Tiny in-process scheduler (persistent reminders: core/reminders.py)."""
import threading
import time
from typing import Callable, List, Tuple

class Scheduler:
    def __init__(self):
        self._jobs: List[Tuple[float, Callable, str]] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    def schedule_in(self, seconds: float, callback: Callable, label: str = "") -> None:
        with self._lock:
            self._jobs.append((time.time() + seconds, callback, label))

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="ayesha-scheduler")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(0.5):
            now = time.time()
            due = []
            with self._lock:
                self._jobs, pending = [], self._jobs
                for job in pending:
                    (due if job[0] <= now else self._jobs).append(job)
            for _, callback, _label in due:
                try:
                    callback()
                except Exception:
                    pass

scheduler = Scheduler()
