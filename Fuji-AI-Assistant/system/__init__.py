"""System helpers for Ayesha (Windows-first, Linux-graceful).

Modules:
    window_manager  active window / browser detection (existing)
    volume          get/set speaker volume (pycaw / pactl / amixer)
    brightness      get/set display brightness (WMI / brightnessctl)
    wifi            current Wi-Fi SSID (netsh / iwgetid / nmcli)
    startup         run-on-startup toggle (registry / .desktop)
    activity        idle time + active window title
    process         list / top processes (psutil / /proc / tasklist)
    reminder        thin wrapper over core.reminders (canonical store)
    pc_control      lock screen; shutdown/restart ONLY with confirmation

Every function degrades gracefully (``None`` / ``False`` / blocked
result) when the platform tool or library is missing, so importing
this package headless is always safe.  Submodules are imported lazily
by callers (``from system import volume``) to keep import cheap.
"""

__all__ = [
    "window_manager", "volume", "brightness", "wifi", "startup",
    "activity", "process", "reminder", "pc_control",
]
