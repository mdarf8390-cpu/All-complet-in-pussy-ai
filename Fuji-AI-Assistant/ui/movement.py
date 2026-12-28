"""Headless movement/animation math for Ayesha's floating avatar.

Pure logic -- no Tk, no display -- so tweening can be unit-tested
with a fake clock (``tests/test_avatar_movement.py``).
``ui.floating_avatar.FloatingAvatar`` samples an :class:`Animation`
every GUI tick and applies the returned :class:`Transform` to the
window position and sprite image (rotate/flip/squash via Pillow).

Animation kinds: ``move`` (walk/run/move_to, eased position tween
with bob + facing flip + leg/arm swing sprite frames), ``dance``
(bounce/sway/tilt/spin pulses + dance frames), ``wave`` (hand-wave
frames), ``jump`` (squash-stretch arc), ``spin`` (360° rotation),
and the held poses ``sit`` / ``sleep`` (lowered, still / breathing).
Sprite frames (walk1-4/run1-4/dance1-4/wave1-3/...) are generated
per variant by ``tools/generate_assets.py``; cloth (kimono hem and
sleeves) and hair sway are baked into those frames -- gentle in
idle, stronger while walking/dancing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

__all__ = ["Transform", "Animation", "ease_in_out", "ease_out",
           "lerp", "tween_position", "named_position",
           "POSITION_NAMES", "flip_for_direction"]

POSITION_NAMES = ("left", "right", "top", "bottom", "top-left",
                  "top-right", "bottom-left", "bottom-right", "center")


def clamp01(t: float) -> float:
    return max(0.0, min(1.0, float(t)))


def ease_in_out(t: float) -> float:
    t = clamp01(t)
    return t * t * (3 - 2 * t)                    # smoothstep


def ease_out(t: float) -> float:
    t = clamp01(t)
    return 1 - (1 - t) ** 3


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def tween_position(start, end, t: float, easing=ease_in_out):
    """Eased (x, y) between two points at progress ``t`` (0..1)."""
    e = easing(t)
    return (lerp(start[0], end[0], e), lerp(start[1], end[1], e))


def named_position(name: str, screen_w: int, screen_h: int,
                   win_w: int, win_h: int, margin: int = 24,
                   bottom_margin: int = 72) -> tuple[int, int]:
    """Window top-left for a named screen position.

    ``bottom_margin`` leaves room for the Windows taskbar.
    Raises ValueError for unknown names.
    """
    key = str(name).strip().lower().replace("_", "-").replace(" ", "-")
    left, right = margin, max(margin, screen_w - win_w - margin)
    top = margin
    bottom = max(margin, screen_h - win_h - bottom_margin)
    cx, cy = (screen_w - win_w) // 2, (screen_h - win_h) // 2
    table = {
        "left": (left, cy), "right": (right, cy),
        "top": (cx, top), "bottom": (cx, bottom),
        "top-left": (left, top), "top-right": (right, top),
        "bottom-left": (left, bottom), "bottom-right": (right, bottom),
        "center": (cx, cy), "centre": (cx, cy),
    }
    if key not in table:
        raise ValueError(
            f"unknown position {name!r}; expected one of "
            f"{', '.join(POSITION_NAMES)} or an (x, y) tuple")
    return table[key]


def flip_for_direction(dx: float) -> bool:
    """Sprite faces right by default; flip when moving left."""
    return dx < -1


@dataclass
class Transform:
    """One sampled animation frame.

    ``x``/``y``: absolute window position (None = don't move window).
    ``dx``/``dy``: sprite offset inside the window (bounce/jump/sit).
    ``angle``: sprite rotation degrees (clockwise positive).
    ``scale_x``/``scale_y``: squash-stretch factors.
    ``flip``: mirror horizontally.  ``sprite``: sprite override path.
    ``done``: animation finished (held poses never finish).
    """
    x: float | None = None
    y: float | None = None
    dx: float = 0.0
    dy: float = 0.0
    angle: float = 0.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    flip: bool = False
    sprite: str | None = None
    done: bool = False


class Animation:
    """A tweened movement sampled against a monotonic clock.

    ``kind``: move/dance/jump/spin/sit/sleep.
    ``duration``: seconds (ignored for held sit/sleep poses).
    ``from_pos``/``to_pos``: window positions for ``move``.
    ``bob_amplitude``/``bob_hz``/``lean``: gait for move (run > walk).
    ``height``: jump arc height px.
    """

    def __init__(self, kind: str, start_time: float, duration: float = 1.0,
                 from_pos=(0, 0), to_pos=None, bob_amplitude: float = 0.0,
                 bob_hz: float = 2.0, lean: float = 0.0,
                 height: float = 90.0):
        self.kind = kind
        self.start = float(start_time)
        self.duration = max(0.01, float(duration))
        self.from_pos = from_pos
        self.to_pos = to_pos if to_pos is not None else from_pos
        self.bob_amplitude = bob_amplitude
        self.bob_hz = bob_hz
        self.lean = lean
        self.height = height

    def progress(self, now: float) -> float:
        return clamp01((now - self.start) / self.duration)

    def sample(self, now: float) -> Transform:
        elapsed = max(0.0, now - self.start)
        t = self.progress(now)
        done = t >= 1.0 and self.kind not in ("sit", "sleep", "dangle", "peek")
        fn = getattr(self, f"_sample_{self.kind}", None)
        if fn is None:
            raise ValueError(f"unknown animation kind {self.kind!r}")
        tr = fn(elapsed, t)
        tr.done = done
        return tr

    # -- kinds ---------------------------------------------------------------
    def _sample_move(self, elapsed, t):
        x, y = tween_position(self.from_pos, self.to_pos, t)
        moving = 0.0 < t < 1.0
        bob = (-abs(math.sin(elapsed * 2 * math.pi * self.bob_hz))
               * self.bob_amplitude) if moving else 0.0
        dx_total = self.to_pos[0] - self.from_pos[0]
        sprite = None
        if moving:                       # leg/arm swing + cloth flutter
            gait = "run" if self.bob_hz >= 2.6 else "walk"
            fps = 9.0 if gait == "run" else 6.0
            sprite = f"{gait}{1 + int(elapsed * fps) % 4}.png"
        return Transform(
            x=x, y=y, dy=bob, sprite=sprite,
            angle=(self.lean if dx_total >= 0 else -self.lean) if moving else 0.0,
            flip=flip_for_direction(dx_total) if moving else False)

    def _sample_dance(self, elapsed, t):
        beat = elapsed * 2 * math.pi * 1.6          # ~1.6 bounces/sec
        # A full spin pulse in the last 0.6 s of every 2 s cycle.
        cycle = elapsed % 2.0
        spin = 360.0 * ease_in_out((cycle - 1.4) / 0.6) if cycle > 1.4 else 0.0
        squash = 1.0 + 0.06 * math.sin(beat * 2)
        return Transform(
            dx=16 * math.sin(elapsed * 2 * math.pi * 0.8),
            dy=-abs(math.sin(beat)) * 26,
            angle=12 * math.sin(elapsed * 2 * math.pi * 0.8) + spin,
            scale_x=2.0 - squash, scale_y=squash,
            sprite=f"dance{1 + int(elapsed * 3.2) % 4}.png")

    def _sample_wave(self, elapsed, t):
        # Hand waves side to side (wave1-3 frames), happy bounce.
        frame = (1, 2, 3, 2)[int(elapsed * 5) % 4]
        return Transform(
            dy=-abs(math.sin(elapsed * 2 * math.pi * 1.4)) * 7,
            angle=4 * math.sin(elapsed * 2 * math.pi * 1.4),
            sprite=f"wave{frame}.png")

    def _sample_jump(self, elapsed, t):
        # Squash at take-off/landing, stretch at the top of the arc.
        stretch = 1.0 + 0.14 * math.sin(math.pi * t) \
            - 0.12 * math.exp(-((t - 0.02) / 0.08) ** 2) \
            - 0.12 * math.exp(-((t - 0.98) / 0.08) ** 2)
        return Transform(dy=-self.height * math.sin(math.pi * t),
                         scale_x=2.0 - stretch, scale_y=stretch,
                         sprite="jump.png")

    def _sample_spin(self, elapsed, t):
        return Transform(angle=360.0 * ease_in_out(t),
                         dy=-14 * math.sin(math.pi * t))

    def _sample_sit(self, elapsed, t):
        e = ease_out(min(1.0, elapsed / 0.4))       # settle down, then still
        return Transform(dy=38 * e, scale_x=1.0 - 0.05 * e,
                         scale_y=1.0 - 0.08 * e, sprite="sit.png")

    def _sample_dangle(self, elapsed, t):
        # v2.8.0 Desktop Mate: বসে পা দোলানো (held pose, sit sprite,
        # gentle alternating leg-swing sway; never finishes alone).
        try:
            from ui.desktop_mate import dangle_transform
        except Exception:
            try:
                from desktop_mate import dangle_transform  # type: ignore
            except Exception:
                dangle_transform = lambda e: (3.0 * abs(__import__("math").sin(e * 3.45)),
                                              2.6 * __import__("math").sin(e * 3.45), 1.0)
        e = ease_out(min(1.0, elapsed / 0.4))
        dy, angle, sy = dangle_transform(elapsed)
        return Transform(dy=38 * e + dy, angle=angle * e,
                         scale_x=1.0 - 0.05 * e, scale_y=(1.0 - 0.08 * e) * sy,
                         sprite="sit.png")

    def _sample_stretch(self, elapsed, t):
        # আড়মোড়া: squash down, stretch tall with arms-up wave frame.
        stretch = 1.0 + 0.13 * math.sin(math.pi * t)
        return Transform(dy=-10 * math.sin(math.pi * t),
                         angle=5 * math.sin(2 * math.pi * t),
                         scale_x=2.0 - stretch, scale_y=stretch,
                         sprite="wave2.png")

    def _sample_peek(self, elapsed, t):
        # উঁকি: lean in/out from an edge (held; dx set by caller side
        # via lean sign: lean>0 peeks from left, lean<0 from right).
        e = ease_out(min(1.0, elapsed / 0.45))
        bob = 4 * math.sin(elapsed * 2 * math.pi * 0.5)
        return Transform(dx=(26 * e + bob) * (1 if self.lean >= 0 else -1),
                         angle=7 * e * (1 if self.lean >= 0 else -1),
                         sprite="look_right.png" if self.lean >= 0
                         else "look_left.png")

    def _sample_climb(self, elapsed, t):
        # দেয়াল/জানালার ধার বেয়ে ওঠা: walk frames, vertical tween.
        x, y = tween_position(self.from_pos, self.to_pos, t)
        moving = 0.0 < t < 1.0
        sprite = f"walk{1 + int(elapsed * 6.0) % 4}.png" if moving else None
        return Transform(x=x, y=y, sprite=sprite,
                         angle=6 * math.sin(elapsed * 2 * math.pi * 1.5)
                         if moving else 0.0,
                         flip=self.lean < 0)

    def _sample_sleep(self, elapsed, t):
        e = ease_out(min(1.0, elapsed / 0.5))
        breath = 1.0 + 0.02 * math.sin(elapsed * 2 * math.pi * 0.22)
        return Transform(dy=40 * e, angle=4 * e,
                         scale_x=(1.0 - 0.05 * e) * breath,
                         scale_y=(1.0 - 0.08 * e) * breath,
                         sprite="sleep.png")
