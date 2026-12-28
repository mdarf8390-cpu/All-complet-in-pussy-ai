# -*- coding: utf-8 -*-
"""core/connectivity.py — v2.7.9 offline work.

One cached online check so the whole app switches to its offline
path at once when the internet is gone: offline STT (faster-whisper
/ Vosk on this PC), cached/offline TTS voice, Ollama/local brain —
no long timeouts waiting for online services that cannot answer.
AYESHA_OFFLINE=1 forces offline (testing / privacy)."""
from __future__ import annotations

import os
import socket
import time

_cache = {"at": 0.0, "online": True}
_TTL = 20.0


def forced_offline() -> bool:
    return os.environ.get("AYESHA_OFFLINE", "").strip().lower() in (
        "1", "true", "yes", "on")


def is_online(force: bool = False) -> bool:
    if forced_offline():
        return False
    now = time.monotonic()
    if not force and now - _cache["at"] < _TTL:
        return _cache["online"]
    online = False
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            with socket.create_connection((host, 53), timeout=1.2):
                online = True
                break
        except OSError:
            continue
    _cache.update(at=now, online=online)
    return online


def is_offline() -> bool:
    return not is_online()
