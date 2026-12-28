"""Ayesha's floating avatar window (2D sprite, always-on-top).

A transparent, borderless, draggable window showing the locally
generated sprite set in ``assets/`` (see ``tools/generate_assets.py``;
no external URLs).  Emotion / blink / idle-bob / lip-sync logic lives
headless in ``assets/avatar/`` -- this module only renders it.

Public API::

    avatar = FloatingAvatar(parent=None, size=None,    # None: saved/220
                            on_double_click=None,      # optional, see below
                            on_click_reaction=None,    # callable(text)
                            on_close=None,             # callable()
                            variant=None, opacity=None)  # None: saved
    avatar.show(); avatar.hide(); avatar.toggle()
    avatar.minimize(); avatar.restore()   # taskbar minimize / bring back
    avatar.set_variant("kimono")          # character: kimono/neela/...
    avatar.wave()                         # hand wave (হাত নাড়ো)
    avatar.available_variants(); avatar.set_size(260); avatar.set_opacity(0.9)
    avatar.dance(); avatar.run_to(); avatar.walk_to(100, 200)
    avatar.move_to("bottom-right"); avatar.jump(); avatar.spin()
    avatar.sit(); avatar.sleep(); avatar.stop_moving()
    avatar.set_emotion("happy")      # neutral/happy/thinking/angry/
                                     # sad/confused/excited/love
                                     # ("pain"/"surprised" -> confused)
    avatar.start_talking(); avatar.stop_talking()
    avatar.set_mouth_open(0.7)       # 0..1, e.g. from TTS amplitude
    avatar.destroy()
    avatar.window                    # the tk Toplevel / Tk root

Interaction (Arafat's spec -- frameless: no close/minimize buttons,
no border or title bar; transparent and always-on-top):

* Drag her to move her (movement > ~6 px; dragging never hurts).
* Single click: pain reaction -- surprised/confused face, a quick
  flinch/shake, and a cute Bangla line passed to ``on_click_reaction``
  (the app speaks it).  Emotion reverts after ~1.2 s.
* Double click: minimize to the taskbar like a normal app; clicking
  the taskbar icon restores her frameless.  ``on_double_click`` is
  still called if given; returning ``True`` from it suppresses the
  minimize (legacy "handled" contract).
* Four rapid clicks (within ~1.5 s): goodbye line via
  ``on_click_reaction``, then after ~0.7 s ``on_close()`` if given,
  else her own window is destroyed.
* Right-click menu (hide/minimize/close/...) stays as a fallback.

Click sequences are classified headless by
:class:`ui.click_classifier.ClickClassifier`: a single click waits
~0.35 s before reacting, so double/rapid clicks never fire pain
reactions first.  Callbacks run on the GUI thread and should return
quickly (spawn a thread for TTS).

Threading: construct on the GUI thread (the thread that will run the
Tk mainloop -- pass the main app's root as ``parent`` to share its
mainloop, or call :meth:`FloatingAvatar.run` for a standalone root).
Every public method may then be called from any other thread: calls
are queued and executed on the GUI thread by an ``after()`` poll loop.

Importing this module never creates a window and works headless
(no DISPLAY).  Missing tkinter/Pillow raises a clear ``RuntimeError``
only when a ``FloatingAvatar`` is constructed.
"""

from __future__ import annotations

import json
import logging
import math
import queue
import random
import threading
import time
from enum import Enum
from pathlib import Path
from types import SimpleNamespace

logger = logging.getLogger(__name__)

try:
    from .click_classifier import ClickAction, ClickClassifier
    from .movement import Animation, Transform, named_position
    from . import desktop_mate as _mate
except ImportError:                                  # run as top-level module
    from click_classifier import ClickAction, ClickClassifier
    from movement import Animation, Transform, named_position
    import desktop_mate as _mate  # type: ignore

try:
    import tkinter as tk
except Exception:                                    # pragma: no cover
    tk = None

try:
    from PIL import Image, ImageDraw, ImageTk
except Exception:                                    # pragma: no cover
    Image = ImageDraw = ImageTk = None

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = _PROJECT_ROOT / "assets"
CONFIG_PATH = _PROJECT_ROOT / "avatar_config.json"
_TRANSPARENT = "#ff00ff"          # magic colour keyed out on Windows

EMOTIONS = ("neutral", "happy", "thinking", "angry",
            "sad", "confused", "excited", "love", "pain")
_ALIASES = {"normal": "neutral", "caring": "sad",
            "playful_angry": "angry", "sleep": "neutral",
            "cheerful": "happy", "joy": "happy", "worried": "confused",
            "surprised": "pain", "hurt": "pain", "ouch": "pain"}

# Spoken (via on_click_reaction) when she is clicked once.  Varied,
# never the same line twice in a row.
PAIN_LINES = (
    "আউচ! ব্যথা পেলাম তো",
    "উফ! আস্তে, ব্যথা লাগে",
    "আরে! চিমটি দিলে নাকি?",
    "আহ্! ওখানে ব্যথা পাচ্ছি তো",
    "উই! এত জোরে ক্লিক করো কেন?",
    "আউ! আমি তো ব্যথা পেয়ে গেলাম",
)
GOODBYE_LINE = "আচ্ছা, যাচ্ছি তাহলে! পরে আবার ডেকো"

_DRAG_THRESHOLD_PX = 6        # movement beyond this is a drag, not a click
_MAX_CLICK_SECONDS = 0.6      # a longer press is holding her, not a click
_PAIN_REVERT_MS = 1200
_SHAKE_SECONDS = 0.3
_GOODBYE_DELAY_MS = 700

# Appearance variants (assets/variants/<name>/..., generated by
# tools/generate_assets.py).  Bengali labels for the right-click menu.
DEFAULT_VARIANT = "kimono"   # কিমোনো আয়েশা (Arafat's chosen look)
# Characters are SEPARATE people (like changing avatar in apps):
# switching changes look + name; brain/memory stay shared.
VARIANT_LABELS_BN = {
    "kimono": "কিমোনো আয়েশা (Kimono Ayesha)",
    "neela": "কালো ড্রেসের নীলা (Neela)",
    "classic": "ক্লাসিক (Classic)",
    "rose": "গোলাপি (Rose)",
    "sky": "আকাশি (Sky)",
    "festive": "উৎসবের সাজ (Festive)",
}
_VARIANT_ORDER = ("kimono", "neela", "classic", "rose", "sky", "festive")


def available_variants() -> list[str]:
    """Variant names with a complete sprite set on disk.

    ``kimono`` is the default look; ``classic`` is always available
    (assets/ root mirrors it) even if variants are not generated yet.
    """
    found = []
    variants_dir = ASSETS_DIR / "variants"
    try:
        for child in sorted(variants_dir.iterdir()):
            if child.is_dir() and (child / "ayesha.png").exists():
                found.append(child.name)
    except Exception:
        pass
    for v in ("kimono", "neela"):
        if v not in found and has_embedded(v):
            found.append(v)
    ordered = [v for v in _VARIANT_ORDER if v in found]
    ordered += [v for v in found if v not in ordered]
    return ordered or [DEFAULT_VARIANT, "classic"]


def variant_label(name: str) -> str:
    """Bangla label; custom characters read their label.txt."""
    if name in VARIANT_LABELS_BN:
        return VARIANT_LABELS_BN[name]
    try:
        label = (ASSETS_DIR / "variants" / name / "label.txt").read_text(
            encoding="utf-8").strip()
        if label:
            return label
    except Exception:
        pass
    return name


def _load_config() -> dict:
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return cfg if isinstance(cfg, dict) else {}
    except Exception:
        return {}


class Emotion(str, Enum):
    """Avatar emotions (kept for compatibility with older callers)."""

    NEUTRAL = "neutral"
    HAPPY = "happy"
    THINKING = "thinking"
    ANGRY = "angry"
    SAD = "sad"
    CONFUSED = "confused"
    EXCITED = "excited"
    LOVE = "love"
    PAIN = "pain"


def normalize_emotion_name(name) -> str:
    """Canonical emotion name; raises ValueError for unknown names."""
    key = str(getattr(name, "value", name)).strip().lower()
    key = _ALIASES.get(key, key)
    if key not in EMOTIONS:
        raise ValueError(
            f"unknown emotion {name!r}; expected one of {', '.join(EMOTIONS)}")
    return key


def sprite_path(relpath: str) -> Path:
    return ASSETS_DIR / relpath


def _embedded_sprite(relpath: str):
    """কোডের ভেতরে বসানো কিমোনো/নীলা ছবি (GitHub download-এ
    PNG আসে না, তখন smiley-র বদলে আসল চরিত্রই ভাসবে)।"""
    try:
        try:
            from .embedded_sprites import EMBEDDED_SPRITES
        except ImportError:
            from embedded_sprites import EMBEDDED_SPRITES  # type: ignore
    except Exception:
        return None
    import base64, io
    key = relpath.replace("\\", "/")
    candidates = [key]
    if key.startswith("variants/"):
        candidates.append(key[len("variants/"):])
    else:
        candidates += [f"kimono/{key}", f"neela/{key}"]
    for cand in candidates:
        data = EMBEDDED_SPRITES.get(cand)
        if data:
            try:
                return Image.open(io.BytesIO(
                    base64.b64decode(data))).convert("RGBA")
            except Exception:
                return None
    return None


def has_embedded(variant: str) -> bool:
    try:
        try:
            from .embedded_sprites import EMBEDDED_SPRITES
        except ImportError:
            from embedded_sprites import EMBEDDED_SPRITES  # type: ignore
        return f"{variant}/ayesha.png" in EMBEDDED_SPRITES
    except Exception:
        return False


def tap_cycle_variants() -> list[str]:
    """Tap cycle: কিমোনো আয়েশা -> নীলা -> নিজের ছবি -> আবার।"""
    found = available_variants()
    cycle = [v for v in ("kimono", "neela") if v in found]
    cycle += [v for v in found
              if v not in ("kimono", "neela", "classic", "rose",
                           "sky", "festive")]
    return cycle or found


def load_sprite_image(relpath: str, size: int):
    """PIL image for a sprite, resized to ``size`` px wide.

    Missing/corrupt files yield a simple placeholder instead of
    crashing the avatar (regenerate real art with
    ``tools/generate_assets.py``).
    """
    height = int(size * 520 / 400)
    path = sprite_path(relpath)
    try:
        img = Image.open(path).convert("RGBA")
    except Exception:
        img = _embedded_sprite(relpath)
        if img is not None:
            return img.resize((size, height), Image.LANCZOS)
        logger.warning("avatar sprite missing/unreadable: %s", path)
        img = Image.new("RGBA", (400, 520), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse([90, 60, 310, 300], fill=(255, 226, 199, 255),
                     outline=(74, 45, 58, 255), width=5)
        draw.ellipse([140, 160, 175, 205], fill=(60, 37, 52, 255))
        draw.ellipse([225, 160, 260, 205], fill=(60, 37, 52, 255))
        draw.arc([160, 215, 240, 275], 20, 160, fill=(146, 52, 62, 255),
                 width=7)
    return img.resize((size, height), Image.LANCZOS)


def _make_state():
    """AvatarState from assets.avatar, with a tiny fallback shim."""
    try:
        import sys
        if str(_PROJECT_ROOT) not in sys.path:
            sys.path.insert(0, str(_PROJECT_ROOT))
        from assets.avatar.avatar import AvatarState
        return AvatarState()
    except Exception as exc:                         # pragma: no cover
        logger.warning("assets.avatar unavailable (%s); using fallback", exc)

        class _Fallback:
            _sprites = {"neutral": "ayesha.png", "happy": "images/happy.png",
                        "thinking": "images/thinking.png",
                        "angry": "images/angry.png", "sad": "images/sad.png",
                        "confused": "images/confused.png",
                        "excited": "images/excited.png",
                        "love": "images/love.png",
                        "pain": "images/pain.png"}

            def __init__(self):
                self.emotion = "neutral"
                self.talking = False
                self._mouth = 0.0
                self._t0 = time.monotonic()

            def set_emotion(self, name):
                self.emotion = normalize_emotion_name(name)

            def start_talking(self):
                self.talking = True

            def stop_talking(self):
                self.talking, self._mouth = False, 0.0

            def set_mouth_open(self, value):
                self._mouth = max(0.0, min(1.0, float(value)))

            def feed_amplitude(self, amplitude):
                self.set_mouth_open(abs(float(amplitude)) * 2.2)

            def update(self, now=None):
                t = time.monotonic() - self._t0
                mouth = self._mouth
                if self.talking:
                    mouth = 0.55 + 0.4 * math.sin(t * 11.0)
                frame = (0 if mouth < 0.12 else 1 if mouth < 0.42
                         else 2 if mouth < 0.74 else 3)
                sprite = (f"talk{frame}.png" if (self.talking or mouth > 0.12)
                          and frame else self._sprites[self.emotion])
                return SimpleNamespace(
                    sprite=sprite, mouth_open=mouth,
                    dx=2 * math.sin(t * 1.4), dy=4 * math.sin(t * 2.2),
                    blinking=False, talking=self.talking)

        return _Fallback()


class FloatingAvatar:
    """Transparent always-on-top floating Ayesha.

    ``parent``: existing Tk root/widget -> avatar is a ``Toplevel``
    sharing that mainloop (recommended inside the main app).
    ``None`` -> creates its own ``Tk`` root; call :meth:`run` (on the
    constructing thread) to enter its mainloop.
    ``size``: sprite width in px (height follows the 400x520 art);
    ``None`` loads the saved size from avatar_config.json (else 220).
    ``variant``/``opacity``: appearance look / window alpha 0..1;
    ``None`` loads the saved choice.  Changes via set_variant /
    set_size / set_opacity are persisted to avatar_config.json.
    ``on_double_click``: optional callback, called on double-click;
    she then minimizes to the taskbar unless it returns ``True``.
    ``on_click_reaction``: optional ``callable(text)`` receiving the
    Bangla line to speak for a single-click pain reaction and for
    the rapid-click goodbye.
    ``on_close``: optional callback for the 4-rapid-click close
    (after the goodbye); without it her own window is destroyed.
    The window is frameless (no buttons/border/title bar),
    transparent and always-on-top.
    """

    def __init__(self, parent=None, size: int | None = None,
                 on_double_click=None, on_click_reaction=None,
                 on_close=None, variant: str | None = None,
                 opacity: float | None = None,
                 desktop_mate: bool | None = None):
        if tk is None:
            raise RuntimeError(
                "FloatingAvatar needs tkinter, which is not available "
                "in this Python installation.")
        if Image is None or ImageTk is None:
            raise RuntimeError(
                "FloatingAvatar needs Pillow (PIL) with ImageTk; "
                "install it with: pip install Pillow")

        cfg = _load_config()
        if size is None:
            size = cfg.get("size", 220)
        self.size = max(120, min(420, int(size)))
        if variant is None:
            variant = cfg.get("variant", DEFAULT_VARIANT)
        self._variant = (str(variant).strip().lower()
                         if str(variant).strip().lower()
                         in available_variants() else DEFAULT_VARIANT)
        if opacity is None:
            opacity = cfg.get("opacity", 1.0)
        self._opacity = max(0.25, min(1.0, float(opacity)))
        self.on_double_click = on_double_click
        self.on_click_reaction = on_click_reaction
        self.on_close = on_close
        self.emotion = "neutral"
        self._state = _make_state()
        self._queue: queue.Queue = queue.Queue()
        self._gui_thread = threading.get_ident()
        self._destroyed = False
        self._visible = True
        self._talking = False
        self._photos: dict[str, object] = {}
        self._current_sprite: str | None = None
        self._drag_offset = (0, 0)
        self._press_pos = (0, 0)
        self._press_time = 0.0
        self._dragging = False
        self._after_id = None
        self._minimized = False
        self._closing = False
        self._classifier = ClickClassifier(on_action=self._on_click_action)
        self._click_after_id = None
        self._pain_after_id = None
        self._close_after_id = None
        self._pain_token = 0
        self._pre_pain_emotion = None
        self._shake_start = None
        self._last_pain_line = None
        self._bg = None
        self._sprite_override = None
        self._override_until = 0.0
        self._anim = None                # ui.movement.Animation | None
        self._anim_on_done = None
        self._anim_prev_emotion = None
        self._pil_cache: dict[str, object] = {}
        self._render_cache: dict[str, object] = {}
        self._last_geometry = None
        # v2.8.0 Desktop Mate: নিজে নিজে ডেস্কটপে বসে/ঘোরে/পড়ে।
        if desktop_mate is None:
            desktop_mate = cfg.get("desktop_mate", True)
        self._desktop_mate = bool(desktop_mate)
        self._surface = None            # ledge she sits on
        self._surfaces: list = []
        self._surfaces_at = 0.0
        self._fall = None
        self._fall_last = 0.0
        self._mate_next_at = time.monotonic() + 2.5
        self._mate_until = 0.0
        self._bubble = None
        self._bubble_label = None
        self._bubble_until = 0.0
        self._hover_at = 0.0

        try:
            self.window = tk.Toplevel(parent) if parent is not None else tk.Tk()
        except Exception as exc:
            raise RuntimeError(
                f"FloatingAvatar could not create a window ({exc}). "
                "Is a display available?") from exc
        self.root = self.window          # compatibility alias
        self._owns_root = parent is None

        win = self.window
        win.title("Ayesha")              # taskbar label only; no title bar
        bg = self._apply_frameless(win)

        self._width = self.size + 16
        self._height = int(self.size * 520 / 400) + 16
        x, y = self._load_position()
        win.geometry(f"{self._width}x{self._height}+{x}+{y}")
        win.configure(bg=bg)
        self._apply_opacity()

        self._label = tk.Label(win, bg=bg, borderwidth=0, highlightthickness=0)
        self._label.place(x=8, y=8)
        self._show_sprite("ayesha.png")

        # Bind on the window only: label events reach it via bindtags,
        # and binding both would fire every handler twice per click
        # (one physical click would count as a double-click).
        win.bind("<ButtonPress-1>", self._press)
        win.bind("<B1-Motion>", self._drag_move)
        win.bind("<ButtonRelease-1>", self._release)
        # No <Double-Button-1>: ClickClassifier decides single vs
        # double vs rapid-close from release timestamps, so the
        # actions cannot double-fire.
        win.bind("<Button-3>", self._popup_menu)
        win.bind("<Button-2>", self._popup_menu)   # macOS right-click
        win.bind("<Map>", self._on_map)   # taskbar restore -> frameless again
        win.bind("<Enter>", self._on_hover)
        win.bind("<Leave>", self._on_leave)
        win.protocol("WM_DELETE_WINDOW", self.destroy)
        self._make_bubble()
        self._schedule_tick()
        if self._desktop_mate:
            # Desktop Mate-এর মতো টাস্কবারে বসে শুরু করবে।
            win.after(900, lambda: self._dispatch(self._sit_taskbar_impl))

    # -- window setup -------------------------------------------------------
    def _apply_frameless(self, win=None) -> str:
        """No frame/buttons/title bar, transparent, always-on-top.

        Re-applied after a taskbar restore (minimize temporarily
        restores the frame so Windows gives her a taskbar button).
        Graceful where the platform refuses any piece (Linux).
        """
        win = win or self.window
        try:
            win.overrideredirect(True)
        except Exception:
            pass
        try:
            win.attributes("-topmost", True)
        except Exception:
            pass
        bg = self._make_transparent(win)
        self._bg = bg
        try:
            win.configure(bg=bg)
            if hasattr(self, "_label"):
                self._label.configure(bg=bg)
        except Exception:
            pass
        return bg

    def _apply_opacity(self) -> None:
        # v2.7.5: -alpha (even 1.0) makes Windows treat her as a
        # layered window and recomposite her on the GPU every
        # frame.  Fully opaque -> do not set it at all.
        if self._opacity >= 0.999:
            return
        try:
            self.window.attributes("-alpha", self._opacity)
        except Exception:
            pass                      # no compositor: stay opaque

    @staticmethod
    def _make_transparent(win) -> str:
        """Best-effort transparency; returns the background colour to use."""
        try:                                   # macOS
            win.attributes("-transparent", True)
            return "systemTransparent"
        except Exception:
            pass
        try:                                   # Windows colour-key
            win.attributes("-transparentcolor", _TRANSPARENT)
            return _TRANSPARENT
        except Exception:
            return "#f4f0fa"                   # opaque fallback (Linux)

    def _load_position(self) -> tuple[int, int]:
        cfg = _load_config()
        try:
            return int(cfg["x"]), int(cfg["y"])
        except Exception:
            pass
        try:
            return (max(0, self.window.winfo_screenwidth() - self._width - 32),
                    max(0, self.window.winfo_screenheight() - self._height - 72))
        except Exception:
            return 100, 100

    def _save_config(self, **updates) -> None:
        """Merge updates into avatar_config.json (keeps other keys)."""
        try:
            cfg = _load_config()
            cfg.update(updates)
            CONFIG_PATH.write_text(
                json.dumps(cfg, ensure_ascii=False, indent=2),
                encoding="utf-8")
        except Exception as exc:
            logger.debug("could not save avatar config: %s", exc)

    def _save_position(self) -> None:
        try:
            self._save_config(x=self.window.winfo_x(),
                              y=self.window.winfo_y())
        except Exception as exc:
            logger.debug("could not save avatar position: %s", exc)

    # -- thread-safe dispatch -------------------------------------------------
    def _dispatch(self, fn) -> None:
        if self._destroyed:
            return
        if threading.get_ident() == self._gui_thread:
            fn()
        else:
            self._queue.put(fn)

    def _tick_ms(self) -> int:
        """v2.7.5 adaptive frame rate (was a fixed 33ms/30fps even
        while idle, which kept GPU/compositor at 90-100%):
        hidden/minimised 2fps, idle 8fps, talking/moving 20fps."""
        if self._minimized or not self._visible:
            return 500
        try:
            from core.performance import avatar_fps
            active = (self._talking or self._shake_start is not None
                      or getattr(self, "_fall", None) is not None
                      or (self._anim is not None and self._anim.kind
                          not in ("dangle", "peek", "sit", "sleep")))
            return max(33, round(1000 / avatar_fps(idle=not active)))
        except Exception:
            return 50 if self._talking else 125

    def _schedule_tick(self) -> None:
        if not self._destroyed:
            self._after_id = self.window.after(self._tick_ms(), self._tick)

    def _tick(self) -> None:
        if self._destroyed:
            return
        while True:                            # drain cross-thread calls
            try:
                self._queue.get_nowait()()
            except queue.Empty:
                break
            except Exception:
                logger.exception("avatar queued call failed")
            if self._destroyed:
                return
        if self._minimized or not self._visible:
            self._schedule_tick()
            return
        try:
            self._mate_tick()
        except Exception:
            logger.debug("desktop mate tick failed", exc_info=True)
        try:
            frame = self._state.update()
            sprite = frame.sprite
            if self._sprite_override:
                if time.monotonic() < self._override_until:
                    sprite = self._sprite_override
                else:
                    self._sprite_override = None
            transform = Transform()
            if self._anim is not None:
                transform = self._anim.sample(time.monotonic())
                if transform.sprite:
                    sprite = transform.sprite
                if transform.x is not None:
                    geo = (round(transform.x), round(transform.y))
                    if geo != self._last_geometry:
                        self._last_geometry = geo
                        self.window.geometry(f"+{geo[0]}+{geo[1]}")
                if transform.done:
                    self._finish_animation()
                    transform = Transform(
                        x=transform.x, y=transform.y)  # settle at rest
            if self._anim is None:
                # Natural idle: হালকা দোলা + শ্বাসের ওঠানামা +
                # মাথা/শরীরের সূক্ষ্ম হেলানো, একটানা smooth।
                t = time.monotonic()
                transform.angle += 1.6 * math.sin(t * 0.9)
                breathe = 1.0 + 0.012 * math.sin(t * 1.75)
                transform.scale_y *= breathe
                transform.scale_x *= 2.0 - breathe
                transform.dx += 2.5 * math.sin(t * 0.9 + 0.6)
                transform.dy += 3.0 * math.sin(t * 1.75 + 1.2)
            img_w, img_h = self._render_sprite(sprite, transform)
            shake = 0.0
            if self._shake_start is not None:
                progress = (time.monotonic() - self._shake_start) / _SHAKE_SECONDS
                if progress >= 1.0:
                    self._shake_start = None
                else:                 # decaying flinch oscillation
                    shake = 7 * (1 - progress) * math.sin(progress * 4 * math.pi)
            pos = (8 + round(frame.dx + shake + transform.dx)
                   - (img_w - self.size) // 2,
                   8 + round(frame.dy + transform.dy)
                   - (img_h - int(self.size * 520 / 400)) // 2)
            if pos != getattr(self, "_last_place", None):
                # place() every frame forces a full recomposite of
                # the transparent window; only move when she moved.
                self._last_place = pos
                self._label.place(x=pos[0], y=pos[1])
        except Exception:
            logger.exception("avatar animation tick failed")
        self._schedule_tick()

    def _resolve_sprite(self, relpath: str) -> str:
        """Variant sprite if generated, else the classic root sprite."""
        candidate = f"variants/{self._variant}/{relpath}"
        if (ASSETS_DIR / candidate).exists() or \
                _embedded_sprite(candidate) is not None:
            return candidate
        return relpath

    def _show_sprite(self, relpath: str) -> None:
        self._render_sprite(relpath, Transform())

    def _render_sprite(self, relpath: str, transform) -> tuple[int, int]:
        """Show sprite with flip/squash-stretch/rotation applied.

        Transformed frames are cached on a quantised key (angle to
        3 degrees, scale to 0.02) so a dance/spin reuses frames.
        Returns the rendered image size for centring.
        """
        resolved = self._resolve_sprite(relpath)
        # Coarse quantisation (3 degrees / 0.03 scale): idle sway
        # then reuses cached PhotoImages instead of building a new
        # resized/rotated image almost every frame (GPU/CPU churn).
        angle = round(transform.angle / 3) * 3
        sx = round(transform.scale_x / 0.03) * 0.03
        sy = round(transform.scale_y / 0.03) * 0.03
        if angle % 360:
            # Shrink while tilted/spinning so she stays in-window.
            a = math.radians(angle)
            fit = 1.0 / (abs(math.cos(a)) + 0.8 * abs(math.sin(a)))
            sx, sy = sx * fit, sy * fit
        key = (f"{self._variant}:{self.size}:{resolved}:{transform.flip}"
               f":{angle % 360}:{sx:.2f}:{sy:.2f}")
        cached = self._render_cache.get(key)
        if cached is not None:
            photo, img_w, img_h = cached
        else:
            base_key = f"{self._variant}:{self.size}:{resolved}"
            img = self._pil_cache.get(base_key)
            if img is None:
                img = load_sprite_image(resolved, self.size)
                self._pil_cache[base_key] = img
            if transform.flip:
                img = img.transpose(Image.FLIP_LEFT_RIGHT)
            if abs(sx - 1) > 0.015 or abs(sy - 1) > 0.015:
                img = img.resize(
                    (max(1, round(img.width * sx)),
                     max(1, round(img.height * sy))), Image.LANCZOS)
            if angle % 360:
                img = img.rotate(-angle, resample=Image.BICUBIC,
                                 expand=True)
            photo = ImageTk.PhotoImage(img)
            img_w, img_h = img.width, img.height
            if len(self._render_cache) > 240:
                self._render_cache.clear()
            self._render_cache[key] = (photo, img_w, img_h)
        if key != self._current_sprite:
            self._label.configure(image=photo)
            self._current_sprite = key
        return img_w, img_h

    # -- public API (callable from any thread) --------------------------------
    def show(self) -> None:
        def impl():
            self._visible = True
            self._minimized = False
            self.window.deiconify()
            self._apply_frameless()
            self._apply_opacity()
            self.window.lift()
        self._dispatch(impl)

    def hide(self) -> None:
        def impl():
            if getattr(self, "_bubble", None) is not None:
                try:
                    self._bubble.withdraw()
                except Exception:
                    pass
            self._visible = False
            self._minimized = False
            self._save_position()
            self.window.withdraw()
        self._dispatch(impl)

    def minimize(self) -> None:
        """Minimize to the taskbar like a normal app.

        Tk trick: a frameless (overrideredirect) window has no
        taskbar button, so temporarily restore the frame and
        iconify; the <Map> handler re-applies frameless +
        transparent + topmost when the taskbar icon restores her.
        Works for an owned root and for a Toplevel (which gets its
        own taskbar entry as it is not transient to the parent).
        """
        def impl():
            if self._destroyed or self._minimized:
                return
            self._cancel_pending_click()
            self._cancel_movement()
            self._save_position()
            self._minimized = True
            self._visible = False
            try:
                self.window.attributes("-topmost", False)
            except Exception:
                pass
            try:
                self.window.overrideredirect(False)
            except Exception:
                pass
            try:
                self.window.update_idletasks()
                self.window.iconify()
            except Exception:
                logger.exception("avatar minimize failed; hiding instead")
                self._minimized = False
                self.window.withdraw()
        self._dispatch(impl)

    def restore(self) -> None:
        """Bring her back from the taskbar, frameless again."""
        self.show()

    @property
    def is_minimized(self) -> bool:
        return self._minimized

    def _on_map(self, event=None) -> None:
        # Taskbar click restored the (temporarily framed) window.
        if event is not None and getattr(event, "widget", None) is not self.window:
            return
        if self._minimized and not self._destroyed:
            self._minimized = False
            self._visible = True
            self._apply_frameless()
            self._apply_opacity()
            try:
                self.window.lift()
            except Exception:
                pass

    def toggle(self) -> None:
        def impl():
            (self.hide if self._visible else self.show)()
        self._dispatch(impl)

    @property
    def is_visible(self) -> bool:
        return self._visible

    def set_emotion(self, name) -> None:
        """Set emotion: neutral/happy/thinking/angry/sad/confused/
        excited/love/pain (aliases like ``normal``/``surprised``
        also accepted)."""
        canonical = normalize_emotion_name(name)     # raises on bad name
        def impl():
            self._pain_token += 1        # manual emotion cancels revert
            self.emotion = canonical
            if canonical == "pain":
                # Headless state has no pain emotion; show its sprite
                # as an override over a confused base.
                try:
                    self._state.set_emotion("confused")
                except Exception:
                    pass
                self._sprite_override = "images/pain.png"
                self._override_until = time.monotonic() + 3600
            else:
                self._sprite_override = None
                self._state.set_emotion(canonical)
        self._dispatch(impl)

    def update_emotion_external(self, emotion) -> None:   # old name
        self.set_emotion(emotion)

    def start_talking(self) -> None:
        self._talking = True
        self._dispatch(self._state.start_talking)

    def stop_talking(self) -> None:
        self._talking = False
        self._dispatch(self._state.stop_talking)

    @property
    def talking(self) -> bool:
        return self._talking

    def set_mouth_open(self, value: float) -> None:
        """Mouth openness 0..1 (lip-sync); picks the matching talk sprite."""
        v = max(0.0, min(1.0, float(value)))
        self._dispatch(lambda: self._state.set_mouth_open(v))

    def feed_amplitude(self, amplitude: float) -> None:
        """Feed TTS audio amplitude (0..1) for amplitude lip-sync."""
        self._dispatch(lambda: self._state.feed_amplitude(amplitude))

    def set_double_click_callback(self, callback) -> None:
        self.on_double_click = callback

    def set_click_reaction_callback(self, callback) -> None:
        self.on_click_reaction = callback

    def set_close_callback(self, callback) -> None:
        self.on_close = callback

    # -- appearance (variant / size / opacity, persisted) --------------------
    @staticmethod
    def available_variants() -> list[str]:
        return available_variants()

    @property
    def variant(self) -> str:
        return self._variant

    @property
    def opacity(self) -> float:
        return self._opacity

    def set_variant(self, name: str) -> None:
        """Switch character (kimono/neela/custom/...); persisted."""
        key = str(name).strip().lower()
        if key not in available_variants():
            raise ValueError(
                f"unknown variant {name!r}; expected one of "
                f"{', '.join(available_variants())}")
        def impl():
            self._variant = key
            self._photos.clear()
            self._pil_cache.clear()
            self._render_cache.clear()
            self._current_sprite = None
            self._save_config(variant=key)
        self._dispatch(impl)

    def add_custom_picture(self) -> None:
        """'আমার ছবি যোগ করো': pick a picture -> new live character.

        File picker (png/jpg/webp) -> ask her name -> background is
        removed automatically and all animation frames are generated
        (core.avatar_builder) -> she appears in the character menu
        immediately and becomes the active character.
        """
        def impl():
            from tkinter import filedialog, messagebox, simpledialog
            path = filedialog.askopenfilename(
                parent=self.window, title="তোমার ছবি বেছে নাও",
                filetypes=[("ছবি (png/jpg/webp)",
                            "*.png *.jpg *.jpeg *.webp"),
                           ("সব ফাইল", "*.*")])
            if not path:
                return
            name = simpledialog.askstring(
                "নতুন ক্যারেক্টার", "তার নাম কী দেবে?",
                initialvalue="আমার ক্যারেক্টার", parent=self.window)
            if not name:
                return
            self._speak_line("একটু অপেক্ষা করো, তোমার ছবি থেকে "
                             "নতুন ক্যারেক্টার বানাচ্ছি…")
            def work():
                try:
                    import sys
                    if str(_PROJECT_ROOT) not in sys.path:
                        sys.path.insert(0, str(_PROJECT_ROOT))
                    from core.avatar_builder import add_custom_character
                    key, _dir = add_custom_character(path, name)
                except Exception as exc:
                    logger.exception("add_custom_picture failed")
                    self._dispatch(lambda: messagebox.showerror(
                        "হলো না", f"ছবিটা যোগ করা গেল না:\n{exc}",
                        parent=self.window))
                    return
                self.set_variant(key)
                self._speak_line(f"হয়ে গেছে! {name} এসে গেছে!")
            import threading
            threading.Thread(target=work, daemon=True).start()
        self._dispatch(impl)

    def next_character(self) -> str:
        """Cycle to the next character ('ক্যারেক্টার বদলাও')."""
        variants = available_variants()
        idx = variants.index(self._variant) if self._variant in variants else -1
        nxt = variants[(idx + 1) % len(variants)]
        self.set_variant(nxt)
        return nxt

    def set_size(self, px: int) -> None:
        """Resize sprite width in px (120..420); persisted."""
        size = max(120, min(420, int(px)))
        def impl():
            self.size = size
            self._width = size + 16
            self._height = int(size * 520 / 400) + 16
            self._photos.clear()
            self._pil_cache.clear()
            self._render_cache.clear()
            self._current_sprite = None
            try:
                x, y = self.window.winfo_x(), self.window.winfo_y()
                self.window.geometry(
                    f"{self._width}x{self._height}+{x}+{y}")
            except Exception:
                pass
            self._save_config(size=size)
        self._dispatch(impl)

    def set_opacity(self, value: float) -> None:
        """Window opacity 0..1 (clamped to >=0.25 so she stays
        findable/clickable); persisted."""
        opacity = max(0.25, min(1.0, float(value)))
        def impl():
            self._opacity = opacity
            self._apply_opacity()
            self._save_config(opacity=opacity)
        self._dispatch(impl)

    # -- movement (thread-safe, tweened on the GUI tick) ----------------------
    @property
    def is_moving(self) -> bool:
        return self._anim is not None

    def _start_animation(self, anim, on_done=None, emotion=None) -> None:
        # GUI thread only.
        self._anim = anim
        self._anim_on_done = on_done
        if emotion is not None:
            if self._anim_prev_emotion is None:
                self._anim_prev_emotion = self.emotion
            self.emotion = emotion
            self._sprite_override = None
            try:
                self._state.set_emotion(emotion)
            except Exception:
                pass

    def _finish_animation(self) -> None:
        self._anim = None
        if self._anim_prev_emotion is not None:
            previous, self._anim_prev_emotion = self._anim_prev_emotion, None
            self.emotion = previous
            try:
                self._state.set_emotion(
                    "confused" if previous == "pain" else previous)
            except Exception:
                pass
        on_done, self._anim_on_done = self._anim_on_done, None
        if on_done is not None:
            try:
                on_done()
            except Exception:
                logger.exception("avatar movement on_done failed")

    def _cancel_movement(self) -> None:
        # GUI thread only; no on_done, emotion restored.
        if self._anim is not None:
            self._anim = None
            self._anim_on_done = None
            if self._anim_prev_emotion is not None:
                previous = self._anim_prev_emotion
                self._anim_prev_emotion = None
                self.emotion = previous
                try:
                    self._state.set_emotion(
                        "confused" if previous == "pain" else previous)
                except Exception:
                    pass

    def stop_moving(self) -> None:
        """Cancel any movement/pose and return to idle."""
        self._dispatch(self._cancel_movement)

    def wave(self, seconds: float = 2.4, on_done=None) -> None:
        """Wave her hand happily (হাত নাড়ো), sleeve fluttering."""
        def impl():
            self._start_animation(
                Animation("wave", time.monotonic(), duration=seconds),
                on_done=on_done, emotion="happy")
        self._dispatch(impl)

    def dance(self, seconds: float = 6.0, on_done=None) -> None:
        """Bounce + sway + tilt + spin pulses, happy, for ``seconds``."""
        def impl():
            self._start_animation(
                Animation("dance", time.monotonic(), duration=seconds),
                on_done=on_done, emotion="happy")
        self._dispatch(impl)

    def jump(self, height: float = 90.0, on_done=None) -> None:
        """Squash-stretch jump arc."""
        def impl():
            self._start_animation(
                Animation("jump", time.monotonic(), duration=0.65,
                          height=height), on_done=on_done)
        self._dispatch(impl)

    def spin(self, on_done=None) -> None:
        """One full 360-degree spin with a little hop."""
        def impl():
            self._start_animation(
                Animation("spin", time.monotonic(), duration=0.8),
                on_done=on_done)
        self._dispatch(impl)

    def sit(self) -> None:
        """Sit down: lowered, slightly squashed, still (held pose)."""
        def impl():
            self._start_animation(
                Animation("sit", time.monotonic()), emotion="neutral")
        self._dispatch(impl)

    def sleep(self) -> None:
        """Sleep: sitting, eyes closed, slow breathing (held pose)."""
        def impl():
            self._start_animation(
                Animation("sleep", time.monotonic()), emotion="neutral")
        self._dispatch(impl)

    def _move_impl(self, target, speed, bob_amplitude, bob_hz, lean,
                   on_done):
        start = (self.window.winfo_x(), self.window.winfo_y())
        distance = math.hypot(target[0] - start[0], target[1] - start[1])
        duration = max(0.35, distance / max(1.0, speed))
        self._last_geometry = start
        self._start_animation(
            Animation("move", time.monotonic(), duration=duration,
                      from_pos=start, to_pos=target,
                      bob_amplitude=bob_amplitude, bob_hz=bob_hz,
                      lean=lean), on_done=on_done)

    def run_to(self, x: int | None = None, y: int | None = None,
               on_done=None) -> None:
        """Run fast across the screen (flips to face direction).

        With no ``x``, runs to the opposite side of the screen.
        """
        def impl():
            if x is None:
                screen_w = self.window.winfo_screenwidth()
                centre = self.window.winfo_x() + self._width // 2
                target_x = (24 if centre > screen_w // 2
                            else screen_w - self._width - 24)
            else:
                target_x = int(x)
            target_y = self.window.winfo_y() if y is None else int(y)
            self._move_impl((target_x, target_y), speed=950,
                            bob_amplitude=10, bob_hz=3.2, lean=7,
                            on_done=on_done)
        self._dispatch(impl)

    def walk_to(self, x: int | None = None, y: int | None = None,
                on_done=None) -> None:
        """Walk (slower, gentle bob, leg swing) to (x, y).

        With no ``x`` (voice 'হাঁটো'), walks to the opposite side.
        """
        def impl():
            if x is None:
                screen_w = self.window.winfo_screenwidth()
                centre = self.window.winfo_x() + self._width // 2
                target_x = (24 if centre > screen_w // 2
                            else screen_w - self._width - 24)
            else:
                target_x = int(x)
            target_y = self.window.winfo_y() if y is None else int(y)
            self._move_impl((target_x, target_y), speed=230,
                            bob_amplitude=4, bob_hz=1.8, lean=3,
                            on_done=on_done)
        self._dispatch(impl)

    def move_to(self, position, on_done=None) -> None:
        """Move to a named position or (x, y) tuple.

        Names: left/right/top/bottom/top-left/top-right/
        bottom-left/bottom-right/center.
        """
        if isinstance(position, str):
            named_position(position, 1920, 1080, 100, 100)  # validate
        elif not (isinstance(position, (tuple, list))
                  and len(position) == 2):
            raise ValueError(
                "position must be a name like 'bottom-right' or (x, y)")
        def impl():
            if isinstance(position, str):
                target = named_position(
                    position, self.window.winfo_screenwidth(),
                    self.window.winfo_screenheight(),
                    self._width, self._height)
            else:
                target = (int(position[0]), int(position[1]))
            self._move_impl(target, speed=420, bob_amplitude=5,
                            bob_hz=2.2, lean=4, on_done=on_done)
        self._dispatch(impl)


    # -- Desktop Mate (v2.8.0) ---------------------------------------------
    @property
    def desktop_mate(self) -> bool:
        return self._desktop_mate

    def set_desktop_mate(self, on: bool) -> None:
        def impl():
            self._desktop_mate = bool(on)
            self._save_config(desktop_mate=self._desktop_mate)
            if self._desktop_mate:
                self._mate_next_at = time.monotonic() + 0.5
                self.show_bubble("ডেস্কটপ মেট মোড চালু! 🪟")
            else:
                self._fall = None
                self._cancel_movement()
                self.show_bubble("ঠিক আছে, চুপ করে থাকছি।")
        self._dispatch(impl)

    def _refresh_surfaces(self, force: bool = False) -> list:
        now = time.monotonic()
        if not force and now - self._surfaces_at < 5.0 and self._surfaces:
            return self._surfaces
        self._surfaces_at = now
        sw = self.window.winfo_screenwidth()
        sh = self.window.winfo_screenheight()
        surfaces = _mate.screen_surfaces(sw, sh, _mate.work_area_bottom())
        surfaces += _mate.window_surfaces(
            _mate.enumerate_window_rects(), sw, sh)
        self._surfaces = surfaces
        return surfaces

    def _sit_on(self, surface, x: int | None = None) -> None:
        # GUI thread: walk/glide to the ledge, then sit & dangle.
        if x is None:
            x = self.window.winfo_x()
        target = _mate.sit_position(surface, x, self._width, self._height)
        self._surface = surface
        def done():
            self._start_animation(
                Animation("dangle", time.monotonic()), emotion="happy")
            self._mate_until = time.monotonic() + random.uniform(7, 14)
            self._save_position()
        self._move_impl(target, speed=520, bob_amplitude=5, bob_hz=2.0,
                        lean=3, on_done=done)

    def _sit_taskbar_impl(self) -> None:
        if self._destroyed or self._minimized or not self._visible:
            return
        surfaces = self._refresh_surfaces(force=True)
        taskbar = next((s for s in surfaces if s.kind == "taskbar"),
                       surfaces[0])
        self._sit_on(taskbar)

    def sit_taskbar(self) -> None:
        """টাস্কবারের ওপরে বসে পা দোলাবে।"""
        self._dispatch(self._sit_taskbar_impl)

    def sit_window(self) -> None:
        """কোনো জানালার (window) ওপরে বসবে; না পেলে টাস্কবারে।"""
        def impl():
            surfaces = self._refresh_surfaces(force=True)
            wins = [s for s in surfaces if s.kind == "window"]
            if not wins:
                self.show_bubble("কোনো জানালা পেলাম না, টাস্কবারেই বসি! 📌")
                self._sit_taskbar_impl()
                return
            cx = self.window.winfo_x() + self._width // 2
            best = min(wins, key=lambda s: abs((s.left + s.right) // 2 - cx)
                       + abs(s.top - self.window.winfo_y()))
            self.show_bubble(f"এই জানালাটায় বসছি! 🪟")
            self._sit_on(best)
        self._dispatch(impl)

    def sit_edge(self) -> None:
        self.sit_taskbar()

    def dangle(self) -> None:
        """যেখানে আছে সেখানেই বসে পা দোলাবে।"""
        def impl():
            self._start_animation(
                Animation("dangle", time.monotonic()), emotion="happy")
            self._mate_until = time.monotonic() + 18
        self._dispatch(impl)

    def wander(self) -> None:
        """নিজে নিজে ডেস্কটপে ঘুরবে (Desktop Mate মোড চালু করে)।"""
        def impl():
            self._desktop_mate = True
            self._save_config(desktop_mate=True)
            self._cancel_movement()
            self._mate_next_at = time.monotonic()
            self.show_bubble("ঘুরতে বেরোলাম! 🚶")
        self._dispatch(impl)

    def follow_mouse(self) -> None:
        """মাউস কার্সরের কাছে এসে বসবে।"""
        def impl():
            try:
                mx = self.window.winfo_pointerx()
            except Exception:
                mx = self.window.winfo_x()
            surfaces = self._refresh_surfaces()
            feet = self.window.winfo_y() + self._height
            surface = _mate.nearest_surface_below(
                surfaces, mx - self._width // 2, self._width, feet) \
                or next((s for s in surfaces if s.kind == "taskbar"), None)
            if surface is not None:
                self._sit_on(surface, x=mx - self._width // 2)
        self._dispatch(impl)

    def peek(self) -> None:
        """স্ক্রিনের ধার থেকে উঁকি দেবে।"""
        def impl():
            sw = self.window.winfo_screenwidth()
            cx = self.window.winfo_x() + self._width // 2
            left = cx < sw // 2
            target = (-self._width // 3 if left
                      else sw - (2 * self._width) // 3,
                      self.window.winfo_y())
            def done():
                self._start_animation(
                    Animation("peek", time.monotonic(),
                              lean=1 if left else -1), emotion="happy")
                self._mate_until = time.monotonic() + random.uniform(4, 7)
            self._move_impl(target, speed=560, bob_amplitude=4, bob_hz=2.2,
                            lean=3, on_done=done)
        self._dispatch(impl)

    def stretch(self) -> None:
        def impl():
            self._start_animation(
                Animation("stretch", time.monotonic(), duration=1.6),
                emotion="happy")
        self._dispatch(impl)

    # -- speech bubble ------------------------------------------------------
    def _make_bubble(self) -> None:
        try:
            bubble = tk.Toplevel(self.window)
            bubble.overrideredirect(True)
            try:
                bubble.attributes("-topmost", True)
            except Exception:
                pass
            label = tk.Label(bubble, text="", bg="#fff7ed", fg="#3b2f2f",
                             font=("Segoe UI", 11), padx=10, pady=5,
                             wraplength=240, justify="center",
                             borderwidth=1, relief="solid")
            label.pack()
            bubble.withdraw()
            self._bubble, self._bubble_label = bubble, label
        except Exception:
            self._bubble = self._bubble_label = None

    def show_bubble(self, text: str, seconds: float = 3.2) -> None:
        def impl():
            if self._bubble is None or self._destroyed:
                return
            try:
                self._bubble_label.configure(text=str(text))
                self._bubble.deiconify()
                self._bubble.lift()
                self._bubble_until = time.monotonic() + seconds
                self._place_bubble()
            except Exception:
                pass
        self._dispatch(impl)

    def _place_bubble(self) -> None:
        if self._bubble is None:
            return
        try:
            self._bubble.update_idletasks()
            bw = self._bubble.winfo_reqwidth()
            bh = self._bubble.winfo_reqheight()
            sw = self.window.winfo_screenwidth()
            x = self.window.winfo_x() + (self._width - bw) // 2
            x = max(4, min(sw - bw - 4, x))
            y = max(4, self.window.winfo_y() - bh - 6)
            self._bubble.geometry(f"+{x}+{y}")
        except Exception:
            pass

    def _on_hover(self, event=None) -> None:
        now = time.monotonic()
        if now - self._hover_at < 20 or self._talking:
            return
        self._hover_at = now
        try:
            self._state.set_emotion("happy")
        except Exception:
            pass
        if self._desktop_mate and random.random() < 0.5:
            self.show_bubble(random.choice(
                ("হাই! 👋", "কী করছো? 😊", "আমাকে দেখছো? 💕")), 2.2)

    def _on_leave(self, event=None) -> None:
        if not self._talking and self.emotion == "neutral":
            try:
                self._state.set_emotion("neutral")
            except Exception:
                pass

    # -- physics + autonomous life ------------------------------------------
    def _drop_physics(self) -> None:
        # GUI thread, after a drag ends: snap to edge, sit, or fall.
        try:
            self.window.update_idletasks()
        except Exception:
            pass
        x, y = self.window.winfo_x(), self.window.winfo_y()
        sw = self.window.winfo_screenwidth()
        sh = self.window.winfo_screenheight()
        sx, sy, edge = _mate.snap_to_edge(x, y, self._width, self._height,
                                          sw, sh)
        if edge in ("left", "right"):
            self.window.geometry(f"+{sx}+{sy}")
            self._surface = None
            self._start_animation(
                Animation("peek", time.monotonic(),
                          lean=1 if edge == "left" else -1),
                emotion="happy")
            self._mate_until = time.monotonic() + random.uniform(4, 7)
            self._save_position()
            return
        surfaces = self._refresh_surfaces(force=True)
        feet = y + self._height - round(self._height * 0.16)
        surface = _mate.nearest_surface_below(surfaces, x, self._width, feet)
        if surface is None:
            self._save_position()
            return
        target_x, target_y = _mate.sit_position(
            surface, x, self._width, self._height)
        self._surface = surface
        if target_y - y <= 26:            # close enough: just sit
            self.window.geometry(f"+{target_x}+{target_y}")
            self._start_animation(
                Animation("dangle", time.monotonic()), emotion="happy")
            self._mate_until = time.monotonic() + random.uniform(7, 14)
            self._save_position()
            return
        self.window.geometry(f"+{target_x}+{y}")
        self._cancel_movement()
        self._fall = _mate.Fall(y, target_y)
        self._fall_last = time.monotonic()
        try:
            self._state.set_emotion("confused")
        except Exception:
            pass
        self.show_bubble(random.choice(_mate.DROP_LINES), 1.6)

    def _land(self) -> None:
        self._fall = None
        self._shake_start = time.monotonic()
        try:
            self._state.set_emotion("happy")
        except Exception:
            pass
        self.show_bubble(random.choice(_mate.LAND_LINES), 2.4)
        self._start_animation(
            Animation("dangle", time.monotonic()), emotion="happy")
        self._mate_until = time.monotonic() + random.uniform(7, 14)
        self._save_position()

    def _mate_tick(self) -> None:
        now = time.monotonic()
        if self._bubble is not None:
            if now > self._bubble_until:
                try:
                    self._bubble.withdraw()
                except Exception:
                    pass
                self._bubble_until = float("inf")
            elif self._bubble_until != float("inf"):
                self._place_bubble()
        if not self._desktop_mate or self._dragging:
            return
        if self._fall is not None:
            dt = now - self._fall_last
            self._fall_last = now
            y, done = self._fall.step(dt)
            self.window.geometry(
                f"+{self.window.winfo_x()}+{round(y)}")
            if done:
                self._land()
            return
        # জানালা সরে গেলে/বন্ধ হলে তার ওপর বসে থাকা যাবে না: পড়বে।
        if self._surface is not None and self._surface.kind == "window" \
                and self._anim is not None \
                and self._anim.kind in ("dangle", "sit"):
            surfaces = self._refresh_surfaces()
            match = next((s for s in surfaces if s.kind == "window"
                          and s.title == self._surface.title
                          and abs(s.top - self._surface.top) <= 8), None)
            if match is None:
                self._surface = None
                self._cancel_movement()
                self._drop_physics()
                return
            self._surface = match
        if self._talking:
            return
        # Held pose finished its time -> decide the next act.
        if self._anim is not None and self._anim.kind in (
                "dangle", "peek", "sit", "sleep") and now >= self._mate_until:
            self._cancel_movement()
            self._mate_next_at = now
        if self._anim is not None or now < self._mate_next_at:
            return
        sitting = self._surface is not None
        behaviour = _mate.plan_behaviour(sitting=sitting)
        if behaviour.line:
            self.show_bubble(behaviour.line, 3.0)
        kind = behaviour.kind
        if kind == "dangle" or not sitting:
            if self._surface is not None:
                self._start_animation(
                    Animation("dangle", now), emotion="happy")
                self._mate_until = now + behaviour.seconds
            else:
                self._sit_taskbar_impl()
        elif kind == "stroll" and self._surface is not None:
            target_x = _mate.stroll_target(
                self._surface, self.window.winfo_x(), self._width)
            _tx, target_y = _mate.sit_position(
                self._surface, target_x, self._width, self._height)
            def done():
                self._start_animation(
                    Animation("dangle", time.monotonic()), emotion="happy")
                self._mate_until = time.monotonic() + random.uniform(6, 12)
            self._move_impl((target_x, target_y), speed=150,
                            bob_amplitude=4, bob_hz=1.8, lean=3,
                            on_done=done)
        elif kind == "wave":
            self.wave(seconds=behaviour.seconds)
            self._mate_next_at = now + behaviour.seconds + random.uniform(2, 6)
        elif kind == "stretch":
            self.stretch()
            self._mate_next_at = now + behaviour.seconds + random.uniform(2, 6)
        elif kind == "hop":
            self.jump(height=55)
            self._mate_next_at = now + behaviour.seconds + random.uniform(2, 6)
        elif kind == "peek":
            self.peek()
        elif kind == "nap":
            self._start_animation(
                Animation("sleep", now), emotion="neutral")
            self._mate_until = now + behaviour.seconds
            self.show_bubble("একটু ঘুমাই… 💤", 2.6)
        elif kind == "look":
            try:
                mx = self.window.winfo_pointerx()
            except Exception:
                mx = self.window.winfo_x()
            sprite = _mate.look_sprite(
                self.window.winfo_x() + self._width / 2, mx)
            if sprite:
                self._sprite_override = sprite
                self._override_until = now + behaviour.seconds
            self._mate_next_at = now + behaviour.seconds + random.uniform(1, 4)
        else:
            self._mate_next_at = now + behaviour.seconds

    def destroy(self) -> None:
        def impl():
            if self._destroyed:
                return
            self._save_position()
            self._destroyed = True
            if getattr(self, "_bubble", None) is not None:
                try:
                    self._bubble.destroy()
                except Exception:
                    pass
            for after_id in (self._after_id, self._click_after_id,
                             self._pain_after_id, self._close_after_id):
                if after_id is not None:
                    try:
                        self.window.after_cancel(after_id)
                    except Exception:
                        pass
            self.window.destroy()
        self._dispatch(impl)

    def _on_closing(self) -> None:             # old name
        self.destroy()

    def run(self) -> None:
        """Enter the Tk mainloop (standalone use; GUI thread only)."""
        self.window.mainloop()

    mainloop = run

    # -- mouse interaction (GUI thread) ---------------------------------------
    def _press(self, event) -> None:
        self._fall = None
        self._mate_next_at = time.monotonic() + 6
        self._drag_offset = (event.x_root - self.window.winfo_x(),
                             event.y_root - self.window.winfo_y())
        self._press_pos = (event.x_root, event.y_root)
        self._press_time = time.monotonic()
        self._dragging = False

    def _drag_move(self, event) -> None:
        if not self._dragging:
            dx = event.x_root - self._press_pos[0]
            dy = event.y_root - self._press_pos[1]
            if dx * dx + dy * dy <= _DRAG_THRESHOLD_PX ** 2:
                return                    # still possibly a click
            self._dragging = True
            self._cancel_pending_click()  # grabbing her is not a click
            self._cancel_movement()       # dragging cancels movement
        x = event.x_root - self._drag_offset[0]
        y = event.y_root - self._drag_offset[1]
        self.window.geometry(f"+{x}+{y}")

    def _release(self, event) -> None:
        if self._dragging:
            self._dragging = False
            if self._desktop_mate:
                self._drop_physics()      # ছেড়ে দিলে পড়ে/বসে যাবে
            else:
                self._save_position()
            return                        # drag: no pain reaction
        if time.monotonic() - self._press_time > _MAX_CLICK_SECONDS:
            return                        # long press = holding, not a click
        self._classifier.feed_click()     # may emit "close" immediately
        self._schedule_click_poll()

    # Backwards-compatible names.
    _drag_start = _press
    _drag_end = _release

    def _cancel_pending_click(self) -> None:
        self._classifier.cancel()
        if self._click_after_id is not None:
            try:
                self.window.after_cancel(self._click_after_id)
            except Exception:
                pass
            self._click_after_id = None

    def _schedule_click_poll(self) -> None:
        if self._click_after_id is not None:
            try:
                self.window.after_cancel(self._click_after_id)
            except Exception:
                pass
            self._click_after_id = None
        deadline = self._classifier.next_deadline()
        if deadline is not None and not self._destroyed:
            delay_ms = max(1, int((deadline - time.monotonic()) * 1000) + 5)
            self._click_after_id = self.window.after(
                delay_ms, self._poll_clicks)

    def _poll_clicks(self) -> None:
        self._click_after_id = None
        if not self._destroyed:
            self._classifier.poll()       # emits single/double via callback

    def _on_click_action(self, action: str) -> None:
        if action == ClickAction.SINGLE:
            self._tap_cycle()
        elif action == ClickAction.DOUBLE:
            self._double_click()
        elif action == ClickAction.CLOSE:
            self._goodbye_and_close()

    def _speak_line(self, text: str) -> None:
        self.show_bubble(text)
        if self.on_click_reaction is not None:
            try:
                self.on_click_reaction(text)
            except Exception:
                logger.exception("avatar click-reaction callback failed")

    def _tap_cycle(self) -> None:
        """এক tap: কিমোনো আয়েশা -> নীলা -> নিজের ছবি -> আবার।
        নতুন চরিত্র হাত নেড়ে নিজের নাম বলবে।"""
        cycle = tap_cycle_variants()
        if not cycle:
            return
        idx = cycle.index(self._variant) if self._variant in cycle else -1
        nxt = cycle[(idx + 1) % len(cycle)]
        self.set_variant(nxt)
        self._sprite_override = None
        try:
            self._state.set_emotion("happy")
        except Exception:
            pass
        self.wave(seconds=1.6)
        label = variant_label(nxt)
        name = label.split("(")[0].strip() or nxt
        self._speak_line(f"হাই! আমি {name}।")

    def _pain_reaction(self) -> None:
        """Single click: hurt face, flinch, cute Bangla complaint."""
        if self._pre_pain_emotion is None and self.emotion != "pain":
            self._pre_pain_emotion = self.emotion
        self._pain_token += 1
        token = self._pain_token
        self.emotion = "pain"
        self._sprite_override = "images/pain.png"
        # Show the hurt face ~0.7 s even if TTS lip-sync starts,
        # then talk frames may take over until the emotion reverts.
        self._override_until = time.monotonic() + 0.7
        self._shake_start = time.monotonic()
        lines = [line for line in PAIN_LINES
                 if line != self._last_pain_line] or list(PAIN_LINES)
        self._last_pain_line = random.choice(lines)
        self._speak_line(self._last_pain_line)
        if self._pain_after_id is not None:
            try:
                self.window.after_cancel(self._pain_after_id)
            except Exception:
                pass
        self._pain_after_id = self.window.after(
            _PAIN_REVERT_MS, lambda: self._revert_pain(token))

    def _revert_pain(self, token: int) -> None:
        self._pain_after_id = None
        if self._destroyed or token != self._pain_token:
            return                        # newer emotion/pain took over
        previous = self._pre_pain_emotion or "neutral"
        self._pre_pain_emotion = None
        self.emotion = previous
        self._sprite_override = None
        try:
            self._state.set_emotion(
                "confused" if previous == "pain" else previous)
        except Exception:
            pass

    def _double_click(self, event=None) -> None:
        handled = False
        if self.on_double_click is not None:
            try:
                handled = self.on_double_click() is True
            except Exception:
                logger.exception("avatar double-click callback failed")
        if not handled:
            self.minimize()

    def _goodbye_and_close(self) -> None:
        """4 rapid clicks: goodbye, then on_close or destroy."""
        if self._closing or self._destroyed:
            return
        self._closing = True
        self._cancel_pending_click()
        self._cancel_movement()
        self._pain_token += 1
        self.emotion = "sad"
        self._sprite_override = None
        try:
            self._state.set_emotion("sad")
        except Exception:
            pass
        self._speak_line(GOODBYE_LINE)
        self._close_after_id = self.window.after(
            _GOODBYE_DELAY_MS, self._do_close)

    def _do_close(self) -> None:
        self._close_after_id = None
        if self.on_close is not None:
            try:
                self.on_close()
                return
            except Exception:
                logger.exception("avatar on_close callback failed; "
                                 "destroying avatar window")
        self.destroy()

    def _popup_menu(self, event) -> None:
        self._cancel_pending_click()
        menu = tk.Menu(self.window, tearoff=0)
        menu.add_command(label="লুকাও (Hide)" if self._visible
                         else "দেখাও (Show)", command=self.toggle)
        menu.add_command(label="টাস্কবারে লুকাও (Minimize)",
                         command=self.minimize)
        appearance = tk.Menu(menu, tearoff=0)
        for name in available_variants():
            appearance.add_command(
                label=("✓ " if name == self._variant else "   ")
                      + variant_label(name),
                command=lambda n=name: self.set_variant(n))
        appearance.add_separator()
        appearance.add_command(label="➕ আমার ছবি যোগ করো (Add my picture)",
                               command=self.add_custom_picture)
        appearance.add_separator()
        appearance.add_command(label="বড় করো (Bigger)",
                               command=lambda: self.set_size(self.size + 30))
        appearance.add_command(label="ছোট করো (Smaller)",
                               command=lambda: self.set_size(self.size - 30))
        appearance.add_command(
            label="আরও স্পষ্ট (More opaque)",
            command=lambda: self.set_opacity(self._opacity + 0.1))
        appearance.add_command(
            label="আরও স্বচ্ছ (More transparent)",
            command=lambda: self.set_opacity(self._opacity - 0.1))
        menu.add_cascade(label="ক্যারেক্টার বদলাও / সাজ (Character)", menu=appearance)
        movement = tk.Menu(menu, tearoff=0)
        movement.add_command(label="হাত নাড়ো (Wave)", command=self.wave)
        movement.add_command(label="নাচো (Dance)", command=self.dance)
        movement.add_command(label="দৌড়াও (Run)", command=self.run_to)
        movement.add_command(label="লাফ দাও (Jump)", command=self.jump)
        movement.add_command(label="ঘোরো (Spin)", command=self.spin)
        movement.add_command(label="বসো (Sit)", command=self.sit)
        movement.add_command(label="ঘুমাও (Sleep)", command=self.sleep)
        movement.add_command(label="থামো (Stop moving)",
                             command=self.stop_moving)
        menu.add_cascade(label="নড়াচড়া (Movement)", menu=movement)
        mate = tk.Menu(menu, tearoff=0)
        mate.add_command(
            label=("✓ 🪟 ডেস্কটপ মেট মোড" if self._desktop_mate
                   else "   🪟 ডেস্কটপ মেট মোড"),
            command=lambda: self.set_desktop_mate(not self._desktop_mate))
        mate.add_command(label="📌 টাস্কবারে বসো", command=self.sit_taskbar)
        mate.add_command(label="🪟 জানালার ওপরে বসো", command=self.sit_window)
        mate.add_command(label="🦶 পা দোলাও", command=self.dangle)
        mate.add_command(label="🚶 নিজে নিজে ঘোরো", command=self.wander)
        mate.add_command(label="🖱️ মাউসের কাছে এসো",
                         command=self.follow_mouse)
        mate.add_command(label="👀 উঁকি দাও", command=self.peek)
        menu.add_cascade(label="ডেস্কটপ মেট (Desktop Mate)", menu=mate)
        emotions = tk.Menu(menu, tearoff=0)
        for name in EMOTIONS:
            emotions.add_command(
                label=("✓ " if name == self.emotion else "   ") + name,
                command=lambda n=name: self.set_emotion(n))
        menu.add_cascade(label="Emotion", menu=emotions)
        # মুখ শুধু আসল কণ্ঠ বাজলেই নড়বে — হাতে start নয়,
        # শুধু থামানো যাবে।
        if self._talking:
            menu.add_command(label="কথা থামাও (Stop talking)",
                             command=self.stop_talking)
        menu.add_separator()
        menu.add_command(label="বন্ধ করো (Close)",
                         command=self._goodbye_and_close)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()


# Compatibility aliases for older modules (main.py, character_launcher.py…).
FloatingCharacterWindow = FloatingAvatar

__all__ = ["FloatingAvatar", "FloatingCharacterWindow", "Emotion",
           "EMOTIONS", "normalize_emotion_name", "load_sprite_image",
           "sprite_path", "ASSETS_DIR", "ClickClassifier", "ClickAction",
           "PAIN_LINES", "GOODBYE_LINE", "VARIANT_LABELS_BN", "DEFAULT_VARIANT",
           "available_variants", "variant_label"]


if __name__ == "__main__":                     # standalone demo
    logging.basicConfig(level=logging.INFO)
    avatar = FloatingAvatar()
    demo = list(EMOTIONS)

    def cycle(i=0):
        avatar.set_emotion(demo[i % len(demo)])
        if demo[i % len(demo)] in ("happy", "excited"):
            avatar.start_talking()
        else:
            avatar.stop_talking()
        avatar.window.after(2500, cycle, i + 1)

    avatar.window.after(600, cycle)
    avatar.run()
