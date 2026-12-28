"""True-3D (VRM) avatar for Ayesha — optional alternative to the 2D sprite.

The 2D sprite (``ui.floating_avatar.FloatingAvatar``) stays the default.
This module is only used when the coordinator/user opts in (e.g.
``AYESHA_AVATAR_3D=1``) *and* a ``.vrm`` model file exists — see
``assets/models/README.md`` for how to make one free in VRoid Studio.

How it works
------------
* A tiny HTTP server on ``127.0.0.1`` (ephemeral port unless ``port=`` is
  given) serves three things and nothing else:

    - ``/`` / ``/viewer.html``  the three.js + three-vrm viewer page
    - ``/model.vrm``            the user's model file
    - ``/state``                JSON snapshot of emotion/talking/mouth

* The page is opened in a transparent, always-on-top, frameless window if
  ``pywebview`` is installed (``pip install pywebview``); otherwise it opens
  in the default browser. Either way it works.
* State sync is belt-and-braces: the viewer polls ``/state`` every 150 ms
  (works in a plain browser tab), and when a pywebview window exists we
  *also* push each change immediately via ``evaluate_js``.

API mirrors the sprite avatar so call sites can swap classes::

    avatar = VRMAvatar(size=360)          # parent=... accepted, ignored
    ok, reason = avatar.is_available()
    if ok:
        avatar.show()
        avatar.set_emotion("happy")       # str or an Enum with .value
        avatar.start_talking()
        avatar.set_mouth_open(0.6)        # 0..1 lip-sync
        avatar.stop_talking()
        avatar.dance()                    # movement, mirrors 2D sprite
        avatar.run_to() / avatar.walk_to(-0.5, 0) / avatar.move_to("left")
        avatar.jump() / avatar.spin() / avatar.sit() / avatar.sleep()
        avatar.stop_moving()
        avatar.hide() / avatar.toggle()
        avatar.destroy()

Importing this module is headless-safe: stdlib only, ``pywebview`` is
imported lazily inside :meth:`VRMAvatar.show`.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import quote, urlparse

logger = logging.getLogger(__name__)

#: Environment variable pointing at a .vrm file (overrides the default path).
MODEL_ENV_VAR = "AYESHA_VRM_MODEL"

_REPO_ROOT = Path(__file__).resolve().parents[2]
_VIEWER_PATH = Path(__file__).resolve().parent / "viewer.html"
_DEFAULT_MODEL = _REPO_ROOT / "assets" / "models" / "ayesha.vrm"

#: Emotions the viewer knows how to express (unknown names -> "neutral").
EMOTIONS = (
    "neutral", "happy", "sad", "angry",
    "excited", "thinking", "confused", "love", "pain",
)

#: Movement kinds the viewer animates (None/idle = rest pose).
MOVEMENTS = ("dance", "run", "walk", "move", "jump", "spin",
             "sit", "sleep")

#: Named positions -> normalised view coords (x, y in -1..1).
NAMED_POSITIONS = {
    "left": (-0.8, 0.0), "right": (0.8, 0.0),
    "top": (0.0, 0.6), "bottom": (0.0, -0.6),
    "top-left": (-0.8, 0.6), "top-right": (0.8, 0.6),
    "bottom-left": (-0.8, -0.6), "bottom-right": (0.8, -0.6),
    "center": (0.0, 0.0), "centre": (0.0, 0.0),
}


def normalize_emotion(emotion) -> str:
    """Accept a string or an Enum-like value; return a known emotion name."""
    value = getattr(emotion, "value", emotion)
    name = str(value or "neutral").strip().lower()
    if name in ("surprised", "hurt", "ouch"):
        name = "pain"
    return name if name in EMOTIONS else "neutral"


class AvatarState:
    """Thread-safe emotion/talking/mouth state shared with the viewer page.

    Every mutation bumps ``seq`` so the polling page can tell a fresh
    snapshot from the one it already applied.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._emotion = "neutral"
        self._talking = False
        self._mouth_open = 0.0
        self._visible = False
        self._movement = None        # dict or None (idle)
        self._movement_seq = 0
        self._seq = 0

    def _bump(self):
        self._seq += 1

    def set_emotion(self, emotion) -> str:
        with self._lock:
            self._emotion = normalize_emotion(emotion)
            self._bump()
            return self._emotion

    def set_mouth_open(self, value) -> float:
        try:
            amount = float(value)
        except (TypeError, ValueError):
            amount = 0.0
        amount = min(1.0, max(0.0, amount))
        with self._lock:
            self._mouth_open = amount
            self._bump()
            return self._mouth_open

    def start_talking(self) -> None:
        with self._lock:
            self._talking = True
            self._bump()

    def stop_talking(self) -> None:
        with self._lock:
            self._talking = False
            self._mouth_open = 0.0
            self._bump()

    def set_movement(self, kind, duration: float = 1.0,
                     target=None) -> dict:
        """Set/clear the movement the viewer should animate.

        ``kind``: one of MOVEMENTS, or None/"idle" to stop.
        ``target``: normalised (x, y) in -1..1 for run/walk/move.
        Each call gets a fresh movement id so the viewer restarts
        the animation even if the same kind is requested again.
        """
        with self._lock:
            self._movement_seq += 1
            if kind is None or str(kind).lower() in ("idle", "stop", ""):
                self._movement = None
            else:
                kind = str(kind).strip().lower()
                if kind not in MOVEMENTS:
                    raise ValueError(
                        f"unknown movement {kind!r}; expected {MOVEMENTS}")
                tx = ty = None
                if target is not None:
                    tx = max(-1.0, min(1.0, float(target[0])))
                    ty = max(-1.0, min(1.0, float(target[1])))
                self._movement = {
                    "id": self._movement_seq,
                    "kind": kind,
                    "duration": max(0.05, float(duration)),
                    "target": ({"x": tx, "y": ty}
                               if tx is not None else None),
                    "started_at": time.time(),
                }
            self._bump()
            return self._movement

    @property
    def movement(self):
        with self._lock:
            return dict(self._movement) if self._movement else None

    def set_visible(self, visible: bool) -> None:
        with self._lock:
            self._visible = bool(visible)
            self._bump()

    @property
    def visible(self) -> bool:
        with self._lock:
            return self._visible

    @property
    def emotion(self) -> str:
        with self._lock:
            return self._emotion

    def snapshot(self) -> dict:
        """JSON-serializable dict served at ``/state``."""
        with self._lock:
            return {
                "emotion": self._emotion,
                "talking": self._talking,
                "mouth_open": self._mouth_open,
                "visible": self._visible,
                "movement": (dict(self._movement)
                             if self._movement else None),
                "seq": self._seq,
                "updated_at": time.time(),
            }

    def to_json(self) -> bytes:
        return json.dumps(self.snapshot()).encode("utf-8")


def resolve_model_path(model_path=None, env=None) -> Optional[Path]:
    """Find the .vrm model: explicit arg > $AYESHA_VRM_MODEL > default path.

    Returns the first candidate that exists as a file, else ``None``.
    An explicitly given path that does not exist is *not* silently replaced
    by the default — the caller asked for that file, so report it missing
    (``is_available`` explains). Same for a set-but-wrong env var.
    """
    env = os.environ if env is None else env
    if model_path:
        path = Path(model_path).expanduser()
        return path if path.is_file() else None
    env_value = (env.get(MODEL_ENV_VAR) or "").strip()
    if env_value:
        path = Path(env_value).expanduser()
        return path if path.is_file() else None
    return _DEFAULT_MODEL if _DEFAULT_MODEL.is_file() else None


def _missing_reason(model_path=None, env=None) -> str:
    env = os.environ if env is None else env
    if model_path:
        wanted = str(Path(model_path).expanduser())
    elif (env.get(MODEL_ENV_VAR) or "").strip():
        wanted = env[MODEL_ENV_VAR].strip()
    else:
        wanted = str(_DEFAULT_MODEL)
    return (
        "3D avatar model not found: {wanted} — make a free anime .vrm in "
        "VRoid Studio and save it as assets/models/ayesha.vrm (or set "
        "{env}=<path to .vrm>). See assets/models/README.md. "
        "মডেল ফাইলটা পাওয়া যায়নি; আপাতত 2D avatar-ই চলবে।"
    ).format(wanted=wanted, env=MODEL_ENV_VAR)


def is_available(model_path=None, env=None) -> Tuple[bool, str]:
    """``(True, path)`` if a model + viewer exist, else ``(False, reason)``."""
    if not _VIEWER_PATH.is_file():
        return False, "VRM viewer page missing: {}".format(_VIEWER_PATH)
    resolved = resolve_model_path(model_path, env=env)
    if resolved is None:
        env = os.environ if env is None else env
        if model_path or (env.get(MODEL_ENV_VAR) or "").strip():
            return False, _missing_reason(model_path, env=env)
        # v2.8.2: original built-in TRUE 3D model (procedural
        # geometry in viewer.html) — no .vrm file needed any more.
        # A user .vrm, if present, still upgrades/replaces it.
        return True, "builtin-original-3d"
    return True, str(resolved)


def route_request(path: str, state: AvatarState,
                  model_path: Optional[Path],
                  viewer_path: Path = _VIEWER_PATH):
    """Pure routing for the local server -> (status, content_type, body).

    Kept socket-free so tests can exercise the endpoint logic headlessly.
    Only fixed routes are served — no directory listing, no path traversal.
    """
    route = urlparse(path).path
    if route in ("/", "/viewer.html", "/index.html"):
        try:
            return 200, "text/html; charset=utf-8", viewer_path.read_bytes()
        except OSError:
            return 404, "application/json", b'{"error": "viewer missing"}'
    if route == "/state":
        return 200, "application/json", state.to_json()
    if route in ("/model.vrm", "/model"):
        if model_path is not None and Path(model_path).is_file():
            return (200, "model/gltf-binary",
                    Path(model_path).read_bytes())
        return 404, "application/json", b'{"error": "no model"}'
    if route == "/health":
        body = json.dumps({"ok": True, "model": bool(model_path)}).encode()
        return 200, "application/json", body
    return 404, "application/json", b'{"error": "not found"}'


def _make_handler(state: AvatarState, model_path: Optional[Path]):
    class _Handler(BaseHTTPRequestHandler):
        server_version = "AyeshaVRM/1.0"

        def _serve(self, head_only=False):
            status, content_type, body = route_request(
                self.path, state, model_path)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            # /state must never be cached; the model/viewer are local and
            # may be swapped while running, so keep it simple: no-store.
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if not head_only:
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # page closed mid-download; not an error

        def do_GET(self):
            self._serve()

        def do_HEAD(self):
            self._serve(head_only=True)

        def log_message(self, fmt, *args):  # keep the console quiet
            logger.debug("vrm-avatar http: " + fmt, *args)

    return _Handler


class VRMAvatar:
    """Floating true-3D avatar; drop-in API twin of the 2D sprite avatar.

    Parameters
    ----------
    model_path:
        Path to a ``.vrm`` file. Defaults to ``$AYESHA_VRM_MODEL``, then
        ``assets/models/ayesha.vrm``.
    size:
        Window width in pixels (height is ~1.35x). Browser tabs ignore it.
    port:
        Local server port; ``None`` picks an ephemeral free port.
    parent:
        Accepted (and ignored) so the sprite's ``FloatingAvatar(parent=...,
        size=...)`` call site can swap classes unchanged.
    prefer_webview:
        Use a transparent always-on-top pywebview window when available;
        set False to always open the default browser.
    """

    def __init__(self, model_path=None, size=360, port=None, parent=None,
                 prefer_webview=True):
        self._requested_model = model_path
        self.model_path = resolve_model_path(model_path)
        self.size = int(size) if size else 360
        self._requested_port = port
        self.prefer_webview = prefer_webview
        self.state = AvatarState()
        self._server: Optional[ThreadingHTTPServer] = None
        self._server_thread: Optional[threading.Thread] = None
        self._window = None          # pywebview window, if any
        self._opened = False         # a window/tab has been opened once
        self._destroyed = False
        self.url: Optional[str] = None

    # ------------------------------------------------------------ status
    def is_available(self) -> Tuple[bool, str]:
        """(bool, reason) — False with a clear reason when no model exists."""
        return is_available(self._requested_model)

    # ------------------------------------------------------------ server
    def _ensure_server(self) -> str:
        if self._server is not None and self.url:
            return self.url
        # Re-resolve: the user may have dropped the model in after startup.
        self.model_path = resolve_model_path(self._requested_model)
        handler = _make_handler(self.state, self.model_path)
        self._server = ThreadingHTTPServer(
            ("127.0.0.1", self._requested_port or 0), handler)
        self._server.daemon_threads = True
        actual_port = self._server.server_address[1]
        self._server_thread = threading.Thread(
            target=self._server.serve_forever,
            name="ayesha-vrm-http", daemon=True)
        self._server_thread.start()
        query = ("model=" + quote("/model.vrm", safe="")
                 if self.model_path else "builtin=1")
        self.url = "http://127.0.0.1:{}/viewer.html?{}".format(
            actual_port, query)
        logger.info("VRM avatar serving at %s", self.url)
        return self.url

    # ------------------------------------------------------------ window
    def show(self, force_open=False, block=False) -> str:
        """Open (first time) / un-hide the avatar. Returns the viewer URL.

        Raises ``FileNotFoundError`` with setup instructions when no model
        file exists, so the caller can fall back to the 2D sprite.

        ``force_open=True`` opens a fresh window/tab even if one was opened
        before (e.g. the user closed the browser tab). ``block=True`` runs
        the pywebview GUI loop on the calling thread — required on macOS,
        where pywebview must own the main thread; elsewhere the loop runs
        on a daemon thread so the assistant keeps working.
        """
        ok, reason = self.is_available()
        if not ok:
            raise FileNotFoundError(reason)
        self._destroyed = False
        url = self._ensure_server()
        self.state.set_visible(True)
        self._push_js()

        if self._window is not None:
            try:
                self._window.show()
                return url
            except Exception:
                logger.debug("pywebview show failed", exc_info=True)
                self._window = None

        if self._opened and not force_open:
            # Browser tab from before should still be polling /state and
            # will fade back in now that visible=True.
            return url

        if self.prefer_webview and self._open_webview(url, block=block):
            self._opened = True
            return url

        # v2.8.4: NEVER fall back to the browser. Opening Chrome
        # while he is just talking (pywebview missing/failed) was
        # the reported bug; caller falls back to the sprite avatar.
        raise RuntimeError(
            "pywebview window unavailable; not opening browser")

    def _open_webview(self, url: str, block=False) -> bool:
        try:
            import webview  # pywebview, optional dependency
        except Exception:
            logger.info("pywebview not installed; 3D avatar unavailable (never browser)")
            return False
        try:
            self._window = webview.create_window(
                "আয়েশা",
                url,
                width=self.size,
                height=int(self.size * 1.35),
                frameless=True,
                transparent=True,
                on_top=True,
                resizable=True,
            )
        except Exception:
            logger.warning("pywebview window failed; 3D avatar unavailable (never browser)",
                           exc_info=True)
            self._window = None
            return False

        def _run():
            try:
                webview.start()
            except Exception:
                # v2.8.4: no browser fallback, ever (Chrome bug).
                logger.warning("pywebview loop failed", exc_info=True)
                self._window = None
                self._opened = False

        if block:
            _run()
        else:
            threading.Thread(target=_run, name="ayesha-vrm-webview",
                             daemon=True).start()
        return True

    def hide(self) -> None:
        """Fade the avatar out (browser tabs hide via /state polling)."""
        self.state.set_visible(False)
        self._push_js()
        if self._window is not None:
            try:
                self._window.hide()
            except Exception:
                logger.debug("pywebview hide failed", exc_info=True)

    def toggle(self) -> None:
        if self.state.visible:
            self.hide()
        else:
            self.show()

    # ------------------------------------------------------------ acting
    def set_emotion(self, emotion) -> None:
        self.state.set_emotion(emotion)
        self._push_js()

    def start_talking(self) -> None:
        self.state.start_talking()
        self._push_js()

    def stop_talking(self) -> None:
        self.state.stop_talking()
        self._push_js()

    def set_mouth_open(self, value) -> None:
        """Lip-sync: 0 (closed) .. 1 (fully open 'aa' blendshape)."""
        self.state.set_mouth_open(value)
        self._push_js()

    # ------------------------------------------------------------ movement
    def _move(self, kind, duration=1.0, target=None) -> None:
        self.state.set_movement(kind, duration=duration, target=target)
        self._push_js()

    def dance(self, seconds: float = 6.0) -> None:
        self.state.set_emotion("happy")
        self._move("dance", duration=seconds)

    def run_to(self, x=None, y=None) -> None:
        """Run across the view; x/y normalised -1..1.

        No ``x``: run to the opposite side from the last target.
        """
        if x is None:
            last = (self.state.movement or {}).get("target") or {}
            x = -0.85 if (last.get("x") or 0) > 0 else 0.85
        self._move("run", duration=1.4, target=(x, 0.0 if y is None else y))

    def walk_to(self, x, y=0.0) -> None:
        """Walk to normalised view coords (x, y in -1..1)."""
        self._move("walk", duration=2.6, target=(x, y))

    def move_to(self, position) -> None:
        """Move to a named position or normalised (x, y) tuple."""
        if isinstance(position, str):
            key = position.strip().lower().replace("_", "-").replace(" ", "-")
            if key not in NAMED_POSITIONS:
                raise ValueError(
                    f"unknown position {position!r}; expected one of "
                    f"{', '.join(NAMED_POSITIONS)} or (x, y)")
            target = NAMED_POSITIONS[key]
        else:
            target = (float(position[0]), float(position[1]))
        self._move("move", duration=1.8, target=target)

    def jump(self) -> None:
        self._move("jump", duration=0.65)

    def spin(self) -> None:
        self._move("spin", duration=0.8)

    def sit(self) -> None:
        self._move("sit", duration=0.4)

    def sleep(self) -> None:
        self._move("sleep", duration=0.5)

    def stop_moving(self) -> None:
        self._move(None)

    def _push_js(self) -> None:
        """Instant push into a pywebview window; /state polling is backup."""
        if self._window is None:
            return
        payload = json.dumps(self.state.snapshot())
        try:
            self._window.evaluate_js(
                "window.ayesha && window.ayesha.applyState({})".format(payload))
        except Exception:
            logger.debug("evaluate_js failed; /state polling still active",
                         exc_info=True)

    # ------------------------------------------------------------ teardown
    def destroy(self) -> None:
        """Close the window and stop the local server. Safe to call twice."""
        if self._destroyed:
            return
        self._destroyed = True
        self.state.set_visible(False)
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:
                logger.debug("pywebview destroy failed", exc_info=True)
            self._window = None
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                logger.debug("VRM http shutdown failed", exc_info=True)
            self._server = None
            self._server_thread = None
        self._opened = False
        self.url = None

    # Sprite-parity alias some call sites use.
    close = destroy

    def __enter__(self):
        self.show()
        return self

    def __exit__(self, *exc):
        self.destroy()
        return False
