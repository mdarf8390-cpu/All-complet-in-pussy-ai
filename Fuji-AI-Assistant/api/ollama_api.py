"""Ollama HTTP client (chat / generate / tags).

Config comes from the environment, matching ``config.py``:
``AYESHA_OLLAMA_URL`` (default ``http://127.0.0.1:11434``) and
``AYESHA_OLLAMA_MODEL`` (default ``qwen3:1.7b``; ``AYESHA_MODEL`` is
also honoured).  Uses ``requests`` when installed, otherwise stdlib
``urllib``.  Every method returns a dict and never raises for network
problems, so callers can show a graceful Bengali message::

    client = OllamaAPI()
    result = client.chat("কেমন আছো?")
    reply = result["text"] if result["ok"] else result["message_bn"]
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Union

logger = logging.getLogger(__name__)

try:
    import requests as _requests
except Exception:  # pragma: no cover - requests is a core dependency
    _requests = None

OFFLINE_MESSAGE_BN = (
    "দুঃখিত, Ollama-র সাথে যোগাযোগ করা যাচ্ছে না। "
    "Ollama চালু আছে কিনা দেখো (সাধারণত http://127.0.0.1:11434)।"
)


def _default_url() -> str:
    try:
        import config
        return config.OLLAMA_URL
    except Exception:
        return os.environ.get("AYESHA_OLLAMA_URL", "http://127.0.0.1:11434")


def _default_model() -> str:
    try:
        import config
        return config.MODEL_NAME
    except Exception:
        return (os.environ.get("AYESHA_OLLAMA_MODEL")
                or os.environ.get("AYESHA_MODEL", "qwen3:1.7b"))


class OllamaAPI:
    def __init__(self, base_url: Optional[str] = None,
                 model: Optional[str] = None, timeout: float = 60.0):
        self.base_url = (base_url or _default_url()).rstrip("/")
        self.model = model or _default_model()
        self.timeout = float(timeout)

    # -- transport ---------------------------------------------------------
    def _request(self, method: str, path: str,
                 payload: Optional[dict] = None) -> Dict[str, Any]:
        url = self.base_url + path
        try:
            if _requests is not None:
                resp = _requests.request(method, url, json=payload,
                                         timeout=self.timeout)
                resp.raise_for_status()
                return {"ok": True, "data": resp.json()}
            data = (json.dumps(payload).encode("utf-8")
                    if payload is not None else None)
            req = urllib.request.Request(
                url, data=data, method=method,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return {"ok": True,
                        "data": json.loads(resp.read().decode("utf-8"))}
        except Exception as exc:
            logger.info("Ollama %s %s failed: %s", method, path, exc)
            return {"ok": False, "error": str(exc),
                    "message_bn": OFFLINE_MESSAGE_BN}

    # -- public API --------------------------------------------------------
    def tags(self) -> Dict[str, Any]:
        """List locally installed models: ``{ok, models: [name, ...]}``."""
        result = self._request("GET", "/api/tags")
        if not result["ok"]:
            return {**result, "models": []}
        models = [m.get("name", "") for m in result["data"].get("models", [])]
        return {"ok": True, "models": [m for m in models if m]}

    def is_available(self) -> bool:
        return bool(self.tags()["ok"])

    ping = is_available

    def generate(self, prompt: str, system: str = "",
                 model: Optional[str] = None) -> Dict[str, Any]:
        """Single-prompt completion: ``{ok, text}`` or ``{ok: False, ...}``."""
        result = self._request("POST", "/api/generate", {
            "model": model or self.model,
            "prompt": prompt,
            "system": system,
            "stream": False,
        })
        if not result["ok"]:
            return {**result, "text": ""}
        return {"ok": True, "text": result["data"].get("response", "").strip()}

    def chat(self, messages: Union[str, List[Dict[str, str]]],
             system: str = "", model: Optional[str] = None) -> Dict[str, Any]:
        """Chat completion. *messages* may be a plain string or a list of
        ``{"role": ..., "content": ...}`` dicts."""
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]
        if system:
            messages = [{"role": "system", "content": system}] + list(messages)
        result = self._request("POST", "/api/chat", {
            "model": model or self.model,
            "messages": messages,
            "stream": False,
        })
        if not result["ok"]:
            return {**result, "text": ""}
        message = result["data"].get("message") or {}
        return {"ok": True, "text": (message.get("content") or "").strip()}


# Convenience singleton (construction does no network I/O).
ollama_api = OllamaAPI()

__all__ = ["OllamaAPI", "ollama_api", "OFFLINE_MESSAGE_BN"]
