"""Shared constants for Ayesha (Bangla_AI_Assistant).

One place for the app identity, wake words, canonical emotion names and
filesystem paths, so modules stop hardcoding their own copies.  Values
that ``config.py`` owns (name, wake words) are read from it when it is
importable; the literals here are the fallback so this module also works
standalone / headless.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

try:  # config.py is the canonical owner; never fail import because of it
    import config as _config

    APP_NAME = _config.AI_NAME
    WAKE_WORDS = list(_config.WAKE_WORDS)
except Exception:  # pragma: no cover - standalone fallback
    APP_NAME = os.environ.get("AYESHA_NAME", "Ayesha")
    WAKE_WORDS = ["আয়েশা", "ayesha", "hey ayesha", "হে আয়েশা"]

APP_NAME_BN = "আয়েশা"
APP_TITLE = f"{APP_NAME} — বাংলা AI Assistant"
LANGUAGE = "bn-BD"

# Canonical emotions: match assets/avatar/emotion.Emotion and the sprite
# files assets/images/<emotion>.png.
EMOTIONS = (
    "neutral", "happy", "thinking", "angry",
    "sad", "confused", "excited", "love",
)
DEFAULT_EMOTION = "neutral"

# Paths (all inside the project unless overridden by env, as in config.py)
DATABASE_DIR = BASE_DIR / "database"
ASSETS_DIR = BASE_DIR / "assets"
IMAGES_DIR = ASSETS_DIR / "images"
SOUNDS_DIR = ASSETS_DIR / "sounds"
SKILLS_DIR = BASE_DIR / "skills"
MEMORY_FILE = Path(os.environ.get(
    "AYESHA_MEMORY_FILE", str(DATABASE_DIR / "memory.json")))
DATABASE_FILE = Path(os.environ.get(
    "AYESHA_DATABASE_FILE", str(DATABASE_DIR / "ayesha_memory.db")))

# Local API defaults (api/local_api.py)
LOCAL_API_HOST = os.environ.get("AYESHA_API_HOST", "127.0.0.1")
LOCAL_API_PORT = int(os.environ.get("AYESHA_API_PORT", "8765"))

__all__ = [
    "APP_NAME", "APP_NAME_BN", "APP_TITLE", "LANGUAGE", "WAKE_WORDS",
    "EMOTIONS", "DEFAULT_EMOTION", "BASE_DIR", "DATABASE_DIR",
    "ASSETS_DIR", "IMAGES_DIR", "SOUNDS_DIR", "SKILLS_DIR",
    "MEMORY_FILE", "DATABASE_FILE", "LOCAL_API_HOST", "LOCAL_API_PORT",
]
