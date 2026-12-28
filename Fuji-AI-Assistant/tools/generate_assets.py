#!/usr/bin/env python3
"""Generate Ayesha's local avatar assets (sprites + UI sounds).

Ayesha is a polished *2D sprite* character drawn programmatically with
Pillow on a transparent background -- she is NOT a 3D model.  A future
3D path (VRoid ``.vrm`` model rendered in a transparent three-vrm
web-view, driven from Python) is documented in ``assets/README.md``.

Everything is generated locally: no external URLs, no downloaded art,
so the avatar works offline and the character is ours.

Usage::

    python tools/generate_assets.py            # writes into ../assets
    python tools/generate_assets.py --out DIR  # custom assets directory

The same parameterised drawing routine renders every state (idle,
blink, talk frames, emotions incl. ``pain``), so the character stays
consistent: only eyes / brows / mouth / blush / arm pose / extras
change.  Four appearance variants are generated under
``assets/variants/<name>/`` (classic / rose / sky / festive), each
with the full state set; ``assets/`` root mirrors ``classic`` for
compatibility.  Preview/contact-sheet images land in
``assets/previews/``.

Art quality: everything is drawn at 3x supersampling and downscaled
with LANCZOS (anti-aliased), with gradient hair/dress shading, shine
strands, soft skin shading, layered-iris eyes with lashes and
highlights, blush strokes, and outfit folds/trim/lace.
"""

from __future__ import annotations

import argparse
import math
import struct
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

# --------------------------------------------------------------------------
# Canvas / palette
# --------------------------------------------------------------------------

W, H = 400, 520          # final sprite size
S = 3                    # supersampling factor (draw big, shrink = smooth)

SKIN = (255, 226, 199, 255)
SKIN_SHADOW = (240, 192, 155, 255)
HAIR = (86, 54, 72, 255)          # dark plum-brown
HAIR_DARK = (60, 37, 52, 255)
HAIR_LIGHT = (151, 102, 124, 255)
OUTLINE = (74, 45, 58, 255)
DRESS = (38, 168, 155, 255)       # teal
DRESS_DARK = (23, 122, 115, 255)
DRESS_LIGHT = (96, 205, 190, 255)
TRIM = (255, 205, 84, 255)        # gold
BOW = (255, 105, 150, 255)
BOW_DARK = (226, 72, 118, 255)
IRIS = (128, 70, 32, 255)
IRIS_LIGHT = (205, 134, 62, 255)
MOUTH_DARK = (146, 52, 62, 255)
TONGUE = (255, 130, 145, 255)
WHITE = (255, 255, 255, 255)


def _c(hexstr):
    """'#rrggbb' -> RGBA tuple."""
    h = hexstr.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


class Variant:
    """One appearance look: palette + hairstyle + outfit + accessory."""

    def __init__(self, name, label_bn, label_en, *, hair, hair_dark,
                 hair_light, dress, dress_dark, dress_light, trim,
                 bow, bow_dark, iris, iris_light, hairstyle="long",
                 outfit="dress", accessory="bow", collar=WHITE,
                 preview_bg=("#fdf3f7", "#e8f6f3")):
        self.name, self.label_bn, self.label_en = name, label_bn, label_en
        self.hair, self.hair_dark, self.hair_light = hair, hair_dark, hair_light
        self.dress, self.dress_dark = dress, dress_dark
        self.dress_light, self.trim = dress_light, trim
        self.bow, self.bow_dark = bow, bow_dark
        self.iris, self.iris_light = iris, iris_light
        self.hairstyle, self.outfit = hairstyle, outfit
        self.accessory, self.collar = accessory, collar
        self.preview_bg = preview_bg


VARIANTS = {
    "kimono": Variant(
        "kimono", "কিমোনো আয়েশা", "Kimono",
        hair=_c("#3a2430"), hair_dark=_c("#241219"),
        hair_light=_c("#6e4453"),
        dress=_c("#eed3a4"), dress_dark=_c("#cfa96f"),
        dress_light=_c("#f9ecd2"), trim=_c("#c62828"),
        bow=_c("#c62828"), bow_dark=_c("#8e1414"),
        iris=_c("#4a2410"), iris_light=_c("#9c5a24"),
        hairstyle="bob", outfit="kimono", accessory="redflower",
        collar=WHITE, preview_bg=("#e3f2fd", "#bbdefb")),
    "classic": Variant(
        "classic", "ক্লাসিক", "Classic",
        hair=HAIR, hair_dark=HAIR_DARK, hair_light=HAIR_LIGHT,
        dress=DRESS, dress_dark=DRESS_DARK, dress_light=DRESS_LIGHT,
        trim=TRIM, bow=BOW, bow_dark=BOW_DARK,
        iris=IRIS, iris_light=IRIS_LIGHT,
        hairstyle="long", outfit="dress", accessory="bow"),
    "rose": Variant(
        "rose", "গোলাপি", "Rose",
        hair=_c("#8a4b2a"), hair_dark=_c("#5e2f18"),
        hair_light=_c("#c98a54"),
        dress=_c("#f78fb3"), dress_dark=_c("#d9577f"),
        dress_light=_c("#ffc2d4"), trim=_c("#fff1f6"),
        bow=_c("#e63950"), bow_dark=_c("#b81f38"),
        iris=_c("#7a3b1e"), iris_light=_c("#c97b3f"),
        hairstyle="twintails", outfit="dress", accessory="ribbons",
        preview_bg=("#fff0f5", "#ffe0ec")),
    "sky": Variant(
        "sky", "আকাশি", "Sky",
        hair=_c("#b9c8e8"), hair_dark=_c("#7286b8"),
        hair_light=_c("#eef3ff"),
        dress=_c("#4a7fd6"), dress_dark=_c("#2f56a3"),
        dress_light=_c("#8fb4ec"), trim=_c("#ffffff"),
        bow=_c("#ffd166"), bow_dark=_c("#e0a83c"),
        iris=_c("#2f5fb8"), iris_light=_c("#6fa8e8"),
        hairstyle="long", outfit="dress", accessory="star",
        collar=_c("#eaf2ff"), preview_bg=("#eef5ff", "#dbeafe")),
    "festive": Variant(
        "festive", "উৎসবের সাজ", "Festive",
        hair=_c("#2e1a24"), hair_dark=_c("#170b12"),
        hair_light=_c("#6b4258"),
        dress=_c("#b3122e"), dress_dark=_c("#7c0a1f"),
        dress_light=_c("#e0344f"), trim=_c("#f2b63c"),
        bow=_c("#f2b63c"), bow_dark=_c("#c98a1b"),
        iris=_c("#4a2410"), iris_light=_c("#9c5a24"),
        hairstyle="bun", outfit="saree", accessory="flower",
        collar=_c("#f2b63c"), preview_bg=("#fff6e8", "#ffe3e3")),
}
VARIANT_NAMES = tuple(VARIANTS)


class D:
    """ImageDraw wrapper that scales 400x520-space coords by ``S``."""

    def __init__(self, img: Image.Image):
        self.d = ImageDraw.Draw(img, "RGBA")

    @staticmethod
    def _pts(points):
        return [(x * S, y * S) for x, y in points]

    @staticmethod
    def _box(box):
        return [v * S for v in box]

    def ellipse(self, box, fill=None, outline=None, width=1):
        self.d.ellipse(self._box(box), fill=fill, outline=outline,
                       width=max(1, int(width * S)))

    def polygon(self, points, fill=None, outline=None, width=1):
        self.d.polygon(self._pts(points), fill=fill)
        if outline:
            self.line(list(points) + [points[0]], fill=outline, width=width)

    def line(self, points, fill=None, width=1, joint="curve"):
        self.d.line(self._pts(points), fill=fill,
                    width=max(1, int(width * S)), joint=joint)

    def arc(self, box, start, end, fill=None, width=1):
        self.d.arc(self._box(box), start, end, fill=fill,
                   width=max(1, int(width * S)))

    def pieslice(self, box, start, end, fill=None, outline=None, width=1):
        self.d.pieslice(self._box(box), start, end, fill=fill,
                        outline=outline, width=max(1, int(width * S)))

    def rounded_rectangle(self, box, radius, fill=None, outline=None, width=1):
        self.d.rounded_rectangle(self._box(box), radius * S, fill=fill,
                                 outline=outline,
                                 width=max(1, int(width * S)))

    def text(self, xy, txt, fill, size=40):
        try:
            font = ImageFont.load_default(size=size * S)
        except TypeError:                       # very old Pillow
            font = ImageFont.load_default()
        self.d.text((xy[0] * S, xy[1] * S), txt, fill=fill, font=font)


def _overlay(base: Image.Image, fn, blur: float = 0) -> None:
    """Draw on a transparent layer, optionally blur it, composite it."""
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    fn(D(layer))
    if blur:
        # Blur at half resolution (soft shading only) -- much faster
        # on the 3x supersampled canvas, visually identical.
        small = layer.resize((base.size[0] // 2, base.size[1] // 2),
                             Image.NEAREST)
        small = small.filter(ImageFilter.GaussianBlur(blur * S / 2))
        layer = small.resize(base.size, Image.NEAREST)
    base.alpha_composite(layer)


def _gradient_polygon(base, points, top, bottom, outline=None, width=3):
    """Polygon filled with a vertical top->bottom colour gradient."""
    xs = [pt[0] for pt in points]
    ys = [pt[1] for pt in points]
    x0, y0 = int(min(xs) * S), int(min(ys) * S)
    x1, y1 = int(max(xs) * S) + 1, int(max(ys) * S) + 1
    if x1 <= x0 or y1 <= y0:
        return
    steps = 128
    grad = Image.new("RGBA", (1, steps))
    for i in range(steps):
        t = i / (steps - 1)
        grad.putpixel((0, i), tuple(
            int(top[c] + (bottom[c] - top[c]) * t) for c in range(4)))
    grad = grad.resize((x1 - x0, y1 - y0), Image.BILINEAR)
    mask = Image.new("L", (x1 - x0, y1 - y0), 0)
    ImageDraw.Draw(mask).polygon(
        [(x * S - x0, y * S - y0) for x, y in points], fill=255)
    base.paste(grad, (x0, y0), mask)
    if outline:
        D(base).line(list(points) + [points[0]], fill=outline, width=width)


def _bezier(p0, p1, p2, p3, n=24):
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1 - t
        x = (mt**3 * p0[0] + 3 * mt**2 * t * p1[0]
             + 3 * mt * t**2 * p2[0] + t**3 * p3[0])
        y = (mt**3 * p0[1] + 3 * mt**2 * t * p1[1]
             + 3 * mt * t**2 * p2[1] + t**3 * p3[1])
        pts.append((x, y))
    return pts


def _heart_points(cx, cy, size):
    pts = []
    for i in range(41):
        t = 2 * math.pi * i / 40
        x = 16 * math.sin(t) ** 3
        y = (13 * math.cos(t) - 5 * math.cos(2 * t)
             - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * size / 16, cy - y * size / 16))
    return pts


def _sparkle(d: D, cx, cy, r, fill):
    pts = []
    for i in range(8):
        ang = math.pi / 4 * i - math.pi / 2
        rad = r if i % 2 == 0 else r * 0.32
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    d.polygon(pts, fill=fill)


def _sakura(d: D, cx, cy, r, fill, centre):
    """Five-petal cherry-blossom motif (original pattern drawing)."""
    for k in range(5):
        a = -math.pi / 2 + 2 * math.pi * k / 5
        px, py = cx + r * 0.62 * math.cos(a), cy + r * 0.62 * math.sin(a)
        d.ellipse([px - r * 0.52, py - r * 0.52, px + r * 0.52,
                   py + r * 0.52], fill=fill)
    d.ellipse([cx - r * 0.3, cy - r * 0.3, cx + r * 0.3, cy + r * 0.3],
              fill=centre)


def _masked(base, points, fn):
    """Draw fn(D) on a layer, keep only the part inside ``points``."""
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    fn(D(layer))
    mask = Image.new("L", base.size, 0)
    ImageDraw.Draw(mask).polygon(
        [(x * S, y * S) for x, y in points], fill=255)
    # Keep only drawn pixels inside the polygon (never erase the base).
    from PIL import ImageChops
    layer.putalpha(ImageChops.darker(mask, layer.split()[3]))
    base.alpha_composite(layer)


# --------------------------------------------------------------------------
# Character drawing
# --------------------------------------------------------------------------

# emotion -> eyes / brows / mouth / blush(0..1) / arm pose / extras
PRESETS = {
    "neutral":  dict(eyes="open",   brows="soft",    mouth="smile",
                     blush=0.55, arms="down",   extras=()),
    "happy":    dict(eyes="happy",  brows="raised",  mouth="grin",
                     blush=0.85, arms="wave",   extras=("sparkles",)),
    "excited":  dict(eyes="open",   brows="raised",  mouth="open_big",
                     blush=0.9,  arms="up",     extras=("sparkles",)),
    "love":     dict(eyes="heart",  brows="raised",  mouth="cat",
                     blush=1.0,  arms="down",   extras=("hearts",)),
    "thinking": dict(eyes="side",   brows="think",   mouth="o",
                     blush=0.4,  arms="think",  extras=("dots",)),
    "confused": dict(eyes="dizzy",  brows="confused", mouth="wavy",
                     blush=0.5,  arms="down",   extras=("question", "sweat")),
    "sad":      dict(eyes="sad",    brows="sad",     mouth="frown",
                     blush=0.3,  arms="down",   extras=("tear",)),
    "angry":    dict(eyes="angry",  brows="angry",   mouth="frown_open",
                     blush=0.75, arms="hips",   extras=("vein",)),
    "blink":    dict(eyes="closed", brows="soft",    mouth="smile",
                     blush=0.55, arms="down",   extras=()),
    "pain":     dict(eyes="squeeze", brows="pain",   mouth="ouch",
                     blush=0.8,  arms="down",   extras=("sweat", "burst")),
    "wave":     dict(eyes="happy",  brows="raised",  mouth="grin",
                     blush=0.85, arms="wave",   extras=("sparkles",)),
    "sit":      dict(eyes="open",   brows="soft",    mouth="smile",
                     blush=0.6,  arms="down",   extras=()),
    "sleep":    dict(eyes="closed", brows="soft",    mouth="smile",
                     blush=0.5,  arms="down",   extras=("zzz",)),
}


def draw_character(emotion: str = "neutral", mouth_open: float | None = None,
                   bob: float = 0.0, sway: float = 0.0,
                   look: tuple[float, float] = (0.0, 0.0),
                   variant: str = "classic", arms: str | None = None,
                   leg_swing: float = 0.0, leg_lift: float = 0.0,
                   arm_swing: float = 0.0, cloth: float = 0.0,
                   eye_state: str | None = None) -> Image.Image:
    """Draw Ayesha (400x520, RGBA, transparent background).

    ``mouth_open`` (0..1) overrides the emotion's mouth -- used for the
    talk / lip-sync frames.  ``bob``/``sway``/``look`` make the subtle
    idle-frame variants.  ``variant`` picks the appearance look
    (see :data:`VARIANTS`).
    """
    v = VARIANTS.get(variant, VARIANTS["classic"])
    # Local palette aliases: the drawing code below reads HAIR/DRESS/...
    HAIR, HAIR_DARK, HAIR_LIGHT = v.hair, v.hair_dark, v.hair_light
    DRESS, DRESS_DARK, DRESS_LIGHT = v.dress, v.dress_dark, v.dress_light
    TRIM, BOW, BOW_DARK = v.trim, v.bow, v.bow_dark
    IRIS, IRIS_LIGHT = v.iris, v.iris_light
    p = dict(PRESETS.get(emotion, PRESETS["neutral"]))
    if arms:
        p["arms"] = arms
    if eye_state:
        p["eyes"] = eye_state
    img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = D(img)
    cx = 200.0
    oy = bob                      # whole-character vertical offset

    # ---- back hair (long, wavy hem) -------------------------------------
    hair_pts = []
    for i in range(25):           # top arc, left -> right
        t = i / 24
        ang = math.pi * (1 - t)
        hair_pts.append((cx + 128 * math.cos(ang), 185 - 148 * math.sin(ang) + oy))
    for i in range(1, 13):        # right side down, gentle wave
        t = i / 12
        hair_pts.append((cx + 128 - 14 * t + 7 * math.sin(t * 9) + sway * t,
                         185 + 252 * t + oy))
    for i in range(1, 10):        # scalloped bottom hem, right -> left
        t = i / 9
        hair_pts.append((cx + 114 - 228 * t + sway,
                         437 + 13 * math.sin(t * math.pi * 5) + oy))
    for i in range(1, 13):        # left side up
        t = i / 12
        hair_pts.append((cx - 114 - 14 * (1 - t) - 7 * math.sin((1 - t) * 9)
                         + sway * (1 - t), 437 - 252 * t + oy))
    if v.hairstyle == "bob":
        # Short bob: rounded sides ending at the shoulders, hem
        # curving inwards; bottom sways with ``sway`` (hair physics).
        bob_pts = [(cx + 126 * math.cos(math.pi * (1 - i / 24)),
                    188 - 146 * math.sin(math.pi * (1 - i / 24)) + oy)
                   for i in range(25)]
        for i in range(1, 9):            # right side down + curl in
            t = i / 8
            bob_pts.append((cx + 126 - 26 * t * t + sway * t,
                            188 + 138 * t + oy))
        for i in range(1, 10):           # bottom hem, right -> left
            t = i / 9
            bob_pts.append((cx + 100 - 200 * t + sway,
                            326 + 12 * math.sin(t * math.pi) + oy))
        for i in range(1, 9):            # left side up
            t = i / 8
            bob_pts.append((cx - 100 - 26 * (1 - t) ** 2 + sway * (1 - t),
                            326 - 138 * t + oy))
        _gradient_polygon(img, bob_pts, HAIR_LIGHT, HAIR, HAIR_DARK, 3)
        for side in (-1, 1):             # glossy bob strands
            for k in range(3):
                x0 = cx + side * (86 + 13 * k)
                d.line(_bezier((x0, 150 + oy), (x0 + side * 16, 225 + oy),
                               (x0 + side * 8, 285 + oy),
                               (x0 - side * 6 + sway, 318 + oy)),
                       fill=(HAIR_LIGHT[0], HAIR_LIGHT[1],
                             HAIR_LIGHT[2], 120), width=4)
    elif v.hairstyle == "bun":
        # Hair pulled back: only a cap behind the head (bun drawn later).
        cap = [(cx + 112 * math.cos(math.pi * (1 - i / 24)),
                190 - 128 * math.sin(math.pi * (1 - i / 24)) + oy)
               for i in range(25)]
        cap += [(cx + 104, 300 + oy), (cx - 104, 300 + oy)]
        _gradient_polygon(img, cap, HAIR_LIGHT, HAIR, HAIR_DARK, 3)
    elif v.hairstyle == "twintails":
        # Shorter back hair; the twin-tails themselves come after dress.
        short = [(cx + 124 * math.cos(math.pi * (1 - i / 24)),
                  188 - 146 * math.sin(math.pi * (1 - i / 24)) + oy)
                 for i in range(25)]
        short += [(cx + 116, 330 + oy), (cx + 60, 352 + oy),
                  (cx - 60, 352 + oy), (cx - 116, 330 + oy)]
        _gradient_polygon(img, short, HAIR_LIGHT, HAIR, HAIR_DARK, 3)
    else:
        _gradient_polygon(img, hair_pts, HAIR_LIGHT, HAIR, HAIR_DARK, 3)
    # hair sheen bands + shine strands
    _overlay(img, lambda o: (
        o.arc([cx - 118, 52 + oy, cx + 118, 300 + oy], 200, 320,
              fill=(255, 205, 225, 70), width=13),
        o.arc([cx - 104, 66 + oy, cx + 104, 290 + oy], 215, 305,
              fill=(255, 255, 255, 55), width=7),
    ), blur=5)
    if v.hairstyle == "long":
        for side in (-1, 1):
            for k in range(3):        # glossy strands down the back hair
                x0 = cx + side * (92 + 12 * k)
                d.line(_bezier((x0, 150 + oy), (x0 + side * 14, 260 + oy),
                               (x0 + side * 6, 360 + oy),
                               (x0 - side * 4 + sway, 428 + oy)),
                       fill=HAIR_LIGHT + (0,) if False else
                       (HAIR_LIGHT[0], HAIR_LIGHT[1], HAIR_LIGHT[2], 120),
                       width=4)

    # ---- legs & shoes -----------------------------------------------------
    for sx in (-1, 1):
        # leg_swing: walk/run stride; the forward leg lifts a little.
        stride = leg_swing * sx
        lx = cx + sx * 34 + stride * 26
        lift = leg_lift * max(0.0, stride) + (10 if emotion == "sit" else 0)
        top_y = 462 + oy - lift * 0.4
        d.rounded_rectangle([lx - 15, top_y, lx + 15, 506 + oy - lift], 12,
                            fill=SKIN, outline=OUTLINE, width=2.5)
        d.rounded_rectangle([lx - 15, 478 + oy - lift, lx + 15,
                             494 + oy - lift], 6, fill=WHITE)  # sock/tabi
        shoe = (43, 32, 38, 255) if v.outfit == "kimono" else BOW_DARK
        d.ellipse([lx - 24, 496 + oy - lift, lx + 24, 519 + oy - lift],
                  fill=shoe, outline=OUTLINE, width=2.5)      # shoe
        if v.outfit != "kimono":
            d.ellipse([lx - 24, 496 + oy - lift, lx + 24,
                       510 + oy - lift], fill=BOW)

    # ---- arms (behind dress for down/hips, raised for wave/up) -----------
    def arm(side, pose):
        sh = (cx + side * 66, 348 + oy)          # shoulder
        swing = arm_swing * side                 # walk/run arm swing
        if pose == "up":
            elbow = (cx + side * 108, 300 + oy)
            hand = (cx + side * 122 + arm_swing * 14, 238 + oy)
        elif pose == "wave" and side > 0:
            elbow = (cx + 104, 306 + oy)
            hand = (cx + 118 + arm_swing * 26, 240 + oy)
        elif pose == "hips":
            elbow = (cx + side * 112, 392 + oy)
            hand = (cx + side * 66, 420 + oy)
        elif pose == "think" and side > 0:
            elbow = (cx + 104, 398 + oy)
            hand = (cx + 44, 302 + oy)           # hand to chin (drawn later)
        else:                                    # down (+ swing)
            elbow = (cx + side * 96 + swing * 16, 402 + oy)
            hand = (cx + side * 104 + swing * 30,
                    452 + oy - abs(swing) * 10)
        if v.outfit == "kimono":
            # Wide hanging sleeve (furisode style): a tapered quad from
            # the shoulder past the elbow, hem fluttering with ``cloth``
            # (breeze sway) and trailing opposite the arm swing.
            flutter = cloth * 10 - swing * 12
            if pose in ("up",) or (pose == "wave" and side > 0) or \
                    (pose == "think" and side > 0):
                # Raised arm: sleeve drapes from the elbow, forearm shows.
                hang = (elbow[0] + side * 8 + flutter, elbow[1] + 82)
                sleeve = [(sh[0] - side * 8, sh[1] - 16),
                          (elbow[0] + side * 34, elbow[1] - 22),
                          (hang[0] + side * 30, hang[1]),
                          (hang[0] - side * 26, hang[1] - 8),
                          (sh[0] + side * 18, sh[1] + 40)]
                d.line([elbow, hand], fill=SKIN, width=22)
            else:
                hang = (cx + side * 104 + swing * 26 + flutter, 476 + oy)
                sleeve = [(sh[0] - side * 10, sh[1] - 16),
                          (cx + side * 120 + swing * 18, 374 + oy),
                          (hang[0] + side * 28, hang[1]),
                          (hang[0] - side * 30, hang[1] - 4),
                          (cx + side * 60, 424 + oy)]
            _gradient_polygon(img, sleeve, DRESS_LIGHT, DRESS,
                              (122, 92, 70, 255), 3)
            _masked(img, sleeve, lambda o: (
                _sakura(o, (elbow[0] + hang[0]) / 2, (elbow[1] + hang[1]) / 2,
                        15, (198, 40, 40, 220), (255, 205, 120, 255)),
                _sakura(o, elbow[0] + side * 8, elbow[1] + 26, 10,
                        (244, 130, 150, 210), (255, 230, 170, 255))))
            # black cuff band along the sleeve hem
            d.line([sleeve[2], sleeve[3]], fill=(43, 32, 38, 255), width=13)
            d.line([sleeve[2], sleeve[3]], fill=(198, 40, 40, 255), width=3)
            # hand peeking from the sleeve opening
            hx, hy = hand
            if pose == "down" or (pose == "wave" and side < 0):
                hx, hy = hang[0] - side * 6, hang[1] + 6
            d.ellipse([hx - 14, hy - 14, hx + 14, hy + 14],
                      fill=SKIN, outline=OUTLINE, width=2.5)
            if pose in ("up", "wave") and (pose == "up" or side > 0):
                for fx in (-9, 0, 9):
                    d.line([(hx, hy), (hx + fx, hy - 22)], fill=SKIN, width=7)
            return (hx, hy)
        # sleeve (upper arm) then skin forearm, as thick round lines
        d.line([sh, elbow], fill=DRESS, width=34)
        d.line([sh, elbow], fill=DRESS_LIGHT, width=12)
        d.ellipse([elbow[0] - 17, elbow[1] - 17, elbow[0] + 17,
                   elbow[1] + 17], outline=TRIM, width=4)   # cuff trim
        d.line([elbow, hand], fill=SKIN, width=24)
        d.ellipse([hand[0] - 15, hand[1] - 15, hand[0] + 15, hand[1] + 15],
                  fill=SKIN, outline=OUTLINE, width=2.5)
        if pose in ("up", "wave") and (pose == "up" or side > 0):
            for fx in (-9, 0, 9):                # little fingers
                d.line([hand, (hand[0] + fx, hand[1] - 22)],
                       fill=SKIN, width=7)
        return hand

    # ---- outfit ------------------------------------------------------------
    if v.outfit == "kimono":
        hem = cloth * 9                  # hem flutter (breeze / motion)
        kimono_pts = (
            _bezier((cx - 66, 334 + oy), (cx - 80, 392 + oy),
                    (cx - 76, 446 + oy), (cx - 88 + hem, 486 + oy))
            + _bezier((cx - 88 + hem, 486 + oy), (cx - 30, 496 + oy),
                      (cx + 30, 496 + oy), (cx + 88 + hem, 486 + oy))
            + _bezier((cx + 88 + hem, 486 + oy), (cx + 76, 446 + oy),
                      (cx + 80, 392 + oy), (cx + 66, 334 + oy))
            + _bezier((cx + 66, 334 + oy), (cx + 28, 324 + oy),
                      (cx - 28, 324 + oy), (cx - 66, 334 + oy)))
        _gradient_polygon(img, kimono_pts, DRESS_LIGHT, DRESS,
                          (122, 92, 70, 255), 3)
        _overlay(img, lambda o: o.polygon(
            [(cx + 34, 332 + oy), (cx + 66, 334 + oy),
             (cx + 88 + hem, 486 + oy), (cx + 44, 492 + oy)],
            fill=(150, 110, 70, 60)), blur=7)          # side shade
        # red floral pattern, denser toward the hem (masked to cloth)
        flowers = [(-58, 452, 17), (-18, 472, 20), (26, 458, 16),
                   (58, 476, 18), (-40, 424, 12), (44, 428, 12),
                   (2, 440, 13), (-64, 486, 13), (66, 448, 11),
                   (-30, 382, 9), (36, 376, 9)]
        def _pattern(o):
            for fx, fy, fr in flowers:
                _sakura(o, cx + fx + hem * (fy - 400) / 90, fy + oy, fr,
                        (198, 40, 40, 225), (255, 205, 120, 255))
            for fx, fy in ((-48, 466), (12, 484), (52, 440), (-8, 458)):
                o.ellipse([cx + fx - 4, fy + oy - 4, cx + fx + 4,
                           fy + oy + 4], fill=(244, 130, 150, 200))
        _masked(img, kimono_pts, _pattern)
        # wrap collar: white inner V + red-trimmed crossing panels
        d.polygon([(cx - 40, 328 + oy), (cx, 398 + oy), (cx + 40, 328 + oy),
                   (cx + 24, 322 + oy), (cx, 368 + oy), (cx - 24, 322 + oy)],
                  fill=WHITE, outline=(122, 92, 70, 255), width=2.5)
        d.line([(cx - 40, 328 + oy), (cx + 6, 402 + oy)],
               fill=(198, 40, 40, 255), width=6)
        d.line([(cx + 40, 328 + oy), (cx - 52, 424 + oy)],
               fill=(198, 40, 40, 255), width=6)
        d.line([(cx + 40, 328 + oy), (cx - 52, 424 + oy)],
               fill=(122, 92, 70, 255), width=2)
        # obi: wide black band, red stripe, cord + knot
        d.rounded_rectangle([cx - 70, 398 + oy, cx + 70, 444 + oy], 12,
                            fill=(43, 32, 38, 255),
                            outline=(20, 14, 18, 255), width=3)
        d.polygon([(cx - 70, 414 + oy), (cx + 70, 414 + oy),
                   (cx + 70, 428 + oy), (cx - 70, 428 + oy)],
                  fill=(198, 40, 40, 255))
        d.line([(cx - 70, 421 + oy), (cx + 70, 421 + oy)],
               fill=(255, 205, 120, 255), width=3)
        d.ellipse([cx - 13, 409 + oy, cx + 13, 435 + oy],
                  fill=(198, 40, 40, 255), outline=(20, 14, 18, 255), width=2.5)
        d.ellipse([cx - 5, 417 + oy, cx + 5, 427 + oy],
                  fill=(255, 205, 120, 255))
        for sx in (-1, 1):               # obi cord tails
            d.line(_bezier((cx + sx * 8, 432 + oy), (cx + sx * 20, 448 + oy),
                           (cx + sx * 14, 462 + oy), (cx + sx * 22, 474 + oy)),
                   fill=(198, 40, 40, 255), width=5)
        d.arc([cx - 88 + hem, 462 + oy, cx + 88 + hem, 500 + oy], 15, 165,
              fill=(198, 40, 40, 255), width=4)        # hem trim
    else:
        dress_pts = (_bezier((cx - 68, 336 + oy), (cx - 96, 400 + oy),
                             (cx - 112, 442 + oy),
                             (cx - 118 + cloth * 7, 474 + oy))
                     + _bezier((cx - 118 + cloth * 7, 474 + oy),
                               (cx - 40, 490 + oy), (cx + 40, 490 + oy),
                               (cx + 118 + cloth * 7, 474 + oy))
                     + _bezier((cx + 118 + cloth * 7, 474 + oy),
                               (cx + 112, 442 + oy), (cx + 96, 400 + oy),
                               (cx + 68, 336 + oy))
                     + _bezier((cx + 68, 336 + oy), (cx + 30, 322 + oy),
                               (cx - 30, 322 + oy), (cx - 68, 336 + oy)))
        _gradient_polygon(img, dress_pts, DRESS_LIGHT, DRESS, DRESS_DARK, 3)
        _overlay(img, lambda o: o.polygon(
            [(cx + 38, 330 + oy), (cx + 68, 336 + oy), (cx + 118, 474 + oy),
             (cx + 60, 484 + oy)], fill=(10, 70, 66, 70)), blur=7)   # side shade
        # hem trim + waist sash
        d.arc([cx - 118, 436 + oy, cx + 118, 492 + oy], 15, 165, fill=TRIM, width=6)
        d.line([(cx - 82, 408 + oy), (cx + 82, 408 + oy)], fill=BOW, width=13)
        d.polygon(_heart_points(cx, 408 + oy, 13), fill=TRIM, outline=OUTLINE, width=2)
        # collar
        d.polygon([(cx - 46, 330 + oy), (cx, 368 + oy), (cx + 46, 330 + oy),
                   (cx + 30, 322 + oy), (cx, 344 + oy), (cx - 30, 322 + oy)],
                  fill=v.collar, outline=DRESS_DARK, width=2.5)
        for px in (-72, -36, 0, 36, 72):         # skirt pleats / folds
            d.line(_bezier((cx + px * 0.72, 416 + oy), (cx + px * 0.9, 438 + oy),
                           (cx + px, 456 + oy), (cx + px, 470 + oy)),
                   fill=(DRESS_DARK[0], DRESS_DARK[1], DRESS_DARK[2], 150),
                   width=4)
            d.line(_bezier((cx + px * 0.72 + 7, 416 + oy),
                           (cx + px * 0.9 + 7, 438 + oy),
                           (cx + px + 7, 456 + oy), (cx + px + 7, 468 + oy)),
                   fill=(255, 255, 255, 70), width=3)
        for i in range(9):                       # lace scallops on the hem
            lx = cx - 96 + 24 * i
            d.arc([lx - 11, 462 + oy, lx + 11, 486 + oy], 0, 180,
                  fill=(255, 255, 255, 190), width=3.5)
        if v.outfit == "saree":
            # Diagonal drape with a wide gold border + gold hem band.
            drape = [(cx - 66, 338 + oy), (cx - 18, 330 + oy),
                     (cx + 84, 452 + oy), (cx + 96, 474 + oy),
                     (cx + 40, 482 + oy), (cx - 58, 372 + oy)]
            _gradient_polygon(img, drape, DRESS_LIGHT, DRESS_DARK,
                              TRIM, 5)
            d.line([(cx - 52, 362 + oy), (cx + 52, 478 + oy)],
                   fill=TRIM, width=4)
            for i in range(7):                   # gold dots on the drape
                t = i / 6
                d.ellipse([cx - 44 + 88 * t - 4, 372 + 96 * t + oy - 4,
                           cx - 44 + 88 * t + 4, 372 + 96 * t + oy + 4],
                          fill=TRIM)
            d.arc([cx - 118, 428 + oy, cx + 118, 494 + oy], 12, 168,
                  fill=TRIM, width=10)

    think_hand = None
    for side in (-1, 1):
        hand = arm(side, p["arms"])
        if p["arms"] == "think" and side > 0:
            think_hand = hand

    if v.hairstyle == "twintails":
        for side in (-1, 1):
            tx = cx + side * 104
            tail = (_bezier((tx, 140 + oy), (cx + side * 152, 240 + oy),
                            (cx + side * 146, 380 + oy),
                            (cx + side * 118 + sway, 470 + oy))
                    + _bezier((cx + side * 118 + sway, 470 + oy),
                              (cx + side * 92, 380 + oy),
                              (cx + side * 88, 240 + oy), (tx, 140 + oy)))
            _gradient_polygon(img, tail, HAIR_LIGHT, HAIR, HAIR_DARK, 3)
            for k in range(3):
                d.line(_bezier((tx + side * (6 + 10 * k), 180 + oy),
                               (cx + side * (128 + 6 * k), 300 + oy),
                               (cx + side * (122 + 4 * k), 400 + oy),
                               (cx + side * 112 + sway, 452 + oy)),
                       fill=(HAIR_LIGHT[0], HAIR_LIGHT[1],
                             HAIR_LIGHT[2], 130), width=4)
            # ribbon at the tie
            for sx in (-1, 1):
                d.polygon([(tx, 138 + oy), (tx + sx * 34, 116 + oy),
                           (tx + sx * 38, 152 + oy)],
                          fill=BOW, outline=BOW_DARK, width=3)
            d.ellipse([tx - 10, 128 + oy, tx + 10, 148 + oy],
                      fill=BOW_DARK, outline=OUTLINE, width=2.5)

    # ---- neck & ears --------------------------------------------------------
    d.rounded_rectangle([cx - 17, 292 + oy, cx + 17, 342 + oy], 10, fill=SKIN)
    _overlay(img, lambda o: o.ellipse(
        [cx - 20, 288 + oy, cx + 20, 322 + oy], fill=(214, 150, 110, 110)),
        blur=4)                                   # chin shadow on neck
    for sx in (-1, 1):
        d.ellipse([cx + sx * 92 - 14, 198 + oy, cx + sx * 92 + 14, 236 + oy],
                  fill=SKIN, outline=OUTLINE, width=2.5)

    # ---- face (round cheeks, small chin) ------------------------------------
    face_pts = []
    for i in range(49):
        t = 2 * math.pi * i / 48
        rx = 94 * (1 - 0.16 * max(0.0, math.sin(t)) ** 2)   # narrow at chin
        face_pts.append((cx + rx * math.cos(t),
                         198 + oy + 106 * math.sin(t)
                         + 10 * max(0.0, math.sin(t)) ** 3))
    d.polygon(face_pts, fill=SKIN, outline=OUTLINE, width=3)
    _overlay(img, lambda o: (          # soft skin shading / glow
        o.ellipse([cx - 62, 118 + oy, cx + 62, 196 + oy],
                  fill=(255, 244, 228, 90)),                    # forehead light
        o.ellipse([cx - 96, 216 + oy, cx - 52, 292 + oy],
                  fill=(240, 178, 140, 70)),                    # cheek shade
        o.ellipse([cx + 52, 216 + oy, cx + 96, 292 + oy],
                  fill=(240, 178, 140, 70)),
        o.ellipse([cx - 34, 282 + oy, cx + 34, 316 + oy],
                  fill=(240, 178, 140, 80)),                    # jaw shade
    ), blur=7)

    # ---- blush (soft, blurred) ----------------------------------------------
    blush_a = int(120 * p["blush"])
    if blush_a:
        _overlay(img, lambda o: (
            o.ellipse([cx - 88, 232 + oy, cx - 38, 262 + oy],
                      fill=(255, 130, 150, blush_a)),
            o.ellipse([cx + 38, 232 + oy, cx + 88, 262 + oy],
                      fill=(255, 130, 150, blush_a)),
        ), blur=6)
        for side in (-1, 1):           # cute diagonal blush strokes
            for k in range(3):
                bx0 = cx + side * (52 + 11 * k)
                d.line([(bx0, 240 + oy), (bx0 + side * 8, 254 + oy)],
                       fill=(255, 110, 140, int(90 * p["blush"])), width=3.5)

    # ---- eyes -----------------------------------------------------------------
    eye_y = 208 + oy
    for side in (-1, 1):
        ex = cx + side * 44
        style = p["eyes"]
        if style == "squeeze":         # >_< pain eyes
            d.line([(ex - side * 22, eye_y - 14), (ex + side * 14, eye_y + 2),
                    (ex - side * 22, eye_y + 16)], fill=OUTLINE, width=6.5)
            for fx in (-12, 4):
                d.line([(ex + fx, eye_y + 12), (ex + fx - 4, eye_y + 20)],
                       fill=OUTLINE, width=3.5)                 # lower lashes
        elif style == "happy":
            d.arc([ex - 23, eye_y - 16, ex + 23, eye_y + 22], 185, 355,
                  fill=OUTLINE, width=6)
            d.line([(ex - side * 23, eye_y + 2), (ex - side * 29, eye_y - 4)],
                   fill=OUTLINE, width=5)                      # lash flick
        elif style == "closed":
            d.arc([ex - 22, eye_y - 20, ex + 22, eye_y + 14], 15, 165,
                  fill=OUTLINE, width=5.5)
            for fx in (-14, 0, 14):
                d.line([(ex + fx, eye_y + 6), (ex + fx * 1.15, eye_y + 13)],
                       fill=OUTLINE, width=3.5)
        elif style == "heart":
            d.polygon(_heart_points(ex, eye_y, 24), fill=BOW_DARK,
                      outline=OUTLINE, width=2.5)
            d.ellipse([ex - 11, eye_y - 14, ex - 3, eye_y - 6], fill=WHITE)
        else:
            lx, ly = look
            if style == "side":
                lx, ly = 7, -5
            elif style == "dizzy":
                lx, ly = side * 6, 2
            elif style == "sad":
                ly = 3
            d.ellipse([ex - 22, eye_y - 27, ex + 22, eye_y + 27],
                      fill=WHITE, outline=OUTLINE, width=2.5)
            ix, iy = ex + lx, eye_y + ly
            d.ellipse([ix - 16, iy - 23, ix + 16, iy + 23],
                      fill=(IRIS[0] // 2, IRIS[1] // 2, IRIS[2] // 2, 255))
            d.ellipse([ix - 14.5, iy - 21, ix + 14.5, iy + 21], fill=IRIS)
            d.ellipse([ix - 12, iy - 4, ix + 12, iy + 20], fill=IRIS_LIGHT)
            d.ellipse([ix - 9, iy + 6, ix + 9, iy + 20],
                      fill=(255, 214, 150, 160))                # warm glow
            d.ellipse([ix - 7, iy - 11, ix + 7, iy + 13], fill=(40, 22, 18, 255))
            d.ellipse([ix - 10, iy - 17, ix - 1, iy - 7], fill=WHITE)
            d.ellipse([ix + 4, iy + 6, ix + 10, iy + 12], fill=(255, 255, 255, 220))
            _sparkle(d, ix + 8, iy - 13, 5, (255, 255, 255, 230))
            # thick upper lash line + wing
            d.arc([ex - 24, eye_y - 30, ex + 24, eye_y + 26], 180, 360,
                  fill=OUTLINE, width=7)
            d.line([(ex + side * 22, eye_y - 12), (ex + side * 31, eye_y - 20)],
                   fill=OUTLINE, width=5.5)
            for k, ang in enumerate((-38, -14, 12)):   # extra lashes
                a = math.radians(ang - 90)
                lx0 = ex + 23 * math.cos(a) * side
                ly0 = eye_y + 27 * math.sin(a)
                d.line([(lx0, ly0),
                        (lx0 + side * (7 - k), ly0 - 8 + 3 * k)],
                       fill=OUTLINE, width=3.5)
            d.arc([ex - 24, eye_y - 38, ex + 24, eye_y + 18], 195, 345,
                  fill=(190, 130, 110, 160), width=3)          # eyelid crease
            d.arc([ex - 20, eye_y - 22, ex + 20, eye_y + 28], 25, 155,
                  fill=(150, 95, 85, 200), width=2.5)          # lower lash
            if style == "half":                                # half blink
                d.pieslice([ex - 23, eye_y - 28, ex + 23, eye_y + 28],
                           180, 360, fill=SKIN)
                d.arc([ex - 23, eye_y - 16, ex + 23, eye_y + 22], 185, 355,
                      fill=OUTLINE, width=5)
            if style == "angry":                               # half-lid
                d.pieslice([ex - 23, eye_y - 28, ex + 23, eye_y + 28],
                           180, 360, fill=SKIN)
                d.line([(ex - 22, eye_y - 8), (ex + 22, eye_y - 8)],
                       fill=OUTLINE, width=5)

    # ---- brows ------------------------------------------------------------------
    brow_y = 166 + oy
    for side in (-1, 1):
        bx = cx + side * 44
        kind = p["brows"]
        if kind == "raised":
            pts = [(bx - 20, brow_y + 4), (bx, brow_y - 7), (bx + 20, brow_y + 2)]
        elif kind == "angry":
            pts = [(bx - side * 20, brow_y + 10), (bx + side * 20, brow_y - 6)]
        elif kind == "sad":
            pts = [(bx - side * 20, brow_y - 8), (bx + side * 20, brow_y + 6)]
        elif kind == "think":
            lift = -8 if side > 0 else 2
            pts = [(bx - 20, brow_y + lift + 3), (bx, brow_y + lift - 5),
                   (bx + 20, brow_y + lift + 3)]
        elif kind == "pain":           # inner ends raised, scrunched
            pts = [(bx - side * 20, brow_y - 12), (bx, brow_y - 4),
                   (bx + side * 20, brow_y + 8)]
        elif kind == "confused":
            lift = -9 if side < 0 else 5
            pts = [(bx - 20, brow_y + lift), (bx + 20, brow_y + lift - 3)]
        else:                                                  # soft
            pts = [(bx - 20, brow_y + 3), (bx, brow_y - 5), (bx + 20, brow_y + 3)]
        d.line(pts, fill=HAIR_DARK, width=5)

    # ---- nose & mouth -------------------------------------------------------------
    d.arc([cx - 4, 234 + oy, cx + 5, 246 + oy], 300, 80,
          fill=(214, 150, 110, 255), width=3)
    my = 266 + oy
    mouth = p["mouth"]
    if mouth_open is not None:
        mouth = "open"
    if mouth == "smile":
        d.arc([cx - 15, my - 12, cx + 15, my + 10], 20, 160,
              fill=MOUTH_DARK, width=4.5)
    elif mouth == "cat":
        d.arc([cx - 17, my - 10, cx, my + 8], 15, 165, fill=MOUTH_DARK, width=4)
        d.arc([cx, my - 10, cx + 17, my + 8], 15, 165, fill=MOUTH_DARK, width=4)
    elif mouth == "grin":
        d.pieslice([cx - 20, my - 14, cx + 20, my + 18], 0, 180,
                   fill=WHITE, outline=MOUTH_DARK, width=3.5)
        d.line([(cx - 20, my + 2), (cx + 20, my + 2)], fill=MOUTH_DARK, width=3)
    elif mouth in ("open", "open_big"):
        amt = 1.0 if mouth == "open_big" else max(0.06, min(1.0, mouth_open or 0))
        mw, mh = 13 + 9 * amt, 5 + 21 * amt
        d.ellipse([cx - mw, my - mh * 0.55, cx + mw, my + mh],
                  fill=MOUTH_DARK, outline=OUTLINE, width=2.5)
        d.pieslice([cx - mw, my - mh * 0.55, cx + mw, my + mh * 0.35],
                   180, 360, fill=WHITE)                       # teeth
        d.ellipse([cx - mw * 0.62, my + mh * 0.38, cx + mw * 0.62, my + mh],
                  fill=TONGUE)
    elif mouth == "o":
        d.ellipse([cx + 2, my - 7, cx + 18, my + 9], fill=MOUTH_DARK,
                  outline=OUTLINE, width=2.5)
    elif mouth == "frown":
        d.arc([cx - 14, my - 2, cx + 14, my + 18], 200, 340,
              fill=MOUTH_DARK, width=4.5)
    elif mouth == "frown_open":
        d.pieslice([cx - 16, my - 4, cx + 16, my + 22], 180, 360,
                   fill=MOUTH_DARK, outline=OUTLINE, width=2.5)
        d.line([(cx - 16, my + 9), (cx + 16, my + 9)], fill=WHITE, width=5)
    elif mouth == "ouch":              # small gritted/open ouch mouth
        d.ellipse([cx - 13, my - 6, cx + 13, my + 14], fill=MOUTH_DARK,
                  outline=OUTLINE, width=2.5)
        d.line([(cx - 13, my + 3), (cx + 13, my + 3)], fill=WHITE, width=6)
        for gx in (-7, 0, 7):
            d.line([(cx + gx, my), (cx + gx, my + 7)],
                   fill=MOUTH_DARK, width=2)
    elif mouth == "wavy":
        pts = [(cx - 16 + 4 * i, my + 4 * math.sin(i * math.pi / 2))
               for i in range(9)]
        d.line(pts, fill=MOUTH_DARK, width=4)

    # ---- bangs (scalloped fringe) + side locks -------------------------------------
    _overlay(img, lambda o: o.polygon(
        [(cx - 96, 150 + oy), (cx + 96, 150 + oy), (cx + 92, 104 + oy),
         (cx - 92, 104 + oy)], fill=(190, 120, 90, 55)), blur=6)  # fringe shade
    bang_pts = [(cx - 97, 196 + oy)]
    for i in range(25):                       # top of head, left -> right
        t = i / 24
        ang = math.pi * (1 - t)
        bang_pts.append((cx + 99 * math.cos(ang), 190 - 104 * math.sin(ang) + oy))
    bang_pts.append((cx + 97, 196 + oy))
    for i in range(1, 13):                    # fringe edge, right -> left
        t = i / 12
        x = cx + 97 - 194 * t
        if v.hairstyle == "bob":              # straighter chibi fringe
            y = 152 + 10 * abs(math.sin(t * math.pi * 3)) + oy
        else:
            y = 158 + 26 * abs(math.sin(t * math.pi * 3.5)) + oy
        bang_pts.append((x, y))
    _gradient_polygon(img, bang_pts, HAIR_LIGHT, HAIR, HAIR_DARK, 3)
    _overlay(img, lambda o: o.arc(
        [cx - 88, 92 + oy, cx + 88, 240 + oy], 205, 335,
        fill=(255, 210, 230, 80), width=10), blur=5)           # fringe sheen
    for k in range(-3, 4) if v.hairstyle != "bob" else ():  # fringe shine
        sx = cx + 24 * k
        d.line(_bezier((sx, 96 + oy), (sx + 6, 124 + oy),
                       (sx + 4, 146 + oy), (sx, 164 + oy)),
               fill=(HAIR_LIGHT[0], HAIR_LIGHT[1], HAIR_LIGHT[2], 30),
               width=2)

    lock_end = 312 if v.hairstyle == "bob" else 372
    for side in (-1, 1):                      # side locks framing face
        x0 = cx + side * 88
        lock = (_bezier((x0, 130 + oy), (cx + side * 108, 210 + oy),
                        (cx + side * 104, lock_end - 72 + oy),
                        (cx + side * 92 + sway, lock_end + oy))
                + _bezier((cx + side * 92 + sway, lock_end + oy),
                          (cx + side * 74, lock_end - 72 + oy),
                          (cx + side * 72, 210 + oy),
                          (cx + side * 66, 140 + oy)))
        _gradient_polygon(img, lock, HAIR_LIGHT, HAIR, HAIR_DARK, 3)
        d.line(_bezier((cx + side * 88, 160 + oy), (cx + side * 96, 240 + oy),
                       (cx + side * 92, lock_end - 40 + oy),
                       (cx + side * 86 + sway, lock_end - 16 + oy)),
               fill=HAIR_LIGHT, width=5)

    # ahoge (cowlick) + accessory per variant
    if v.hairstyle not in ("bun", "bob"):
        d.line(_bezier((cx - 4, 84 + oy), (cx - 26, 44 + oy),
                       (cx + 22, 34 + oy), (cx + 30, 66 + oy)),
               fill=HAIR_DARK, width=7)
    bx, by = cx + 76, 92 + oy
    if v.accessory == "redflower":
        fx, fy = cx + 92, 126 + oy       # red flower hairpin, right side
        _sakura(d, fx, fy, 26, (198, 40, 40, 255), (120, 18, 18, 255))
        _sakura(d, fx, fy, 15, (232, 72, 72, 255), (255, 205, 120, 255))
        for k, dy in enumerate((30, 46)):  # dangling beads
            d.line([(fx + 6, fy + 18), (fx + 8, fy + dy)],
                   fill=(198, 40, 40, 255), width=3)
            d.ellipse([fx + 2, fy + dy, fx + 14, fy + dy + 12],
                      fill=(255, 205, 120, 255), outline=BOW_DARK, width=2)
    elif v.accessory == "bow":
        for sx in (-1, 1):
            d.polygon([(bx, by), (bx + sx * 40, by - 24),
                       (bx + sx * 44, by + 20)],
                      fill=BOW, outline=BOW_DARK, width=3)
            d.polygon([(bx, by), (bx + sx * 30, by - 15),
                       (bx + sx * 32, by + 12)],
                      fill=(255, 150, 180, 255))
        d.ellipse([bx - 11, by - 11, bx + 11, by + 11], fill=BOW_DARK,
                  outline=OUTLINE, width=2.5)
        d.polygon(_heart_points(bx, by + 1, 7), fill=TRIM)
    elif v.accessory == "star":
        _sparkle(d, bx, by, 26, BOW)
        _sparkle(d, bx, by, 15, (255, 240, 190, 255))
        d.ellipse([bx - 6, by - 6, bx + 6, by + 6], fill=BOW_DARK)
        _sparkle(d, bx - 42, by + 34, 12, (255, 255, 255, 230))
    elif v.accessory == "flower" or v.hairstyle == "bun":
        # Bun with gold ornament + marigold flower, gold earrings.
        _gradient_polygon(
            img, [(cx + 46 * math.cos(2 * math.pi * i / 28),
                   58 + oy + 42 * math.sin(2 * math.pi * i / 28))
                  for i in range(29)], HAIR_LIGHT, HAIR, HAIR_DARK, 3)
        d.arc([cx - 40, 24 + oy, cx + 40, 92 + oy], 200, 330,
              fill=(255, 220, 180, 110), width=7)
        fx, fy = cx + 44, 62 + oy
        for k in range(6):
            a = math.pi / 3 * k
            d.ellipse([fx + 15 * math.cos(a) - 11, fy + 15 * math.sin(a) - 11,
                       fx + 15 * math.cos(a) + 11, fy + 15 * math.sin(a) + 11],
                      fill=(255, 150, 40, 255), outline=(214, 96, 16, 255),
                      width=2.5)
        d.ellipse([fx - 9, fy - 9, fx + 9, fy + 9], fill=(255, 205, 60, 255),
                  outline=(214, 96, 16, 255), width=2.5)
        d.line([(cx - 30, 96 + oy), (cx, 108 + oy), (cx + 30, 96 + oy)],
               fill=TRIM, width=4)                       # gold hair chain
        for side in (-1, 1):                             # jhumka earrings
            exx = cx + side * 94
            d.ellipse([exx - 6, 232 + oy, exx + 6, 244 + oy], fill=TRIM,
                      outline=BOW_DARK, width=2)
            d.polygon([(exx - 11, 262 + oy), (exx + 11, 262 + oy),
                       (exx, 244 + oy)], fill=TRIM, outline=BOW_DARK, width=2)
            for gx in (-8, 0, 8):
                d.ellipse([exx + gx - 3, 262 + oy, exx + gx + 3, 268 + oy],
                          fill=TRIM)
    # "ribbons" accessory is drawn at the twin-tail ties above.

    if think_hand:                            # hand resting at chin
        hx, hy = think_hand
        d.ellipse([hx - 16, hy - 14, hx + 16, hy + 16], fill=SKIN,
                  outline=OUTLINE, width=2.5)
        d.line([(hx - 4, hy - 12), (hx - 6, hy - 26)], fill=SKIN, width=8)

    # ---- emotion extras ---------------------------------------------------------------
    ex = p["extras"]
    if "sparkles" in ex:
        for sx, sy, r in ((64, 150, 17), (340, 128, 14), (326, 250, 11),
                          (70, 286, 10)):
            _sparkle(d, sx, sy + oy, r, (255, 214, 90, 255))
    if "hearts" in ex:
        for hx, hy, hs in ((66, 168, 17), (338, 150, 21), (322, 248, 13),
                           (78, 272, 12)):
            d.polygon(_heart_points(hx, hy + oy, hs), fill=BOW,
                      outline=BOW_DARK, width=2.5)
    if "vein" in ex:                          # anger vein mark
        vx, vy = cx - 100, 132 + oy
        for ang in (45, 135, 225, 315):
            a = math.radians(ang)
            d.arc([vx + 13 * math.cos(a) - 11, vy + 13 * math.sin(a) - 11,
                   vx + 13 * math.cos(a) + 11, vy + 13 * math.sin(a) + 11],
                  ang + 90, ang + 270, fill=(232, 64, 64, 255), width=6)
    if "sweat" in ex:
        sx, sy = cx + 110, 182 + oy
        drop = (_bezier((sx, sy - 22), (sx - 15, sy + 4), (sx - 13, sy + 18),
                        (sx, sy + 20))
                + _bezier((sx, sy + 20), (sx + 13, sy + 18), (sx + 15, sy + 4),
                          (sx, sy - 22)))
        d.polygon(drop, fill=(140, 205, 255, 235), outline=(80, 150, 220, 255),
                  width=2.5)
        d.ellipse([sx - 7, sy + 2, sx - 1, sy + 12], fill=(255, 255, 255, 220))
    if "tear" in ex:
        tx, ty = cx - 52, 252 + oy
        drop = (_bezier((tx, ty - 16), (tx - 11, ty + 4), (tx - 9, ty + 14),
                        (tx, ty + 15))
                + _bezier((tx, ty + 15), (tx + 9, ty + 14), (tx + 11, ty + 4),
                          (tx, ty - 16)))
        d.polygon(drop, fill=(140, 205, 255, 235), outline=(80, 150, 220, 255),
                  width=2.5)
    if "burst" in ex:                  # pain star-burst marks
        for sx, sy in ((cx - 118, 150), (cx + 122, 132), (cx + 108, 238)):
            _sparkle(d, sx, sy + oy, 15, (255, 170, 40, 255))
            _sparkle(d, sx, sy + oy, 8, (255, 230, 150, 255))
    if "zzz" in ex:
        for zx, zy, zs in ((cx + 104, 150, 26), (cx + 132, 112, 36),
                           (cx + 166, 66, 48)):
            d.text((zx, zy + oy), "Z", fill=(120, 140, 220, 235), size=zs)
    if "question" in ex:
        d.text((cx - 140, 84 + oy), "?", fill=(150, 90, 220, 255), size=54)
    if "dots" in ex:                          # thought bubbles
        for dx, dy, r in ((-104, -64, 9), (-128, -92, 13), (-156, -126, 20)):
            d.ellipse([cx + dx - r, 210 + oy + dy - r,
                       cx + dx + r, 210 + oy + dy + r],
                      fill=(255, 255, 255, 235), outline=(170, 190, 220, 255),
                      width=2.5)
        d.text((cx - 166, 64 + oy), "?", fill=(90, 130, 200, 255), size=30)

    return img.resize((W, H), Image.LANCZOS)


# --------------------------------------------------------------------------
# Sounds (small synthesised chimes, 16-bit mono WAV)
# --------------------------------------------------------------------------

def _tone(freq: float, dur: float, rate: int = 22050, vol: float = 0.5,
          delay: float = 0.0) -> list[float]:
    n = int(rate * dur)
    out = [0.0] * int(rate * delay)
    for i in range(n):
        t = i / rate
        env = math.exp(-3.2 * t / dur) * min(1.0, i / (rate * 0.008))
        out.append(vol * env * (math.sin(2 * math.pi * freq * t)
                                + 0.25 * math.sin(4 * math.pi * freq * t)))
    return out


def _mix(*tracks: list[float]) -> list[float]:
    n = max(len(t) for t in tracks)
    out = [0.0] * n
    for track in tracks:
        for i, v in enumerate(track):
            out[i] += v
    peak = max(1e-6, max(abs(v) for v in out))
    return [v / peak * 0.85 for v in out]


def _write_wav(path: Path, samples: list[float], rate: int = 22050) -> None:
    frames = b"".join(struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767))
                      for v in samples)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(frames)


def generate_sounds(sounds_dir: Path) -> list[Path]:
    sounds_dir.mkdir(parents=True, exist_ok=True)
    specs = {
        # soft single blip
        "click.wav": _mix(_tone(880, 0.09, vol=0.45)),
        # gentle two-tone ding-dong (E5 -> A5)
        "notification.wav": _mix(_tone(659.25, 0.22), _tone(880, 0.34, delay=0.14)),
        # rising wake-up arpeggio (C5 E5 G5 C6)
        "wake.wav": _mix(_tone(523.25, 0.20), _tone(659.25, 0.20, delay=0.11),
                         _tone(783.99, 0.20, delay=0.22),
                         _tone(1046.5, 0.38, delay=0.33)),
    }
    written = []
    for name, samples in specs.items():
        path = sounds_dir / name
        _write_wav(path, samples)
        written.append(path)
    return written


# --------------------------------------------------------------------------
# Sprite set (per variant) + previews
# --------------------------------------------------------------------------

EMOTION_STATES = ("happy", "thinking", "angry", "sad", "confused",
                  "excited", "love", "pain")


def render_variant_states(variant: str) -> dict[str, Image.Image]:
    """All sprites for one variant, keyed by path relative to its dir."""
    neutral = draw_character("neutral", variant=variant)
    blink = draw_character("blink", variant=variant)
    states = {
        "ayesha.png": neutral,
        "images/ayesha.png": neutral,
        "images/neutral.png": neutral,
        "blink.png": blink,
        "images/blink.png": blink,
        "idle/1.png": draw_character("neutral", bob=0, look=(-2, 0),
                                     variant=variant),
        "idle/2.png": draw_character("neutral", bob=-4, sway=3,
                                     variant=variant),
        "idle/3.png": draw_character("neutral", bob=-1, sway=-3,
                                     look=(2, 0), variant=variant),
        "talk1.png": draw_character("neutral", mouth_open=0.25,
                                    variant=variant),
        "talk2.png": draw_character("neutral", mouth_open=0.6,
                                    variant=variant),
        "talk3.png": draw_character("neutral", mouth_open=1.0,
                                    variant=variant),
        # --- live-animation frames (all variants) ---
        "blink_half.png": draw_character("neutral", eye_state="half",
                                         variant=variant),
        "idle/4.png": draw_character("neutral", bob=-3, sway=5, cloth=1.0,
                                     look=(3, -1), variant=variant),
        "idle/5.png": draw_character("neutral", bob=-5, sway=2, cloth=0.4,
                                     variant=variant),
        "idle/6.png": draw_character("neutral", bob=-2, sway=-5, cloth=-1.0,
                                     look=(-3, -1), variant=variant),
        "look_left.png": draw_character("neutral", look=(-6, 0),
                                        variant=variant),
        "look_right.png": draw_character("neutral", look=(6, 0),
                                         variant=variant),
        "wave1.png": draw_character("wave", arm_swing=-1.0, cloth=0.5,
                                    variant=variant),
        "wave2.png": draw_character("wave", arm_swing=0.0, bob=-3,
                                    variant=variant),
        "wave3.png": draw_character("wave", arm_swing=1.0, cloth=-0.5,
                                    variant=variant),
        "walk1.png": draw_character("neutral", leg_swing=1.0, leg_lift=12,
                                    arm_swing=-1.0, cloth=0.8, bob=-2,
                                    variant=variant),
        "walk2.png": draw_character("neutral", leg_swing=0.2, leg_lift=4,
                                    arm_swing=-0.2, cloth=0.2, bob=-5,
                                    variant=variant),
        "walk3.png": draw_character("neutral", leg_swing=-1.0, leg_lift=12,
                                    arm_swing=1.0, cloth=-0.8, bob=-2,
                                    variant=variant),
        "walk4.png": draw_character("neutral", leg_swing=-0.2, leg_lift=4,
                                    arm_swing=0.2, cloth=-0.2, bob=-5,
                                    variant=variant),
        "run1.png": draw_character("excited", leg_swing=1.3, leg_lift=22,
                                   arm_swing=-1.3, cloth=1.6, bob=-4,
                                   variant=variant),
        "run2.png": draw_character("excited", leg_swing=0.3, leg_lift=10,
                                   arm_swing=-0.3, cloth=0.6, bob=-9,
                                   variant=variant),
        "run3.png": draw_character("excited", leg_swing=-1.3, leg_lift=22,
                                   arm_swing=1.3, cloth=-1.6, bob=-4,
                                   variant=variant),
        "run4.png": draw_character("excited", leg_swing=-0.3, leg_lift=10,
                                   arm_swing=0.3, cloth=-0.6, bob=-9,
                                   variant=variant),
        "dance1.png": draw_character("happy", arms="up", arm_swing=-1.0,
                                     cloth=1.2, sway=4, bob=-6,
                                     variant=variant),
        "dance2.png": draw_character("happy", arms="wave", arm_swing=1.0,
                                     cloth=-1.2, sway=-4, bob=-2,
                                     variant=variant),
        "dance3.png": draw_character("excited", arms="up", arm_swing=1.0,
                                     cloth=-1.4, sway=-5, bob=-10,
                                     leg_swing=0.6, leg_lift=10,
                                     variant=variant),
        "dance4.png": draw_character("happy", arms="down", arm_swing=1.2,
                                     cloth=1.4, sway=5, bob=-3,
                                     leg_swing=-0.6, leg_lift=10,
                                     variant=variant),
        "jump.png": draw_character("excited", arms="up", leg_swing=0.7,
                                   leg_lift=18, cloth=1.0, variant=variant),
        "sit.png": draw_character("sit", bob=20, cloth=0.3, variant=variant),
        "sleep.png": draw_character("sleep", bob=20, cloth=0.2,
                                    variant=variant),
    }
    # idle frames breathe + cloth/hair sway like a light breeze
    states["idle/1.png"] = draw_character(
        "neutral", bob=0, sway=-2, cloth=-0.6, look=(-2, 0), variant=variant)
    states["idle/2.png"] = draw_character(
        "neutral", bob=-4, sway=3, cloth=0.8, variant=variant)
    states["idle/3.png"] = draw_character(
        "neutral", bob=-1, sway=-3, cloth=-0.4, look=(2, 0), variant=variant)
    for emotion in EMOTION_STATES:
        img = draw_character(emotion, variant=variant)
        states[f"images/{emotion}.png"] = img
        if emotion == "pain":
            states["pain.png"] = img
    return states


def _write_states(base: Path, states: dict[str, Image.Image]) -> list[Path]:
    written = []
    for rel, img in states.items():
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        # 256-colour palette: flat anime art stays crisp, file ~5x smaller
        # (loader converts back to RGBA at runtime).
        img.quantize(colors=256, method=Image.FASTOCTREE).save(
            path, "PNG", optimize=True)
        written.append(path)
    return written


def _preview_font(size: int):
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf",
        "C:/Windows/Fonts/Nirmala.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _preview_card(variant: Variant, sprite: Image.Image,
                  width: int = 440, height: int = 600) -> Image.Image:
    """One labelled preview card on a soft gradient background."""
    top, bottom = (_c(variant.preview_bg[0]), _c(variant.preview_bg[1]))
    card = Image.new("RGBA", (width, height), top)
    grad = Image.new("RGBA", (1, 128))
    for i in range(128):
        t = i / 127
        grad.putpixel((0, i), tuple(
            int(top[c] + (bottom[c] - top[c]) * t) for c in range(4)))
    card.paste(grad.resize((width, height)), (0, 0))
    draw = ImageDraw.Draw(card, "RGBA")
    for sx, sy, r in ((52, 70, 14), (width - 58, 96, 11), (70, 210, 9),
                      (width - 74, 250, 13)):
        pts = []
        for i in range(8):
            ang = math.pi / 4 * i - math.pi / 2
            rad = r if i % 2 == 0 else r * 0.32
            pts.append((sx + rad * math.cos(ang), sy + rad * math.sin(ang)))
        draw.polygon(pts, fill=(255, 205, 90, 200))
    art_h = height - 92
    art_w = int(art_h * W / H)
    art = sprite.resize((art_w, art_h), Image.LANCZOS)
    card.alpha_composite(art, ((width - art_w) // 2, 8))
    bn_font = _preview_font(34)
    try:
        en_font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 28)
    except Exception:
        en_font = bn_font
    bn_text, en_text = variant.label_bn, f"  ({variant.label_en})"
    bn_box = draw.textbbox((0, 0), bn_text, font=bn_font)
    en_box = draw.textbbox((0, 0), en_text, font=en_font)
    total_w = (bn_box[2] - bn_box[0]) + (en_box[2] - en_box[0])
    x0 = (width - total_w) // 2
    draw.rounded_rectangle(
        [x0 - 18, height - 72, x0 + total_w + 18, height - 14],
        radius=18, fill=(255, 255, 255, 215))
    draw.text((x0 - bn_box[0], height - 66 - bn_box[1]), bn_text,
              fill=(74, 45, 58, 255), font=bn_font)
    draw.text((x0 + (bn_box[2] - bn_box[0]) - en_box[0],
               height - 62 - en_box[1]), en_text,
              fill=(120, 85, 100, 255), font=en_font)
    return card


def generate_previews(assets: Path,
                      neutrals: dict[str, Image.Image]) -> list[Path]:
    previews = assets / "previews"
    previews.mkdir(parents=True, exist_ok=True)
    written, cards = [], []
    for name in VARIANT_NAMES:
        card = _preview_card(VARIANTS[name], neutrals[name])
        path = previews / f"variant_{name}.png"
        card.save(path, "PNG", optimize=True)
        written.append(path)
        cards.append(card)
    # Kimono contact sheet: character + live-animation frames.
    try:
        kdir = assets / "variants" / "kimono"
        frames = ["ayesha.png", "wave2.png", "dance1.png", "walk1.png",
                  "run1.png", "blink.png", "talk2.png", "images/happy.png"]
        cell_w, cell_h = 300, 430
        sheet_k = Image.new("RGBA", (cell_w * 4, cell_h * 2 + 70),
                            (227, 242, 253, 255))
        dk = ImageDraw.Draw(sheet_k, "RGBA")
        for i, rel in enumerate(frames):
            spr = Image.open(kdir / rel).convert("RGBA")
            spr = spr.resize((260, 338), Image.LANCZOS)
            x = (i % 4) * cell_w + 20
            y = (i // 4) * cell_h + 16
            sheet_k.alpha_composite(spr, (x, y))
        dk.rounded_rectangle([220, cell_h * 2 + 8, cell_w * 4 - 220,
                              cell_h * 2 + 58], radius=18,
                             fill=(255, 255, 255, 225))
        label = "কিমোনো আয়েশা — লাইভ অ্যানিমেশন"
        font = _preview_font(30)
        box = dk.textbbox((0, 0), label, font=font)
        dk.text(((cell_w * 4 - (box[2] - box[0])) // 2 - box[0],
                 cell_h * 2 + 16 - box[1]), label,
                fill=(74, 45, 58, 255), font=font)
        kpath = previews / "kimono_ayesha.png"
        sheet_k.save(kpath, "PNG", optimize=True)
        written.append(kpath)
    except Exception:
        pass
    sheet = Image.new("RGBA", (440 * len(cards), 600), (255, 255, 255, 255))
    for i, card in enumerate(cards):
        sheet.alpha_composite(card, (440 * i, 0))
    path = previews / "all_variants.png"
    sheet.save(path, "PNG", optimize=True)
    written.append(path)
    return written


def generate_sprites(assets: Path) -> list[Path]:
    """Classic at assets/ root + every variant + previews."""
    written: list[Path] = []
    neutrals: dict[str, Image.Image] = {}
    for name in VARIANT_NAMES:
        states = render_variant_states(name)
        neutrals[name] = states["ayesha.png"]
        written += _write_states(assets / "variants" / name, states)
        if name == "classic":        # root mirrors classic (compat)
            written += _write_states(assets, states)
    written += generate_previews(assets, neutrals)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=None,
                        help="assets directory (default: <project>/assets)")
    parser.add_argument("--previews-only", action="store_true",
                        help="regenerate preview images from existing sprites")
    args = parser.parse_args()
    assets = args.out or Path(__file__).resolve().parent.parent / "assets"
    if args.previews_only:
        neutrals = {name: Image.open(
            assets / "variants" / name / "ayesha.png").convert("RGBA")
            for name in VARIANT_NAMES}
        paths = generate_previews(assets, neutrals)
    else:
        paths = generate_sprites(assets) + generate_sounds(assets / "sounds")
    for path in paths:
        print(f"{path}  ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
