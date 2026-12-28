"""Power / wake helpers — honest limits.

From FULL shutdown with power off, no software can hear "আয়েশা, কম্পিউটার
অন করো" — the PC is not listening to anything. What IS possible:
1. Auto-start Ayesha on Windows boot/login (startup registration).
2. Sleep/hibernate instead of shutdown + wake timers (Task Scheduler)
   so she wakes the PC at a set time / for reminders.
3. Wake-on-LAN from his phone on the same Wi-Fi.
4. BIOS scheduled power-on (documented in README).
"""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Dict


def _is_windows() -> bool:
    return platform.system() == "Windows"


def enable_autostart() -> Dict:
    """Register Ayesha to start at Windows login (Startup folder .bat)."""
    if not _is_windows():
        return {"ok": False,
                "message": "অটো-স্টার্ট শুধু Windows-এ হয়।"}
    try:
        startup = Path(os.environ["APPDATA"]) / (
            "Microsoft/Windows/Start Menu/Programs/Startup")
        startup.mkdir(parents=True, exist_ok=True)
        project = Path(__file__).resolve().parent.parent
        bat = startup / "Ayesha.bat"
        # v2.8.8: login -> watchdog launcher, so if she ever closes
        # she comes back herself; app need not be opened by hand.
        bat.write_text(
            f'@echo off\r\ncd /d "{project}"\r\n'
            f'start "" /min "ayesha_always_on.bat"\r\n',
            encoding="utf-8")
        return {"ok": True,
                "message": "হয়ে গেছে! কম্পিউটার চালু করে লগইন করলেই "
                           "আয়েশা নিজে থেকে আসবে।"}
    except Exception as exc:
        return {"ok": False, "message": f"অটো-স্টার্ট করা গেল না: {exc}"}


def ensure_autostart() -> Dict:
    """v2.8.8: called on every launch (default ON) so Ayesha always
    auto-starts at Windows login and keeps listening even when the
    app window is not open/in front. Idempotent; no-op off Windows."""
    if not _is_windows():
        return {"ok": False, "message": "অটো-স্টার্ট শুধু Windows-এ হয়।"}
    return enable_autostart()


def disable_autostart() -> Dict:
    if not _is_windows():
        return {"ok": False, "message": "অটো-স্টার্ট শুধু Windows-এ হয়।"}
    try:
        bat = Path(os.environ["APPDATA"]) / (
            "Microsoft/Windows/Start Menu/Programs/Startup/Ayesha.bat")
        if bat.exists():
            bat.unlink()
        return {"ok": True, "message": "অটো-স্টার্ট বন্ধ করে দিলাম।"}
    except Exception as exc:
        return {"ok": False, "message": f"বন্ধ করা গেল না: {exc}"}


def schedule_wake(time_hhmm: str, task_name: str = "AyeshaWake") -> Dict:
    """Task Scheduler wake timer: PC wakes from sleep at HH:MM daily
    and Ayesha greets. Requires sleep/hibernate, not full shutdown."""
    if not _is_windows():
        return {"ok": False,
                "message": "Wake timer শুধু Windows-এ হয়।"}
    try:
        hour, minute = time_hhmm.strip().split(":")
        int(hour); int(minute)
    except Exception:
        return {"ok": False, "message": "সময়টা এমন করে বলো: 07:30"}
    project = Path(__file__).resolve().parent.parent
    python = sys.executable
    cmd = [
        "schtasks", "/Create", "/TN", task_name, "/SC", "DAILY",
        "/ST", time_hhmm, "/TR",
        f'"{python}" "{project / "main.py"}"', "/F",
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        return {"ok": True,
                "message": f"ঠিক আছে, প্রতিদিন {time_hhmm}-এ ঘুমন্ত "
                           "কম্পিউটার জেগে উঠবে আর আমি আসব। মনে রেখো: "
                           "পুরো shutdown নয়, sleep-এ রাখতে হবে।"}
    except Exception as exc:
        return {"ok": False, "message": f"Wake timer বসানো গেল না: {exc}"}


def wol_info() -> Dict:
    """MAC address + Wake-on-LAN instructions for waking from phone."""
    import uuid
    mac = ":".join(f"{(uuid.getnode() >> i) & 0xFF:02X}"
                   for i in range(40, -1, -8))
    return {
        "ok": True, "mac": mac,
        "message": (
            f"তোমার PC-র MAC address: {mac}\n"
            "ফোন থেকে জাগাতে: একই Wi-Fi-তে থেকে ফোনে 'Wake On Lan' "
            "অ্যাপ ইনস্টল করে এই MAC address বসাও, তারপর অ্যাপ থেকে "
            "Wake চাপলেই PC জেগে উঠবে (PC sleep-এ বা WoL চালু থাকলে "
            "shutdown থেকেও)। আগে Windows-এ Device Manager → Network "
            "adapter → Power Management → 'Allow this device to wake "
            "the computer' চালু করো, আর BIOS-এ Wake on LAN enable করো।"
        ),
    }


def parse_power_wake_command(text: str):
    lowered = (text or "").lower()
    if "অটো স্টার্ট" in lowered or "autostart" in lowered or (
            "চালু হলেই" in lowered and "আসবে" in lowered):
        if "বন্ধ" in lowered:
            return {"action": "disable_autostart", "consequential": False,
                    "description_bn": "অটো-স্টার্ট বন্ধ করবো"}
        return {"action": "enable_autostart", "consequential": False,
                "description_bn": "কম্পিউটার চালু হলেই আমি আসব"}
    if "ফোন থেকে" in lowered and ("জাগা" in lowered or "অন" in lowered):
        return {"action": "wol_info", "consequential": False,
                "description_bn": "ফোন থেকে জাগানোর উপায় বলবো"}
    if "কম্পিউটার অন করো" in lowered or "pc on" in lowered:
        return {"action": "explain_power_on", "consequential": False,
                "description_bn": "কম্পিউটার অন করার উপায় বলবো"}
    return None


EXPLAIN_POWER_ON = (
    "সত্যি কথাটা বলি: কম্পিউটার পুরোপুরি বন্ধ (shutdown) থাকলে আমি "
    "তোমার ডাক শুনতে পাই না — তখন কোনো সফটওয়্যারই চলে না। তবে তিনটা "
    "উপায় আছে: ১) shutdown-এর বদলে sleep-এ রাখলে নির্দিষ্ট সময়ে আমি "
    "নিজে জেগে উঠতে পারি, ২) ফোন থেকে Wake-on-LAN দিয়ে একই Wi-Fi-তে "
    "PC জাগাতে পারো, ৩) BIOS-এ প্রতিদিন নির্দিষ্ট সময়ে PC নিজে চালু "
    "হওয়ার সেটিং আছে। আর PC চালু হলেই যেন আমি নিজে আসি, সেটা বললেই "
    "বসিয়ে দেবো — 'অটো স্টার্ট চালু করো' বলো।"
)


def execute_power_wake(cmd: Dict) -> Dict:
    action = cmd.get("action")
    if action == "enable_autostart":
        return enable_autostart()
    if action == "disable_autostart":
        return disable_autostart()
    if action == "wol_info":
        return wol_info()
    if action == "explain_power_on":
        return {"ok": True, "message": EXPLAIN_POWER_ON}
    return {"ok": False, "message": "বুঝতে পারলাম না।"}
