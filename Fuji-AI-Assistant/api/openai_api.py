"""OpenAI chat client (optional cloud brain).

The key is read from the ``OPENAI_API_KEY`` environment variable only —
never hardcode it.  Without a key every call returns a clear Bengali
explanation instead of a fake answer (same contract as
``plugins/openai_plugin.py``).  Model: ``OPENAI_MODEL`` env, default
``gpt-4o-mini``.  Uses ``requests`` when present, else stdlib urllib.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.request
from typing import Any, Dict, List, Optional, Union

logger = logging.getLogger(__name__)

try:
    import requests as _requests
except Exception:  # pragma: no cover
    _requests = None

API_URL = "https://api.openai.com/v1/chat/completions"
NO_KEY_MESSAGE_BN = (
    "OpenAI ব্যবহার করতে OPENAI_API_KEY environment variable-এ আপনার "
    "API key বসাতে হবে। এখনো কোনো key দেওয়া হয়নি, তাই OpenAI দিয়ে "
    "উত্তর দিতে পারছি না — স্থানীয় Ollama মডেল ব্যবহার করা যাবে।"
)


class OpenAIAPI:
    def __init__(self, api_key: Optional[str] = None,
                 model: Optional[str] = None, timeout: float = 60.0):
        self.api_key = api_key if api_key is not None else os.environ.get(
            "OPENAI_API_KEY", "")
        self.model = model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
        self.timeout = float(timeout)

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def chat(self, messages: Union[str, List[Dict[str, str]]],
             system: str = "", model: Optional[str] = None) -> Dict[str, Any]:
        """``{ok, text}`` on success; ``{ok: False, message_bn, ...}``
        when the key is missing or the request fails. Never raises."""
        if not self.api_key:
            return {"ok": False, "text": "", "error": "missing_api_key",
                    "message_bn": NO_KEY_MESSAGE_BN}
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]
        if system:
            messages = [{"role": "system", "content": system}] + list(messages)
        payload = {"model": model or self.model, "messages": messages}
        headers = {"Authorization": f"Bearer {self.api_key}",
                   "Content-Type": "application/json"}
        try:
            if _requests is not None:
                resp = _requests.post(API_URL, headers=headers, json=payload,
                                      timeout=self.timeout)
                resp.raise_for_status()
                data = resp.json()
            else:
                req = urllib.request.Request(
                    API_URL, data=json.dumps(payload).encode("utf-8"),
                    headers=headers, method="POST")
                with urllib.request.urlopen(req,
                                            timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            text = data["choices"][0]["message"]["content"].strip()
            return {"ok": True, "text": text}
        except Exception as exc:
            logger.info("OpenAI request failed: %s", exc)
            return {"ok": False, "text": "", "error": str(exc),
                    "message_bn": f"দুঃখিত, OpenAI-এর সাথে যোগাযোগ করা যাচ্ছে না ({exc})।"}

    def generate(self, prompt: str, system: str = "") -> Dict[str, Any]:
        return self.chat(prompt, system=system)


openai_api = OpenAIAPI()

__all__ = ["OpenAIAPI", "openai_api", "NO_KEY_MESSAGE_BN", "API_URL"]
