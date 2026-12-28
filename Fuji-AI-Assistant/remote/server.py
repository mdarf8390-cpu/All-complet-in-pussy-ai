"""Phone remote server for Ayesha -- control the PC from the phone.

What this is
------------
A tiny stdlib-only (``http.server``, threaded) LAN web server.  Arafat
opens the URL on his phone (same Wi-Fi), pairs once with the 6-digit PIN
shown on the PC, and then can talk/type to Ayesha, see status, and tap
quick actions (lock / sleep / shutdown / open app).  The page is an
installable PWA ("আয়েশা রিমোট"): manifest + service worker + icons are
served from ``remote/static/``.

Honest limits (read before promising anything)
----------------------------------------------
* If the PC is fully OFF, this server is off too -- nothing on the PC can
  hear "PC অন করো".  Turning a powered-off PC on needs Wake-on-LAN: a
  magic packet broadcast by a device that is *already on the LAN* (the
  phone on the same Wi-Fi using a WoL sender app, the router, or an
  always-on home device).  The remote page shows this PC's MAC address
  and step-by-step WoL instructions; the "PC অন" button can only confirm
  "PC already on" (if the page loaded, it is) or wake *another* machine.
* WoL must be enabled first: BIOS/UEFI "Wake on LAN" on, Windows Device
  Manager -> network adapter -> Power Management -> "Allow this device
  to wake the computer", and Fast Startup off.  Wired Ethernet is
  reliable; Wi-Fi wake from full shutdown often does not work at all.
* PWA install + service worker + microphone generally require a secure
  context (HTTPS or localhost).  On plain ``http://192.168.x.x`` Chrome
  may not offer "Install app", may not run the service worker, and may
  block the mic / Web Speech API.  Workarounds: "Add to Home screen"
  shortcut still works; text commands always work; for a proper install
  + voice, serve over HTTPS via Tailscale (below).
* This is plain HTTP on the LAN: the pairing token travels unencrypted
  on the home Wi-Fi.  Never port-forward this server to the internet.

Security model
--------------
* Binds ``0.0.0.0:8765`` by default so the phone on the LAN can reach
  it -- "LAN-only" is enforced by *not* exposing it beyond the router
  (no port forwarding) plus the token below.  Pass ``host="127.0.0.1"``
  to restrict to the PC itself.
* Pairing: the server generates a random 6-digit PIN (``pairing_pin``,
  shown on the PC by the coordinator/main).  ``POST /api/pair`` with the
  correct PIN returns a random token; the PIN then rotates, so a leaked
  PIN cannot pair a second phone.  Wrong PINs are rate-limited per IP:
  5 failures -> lockout (default 5 minutes, HTTP 429).
* Every other API call requires the token in the ``X-Ayesha-Token``
  header (or ``Authorization: Bearer ...``); missing/wrong -> 401.
  Only SHA-256 hashes of tokens are kept, in memory by default (so a
  restart means re-pairing) or in ``token_store`` file if the
  coordinator passes one.  No passwords are stored anywhere.
* Shared memory: ``/api/memory`` (token required) reads/writes the
  PC's one SQLite ``LongMemory`` -- what the phone dictates, the PC
  recalls, and vice versa.  The PWA queues commands/memories offline
  and syncs them when the PC is reachable again.
* Consequential commands keep Ayesha's own confirmation flow: a command
  that needs confirmation returns ``requires_confirmation`` + the
  pending description, and sending ``হ্যাঁ`` resolves it through
  ``assistant.process``.  Quick shutdown/sleep likewise refuse to run
  unless the request carries ``"confirm": true``.

Reaching it from outside home (optional, Tailscale)
---------------------------------------------------
Do NOT port-forward.  Instead: install Tailscale on the PC and phone,
sign both into the same tailnet, then open ``http://<pc-tailscale-ip>:
8765`` from anywhere -- traffic is encrypted and only your devices can
reach it.  ``tailscale serve`` can additionally put it behind HTTPS on
your ``*.ts.net`` name, which unlocks proper PWA install, the service
worker and phone microphone.  Note Tailscale does not magically wake a
powered-off PC: a WoL packet still has to be broadcast by something on
the home LAN (router WoL page, an always-on Raspberry Pi / old phone, or
a Tailscale subnet router at home relaying the broadcast).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import socket
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Optional
from urllib.parse import parse_qs, urlparse

from .wol import get_own_mac, normalize_mac, send_magic_packet

logger = logging.getLogger(__name__)

_STATIC = Path(__file__).resolve().parent / "static"
# Whitelisted static files only -- never serve arbitrary paths.
_STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/manifest.json": ("manifest.json", "application/manifest+json"),
    "/sw.js": ("sw.js", "application/javascript; charset=utf-8"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
}
_MAX_JSON_BYTES = 64 * 1024
_MAX_AUDIO_BYTES = 10 * 1024 * 1024
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_AUDIO_SUFFIX = {
    "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/wave": ".wav",
    "audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a",
    "audio/mpeg": ".mp3", "audio/flac": ".flac",
}


def _lan_ip() -> str:
    """Best-effort LAN IP of this PC (no packet is actually sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"


class RemoteServer:
    """Threaded phone-remote server.  ``start()`` is non-blocking.

    Parameters beyond the contract (all optional, mainly for tests and
    the coordinator): ``pin`` to fix the pairing PIN, ``lockout_seconds``
    / ``max_pin_failures`` for rate limiting, ``token_store`` path to
    persist hashed tokens across restarts, ``quick_handler(action,
    payload) -> dict`` to override quick-action execution, and
    ``stt_factory(path) -> str`` to override voice transcription.
    """

    def __init__(self, assistant=None, host: str = "0.0.0.0",
                 port: int = 8765, *, pin: Optional[str] = None,
                 lockout_seconds: float = 300,
                 max_pin_failures: int = 5,
                 token_store: Optional[str] = None,
                 quick_handler: Optional[Callable] = None,
                 stt_factory: Optional[Callable] = None,
                 memory=None):
        self.assistant = assistant
        self.host = host
        self.port = int(port)
        self._pin = self._clean_pin(pin) if pin else self._new_pin()
        self.lockout_seconds = float(lockout_seconds)
        self.max_pin_failures = int(max_pin_failures)
        self.token_store = token_store
        self.quick_handler = quick_handler
        self.stt_factory = stt_factory
        # Shared PC+phone memory: one SQLite LongMemory on the PC.
        # Inject the assistant's instance if possible; otherwise it is
        # resolved lazily (assistant.long_memory, else a default
        # LongMemory on the same default DB path the PC uses).
        self._memory = memory
        self._token_hashes = set()
        self._load_tokens()
        self._failures: Dict[str, Dict[str, float]] = {}
        self._lock = threading.Lock()          # pairing / tokens
        self._assistant_lock = threading.Lock()  # assistant is stateful
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------- PIN
    @staticmethod
    def _new_pin() -> str:
        return f"{secrets.randbelow(1_000_000):06d}"

    @staticmethod
    def _clean_pin(pin: Any) -> str:
        return str(pin or "").translate(_BN_DIGITS).strip()

    @property
    def pairing_pin(self) -> str:
        """Current 6-digit PIN -- show this on the PC for pairing."""
        return self._pin

    # ---------------------------------------------------------- tokens
    @staticmethod
    def _hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def _load_tokens(self) -> None:
        if not self.token_store:
            return
        try:
            data = json.loads(Path(self.token_store).read_text("utf-8"))
            self._token_hashes = {str(h) for h in data.get("token_hashes", [])}
        except Exception:
            self._token_hashes = set()

    def _save_tokens(self) -> None:
        if not self.token_store:
            return
        try:
            path = Path(self.token_store)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(
                {"token_hashes": sorted(self._token_hashes)}), "utf-8")
        except Exception as exc:  # pairing still works in-memory
            logger.warning("remote token store save failed: %s", exc)

    def _issue_token(self) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._token_hashes.add(self._hash(token))
            self._save_tokens()
        return token

    def check_token(self, token: Optional[str]) -> bool:
        if not token:
            return False
        digest = self._hash(str(token))
        with self._lock:
            hashes = list(self._token_hashes)
        return any(hmac.compare_digest(digest, h) for h in hashes)

    def revoke_all_tokens(self) -> None:
        """Unpair every phone (e.g. a phone is lost)."""
        with self._lock:
            self._token_hashes.clear()
            self._save_tokens()

    # --------------------------------------------------------- pairing
    def pair(self, pin: Any, client_ip: str = "") -> Dict[str, Any]:
        """Pairing logic (also used directly by tests).

        Returns a dict with ``status`` (HTTP code) plus ``ok`` and, on
        success, ``token``.  The PIN rotates after a successful pair.
        """
        now = time.monotonic()
        with self._lock:
            rec = self._failures.get(client_ip)
            if rec and rec.get("locked_until", 0) > now:
                return {"ok": False, "status": 429,
                        "message": "অনেকবার ভুল PIN দেওয়া হয়েছে। "
                                   "কিছুক্ষণ পরে আবার চেষ্টা করো।"}
            if rec and rec.get("locked_until", 0) and \
                    rec["locked_until"] <= now:
                self._failures.pop(client_ip, None)
                rec = None
            if hmac.compare_digest(self._clean_pin(pin), self._pin):
                self._failures.pop(client_ip, None)
                self._pin = self._new_pin()  # rotate: one PIN, one phone
                token = secrets.token_urlsafe(32)
                self._token_hashes.add(self._hash(token))
                self._save_tokens()
                return {"ok": True, "status": 200, "token": token,
                        "message": "পেয়ার হয়ে গেছে! এখন থেকে ফোন থেকে "
                                   "আয়েশাকে বলতে পারবে।"}
            count = int(rec["count"]) + 1 if rec else 1
            locked_until = (now + self.lockout_seconds
                            if count >= self.max_pin_failures else 0)
            self._failures[client_ip] = {"count": count,
                                         "locked_until": locked_until}
            if locked_until:
                return {"ok": False, "status": 429,
                        "message": "অনেকবার ভুল PIN দেওয়া হয়েছে। "
                                   "কিছুক্ষণ পরে আবার চেষ্টা করো।"}
            return {"ok": False, "status": 401,
                    "message": "PIN মেলেনি। PC-র স্ক্রিনে দেখানো "
                               "৬ সংখ্যার PIN টা দাও।"}

    # -------------------------------------------------------- lifecycle
    def start(self) -> str:
        """Start serving in a background thread; returns :meth:`url`."""
        if self._httpd is not None:
            return self.url()
        handler = _make_handler(self)
        self._httpd = ThreadingHTTPServer((self.host, self.port), handler)
        self._httpd.daemon_threads = True
        self.port = int(self._httpd.server_address[1])  # ephemeral port
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="ayesha-remote",
            daemon=True)
        self._thread.start()
        logger.info("Ayesha phone remote at %s (PIN on PC screen)",
                    self.url())
        return self.url()

    def stop(self) -> None:
        if self._httpd is None:
            return
        httpd, self._httpd = self._httpd, None
        httpd.shutdown()
        httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    @property
    def running(self) -> bool:
        return self._httpd is not None

    def url(self) -> str:
        """LAN URL to open on the phone, e.g. http://192.168.1.5:8765/"""
        host = self.host if self.host not in ("0.0.0.0", "::", "") \
            else _lan_ip()
        return f"http://{host}:{self.port}/"

    def qr_text(self) -> str:
        """Text to encode in a QR code (the LAN URL)."""
        return self.url()

    def make_qr_png(self, path: str) -> Dict[str, Any]:
        """Write a QR PNG of :meth:`url` if the ``qrcode`` lib exists."""
        try:
            import qrcode  # optional dependency
        except ImportError:
            return {"ok": False,
                    "message": "qrcode লাইব্রেরি নেই (pip install qrcode)। "
                               f"ফোনে এই ঠিকানাটা লেখো: {self.url()}"}
        try:
            qrcode.make(self.url()).save(path)
        except Exception as exc:
            return {"ok": False, "message": f"QR বানানো গেল না: {exc}"}
        return {"ok": True, "path": str(path), "url": self.url(),
                "message": "QR তৈরি। ফোনের ক্যামেরা দিয়ে স্ক্যান করো।"}

    # ---------------------------------------------------------- status
    def status(self) -> Dict[str, Any]:
        pending = self._pending_description()
        current = getattr(self.assistant, "current_task", None) \
            if self.assistant is not None else None
        return {
            "ok": True,
            "online": True,
            "ayesha": self.assistant is not None,
            "ayesha_name": "আয়েশা",
            "current_task": current or pending,
            "pending": pending,
            "requires_confirmation": pending is not None,
            "mac": get_own_mac(),
            "wol": {
                "mac": get_own_mac(),
                "note": "PC পুরোপুরি বন্ধ থাকলে এই পেজ খুলবে না। তখন "
                        "একই Wi-Fi-তে ফোনের Wake-on-LAN অ্যাপে এই MAC "
                        "address বসিয়ে Wake চাপতে হবে।",
            },
        }

    def _pending_description(self) -> Optional[str]:
        pending = getattr(self.assistant, "_pending", None)
        if pending:
            try:
                return str(pending[0])
            except Exception:
                return None
        return None

    # --------------------------------------------------------- command
    def run_command(self, text: str) -> Dict[str, Any]:
        """Send one utterance through ``assistant.process``.

        The assistant's GUI confirm callback is temporarily disabled so
        consequential actions use the pending হ্যাঁ/না flow on the phone
        instead of popping a dialog on the PC.
        """
        text = str(text or "").strip()
        if not text:
            return {"ok": False, "status": 400, "reply": "কিছু বলো, "
                    "আমি শুনছি।", "requires_confirmation": False}
        if self.assistant is None:
            return {"ok": False, "status": 503,
                    "reply": "আয়েশা এখনো তৈরি নয় (assistant সংযুক্ত নেই)।",
                    "requires_confirmation": False}
        with self._assistant_lock:
            had_callback = hasattr(self.assistant, "confirm_callback")
            saved = getattr(self.assistant, "confirm_callback", None)
            if had_callback:
                self.assistant.confirm_callback = None
            try:
                try:
                    result = self.assistant.process(
                        text, confirm_callback=None)
                except TypeError:  # assistant with process(text) only
                    result = self.assistant.process(text)
            except Exception as exc:
                logger.exception("remote command failed")
                return {"ok": False, "status": 500,
                        "reply": f"দুঃখিত, কাজটা করতে গিয়ে সমস্যা হলো: {exc}",
                        "requires_confirmation": False}
            finally:
                if had_callback:
                    self.assistant.confirm_callback = saved
            if not isinstance(result, dict):
                result = {"reply": str(result)}
            pending = self._pending_description()
            requires = bool(result.get("requires_confirmation")) \
                or pending is not None
            return {
                "ok": True, "status": 200,
                "reply": str(result.get("reply") or "হয়ে গেছে।"),
                "intent": result.get("intent"),
                "emotion": result.get("emotion"),
                "actions": result.get("actions") or [],
                "requires_confirmation": requires,
                "pending": pending if requires else None,
                "description": (pending or result.get("goal"))
                if requires else None,
            }

    # ----------------------------------------------------------- quick
    def run_quick(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        action = str((payload or {}).get("action") or "").strip().lower()
        if action not in ("shutdown", "sleep", "lock", "wake", "open_app"):
            return {"ok": False, "status": 400,
                    "message": "এই quick action টা চিনি না।"}
        descriptions = {"shutdown": "কম্পিউটার বন্ধ করা",
                        "sleep": "কম্পিউটার ঘুম পাড়ানো"}
        if action in descriptions and payload.get("confirm") is not True:
            return {"ok": False, "status": 409, "blocked": True,
                    "requires_confirmation": True,
                    "pending": descriptions[action],
                    "description": descriptions[action],
                    "message": f"{descriptions[action]} — সত্যিই করবো? "
                               "নিশ্চিত করতে আবার চাপো।"}
        if self.quick_handler is not None:
            try:
                result = self.quick_handler(action, payload) or {}
            except Exception as exc:
                result = {"ok": False, "message": f"কাজটা হলো না: {exc}"}
            result.setdefault("status", 200 if result.get("ok") else 500)
            return result
        try:
            if action == "lock":
                from system.pc_control import lock_screen
                result = lock_screen()
            elif action == "shutdown":
                from system.pc_control import shutdown
                result = shutdown(confirm_callback=lambda _msg: True)
            elif action == "sleep":
                from system.pc_control import sleep
                result = sleep(confirm_callback=lambda _msg: True)
            elif action == "open_app":
                app = str(payload.get("app") or "").strip()
                if not app:
                    return {"ok": False, "status": 400,
                            "message": "কোন অ্যাপ খুলবো, নামটা দাও।"}
                from automation.pc_commands import execute_pc_command
                result = execute_pc_command(
                    {"action": "open_app", "params": {"app": app},
                     "consequential": False,
                     "description_bn": f"{app} খুলবো"}, confirmed=False)
            else:  # wake
                result = self._wake(payload)
        except Exception as exc:
            logger.exception("remote quick action failed")
            result = {"ok": False, "message": f"কাজটা হলো না: {exc}"}
        result = dict(result)
        result.setdefault("status", 200 if result.get("ok") else 500)
        return result

    def _wake(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        mac = str(payload.get("mac") or "").strip()
        if not mac:
            return {"ok": True, "already_on": True, "mac": get_own_mac(),
                    "message": "PC তো অনই আছে — এই পেজটা খুলেছে মানেই "
                               "PC চলছে। PC বন্ধ থাকলে একই Wi-Fi-তে "
                               "ফোনের Wake-on-LAN অ্যাপে এই MAC বসিয়ে "
                               f"Wake চাপো: {get_own_mac()}"}
        try:
            if normalize_mac(mac) == normalize_mac(get_own_mac()):
                return {"ok": True, "already_on": True, "mac": mac,
                        "message": "এটা এই PC-রই MAC, আর PC অন আছে।"}
        except ValueError as exc:
            return {"ok": False, "message": str(exc)}
        return send_magic_packet(
            mac, broadcast=str(payload.get("broadcast")
                               or "255.255.255.255"))

    # ---------------------------------------------------------- memory
    def _resolve_memory(self):
        if self._memory is None:
            assistant_memory = getattr(self.assistant, "long_memory", None) \
                if self.assistant is not None else None
            if assistant_memory is not None:
                self._memory = assistant_memory
            else:
                from core.long_memory import LongMemory
                self._memory = LongMemory()
        return self._memory

    def memory_remember(self, text: str, kind: str = "fact",
                        tags=None) -> Dict[str, Any]:
        """Remember from the phone into the PC's shared LongMemory."""
        text = str(text or "").strip()
        if not text:
            return {"ok": False, "status": 400,
                    "message": "কী মনে রাখবো, সেটা বলো।"}
        try:
            memory = self._resolve_memory()
            try:
                result = memory.remember(text, kind=kind or "fact",
                                         tags=tags or [],
                                         source="phone")
            except TypeError:  # minimal fake/older memory object
                result = memory.remember(text)
        except Exception as exc:
            logger.exception("remote memory remember failed")
            return {"ok": False, "status": 500,
                    "message": f"মনে রাখতে পারলাম না: {exc}"}
        result = dict(result or {})
        result.setdefault("ok", True)
        result["status"] = 200 if result["ok"] else 400
        return result

    def memory_recall(self, query: str, limit: int = 5) -> Dict[str, Any]:
        query = str(query or "").strip()
        if not query:
            return {"ok": False, "status": 400, "results": [],
                    "message": "কী খুঁজবো, সেটা বলো।"}
        try:
            results = self._resolve_memory().recall(
                query, limit=max(1, min(50, int(limit))))
        except Exception as exc:
            logger.exception("remote memory recall failed")
            return {"ok": False, "status": 500, "results": [],
                    "message": f"খুঁজতে পারলাম না: {exc}"}
        return {"ok": True, "status": 200, "query": query,
                "results": results,
                "message": (f"{len(results)}টা মনে পড়ল।" if results
                            else "এটা নিয়ে কিছু মনে নেই।")}

    def memory_list(self, limit: int = 20,
                    kind: Optional[str] = None) -> Dict[str, Any]:
        try:
            results = self._resolve_memory().list_memories(
                kind=kind or None,
                limit=max(1, min(50, int(limit))))
        except Exception as exc:
            logger.exception("remote memory list failed")
            return {"ok": False, "status": 500, "results": [],
                    "message": f"তালিকা আনতে পারলাম না: {exc}"}
        return {"ok": True, "status": 200, "results": results,
                "count": len(results)}

    # ----------------------------------------------------------- voice
    def run_voice_audio(self, audio: bytes,
                        content_type: str = "") -> Dict[str, Any]:
        """Transcribe uploaded audio (offline STT) then run it."""
        if not audio:
            return {"ok": False, "status": 400,
                    "reply": "কোনো অডিও পাইনি, আবার বলো।"}
        suffix = _AUDIO_SUFFIX.get(
            content_type.split(";")[0].strip().lower(), ".webm")
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(
                    suffix=suffix, delete=False) as fh:
                fh.write(audio)
                tmp = fh.name
            transcript = self._transcribe(tmp)
        except Exception as exc:
            return {"ok": False, "status": 503, "transcript": "",
                    "reply": "ফোনের অডিও থেকে লেখা বানাতে পারলাম না। "
                             f"({exc}) টেক্সটে লিখে পাঠাও, অথবা PC-তে "
                             "অফলাইন STT বসাও: pip install faster-whisper"}
        finally:
            if tmp:
                Path(tmp).unlink(missing_ok=True)
        transcript = str(transcript or "").strip()
        if not transcript:
            return {"ok": False, "status": 200, "transcript": "",
                    "reply": "শুনতে পাইনি, আরেকবার স্পষ্ট করে বলো।"}
        result = self.run_command(transcript)
        result["transcript"] = transcript
        return result

    def _transcribe(self, path: str) -> str:
        if self.stt_factory is not None:
            produced = self.stt_factory(path)
            if isinstance(produced, str):
                return produced
            return produced.transcribe_audio_file(path)
        # Offline engine: phone audio must not silently go to a cloud STT.
        from voice.stt import SpeechToText
        return SpeechToText(engine="offline").transcribe_audio_file(path)


def _make_handler(server: RemoteServer):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "AyeshaRemote/1.0"

        # Never log headers/bodies: they may carry PINs and tokens.
        def log_message(self, fmt, *args):  # noqa: A003
            logger.debug("remote %s %s", self.command, self.path)

        # ------------------------------------------------------ helpers
        def _send(self, status: int, body: bytes, content_type: str):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, payload: Dict[str, Any]):
            self._send(status, json.dumps(payload, ensure_ascii=False)
                       .encode("utf-8"), "application/json; charset=utf-8")

        def _read_body(self, limit: int) -> Optional[bytes]:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0:
                return b""
            if length > limit:
                self._json(413, {"ok": False,
                                 "message": "অনুরোধটা অনেক বড়।"})
                return None
            return self.rfile.read(length)

        def _read_json(self) -> Optional[Dict[str, Any]]:
            raw = self._read_body(_MAX_JSON_BYTES)
            if raw is None:
                return None
            if not raw:
                return {}
            try:
                data = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._json(400, {"ok": False,
                                 "message": "JSON বুঝতে পারিনি।"})
                return None
            return data if isinstance(data, dict) else {}

        def _authorized(self) -> bool:
            token = self.headers.get("X-Ayesha-Token") or ""
            if not token:
                auth = self.headers.get("Authorization") or ""
                if auth.lower().startswith("bearer "):
                    token = auth[7:].strip()
            if server.check_token(token):
                return True
            self._json(401, {"ok": False,
                             "message": "আগে PIN দিয়ে পেয়ার করো।"})
            return False

        # ---------------------------------------------------------- GET
        def do_GET(self):
            path = urlparse(self.path).path
            if path in _STATIC_FILES:
                name, mime = _STATIC_FILES[path]
                try:
                    body = (_STATIC / name).read_bytes()
                except OSError:
                    return self._json(404, {"ok": False,
                                            "message": "ফাইলটা পাইনি।"})
                return self._send(200, body, mime)
            if path == "/api/status":
                if self._authorized():
                    return self._json(200, server.status())
                return
            if path in ("/api/memory", "/api/memory/list"):
                if not self._authorized():
                    return
                query = parse_qs(urlparse(self.path).query)
                try:
                    limit = int((query.get("limit") or [20])[0])
                except ValueError:
                    limit = 20
                if path == "/api/memory/list":
                    result = server.memory_list(
                        limit=limit,
                        kind=(query.get("kind") or [None])[0])
                else:
                    result = server.memory_recall(
                        (query.get("q") or [""])[0],
                        limit=limit if "limit" in query else 5)
                return self._json(int(result.pop("status", 200)), result)
            return self._json(404, {"ok": False,
                                    "message": "এই ঠিকানাটা নেই।"})

        do_HEAD = do_GET

        # --------------------------------------------------------- POST
        def do_POST(self):
            path = urlparse(self.path).path
            if path == "/api/pair":
                data = self._read_json()
                if data is None:
                    return
                result = server.pair(data.get("pin"),
                                     self.client_address[0])
                return self._json(int(result.pop("status", 200)), result)
            if path not in ("/api/command", "/api/quick", "/api/voice",
                        "/api/memory"):
                return self._json(404, {"ok": False,
                                        "message": "এই ঠিকানাটা নেই।"})
            if not self._authorized():
                # Drain nothing: connection closes after 401 response.
                self.close_connection = True
                return
            if path == "/api/command":
                data = self._read_json()
                if data is None:
                    return
                result = server.run_command(data.get("text") or "")
                return self._json(int(result.pop("status", 200)), result)
            if path == "/api/memory":
                data = self._read_json()
                if data is None:
                    return
                result = server.memory_remember(
                    data.get("text") or "", kind=data.get("kind") or "fact",
                    tags=data.get("tags") or [])
                return self._json(int(result.pop("status", 200)), result)
            if path == "/api/quick":
                data = self._read_json()
                if data is None:
                    return
                result = server.run_quick(data)
                return self._json(int(result.pop("status", 200)), result)
            return self._voice()

        def _voice(self):
            content_type = (self.headers.get("Content-Type") or "").lower()
            if "application/json" in content_type:
                data = self._read_json()
                if data is None:
                    return
                transcript = str(data.get("transcript") or "").strip()
                if transcript:
                    # Phone Web Speech API already transcribed it.
                    result = server.run_command(transcript)
                    result["transcript"] = transcript
                    return self._json(int(result.pop("status", 200)),
                                      result)
                encoded = data.get("audio_base64") or ""
                if encoded:
                    try:
                        audio = base64.b64decode(encoded, validate=True)
                    except Exception:
                        return self._json(400, {"ok": False, "reply":
                                                "অডিওটা বুঝতে পারিনি।"})
                    if len(audio) > _MAX_AUDIO_BYTES:
                        return self._json(413, {"ok": False,
                                                "message": "অডিও অনেক বড়।"})
                    result = server.run_voice_audio(
                        audio, str(data.get("content_type") or ""))
                    return self._json(int(result.pop("status", 200)),
                                      result)
                return self._json(400, {"ok": False,
                                        "reply": "কিছু শুনতে পাইনি।"})
            audio = self._read_body(_MAX_AUDIO_BYTES)
            if audio is None:
                return
            result = server.run_voice_audio(audio, content_type)
            return self._json(int(result.pop("status", 200)), result)

    return Handler


__all__ = ["RemoteServer"]
