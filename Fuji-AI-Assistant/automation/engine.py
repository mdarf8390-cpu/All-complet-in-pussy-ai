"""Automation engine: the assistant's hands.

Safety rules (audit step 5):
- Opening allowlisted apps / web searches: allowed directly.
- Dangerous actions (delete, send message, shell/system commands,
  shutdown/restart, typing into other apps): require explicit user
  confirmation through a callback; without one they are BLOCKED.
- No arbitrary shell execution is exposed at all.

All GUI/OS dependencies are lazy so this module imports headless.
"""

from __future__ import annotations

import logging
import webbrowser
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote_plus

logger = logging.getLogger(__name__)

# Apps Ayesha may open without asking. Anything else needs confirmation.
ALLOWED_APPS = {
    "youtube", "google", "chrome", "notepad", "vscode", "telegram",
    "discord", "spotify", "whatsapp", "calculator", "explorer",
    "paint", "wordpad",
}

DANGEROUS_ACTIONS = {
    "delete", "delete_file", "send", "send_message", "shell",
    "system", "shutdown", "restart", "format", "write", "type",
    "close", "kill", "dangerous",
}

APP_URLS = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "whatsapp": "https://web.whatsapp.com",
    "telegram": "https://web.telegram.org",
    "discord": "https://discord.com/app",
    "spotify": "https://open.spotify.com",
}

# Windows executable names for locally installed apps.
APP_COMMANDS = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "paint": "mspaint.exe",
    "wordpad": "wordpad.exe",
    "explorer": "explorer.exe",
    "chrome": "chrome.exe",
    "vscode": "code",
    "spotify": "spotify.exe",
    "telegram": "telegram.exe",
    "discord": "discord.exe",
    "whatsapp": "whatsapp.exe",
}


class AutomationEngine:
    def __init__(self, confirm_callback: Optional[Callable[[str], bool]] = None):
        self.confirm_callback = confirm_callback
        self._skills: Dict[str, Any] = {}
        self._browser = None
        self._window = None
        self._keyboard = None
        self._clipboard = None

    # -- lazy helpers ------------------------------------------------------
    def _skill(self, app: str):
        if app not in self._skills:
            try:
                module = __import__(
                    f"automation.skills.{app}", fromlist=["*"]
                )
                for name in dir(module):
                    if name.lower() == f"{app}skill":
                        self._skills[app] = getattr(module, name)()
                        break
            except Exception as exc:  # skill unavailable -> URL fallback
                logger.info("Skill %s unavailable: %s", app, exc)
                self._skills[app] = None
        return self._skills[app]

    def _confirm(self, description: str) -> bool:
        if self.confirm_callback is None:
            logger.warning("Blocked (no confirmation channel): %s", description)
            return False
        try:
            return bool(self.confirm_callback(description))
        except Exception:
            return False

    # -- main entry points -------------------------------------------------
    def execute(self, command: Dict[str, Any]) -> Dict[str, Any]:
        """Execute one action dict; always returns {ok, message}."""
        if not isinstance(command, dict):
            return {"ok": False, "message": "Invalid command"}
        action = (command.get("action") or "").lower()
        app = (command.get("app") or "").lower() or None
        query = command.get("query") or ""

        if action in DANGEROUS_ACTIONS or command.get("requires_confirmation"):
            description = command.get("description") or f"{action} {app or ''} {query}".strip()
            if not self._confirm(description):
                return {
                    "ok": False,
                    "blocked": True,
                    "message": "বিপজ্জনক কাজ বলে অনুমতি ছাড়া করা হলো না।",
                }
            if action in ("shell", "system", "dangerous", "shutdown", "restart", "format"):
                # Even with confirmation we do not run arbitrary shell.
                return {
                    "ok": False,
                    "blocked": True,
                    "message": "নিরাপত্তার জন্য সরাসরি সিস্টেম কমান্ড চালানো বন্ধ আছে।",
                }
            if action in ("write", "type"):
                return self._type_text(command.get("text") or query, command.get("target"))
            if action == "close":
                return self._close_window(command.get("target") or app)
            return {"ok": False, "message": f"'{action}' এখনো সমর্থিত নয়।"}

        if action == "search":
            return self._search(app or "google", query)
        if action in ("youtube", "google"):
            return self._search(action, query) if query else self._open_app(action)
        if action == "chrome":
            return self._open_app("chrome")
        if action == "open":
            return self._open_app(app or "")
        if action == "open_url":
            url = command.get("params") or command.get("url") or ""
            if url.startswith(("https://", "http://")):
                webbrowser.open(url)
                return {"ok": True, "message": f"খুললাম: {url}"}
            return {"ok": False, "message": "অবৈধ URL"}
        if action == "chat":
            return {"ok": True, "message": ""}
        return {"ok": False, "message": f"অজানা অ্যাকশন: {action}"}

    def execute_tasks(
        self,
        actions: List[Dict[str, Any]],
        confirm_callback: Optional[Callable[[str], bool]] = None,
    ) -> List[Dict[str, Any]]:
        """Run a list of actions (the method main.py always wanted)."""
        if confirm_callback is not None:
            previous, self.confirm_callback = self.confirm_callback, confirm_callback
        else:
            previous = None
        try:
            return [self.execute(a) for a in (actions or [])]
        finally:
            if confirm_callback is not None:
                self.confirm_callback = previous

    # -- implementations ---------------------------------------------------
    def _open_app(self, app: str) -> Dict[str, Any]:
        if not app:
            return {"ok": False, "message": "কোন অ্যাপ খুলব বুঝতে পারিনি।"}
        if app not in ALLOWED_APPS:
            if not self._confirm(f"'{app}' অ্যাপটি খুলতে চাও?"):
                return {"ok": False, "blocked": True,
                        "message": f"'{app}' অনুমোদিত তালিকায় নেই, অনুমতি ছাড়া খুললাম না।"}
        skill = self._skill(app)
        if skill is not None and hasattr(skill, "open"):
            try:
                if skill.open():
                    return {"ok": True, "message": f"{app} খুললাম।"}
            except Exception as exc:
                logger.info("Skill open failed for %s: %s", app, exc)
        if app in APP_URLS:
            webbrowser.open(APP_URLS[app])
            return {"ok": True, "message": f"{app} খুললাম।"}
        command = APP_COMMANDS.get(app)
        if command:
            import subprocess
            import sys

            try:
                if sys.platform.startswith("win"):
                    subprocess.Popen([command], shell=False)
                else:
                    subprocess.Popen([command.replace(".exe", "")], shell=False)
                return {"ok": True, "message": f"{app} খুললাম।"}
            except Exception as exc:
                return {"ok": False, "message": f"{app} খুলতে পারলাম না: {exc}"}
        return {"ok": False, "message": f"'{app}' খোলার উপায় জানা নেই।"}

    def _search(self, app: str, query: str) -> Dict[str, Any]:
        query = (query or "").strip()
        if not query:
            return self._open_app(app)
        skill = self._skill(app)
        if skill is not None and hasattr(skill, "search"):
            try:
                if skill.search(query):
                    return {"ok": True, "message": f"{app}-এ '{query}' খুঁজলাম।"}
            except Exception as exc:
                logger.info("Skill search failed: %s", exc)
        if app == "youtube":
            url = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
        else:
            url = f"https://www.google.com/search?q={quote_plus(query)}"
        webbrowser.open(url)
        return {"ok": True, "message": f"'{query}' খুঁজলাম।"}

    def _type_text(self, text: str, target: Optional[str]) -> Dict[str, Any]:
        try:
            from services.keyboard import KeyboardService

            ok = KeyboardService().type(text=text, target=target)
            return {"ok": bool(ok), "message": "লিখে দিলাম।" if ok else "লিখতে পারলাম না।"}
        except Exception as exc:
            return {"ok": False, "message": f"কীবোর্ড ব্যবহার করা যাচ্ছে না: {exc}"}

    def _close_window(self, target: Optional[str]) -> Dict[str, Any]:
        if not target:
            return {"ok": False, "message": "কোন উইন্ডো বন্ধ করব বুঝিনি।"}
        try:
            from services.window import WindowService

            ok = WindowService().close(target)
            return {"ok": bool(ok), "message": f"{target} বন্ধ করলাম।" if ok else "বন্ধ করতে পারলাম না।"}
        except Exception as exc:
            return {"ok": False, "message": f"উইন্ডো বন্ধ করা যাচ্ছে না: {exc}"}


# Singleton for convenience imports.
automation_engine = AutomationEngine()
