"""Display brightness get/set (0-100), graceful on every platform.

Windows: WMI ``WmiMonitorBrightness`` via PowerShell.
Linux: ``brightnessctl`` first, then ``xrandr`` (X11 gamma-style
brightness on the first connected output).  Missing tools / headless
-> ``None`` / ``False``, never an exception.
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
                             timeout=8, shell=False)
        return out.stdout if out.returncode == 0 else None
    except Exception:
        return None


def _powershell(script: str) -> Optional[str]:
    exe = shutil.which("powershell") or shutil.which("pwsh")
    if not exe:
        return None
    return _run([exe, "-NoProfile", "-NonInteractive", "-Command", script])


def _xrandr_output() -> Optional[str]:
    out = _run(["xrandr", "--query"]) or ""
    for line in out.splitlines():
        if " connected" in line:
            return line.split()[0]
    return None


def get_brightness() -> Optional[int]:
    """Current brightness 0-100, or None when unknown."""
    if sys.platform.startswith("win"):
        out = _powershell(
            "(Get-CimInstance -Namespace root/WMI "
            "-ClassName WmiMonitorBrightness).CurrentBrightness")
        match = re.search(r"\d+", out or "")
        return _clamp(int(match.group())) if match else None
    if shutil.which("brightnessctl"):
        current = _run(["brightnessctl", "get"])
        maximum = _run(["brightnessctl", "max"])
        try:
            return _clamp(int(current.strip()) * 100 / int(maximum.strip()))
        except (AttributeError, ValueError, ZeroDivisionError):
            pass
    if shutil.which("xrandr"):
        out = _run(["xrandr", "--verbose"]) or ""
        match = re.search(r"Brightness:\s*([0-9.]+)", out)
        if match:
            return _clamp(float(match.group(1)) * 100)
    return None


def set_brightness(level) -> bool:
    """Set brightness to *level* (clamped 0-100). True on success."""
    try:
        level = _clamp(level)
    except (TypeError, ValueError):
        return False
    if sys.platform.startswith("win"):
        out = _powershell(
            "$m = Get-CimInstance -Namespace root/WMI "
            "-ClassName WmiMonitorBrightnessMethods; "
            f"Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness "
            f"-Arguments @{{Timeout=1; Brightness={level}}}")
        return out is not None
    if shutil.which("brightnessctl"):
        return _run(["brightnessctl", "set", f"{level}%"]) is not None
    if shutil.which("xrandr"):
        output = _xrandr_output()
        if output:
            return _run(["xrandr", "--output", output,
                         "--brightness", str(level / 100.0)]) is not None
    return False


__all__ = ["get_brightness", "set_brightness"]
