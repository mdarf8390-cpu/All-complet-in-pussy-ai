"""User activity: idle time and active window title, graceful.

Windows idle: ``GetLastInputInfo`` via ctypes.  Linux idle:
``xprintidle`` if installed.  Active window: the existing
``system.window_manager`` (pygetwindow) first, then ``xdotool``.
Headless / missing tools -> ``None``.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from typing import Dict, Optional


def _run(args) -> Optional[str]:
    try:
        out = subprocess.run(args, capture_output=True, text=True,
                             timeout=5, shell=False)
        return out.stdout.strip() if out.returncode == 0 else None
    except Exception:
        return None


def idle_seconds() -> Optional[float]:
    """Seconds since last keyboard/mouse input, or None if unknown."""
    if sys.platform.startswith("win"):
        try:
            import ctypes

            class LASTINPUTINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint),
                            ("dwTime", ctypes.c_uint)]

            info = LASTINPUTINFO()
            info.cbSize = ctypes.sizeof(LASTINPUTINFO)
            if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
                return None
            elapsed_ms = ctypes.windll.kernel32.GetTickCount() - info.dwTime
            return max(0.0, elapsed_ms / 1000.0)
        except Exception:
            return None
    if shutil.which("xprintidle"):
        out = _run(["xprintidle"])
        try:
            return int(out) / 1000.0
        except (TypeError, ValueError):
            return None
    return None


def active_window_title() -> Optional[str]:
    """Title of the foreground window, or None."""
    try:
        from system.window_manager import WindowManager
        title = WindowManager().get_active_window()
        if title:
            return str(title)
    except Exception:
        pass
    if shutil.which("xdotool"):
        return _run(["xdotool", "getactivewindow", "getwindowname"]) or None
    return None


def activity_info() -> Dict[str, object]:
    idle = idle_seconds()
    return {
        "idle_seconds": idle,
        "active_window": active_window_title(),
        "is_idle": bool(idle is not None and idle >= 300),
    }


__all__ = ["idle_seconds", "active_window_title", "activity_info"]
