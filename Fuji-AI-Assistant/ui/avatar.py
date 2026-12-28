"""In-window Ayesha avatar widget + compatibility re-exports.

The floating (always-on-top) avatar is :class:`FloatingAvatar` in
``ui.floating_avatar``; this module re-exports it and adds
:class:`AvatarWidget`, the same sprite character embedded inside an
existing window/frame.  Both share the sprite set in ``assets/`` and
the headless logic in ``assets/avatar/`` -- no duplicated drawing
code and no external URLs.

Importing this module never creates a window and works headless.
"""

from __future__ import annotations

import logging
import queue
import threading

try:
    import tkinter as tk
except Exception:                                    # pragma: no cover
    tk = None

try:
    from .floating_avatar import (EMOTIONS, PAIN_LINES, VARIANT_LABELS_BN,
                                  ClickClassifier, Emotion, FloatingAvatar,
                                  FloatingCharacterWindow,
                                  available_variants, load_sprite_image,
                                  normalize_emotion_name)
except ImportError:                                  # run as top-level module
    from floating_avatar import (EMOTIONS, PAIN_LINES, VARIANT_LABELS_BN,
                                 ClickClassifier, Emotion, FloatingAvatar,
                                 FloatingCharacterWindow,
                                 available_variants, load_sprite_image,
                                 normalize_emotion_name)

logger = logging.getLogger(__name__)

__all__ = ["FloatingAvatar", "FloatingCharacterWindow", "AvatarWidget",
           "AvatarManager", "AvatarService", "Emotion", "EMOTIONS",
           "ClickClassifier", "PAIN_LINES", "VARIANT_LABELS_BN",
           "available_variants"]


class AvatarWidget:
    """Ayesha embedded in a parent frame (same API flavour as floating).

    Usage::

        widget = AvatarWidget(parent_frame, size=220)
        widget.pack()
        widget.set_emotion("happy"); widget.start_talking()
    """

    def __init__(self, parent, size: int = 220, bg=None):
        if tk is None:
            raise RuntimeError("AvatarWidget needs tkinter, which is not "
                               "available in this Python installation.")
        try:
            from PIL import ImageTk
        except Exception as exc:
            raise RuntimeError("AvatarWidget needs Pillow (PIL) with "
                               "ImageTk; pip install Pillow") from exc
        self._ImageTk = ImageTk
        self.size = int(size)
        self.emotion = "neutral"
        self._queue: queue.Queue = queue.Queue()
        self._gui_thread = threading.get_ident()
        self._destroyed = False
        self._photos: dict[str, object] = {}
        self._current: str | None = None
        self._sprite_override: str | None = None

        # Reuse the floating avatar's headless state machine.
        try:
            from .floating_avatar import _make_state
        except ImportError:
            from floating_avatar import _make_state
        self._state = _make_state()

        kwargs = {"borderwidth": 0, "highlightthickness": 0}
        if bg is not None:
            kwargs["bg"] = bg
        self.widget = tk.Label(parent, **kwargs)
        self._show("ayesha.png")
        self.widget.bind("<Destroy>", self._on_destroy)
        self.widget.after(100, self._tick)

    # -- geometry passthrough -------------------------------------------------
    def pack(self, **kwargs):
        self.widget.pack(**kwargs)
        return self

    def grid(self, **kwargs):
        self.widget.grid(**kwargs)
        return self

    def place(self, **kwargs):
        self.widget.place(**kwargs)
        return self

    # -- thread-safe dispatch ---------------------------------------------------
    def _dispatch(self, fn) -> None:
        if self._destroyed:
            return
        if threading.get_ident() == self._gui_thread:
            fn()
        else:
            self._queue.put(fn)

    def _tick(self) -> None:
        if self._destroyed:
            return
        while True:
            try:
                self._queue.get_nowait()()
            except queue.Empty:
                break
            except Exception:
                logger.exception("avatar widget queued call failed")
        try:
            self._show(self._sprite_override or self._state.update().sprite)
        except Exception:
            logger.exception("avatar widget tick failed")
        if not self._destroyed:
            self.widget.after(100, self._tick)

    def _show(self, relpath: str) -> None:
        if relpath == self._current:
            return
        photo = self._photos.get(relpath)
        if photo is None:
            photo = self._ImageTk.PhotoImage(
                load_sprite_image(relpath, self.size))
            self._photos[relpath] = photo
        self.widget.configure(image=photo)
        self._current = relpath

    def _on_destroy(self, event=None) -> None:
        self._destroyed = True

    # -- public API (callable from any thread) ----------------------------------
    def set_emotion(self, name) -> None:
        canonical = normalize_emotion_name(name)
        self.emotion = canonical
        if canonical == "pain":
            self._sprite_override = "images/pain.png"
            self._dispatch(lambda: self._state.set_emotion("confused"))
        else:
            self._sprite_override = None
            self._dispatch(lambda: self._state.set_emotion(canonical))

    def get_emotion(self) -> str:
        return self.emotion

    def start_talking(self) -> None:
        self._dispatch(self._state.start_talking)

    def stop_talking(self) -> None:
        self._dispatch(self._state.stop_talking)

    def set_mouth_open(self, value: float) -> None:
        v = max(0.0, min(1.0, float(value)))
        self._dispatch(lambda: self._state.set_mouth_open(v))

    def feed_amplitude(self, amplitude: float) -> None:
        self._dispatch(lambda: self._state.feed_amplitude(amplitude))

    def destroy(self) -> None:
        def impl():
            self._destroyed = True
            self.widget.destroy()
        self._dispatch(impl)


class AvatarManager:
    """Compatibility wrapper (old API): owns an AvatarWidget in a frame."""

    def __init__(self, parent_frame, size: int = 220):
        self.avatar = AvatarWidget(parent_frame, size=size)
        self.avatar.pack()

    def set_emotion(self, emotion) -> None:
        self.avatar.set_emotion(emotion)

    def get_emotion(self) -> str:
        return self.avatar.get_emotion()

    def start_update_loop(self, update_interval: int = 100) -> None:
        pass        # AvatarWidget animates itself via after()

    def stop(self) -> None:
        self.avatar.destroy()


class AvatarService:
    """Compatibility shim (old API) backed by the local sprite set."""

    def __init__(self, window_width: int = 1000, window_height: int = 700):
        self.window_width = window_width
        self.window_height = window_height
        self.current_emotion = Emotion.NEUTRAL
        self.avatar_width = 300

    def set_emotion(self, emotion) -> None:
        self.current_emotion = Emotion(normalize_emotion_name(emotion))

    def get_avatar_image(self):
        """Current emotion sprite as a PIL image (300px wide)."""
        rel = ("ayesha.png" if self.current_emotion is Emotion.NEUTRAL
               else f"images/{self.current_emotion.value}.png")
        return load_sprite_image(rel, self.avatar_width)

    def create_avatar_widget(self, parent_frame) -> AvatarWidget:
        return AvatarWidget(parent_frame, size=self.avatar_width).pack()
