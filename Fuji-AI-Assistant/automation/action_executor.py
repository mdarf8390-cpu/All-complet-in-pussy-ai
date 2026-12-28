"""Backward-compatible action executor.

Historically main.py called ``action_executor.execute_tasks(actions)``
which did not exist. This module now delegates to the real
:class:`automation.engine.AutomationEngine`, including its safety
confirmation gate. No arbitrary shell commands are ever run.
"""

from __future__ import annotations

import logging
import webbrowser
from typing import Any, Callable, Dict, List, Optional

from automation.engine import AutomationEngine

logger = logging.getLogger(__name__)


class ActionExecutor:
    def __init__(self, confirm_callback: Optional[Callable[[str], bool]] = None):
        self.engine = AutomationEngine(confirm_callback=confirm_callback)
        self.registry: Dict[str, Callable] = {
            "open_youtube": lambda q="": self.engine.execute(
                {"action": "search", "app": "youtube", "query": q or ""}),
            "open_google": lambda q="": self.engine.execute(
                {"action": "search", "app": "google", "query": q or ""}),
            "open_browser": self._open_web,
            "web": self._open_web,
        }

    def execute(self, action, params: Any = None):
        """Accept either an action dict or (name, params)."""
        if isinstance(action, dict):
            return self.engine.execute(action)
        if action in self.registry:
            return self.registry[action](params)
        return self.engine.execute({"action": action, "params": params})

    def execute_tasks(self, actions: List[Dict[str, Any]], confirm_callback=None):
        return self.engine.execute_tasks(actions, confirm_callback=confirm_callback)

    def _open_web(self, url: str):
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            webbrowser.open(url)
            return {"ok": True, "message": f"খুললাম: {url}"}
        return {"ok": False, "message": "অবৈধ URL"}

    def _system_cmd(self, cmd: str):
        # Deliberately not implemented: arbitrary shell is unsafe.
        logger.warning("Blocked system command request: %r", cmd)
        return {"ok": False, "blocked": True,
                "message": "নিরাপত্তার জন্য সিস্টেম কমান্ড চালানো বন্ধ আছে।"}


action_executor = ActionExecutor()
