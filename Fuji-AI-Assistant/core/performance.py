# -*- coding: utf-8 -*-
"""
core/performance.py — reply-speed + smoothness helpers for Ayesha.

Goal: she should *feel* as fast as a cloud assistant even though the
brain is a local Ollama model, and the UI/avatar must never freeze.

What lives here (all stdlib-only; psutil used opportunistically):

- ``instant_acknowledgement(text)`` — a short Bangla "হুম, এক সেকেন্ড…"
  to speak/show immediately while the model thinks, or ``None`` for
  fast-path commands that are answered instantly anyway.
- ``SentenceStreamer`` / ``split_sentences`` — turn a token stream
  into complete sentences so TTS can start on sentence 1 while the
  model is still writing sentence 3.
- ``BackgroundWorker`` — thread-pool submit with callback, so GUI
  code never blocks on brain/TTS/STT work.
- ``run_with_timeout`` — watchdog: a hung component returns a
  fallback instead of hanging the whole app.
- ``detect_low_ram`` / ``recommended_settings`` / ``measure_idle`` —
  size the model, avatar FPS and listener frame to the machine.

Avatar throttling (applied by ui/floating_avatar.py, not here):
``AYESHA_AVATAR_FPS`` (default 20 while talking/moving) and
``AYESHA_AVATAR_IDLE_FPS`` (default 8 while idle — blinking/breathing
does not need 30 fps, and on a low-RAM PC the saved CPU goes to the
model).  ``avatar_fps(idle=...)`` below resolves those env vars.
"""

from __future__ import annotations

import itertools
import logging
import os
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable, List, Optional

logger = logging.getLogger("AYESHA_PERF")

__all__ = [
    "ACKNOWLEDGEMENTS",
    "BackgroundWorker",
    "SentenceStreamer",
    "avatar_fps",
    "detect_low_ram",
    "instant_acknowledgement",
    "is_fast_path",
    "measure_idle",
    "recommended_settings",
    "run_with_timeout",
    "split_sentences",
    "total_ram_gb",
]

# --------------------------------------------------------------------------
# Sentence splitting / streaming
# --------------------------------------------------------------------------

_TERMINATORS = "।.!?"
# A sentence ends at a terminator (Bangla danda, ., !, ?) or a newline.
# Decimals ("3.5") and ellipses ("...") must not split mid-number/thought.
_SENTENCE_RE = re.compile(
    r"(?:[^।.!?\n]|\.(?=\d))*(?:\.\.\.|[।!?]|\.(?!\d)|\n)")


def split_sentences(text: str) -> List[str]:
    """Split *text* into complete sentences (terminators kept)."""
    if not text:
        return []
    sentences: List[str] = []
    pos = 0
    for match in _SENTENCE_RE.finditer(text):
        piece = match.group(0).strip()
        if piece.strip("।.!? \t"):
            sentences.append(piece)
        pos = match.end()
    tail = text[pos:].strip()
    if tail:
        sentences.append(tail)
    return sentences


class SentenceStreamer:
    """Feed streamed chunks; get back complete sentences as they land.

    >>> s = SentenceStreamer()
    >>> s.feed("আমি ভালো আছি। তুমি কে")
    ['আমি ভালো আছি।']
    >>> s.feed("মন আছো?")
    ['তুমি কেমন আছো?']
    >>> s.flush()
    []
    """

    def __init__(self) -> None:
        self._buffer = ""

    @property
    def pending(self) -> str:
        """Text received but not yet a complete sentence."""
        return self._buffer

    def feed(self, chunk: str) -> List[str]:
        if not chunk:
            return []
        self._buffer += chunk
        sentences: List[str] = []
        while True:
            match = _SENTENCE_RE.match(self._buffer)
            if not match:
                break
            if match.end() == len(self._buffer) and (
                    # "3." at a chunk boundary may become "3.5" — wait.
                    (self._buffer.endswith(".")
                     and len(self._buffer) > 1
                     and self._buffer[-2].isdigit())
                    or self._buffer.endswith("..")):
                break
            piece = match.group(0).strip()
            self._buffer = self._buffer[match.end():]
            if piece.strip("।.!? \t"):
                sentences.append(piece)
            if not self._buffer:
                break
        return sentences

    def flush(self) -> List[str]:
        """Emit whatever is left (end of stream)."""
        tail = self._buffer.strip()
        self._buffer = ""
        return [tail] if tail else []


# --------------------------------------------------------------------------
# Instant acknowledgement + fast-path detection
# --------------------------------------------------------------------------

ACKNOWLEDGEMENTS = (
    "হুম, এক সেকেন্ড…",
    "শুনছি, ভাবছি…",
    "একটু দাঁড়াও, বলছি…",
    "হুম, বুঝেছি…",
    "আচ্ছা, এক মুহূর্ত…",
)

# Mirrors Brain._local_answer in core/brain.py: these are answered
# locally in microseconds, so an ack would only add delay.
_FAST_PATH_PATTERNS = (
    "কেমন আছো", "kemon acho", "how are you",
    "তোমার নাম", "tomar nam", "your name", "তুমি কে",
    "কয়টা বাজে", "কটা বাজে", "সময় কত", "এখন কয়টা", "what time", "time now",
    "আজ তারিখ", "আজকে তারিখ", "কত তারিখ", "কী বার", "কি বার",
    "what date", "today's date",
    "ধন্যবাদ", "thank",
    "কী করতে পারো", "কি করতে পারো", "help", "সাহায্য",
)
_FAST_PATH_EXACT = {
    "হাই", "হ্যালো", "hello", "hi", "আসসালামু আলাইকুম", "সালাম",
    "বাই", "বিদায়", "bye", "শুভ সকাল", "শুভ রাত্রি",
}

_ack_cycle = itertools.cycle(ACKNOWLEDGEMENTS)
_ack_lock = threading.Lock()


def is_fast_path(text: str) -> bool:
    """True when *text* is answered instantly without the LLM."""
    t = (text or "").strip().lower()
    if not t:
        return True  # nothing to think about
    if t in _FAST_PATH_EXACT:
        return True
    return any(p in t for p in _FAST_PATH_PATTERNS)


def instant_acknowledgement(text: str) -> Optional[str]:
    """Short Bangla ack to say *now* while the model thinks.

    Returns ``None`` for fast-path commands (greeting/time/date/name/
    help/…) that answer instantly — acking those would feel slower.
    Acks rotate so she does not repeat the same phrase every time.
    """
    if is_fast_path(text):
        return None
    with _ack_lock:
        return next(_ack_cycle)


# --------------------------------------------------------------------------
# Background work + watchdog (GUI must never block / hang)
# --------------------------------------------------------------------------

class BackgroundWorker:
    """Small thread pool: ``submit(fn, callback)`` runs *fn* off the
    GUI thread and calls ``callback(result)`` when done.

    NOTE: the callback runs on a worker thread.  GUI code must marshal
    UI updates back itself (e.g. ``app.after(0, ...)`` or the existing
    ui_queue in main.py) — never touch Tk widgets from the callback.
    """

    def __init__(self, max_workers: int = 3, name: str = "ayesha-bg"):
        self._pool = ThreadPoolExecutor(
            max_workers=max(1, max_workers), thread_name_prefix=name)

    def submit(self, fn: Callable, callback: Optional[Callable] = None,
               on_error: Optional[Callable[[BaseException], None]] = None):
        """Queue *fn()*; returns a Future.  Never blocks the caller."""
        future = self._pool.submit(fn)
        if callback is not None or on_error is not None:
            def _done(fut):
                try:
                    result = fut.result()
                except BaseException as exc:  # noqa: BLE001 - report, don't die
                    logger.exception("background task failed")
                    if on_error is not None:
                        on_error(exc)
                    elif callback is not None:
                        callback(None)
                else:
                    if callback is not None:
                        callback(result)
            future.add_done_callback(_done)
        return future

    def shutdown(self, wait: bool = False) -> None:
        self._pool.shutdown(wait=wait)


def run_with_timeout(fn: Callable, seconds: float, fallback=None,
                     component: str = "component"):
    """Watchdog: run *fn()*; if it hangs past *seconds*, return
    *fallback* and log, instead of freezing the app.

    Python cannot kill a hung thread, so the stuck call keeps running
    on a daemon thread in the background (it dies with the process).
    Auto-recovery contract for callers: on fallback, treat that
    component as degraded — e.g. reply with the fallback text, stop/
    restart the listener or TTS worker, and let the next request try
    again — rather than waiting on the hung call ever again.
    """
    box: dict = {}

    def _run():
        try:
            box["result"] = fn()
        except BaseException as exc:  # noqa: BLE001
            box["error"] = exc

    thread = threading.Thread(
        target=_run, name=f"ayesha-watchdog-{component}", daemon=True)
    thread.start()
    thread.join(timeout=max(0.0, seconds))
    if thread.is_alive():
        logger.warning(
            "watchdog: %s hung > %.1fs; returning fallback "
            "(component should be restarted/degraded by caller)",
            component, seconds)
        return fallback
    if "error" in box:
        logger.warning("watchdog: %s raised %r; returning fallback",
                       component, box["error"])
        return fallback
    return box.get("result", fallback)


# --------------------------------------------------------------------------
# Machine sizing
# --------------------------------------------------------------------------

def total_ram_gb() -> Optional[float]:
    """Total physical RAM in GB, or None if it cannot be determined."""
    try:
        import psutil
        return psutil.virtual_memory().total / (1024 ** 3)
    except Exception:
        pass
    try:  # Linux
        with open("/proc/meminfo", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) / (1024 ** 2)  # kB -> GB
    except Exception:
        pass
    if sys.platform.startswith("win"):
        try:
            import ctypes

            class _MemStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong),
                            ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            status = _MemStatus()
            status.dwLength = ctypes.sizeof(_MemStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(
                    ctypes.byref(status)):
                return status.ullTotalPhys / (1024 ** 3)
        except Exception:
            pass
    try:  # POSIX fallback
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / (1024 ** 3)
    except Exception:
        return None


def detect_low_ram(threshold_gb: float = 8.0,
                   total_gb: Optional[float] = None) -> bool:
    """True on a low-RAM machine (< *threshold_gb*, default 8 GB).

    *total_gb* is injectable for tests.  Unknown RAM -> False (do not
    silently downgrade the model on a machine we cannot measure).
    """
    if total_gb is None:
        total_gb = total_ram_gb()
    if total_gb is None:
        return False
    return total_gb < threshold_gb


def avatar_fps(idle: bool = False) -> int:
    """Avatar frame cap: AYESHA_AVATAR_FPS (20) / AYESHA_AVATAR_IDLE_FPS (8).

    v2.7.5: 30fps on a transparent always-on-top window kept the
    Windows compositor (GPU) busy non-stop; 20fps talking / 8fps
    idle still looks smooth and roughly halves that cost."""
    name = "AYESHA_AVATAR_IDLE_FPS" if idle else "AYESHA_AVATAR_FPS"
    default = 8 if idle else 20
    try:
        return max(1, min(60, int(os.environ.get(name, default))))
    except (TypeError, ValueError):
        return default


def recommended_settings(total_gb: Optional[float] = None,
                         cpu_count: Optional[int] = None) -> dict:
    """Settings sized to this machine (injectable args for tests)."""
    if total_gb is None:
        total_gb = total_ram_gb()
    cpus = cpu_count or os.cpu_count() or 2
    low = detect_low_ram(total_gb=total_gb)
    return {
        "low_ram": low,
        "total_ram_gb": round(total_gb, 1) if total_gb else None,
        "cpu_count": cpus,
        # qwen3:1.7b is the default; 0.6b keeps a <8 GB PC responsive.
        "model": "qwen3:0.6b" if low else "qwen3:1.7b",
        "avatar_fps": 12 if low else avatar_fps(),
        "avatar_idle_fps": 5 if low else avatar_fps(idle=True),
        # Bigger listener frames = fewer wake-ups/CPU, slightly more
        # latency; smaller frames react faster on a capable PC.
        "listener_frame_size": 1024 if low else 512,
        "context_chars": 2000 if low else 4000,
        "max_tokens": 160 if low else 220,
        "num_thread": max(1, min(cpus, 2 if low else 4)),
        "keep_alive": "30m",
    }


def measure_idle(interval: float = 0.05) -> dict:
    """Current process usage: ``{cpu_percent, ram_mb}`` (floats).

    cpu_percent is sampled over *interval* seconds with psutil when
    available; without psutil it reports 0.0 (unknown) and RAM comes
    from the resource module / /proc.
    """
    cpu_percent = 0.0
    ram_mb = 0.0
    try:
        import psutil
        proc = psutil.Process()
        cpu_percent = float(proc.cpu_percent(interval=interval))
        ram_mb = proc.memory_info().rss / (1024 ** 2)
        return {"cpu_percent": cpu_percent, "ram_mb": float(ram_mb)}
    except Exception:
        pass
    try:  # Linux: VmRSS is current resident size
        with open("/proc/self/status", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    ram_mb = int(line.split()[1]) / 1024.0  # kB -> MB
                    break
    except Exception:
        pass
    if not ram_mb:
        try:
            import resource
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            # ru_maxrss: kilobytes on Linux, bytes on macOS.
            ram_mb = peak / (1024 ** 2) if sys.platform == "darwin" else peak / 1024.0
        except Exception:
            ram_mb = 0.0
    return {"cpu_percent": float(cpu_percent), "ram_mb": float(ram_mb)}
