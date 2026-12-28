"""Async Ollama client using only the standard library (no httpx needed).

Canonical brain is core.brain; this client remains for ai/ package
compatibility and now uses the same central config/model.
"""
import asyncio
import json
import urllib.request
from dataclasses import dataclass

try:
    import config
    _BASE = config.OLLAMA_URL.rstrip("/")
    _MODEL = config.MODEL_NAME
except Exception:
    _BASE = "http://127.0.0.1:11434"
    _MODEL = "qwen3:1.7b"


@dataclass
class OllamaResponse:
    success: bool = False
    text: str = ""
    error: str = ""


class OllamaClient:
    def __init__(self, model: str = None, base_url: str = None):
        self.url = (base_url or _BASE).rstrip("/") + "/api/generate"
        self.model = model or _MODEL

    def _post(self, payload: dict) -> dict:
        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))

    async def generate(self, prompt: str, system_prompt: str = "") -> OllamaResponse:
        payload = {
            "model": self.model,
            "prompt": prompt,
            "system": system_prompt,
            "stream": False,
        }
        try:
            data = await asyncio.to_thread(self._post, payload)
            return OllamaResponse(success=True, text=data.get("response", ""))
        except Exception as exc:
            return OllamaResponse(success=False, error=str(exc))
