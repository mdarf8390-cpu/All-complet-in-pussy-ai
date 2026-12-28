"""Desktop Mate mode (v2.8.0) -- Steam-এর Desktop Mate মেয়েটার মতো।

Headless logic only (no Tk): surfaces she can sit/walk on (taskbar,
window tops, screen edges), gravity when dropped, edge snapping,
and the autonomous behaviour planner (sit & dangle legs, stroll
along an edge, wave, stretch, peek, nap, look at the cursor...).
``ui.floating_avatar`` renders it; everything here is unit-testable
with a fake clock / fake window list (tests/test_v280_desktop_mate).

Windows window enumeration lives here too (ctypes EnumWindows,
guarded -- on Linux it simply returns no window surfaces, she uses
the taskbar/screen edges instead).  No GPU, no screenshots: a rect
list refreshed every few seconds is all it costs.
"""

from __future__ import annotations

import math
import random
import sys
from dataclasses import dataclass

__all__ = ["Rect", "Surface", "taskbar_surface", "window_surfaces",
           "screen_surfaces", "nearest_surface_below", "sit_position",
           "clamp_on_surface", "snap_to_edge", "Fall", "Behaviour",
           "plan_behaviour", "IDLE_LINES", "DROP_LINES", "LAND_LINES"]

# Cute bubble lines (shown in a speech bubble, not spoken aloud --
# unprompted TTS every minute would annoy; voice stays for replies).
IDLE_LINES = (
    "হুমম… কী করছো? 👀",
    "আমি এখানেই বসে আছি, তোমার পাশে 💕",
    "পা দোলাতে কী মজা! 🎵",
    "একটু গান শোনাবে? 🎧",
    "তুমি কাজ করো, আমি দেখি 😊",
    "হাই! 👋",
    "আজ মন কেমন? 🌸",
    "এই জায়গাটা বেশ আরামদায়ক!",
)
DROP_LINES = ("আআআ! পড়ে যাচ্ছি! 😱", "উইইই! ধরো ধরো!", "হুপ! উড়ছি!")
LAND_LINES = ("হুফ! বাঁচলাম 😅", "টুপ করে বসে পড়লাম!", "আহ্, ঠিকঠাক নামলাম!")


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h

    def overlaps_x(self, x: int, w: int) -> bool:
        return x < self.right and x + w > self.x


@dataclass(frozen=True)
class Surface:
    """A horizontal ledge she can sit/walk on: its top edge."""
    kind: str            # taskbar | window | screen-bottom
    left: int
    right: int
    top: int             # y of the ledge
    title: str = ""

    @property
    def width(self) -> int:
        return self.right - self.left


def taskbar_surface(screen_w: int, screen_h: int,
                    work_bottom: int | None = None) -> Surface:
    """The Windows taskbar top (work-area bottom), else a guess."""
    top = work_bottom if work_bottom and 0 < work_bottom < screen_h \
        else screen_h - 48
    return Surface("taskbar", 0, screen_w, int(top), "Taskbar")


def screen_surfaces(screen_w: int, screen_h: int,
                    work_bottom: int | None = None) -> list[Surface]:
    return [taskbar_surface(screen_w, screen_h, work_bottom),
            Surface("screen-bottom", 0, screen_w, screen_h, "")]


def window_surfaces(rects, screen_w: int, screen_h: int,
                    min_width: int = 220) -> list[Surface]:
    """Window rects -> ledges on their title bars.

    Skips tiny/off-screen/maximised-to-top windows (a maximised
    window's top is the screen top; sitting there hides her) and
    duplicates at nearly the same place.
    """
    out: list[Surface] = []
    for r in rects or ():
        try:
            rect = r if isinstance(r, Rect) else Rect(*r[:4])
            title = str(r[4]) if not isinstance(r, Rect) and len(r) > 4 else ""
        except Exception:
            continue
        if rect.w < min_width or rect.h < 120:
            continue
        if rect.y < 40 or rect.y > screen_h - 80:
            continue
        if rect.right < 60 or rect.x > screen_w - 60:
            continue
        left, right = max(0, rect.x), min(screen_w, rect.right)
        if any(abs(s.top - rect.y) < 6 and abs(s.left - left) < 30
               for s in out):
            continue
        out.append(Surface("window", left, right, rect.y, title))
    return out


def enumerate_window_rects(own_titles=("Ayesha",)) -> list[tuple]:
    """Visible top-level window rects on Windows; [] elsewhere."""
    if not sys.platform.startswith("win"):
        return []
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        rects: list[tuple] = []

        class RECT(ctypes.Structure):
            _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                        ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

        def _cb(hwnd, _lparam):
            try:
                if not user32.IsWindowVisible(hwnd) or \
                        user32.IsIconic(hwnd):
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                if length <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
                if not title or title in own_titles or \
                        title in ("Program Manager", "Windows Input Experience"):
                    return True
                r = RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(r)):
                    rects.append((r.left, r.top, r.right - r.left,
                                  r.bottom - r.top, title))
            except Exception:
                pass
            return True

        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND,
                                  wintypes.LPARAM)(_cb)
        user32.EnumWindows(proc, 0)
        return rects
    except Exception:
        return []


def work_area_bottom() -> int | None:
    """Bottom of the Windows work area (= taskbar top), else None."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class RECT(ctypes.Structure):
            _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                        ("right", wintypes.LONG), ("bottom", wintypes.LONG)]
        r = RECT()
        if ctypes.windll.user32.SystemParametersInfoW(
                0x0030, 0, ctypes.byref(r), 0):   # SPI_GETWORKAREA
            return int(r.bottom)
    except Exception:
        pass
    return None


def sit_position(surface: Surface, x: int, win_w: int, win_h: int,
                 dangle_ratio: float = 0.16) -> tuple[int, int]:
    """Window top-left so she SITS on the ledge, legs dangling over.

    Her sprite bottom overlaps the ledge by ``dangle_ratio`` of her
    height -- like Desktop Mate sitting on a window/taskbar edge.
    """
    cx = clamp_on_surface(surface, x, win_w)
    y = surface.top - win_h + round(win_h * dangle_ratio)
    return cx, y


def clamp_on_surface(surface: Surface, x: int, win_w: int) -> int:
    lo = surface.left - win_w // 3
    hi = surface.right - (2 * win_w) // 3
    return max(lo, min(hi, int(x))) if hi > lo else surface.left


def nearest_surface_below(surfaces, x: int, win_w: int,
                          feet_y: int) -> Surface | None:
    """First ledge at/under her feet that she overlaps horizontally."""
    best = None
    for s in surfaces or ():
        if s.top < feet_y - 4:
            continue
        if x + win_w < s.left + 20 or x > s.right - 20:
            continue
        if best is None or s.top < best.top:
            best = s
    return best


def snap_to_edge(x: int, y: int, win_w: int, win_h: int,
                 screen_w: int, screen_h: int,
                 threshold: int = 46) -> tuple[int, int, str | None]:
    """Snap a dropped/dragged avatar to a screen edge (cling/peek).

    Returns (x, y, edge) where edge is left/right/top/None.  Bottom
    is handled by sitting on the taskbar, not here.
    """
    edge = None
    if x < threshold:
        x, edge = -win_w // 3, "left"          # peek from the left
    elif x + win_w > screen_w - threshold:
        x, edge = screen_w - (2 * win_w) // 3, "right"
    if y < threshold:
        y, edge = -win_h // 5, "top"
    y = max(-win_h // 2, min(screen_h - win_h // 2, y))
    return int(x), int(y), edge


class Fall:
    """Gravity: dropped -> accelerates down -> lands with a squash."""

    def __init__(self, y: float, target_y: float, vy: float = 0.0,
                 gravity: float = 2600.0):
        self.y = float(y)
        self.target_y = float(target_y)
        self.vy = float(vy)
        self.gravity = float(gravity)
        self.done = self.y >= self.target_y

    def step(self, dt: float) -> tuple[float, bool]:
        if self.done:
            return self.target_y, True
        dt = max(0.0, min(0.1, dt))
        self.vy += self.gravity * dt
        self.y += self.vy * dt
        if self.y >= self.target_y:
            self.y = self.target_y
            self.done = True
        return self.y, self.done

    @property
    def speed(self) -> float:
        return self.vy


@dataclass(frozen=True)
class Behaviour:
    kind: str        # dangle|stroll|wave|stretch|peek|nap|look|hop
    seconds: float   # how long it runs / until next decision
    line: str = ""   # optional bubble line


# Weighted idle life, Desktop-Mate style: mostly sitting/dangling,
# sometimes a stroll along the ledge, a wave, a stretch, a peek...
_BEHAVIOURS = (
    ("dangle", 34, (6.0, 14.0)),
    ("stroll", 22, (4.0, 9.0)),
    ("look", 12, (3.0, 6.0)),
    ("wave", 8, (2.4, 2.4)),
    ("stretch", 8, (1.6, 1.6)),
    ("peek", 6, (3.0, 5.0)),
    ("hop", 5, (0.9, 0.9)),
    ("nap", 5, (10.0, 20.0)),
)


def plan_behaviour(rng: random.Random | None = None,
                   sitting: bool = True) -> Behaviour:
    """Pick her next autonomous act.  Not sitting -> get seated first."""
    rng = rng or random
    if not sitting:
        return Behaviour("dangle", rng.uniform(6.0, 12.0))
    total = sum(w for _k, w, _d in _BEHAVIOURS)
    pick = rng.uniform(0, total)
    for kind, weight, (lo, hi) in _BEHAVIOURS:
        pick -= weight
        if pick <= 0:
            line = rng.choice(IDLE_LINES) if rng.random() < 0.35 else ""
            return Behaviour(kind, rng.uniform(lo, hi), line)
    return Behaviour("dangle", 8.0)


def stroll_target(surface: Surface, x: int, win_w: int,
                  rng: random.Random | None = None) -> int:
    """A new x along the same ledge, at least a body-width away."""
    rng = rng or random
    lo = surface.left + 10
    hi = max(lo, surface.right - win_w - 10)
    for _ in range(8):
        target = rng.randint(lo, hi)
        if abs(target - x) > win_w * 0.8:
            return target
    return lo if x > (lo + hi) // 2 else hi


def look_sprite(avatar_cx: float, mouse_x: float,
                dead_zone: float = 90.0) -> str | None:
    """Eyes follow the cursor: look_left / look_right / None."""
    if mouse_x < avatar_cx - dead_zone:
        return "look_left.png"
    if mouse_x > avatar_cx + dead_zone:
        return "look_right.png"
    return None


def dangle_transform(elapsed: float):
    """Leg-swing while sitting on an edge (used by ui.movement).

    Returns (dy, angle, scale_y): gentle alternating swing, like
    dangling legs kicking softly.  Pure math, fake-clock friendly.
    """
    swing = math.sin(elapsed * 2 * math.pi * 0.55)
    return (3.0 * abs(swing), 2.6 * swing, 1.0 + 0.008 * swing)
