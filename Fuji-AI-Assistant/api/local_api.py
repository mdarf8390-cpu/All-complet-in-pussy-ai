"""Local HTTP API for Ayesha (stdlib only, localhost by default).

Endpoints::

    GET  /health          -> {"ok": true, "assistant": "Ayesha", ...}
    POST /chat {"text": "কেমন আছো?"} -> core.assistant process() result
                                         {"ok": true, "reply": ..., ...}

Run it with ``python -m api.local_api`` or ``run(port=8765)``.
Coordinator wiring suggestion: ``main.py --api`` -> ``api.local_api.run()``.

Safety: binds to 127.0.0.1 unless a host is passed explicitly, caps the
request body, and the assistant itself still blocks dangerous actions
without a confirmation callback (none is provided over HTTP, so they
stay blocked).
"""

from __future__ import annotations

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_BODY_BYTES = 64 * 1024


def handle_health() -> Dict[str, Any]:
    """Pure health payload (testable without binding a port)."""
    return {"ok": True, "assistant": "Ayesha", "service": "ayesha-local-api"}


def _default_assistant():
    from core.assistant import assistant
    return assistant


def handle_chat(payload: Any, assistant=None) -> Tuple[int, Dict[str, Any]]:
    """Pure ``POST /chat`` logic: returns ``(http_status, json_dict)``."""
    if not isinstance(payload, dict):
        return 400, {"ok": False, "error": "JSON object expected",
                     "message_bn": "JSON আকারে {\"text\": \"...\"} পাঠাও।"}
    text = str(payload.get("text") or "").strip()
    if not text:
        return 400, {"ok": False, "error": "missing 'text'",
                     "message_bn": "কিছু লিখে পাঠাও, আমি শুনছি।"}
    try:
        result = (assistant or _default_assistant()).process(text)
    except Exception as exc:
        logger.exception("local API chat failed")
        return 500, {"ok": False, "error": str(exc),
                     "message_bn": "দুঃখিত, ভেতরে একটা সমস্যা হয়েছে।"}
    return 200, {"ok": True, **result}


def make_handler(assistant=None):
    """Build a request-handler class bound to *assistant* (injectable
    for tests; ``None`` = the shared ``core.assistant.assistant``)."""

    class AyeshaAPIHandler(BaseHTTPRequestHandler):
        server_version = "AyeshaLocalAPI/1.0"

        def log_message(self, fmt, *args):  # keep console quiet
            logger.debug("%s - %s", self.address_string(), fmt % args)

        def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802 - http.server naming
            if self.path.rstrip("/") in ("", "/health"):
                self._send_json(200, handle_health())
            else:
                self._send_json(404, {"ok": False, "error": "not found"})

        def do_POST(self):  # noqa: N802
            if self.path.rstrip("/") != "/chat":
                self._send_json(404, {"ok": False, "error": "not found"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_BODY_BYTES:
                self._send_json(400, {"ok": False,
                                      "error": "invalid or oversized body"})
                return
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send_json(400, {"ok": False, "error": "invalid JSON"})
                return
            status, result = handle_chat(payload, assistant=assistant)
            self._send_json(status, result)

    return AyeshaAPIHandler


def create_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
                  assistant=None) -> ThreadingHTTPServer:
    """Create (but do not start) the server. ``port=0`` = ephemeral."""
    return ThreadingHTTPServer((host, int(port)), make_handler(assistant))


def run(port: int = DEFAULT_PORT, host: str = DEFAULT_HOST,
        assistant=None) -> None:
    """Serve forever on *host*:*port* (localhost only by default)."""
    server = create_server(host=host, port=port, assistant=assistant)
    bound_host, bound_port = server.server_address[:2]
    print(f"Ayesha local API: http://{bound_host}:{bound_port} "
          f"(GET /health, POST /chat) — Ctrl+C to stop")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    import os
    run(port=int(os.environ.get("AYESHA_API_PORT", DEFAULT_PORT)),
        host=os.environ.get("AYESHA_API_HOST", DEFAULT_HOST))

__all__ = ["handle_health", "handle_chat", "make_handler",
           "create_server", "run", "DEFAULT_HOST", "DEFAULT_PORT"]
