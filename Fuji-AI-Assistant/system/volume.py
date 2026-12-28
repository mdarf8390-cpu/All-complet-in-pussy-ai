"""Speaker volume get/set (0-100).

Windows: ``pycaw`` if installed.  Linux: ``pactl`` (PulseAudio /
PipeWire) then ``amixer`` (ALSA).  Anything else / missing tools ->
``get_volume()`` returns ``None`` and ``set_volume()`` returns
``False`` instead of raising.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import sys
from typing import Optional

logger = logging.getLogger(__name__)


def _clamp(level) -> int:
    return max(0, min(100, int(round(float(level)))))


def _run(args) -> Optional[str]:
    try:
        out = subprocess.run(args, capture_output=True, text=True,
                             timeout=5, shell=False)
        return out.stdout if out.returncode == 0 else None
    except Exception:
        return None


def _windows_endpoint():
    """pycaw speaker endpoint volume interface, or None."""
    try:
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL,
                                     None)
        return cast(interface, POINTER(IAudioEndpointVolume))
    except Exception as exc:
        logger.debug("pycaw unavailable: %s", exc)
        return None


def get_volume() -> Optional[int]:
    """Current volume 0-100, or None when it cannot be determined."""
    if sys.platform.startswith("win"):
        endpoint = _windows_endpoint()
        if endpoint is None:
            return None
        try:
            return _clamp(endpoint.GetMasterVolumeLevelScalar() * 100)
        except Exception:
            return None
    if shutil.which("pactl"):
        out = _run(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
        match = re.search(r"(\d+)%", out or "")
        if match:
            return _clamp(int(match.group(1)))
    if shutil.which("amixer"):
        out = _run(["amixer", "get", "Master"])
        match = re.search(r"\[(\d+)%\]", out or "")
        if match:
            return _clamp(int(match.group(1)))
    return None


def set_volume(level) -> bool:
    """Set volume to *level* (clamped 0-100). True on success."""
    try:
        level = _clamp(level)
    except (TypeError, ValueError):
        return False
    if sys.platform.startswith("win"):
        endpoint = _windows_endpoint()
        if endpoint is None:
            return False
        try:
            endpoint.SetMasterVolumeLevelScalar(level / 100.0, None)
            return True
        except Exception:
            return False
    if shutil.which("pactl"):
        return _run(["pactl", "set-sink-volume", "@DEFAULT_SINK@",
                     f"{level}%"]) is not None
    if shutil.which("amixer"):
        return _run(["amixer", "set", "Master", f"{level}%"]) is not None
    return False


def is_muted() -> Optional[bool]:
    if sys.platform.startswith("win"):
        endpoint = _windows_endpoint()
        if endpoint is None:
            return None
        try:
            return bool(endpoint.GetMute())
        except Exception:
            return None
    if shutil.which("pactl"):
        out = _run(["pactl", "get-sink-mute", "@DEFAULT_SINK@"])
        if out:
            return "yes" in out.lower()
    return None


def set_muted(muted: bool) -> bool:
    if sys.platform.startswith("win"):
        endpoint = _windows_endpoint()
        if endpoint is None:
            return False
        try:
            endpoint.SetMute(1 if muted else 0, None)
            return True
        except Exception:
            return False
    if shutil.which("pactl"):
        return _run(["pactl", "set-sink-mute", "@DEFAULT_SINK@",
                     "1" if muted else "0"]) is not None
    return False


__all__ = ["get_volume", "set_volume", "is_muted", "set_muted"]
