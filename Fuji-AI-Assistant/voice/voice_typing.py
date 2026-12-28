# -*- coding: utf-8 -*-
"""voice/voice_typing.py — type dictated text into the focused window.

pyautogui.write() cannot type Bengali (it only sends ASCII key events),
so Bengali text goes through the clipboard + Ctrl+V when pyperclip is
available.  Both libraries are lazy imports; importing this module
needs neither, and type_text() returns False (logged) instead of
crashing when they are missing.
"""

from __future__ import annotations

import logging

logger = logging.getLogger("AYESHA_VOICE")

__all__ = ["VoiceTyping"]


class VoiceTyping:
    def type_text(self, text: str) -> bool:
        if not text:
            return False
        try:
            import pyautogui
        except ImportError:
            logger.warning("pyautogui not installed: pip install pyautogui")
            return False
        if text.isascii():
            pyautogui.write(text, interval=0.03)
            return True
        # Bengali / non-ASCII: clipboard paste is the reliable route.
        try:
            import pyperclip
        except ImportError:
            logger.warning(
                "Bengali typing needs pyperclip: pip install pyperclip")
            return False
        previous = None
        try:
            previous = pyperclip.paste()
        except Exception:
            pass
        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
        if previous is not None:
            # Restore the user's clipboard after the paste lands.
            import threading
            threading.Timer(0.5, lambda: pyperclip.copy(previous)).start()
        return True

    def dictate_once(self, engine=None, language: str = "bn-BD") -> str:
        """Listen for one phrase and type it; returns the typed text."""
        from .stt import SpeechToText, SpeechUnavailableError
        try:
            text = SpeechToText(engine=engine, language=language).listen_once()
        except SpeechUnavailableError as exc:
            logger.warning("Dictation unavailable: %s", exc)
            return ""
        if text:
            self.type_text(text)
        return text
