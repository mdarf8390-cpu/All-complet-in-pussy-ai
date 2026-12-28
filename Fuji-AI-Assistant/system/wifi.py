"""Current Wi-Fi connection (SSID), graceful everywhere.

Windows: ``netsh wlan show interfaces``.  Linux: ``iwgetid -r`` then
``nmcli``.  No Wi-Fi / no tools / headless -> ``None``.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from typing import Dict, Optional


def _run(args) -> Optional[str]:
    try:
        out = subprocess.run(args, capture_output=True, text=True,
                             timeout=5, shell=False)
        return out.stdout if out.returncode == 0 else None
    except Exception:
        return None


def current_ssid() -> Optional[str]:
    """SSID of the connected Wi-Fi network, or None."""
    if sys.platform.startswith("win"):
        out = _run(["netsh", "wlan", "show", "interfaces"]) or ""
        # "    SSID                   : MyNetwork" (not the BSSID line)
        match = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.MULTILINE)
        return match.group(1).strip() if match else None
    if shutil.which("iwgetid"):
        out = (_run(["iwgetid", "-r"]) or "").strip()
        if out:
            return out
    if shutil.which("nmcli"):
        out = _run(["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi"]) or ""
        for line in out.splitlines():
            if line.startswith("yes:"):
                return line[4:].strip() or None
    return None


def is_connected() -> bool:
    return current_ssid() is not None


def wifi_info() -> Dict[str, Optional[str]]:
    ssid = current_ssid()
    return {"ssid": ssid, "connected": bool(ssid)}


__all__ = ["current_ssid", "is_connected", "wifi_info"]
