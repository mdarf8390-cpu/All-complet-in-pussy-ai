"""Qwen plugin — local Ollama দিয়ে উত্তর আনে (default plugin)।

Config (env):
    AYESHA_OLLAMA_URL    default http://127.0.0.1:11434
    AYESHA_OLLAMA_MODEL  default qwen3:1.7b
"""

import os

import requests


class QwenPlugin:
    def __init__(self, model=None, base_url=None):
        self.model = model or os.environ.get("AYESHA_OLLAMA_MODEL", "qwen3:1.7b")
        self.base_url = (base_url or os.environ.get(
            "AYESHA_OLLAMA_URL", "http://127.0.0.1:11434")).rstrip("/")

    def generate(self, prompt: str) -> str:
        try:
            resp = requests.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "options": {"temperature": 0.7, "num_predict": 300},
                },
                timeout=120,
            )
            resp.raise_for_status()
            return resp.json()["message"]["content"]
        except Exception as exc:
            return (f"দুঃখিত, Ollama-র সাথে যোগাযোগ করা যাচ্ছে না ({exc})। "
                    f"Ollama চালু আছে কিনা আর `ollama pull {self.model}` "
                    "করা আছে কিনা দেখুন।")
