"""Decorators: retry, timing, safe_call.

Used to make flaky OS/network calls (Ollama, weather, RSS) degrade
gracefully instead of crashing the assistant.
"""

from __future__ import annotations

import functools
import logging
import time
from typing import Any, Callable, Optional, Tuple, Type

logger = logging.getLogger(__name__)


def retry(times: int = 3, delay: float = 0.5, backoff: float = 2.0,
          exceptions: Tuple[Type[BaseException], ...] = (Exception,)):
    """Retry a call up to *times* attempts with exponential backoff.

    The last exception is re-raised if every attempt fails::

        @retry(times=3, delay=0.2)
        def fetch(): ...
    """
    times = max(1, int(times))

    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            wait = float(delay)
            last_exc: Optional[BaseException] = None
            for attempt in range(1, times + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:
                    last_exc = exc
                    if attempt == times:
                        break
                    logger.debug("%s attempt %d/%d failed: %s",
                                 func.__name__, attempt, times, exc)
                    if wait > 0:
                        time.sleep(wait)
                    wait *= backoff
            raise last_exc  # type: ignore[misc]
        return wrapper
    return decorator


def timing(func: Optional[Callable] = None, *, log: bool = True):
    """Measure call duration; stored on ``func.last_duration`` (seconds).

    Usable as ``@timing`` or ``@timing(log=False)``.
    """
    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                wrapper.last_duration = time.perf_counter() - start
                if log:
                    logger.debug("%s took %.3fs",
                                 fn.__name__, wrapper.last_duration)
        wrapper.last_duration = 0.0
        return wrapper
    return decorator(func) if func is not None else decorator


def safe_call(default: Any = None,
              exceptions: Tuple[Type[BaseException], ...] = (Exception,)):
    """Return *default* instead of raising (for optional OS features)::

        @safe_call(default=None)
        def get_volume(): ...   # pycaw missing -> None, not a crash
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except exceptions as exc:
                logger.debug("%s failed safely: %s", func.__name__, exc)
                return default() if callable(default) else default
        return wrapper
    return decorator


__all__ = ["retry", "timing", "safe_call"]
