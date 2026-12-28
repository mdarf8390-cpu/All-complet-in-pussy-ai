"""PC power/session control with a hard confirmation gate.

``lock_screen()`` is safe and immediate.  ``shutdown()`` / ``restart()``
/ ``sleep()`` NEVER run silently: without a ``confirm_callback`` that
returns True they return ``{"ok": False, "blocked": True, ...}`` and
no command is executed — the same safety contract as
``automation.engine``.  Commands are argv lists (no shell).
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from typing import Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

ConfirmCallback = Optional[Callable[[str], bool]]


def _run(args: List[str]) -> bool:
    try:
        result = subprocess.run(args, capture_output=True, timeout=10,
                                shell=False)
        return result.returncode == 0
    except Exception as exc:
        logger.warning("pc_control command failed %s: %s", args, exc)
        return False


def lock_screen() -> Dict[str, object]:
    """Lock the session now (reversible, no confirmation needed)."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ok = bool(ctypes.windll.user32.LockWorkStation())
        except Exception:
            ok = _run(["rundll32.exe", "user32.dll,LockWorkStation"])
    elif sys.platform == "darwin":
        ok = _run(["pmset", "displaysleepnow"])
    elif shutil.which("loginctl"):
        ok = _run(["loginctl", "lock-session"])
    elif shutil.which("xdg-screensaver"):
        ok = _run(["xdg-screensaver", "lock"])
    elif shutil.which("gnome-screensaver-command"):
        ok = _run(["gnome-screensaver-command", "-l"])
    else:
        ok = False
    return {"ok": ok, "blocked": False,
            "message": "স্ক্রিন লক করলাম।" if ok
                       else "স্ক্রিন লক করার উপায় পেলাম না।"}


def _power_action(action: str, confirm_callback: ConfirmCallback,
                  description_bn: str) -> Dict[str, object]:
    if confirm_callback is None:
        logger.warning("Blocked %s: no confirmation channel", action)
        return {"ok": False, "blocked": True,
                "message": f"{description_bn} অনুমতি ছাড়া করা যাবে না।"}
    try:
        confirmed = bool(confirm_callback(
            f"সত্যিই {description_bn} চাও? সেভ না করা কাজ হারিয়ে যেতে পারে।"))
    except Exception:
        confirmed = False
    if not confirmed:
        return {"ok": False, "blocked": True,
                "message": f"ঠিক আছে, {description_bn} বাতিল করলাম।"}

    if sys.platform.startswith("win"):
        commands = {
            "shutdown": ["shutdown.exe", "/s", "/t", "5"],
            "restart": ["shutdown.exe", "/r", "/t", "5"],
            "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState",
                      "0,1,0"],
        }
    elif sys.platform == "darwin":
        commands = {
            "shutdown": ["osascript", "-e",
                         'tell application "System Events" to shut down'],
            "restart": ["osascript", "-e",
                        'tell application "System Events" to restart'],
            "sleep": ["pmset", "sleepnow"],
        }
    else:
        commands = {
            "shutdown": ["systemctl", "poweroff"],
            "restart": ["systemctl", "reboot"],
            "sleep": ["systemctl", "suspend"],
        }
    ok = _run(commands[action])
    return {"ok": ok, "blocked": False,
            "message": f"{description_bn} শুরু হচ্ছে।" if ok
                       else f"{description_bn} করা গেল না।"}


def shutdown(confirm_callback: ConfirmCallback = None) -> Dict[str, object]:
    """Shut down ONLY after ``confirm_callback`` approves."""
    return _power_action("shutdown", confirm_callback, "কম্পিউটার বন্ধ করা")


def restart(confirm_callback: ConfirmCallback = None) -> Dict[str, object]:
    """Restart ONLY after ``confirm_callback`` approves."""
    return _power_action("restart", confirm_callback, "কম্পিউটার রিস্টার্ট করা")


def sleep(confirm_callback: ConfirmCallback = None) -> Dict[str, object]:
    """Suspend ONLY after ``confirm_callback`` approves."""
    return _power_action("sleep", confirm_callback, "কম্পিউটার ঘুম পাড়ানো")


__all__ = ["lock_screen", "shutdown", "restart", "sleep"]
