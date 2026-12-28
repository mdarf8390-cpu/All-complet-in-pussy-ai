"""Central configuration for Ayesha (Bangla_AI_Assistant).

Every setting can be overridden with an environment variable so no
secret or machine-specific value ever needs to live in the code.
See .env.example for the full list.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


# --- Identity -------------------------------------------------------------
AI_NAME = os.environ.get("AYESHA_NAME", "Ayesha")
LANGUAGE = os.environ.get("AYESHA_LANGUAGE", "Bangla")

PERSONALITY = """
তুমি Ayesha।
তুমি একটি friendly বাংলা AI assistant।
তুমি ভদ্র, সাহায্যকারী এবং বুদ্ধিমান।
তুমি ব্যবহারকারীর সাথে বাংলায় কথা বলবে।
""".strip()

# --- Brain / Ollama -------------------------------------------------------
# One canonical model everywhere (previously qwen2.5 / qwen2.5:latest /
# qwen3:1.7b were hardcoded in different files).
OLLAMA_URL = os.environ.get("AYESHA_OLLAMA_URL", "http://127.0.0.1:11434")
MODEL_NAME = os.environ.get("AYESHA_OLLAMA_MODEL", "qwen3:1.7b")
OLLAMA_TIMEOUT = int(os.environ.get("AYESHA_OLLAMA_TIMEOUT", "60"))

# --- Memory ---------------------------------------------------------------
MEMORY_FILE = os.environ.get(
    "AYESHA_MEMORY_FILE", str(BASE_DIR / "database" / "memory.json")
)
DATABASE_FILE = os.environ.get(
    "AYESHA_DATABASE_FILE", str(BASE_DIR / "database" / "ayesha_memory.db")
)

# --- Voice ----------------------------------------------------------------
# STT engine: "google" (online, audio goes to Google), "offline"
# (Vosk if installed), or "none".
STT_ENGINE = os.environ.get("AYESHA_STT_ENGINE", "google")
STT_LANGUAGE = os.environ.get("AYESHA_STT_LANGUAGE", "bn-BD")
TTS_VOICE = os.environ.get("AYESHA_TTS_VOICE", "bn-BD-NabanitaNeural")
VOICE_ENABLED = _env_bool("AYESHA_VOICE_ENABLED", True)
VOICE_SPEED = int(os.environ.get("AYESHA_VOICE_SPEED", "150"))

# Always-listening listener. ON by default (Arafat wants Ayesha to
# hear commands without pressing anything); turn off with the big mic
# button / side-panel switch, or AYESHA_LISTENER_ENABLED=0.
# Note: with the Google STT engine heard sentences go to Google.
LISTENER_ENABLED = _env_bool("AYESHA_LISTENER_ENABLED", True)
WAKE_WORDS = [
    w.strip()
    for w in os.environ.get(
        "AYESHA_WAKE_WORDS", "আয়েশা,ayesha,hey ayesha,হে আয়েশা"
    ).split(",")
    if w.strip()
]

# --- Avatar ---------------------------------------------------------------
AVATAR_ENABLED = _env_bool("AYESHA_AVATAR_ENABLED", True)
AVATAR_SIZE = int(os.environ.get("AYESHA_AVATAR_SIZE", "220"))

# --- Safety ---------------------------------------------------------------
# Dangerous automation (delete files, send messages, shell/system
# commands, shutdown) always needs explicit confirmation unless the
# user deliberately turns this off.
REQUIRE_CONFIRMATION = _env_bool("AYESHA_REQUIRE_CONFIRMATION", True)
