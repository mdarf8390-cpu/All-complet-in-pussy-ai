"""Ayesha API clients: Ollama, OpenAI (optional) and the local HTTP API.

Imports are lazy for ``local_api`` helpers so ``import api`` never binds
a port or touches the network.
"""

from api.ollama_api import OllamaAPI, ollama_api
from api.openai_api import OpenAIAPI, openai_api

__all__ = ["OllamaAPI", "ollama_api", "OpenAIAPI", "openai_api",
           "run_local_api"]


def run_local_api(port: int = 8765, host: str = "127.0.0.1") -> None:
    """Start the localhost HTTP API (see api/local_api.py)."""
    from api.local_api import run
    run(port=port, host=host)
