"""Run-on-startup toggle for Ayesha.

Windows: ``HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run``
value named ``Ayesha`` (per-user, no admin needed).
Linux: ``~/.config/autostart/ayesha.desktop``.
Other platforms / failures -> ``False``; nothing raises.

``autostart_dir`` / ``name`` parameters exist so tests (and portable
installs) can point at a temp directory instead of the real one.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

APP_NAME = "Ayesha"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _default_command() -> str:
    """Command that relaunches Ayesha from this project."""
    main_py = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{sys.executable}" "{main_py}"'


def _desktop_path(name: str, autostart_dir: Optional[str]) -> Path:
    base = Path(autostart_dir) if autostart_dir else (
        Path.home() / ".config" / "autostart")
    return base / f"{name.lower()}.desktop"


def is_enabled(name: str = APP_NAME,
               autostart_dir: Optional[str] = None) -> bool:
    if sys.platform.startswith("win"):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                winreg.QueryValueEx(key, name)
            return True
        except Exception:
            return False
    if sys.platform.startswith("linux"):
        return _desktop_path(name, autostart_dir).is_file()
    return False


def enable(command: Optional[str] = None, name: str = APP_NAME,
           autostart_dir: Optional[str] = None) -> bool:
    """Register Ayesha to start at login. True on success."""
    command = command or _default_command()
    if sys.platform.startswith("win"):
        try:
            import winreg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
            return True
        except Exception as exc:
            logger.warning("startup enable failed: %s", exc)
            return False
    if sys.platform.startswith("linux"):
        try:
            path = _desktop_path(name, autostart_dir)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                f"Name={name}\n"
                "Comment=বাংলা AI Assistant\n"
                f"Exec={command}\n"
                "X-GNOME-Autostart-enabled=true\n",
                encoding="utf-8")
            return True
        except Exception as exc:
            logger.warning("startup enable failed: %s", exc)
            return False
    return False


def disable(name: str = APP_NAME,
            autostart_dir: Optional[str] = None) -> bool:
    """Remove the startup entry. True if removed or already absent."""
    if sys.platform.startswith("win"):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0,
                                winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
            return True
        except FileNotFoundError:
            return True
        except Exception:
            return False
    if sys.platform.startswith("linux"):
        try:
            _desktop_path(name, autostart_dir).unlink(missing_ok=True)
            return True
        except Exception:
            return False
    return False


__all__ = ["enable", "disable", "is_enabled", "APP_NAME"]
