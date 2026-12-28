"""Build live avatar frames from one character picture.

Used for the bundled characters (কিমোনো আয়েশা, কালো ড্রেসের নীলা) and
for Arafat's own pictures ('আমার ছবি যোগ করো'): pick a png/jpg/webp,
the white/plain background is removed automatically and a full
animated variant (blink, talk, idle sway, wave, dance, walk, run,
jump, sit, sleep, pain, emotions) is generated.

The source is a chibi girl in a cream kimono with red flowers, black bob
hair and a red flower hairpin on a white (sticker) background.  This
script removes the white background by flood-filling only the light
pixels connected to the image edges (so white/cream areas *inside* the
character -- eye highlights, socks, kimono -- survive), then derives
every animation frame procedurally:

* blink / blink_half  -- soft skin patch + closed-eye lash arcs
* talk1-3             -- closed smile / small open / big open mouth
* idle/1-6            -- breathing bob + sinusoidal cloth & hair sway
* wave1-3, dance1-4   -- tilt/sway warp + sparkles / music notes
* walk1-4, run1-4     -- lean + stronger hem sway (+ motion lines)
* jump / sit / sleep  -- squash-stretch, lowered pose, closed eyes + Zzz
* pain                -- >_< eyes, sweat drop (single-click flinch)
* images/*            -- happy/love/excited/thinking/confused/sad/
                         angry/neutral emotion sprites with cute overlays
* look_left/right     -- eye patches shifted sideways

Frames are 400x520 RGBA, matching every other variant, and are written
to assets/variants/kimono/.  A preview strip is written to
assets/previews/kimono_ayesha.png.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "variants" / "kimono"  # set per build
CANVAS = (400, 520)
CHAR_H = 500

SKIN = (253, 222, 196, 255)
LASH = (74, 38, 40, 255)
PINK = (244, 114, 182, 255)
RED = (220, 38, 62, 255)
GOLD = (245, 180, 60, 255)

# Face landmarks as fractions of the trimmed character box
# (measured on the generated source image).
# Landmarks per character (fractions of trimmed char box).  Custom
# pictures get auto landmarks from their aspect ratio (chibi vs tall).
LANDMARKS = {
    "kimono": dict(eye_l=(0.335, 0.315), eye_r=(0.575, 0.310),
                   eye_rx=0.068, eye_ry=0.040, mouth=(0.455, 0.376)),
    "neela": dict(eye_l=(0.40, 0.105), eye_r=(0.58, 0.103),
                  eye_rx=0.058, eye_ry=0.013, mouth=(0.49, 0.140)),
}
EYE_L = LANDMARKS["kimono"]["eye_l"]
EYE_R = LANDMARKS["kimono"]["eye_r"]
EYE_RX, EYE_RY = 0.068, 0.040
MOUTH = LANDMARKS["kimono"]["mouth"]


def auto_landmarks(cut) -> dict:
    """Guess face landmarks: chibi (wide) vs tall full-body picture."""
    if cut.width / max(1, cut.height) > 0.42:
        return dict(LANDMARKS["kimono"])
    return dict(LANDMARKS["neela"])


# ---------------------------------------------------------------- cutout
def cutout(path: Path) -> Image.Image:
    """Remove the white sticker background, keep interior whites."""
    im = Image.open(path).convert("RGB")
    a = np.asarray(im).astype(int)
    mx, mn = a.max(2), a.min(2)
    light = (mx > 232) & ((mx - mn) < 28)          # near-white, low sat
    try:  # rembg if the user installed it: best for busy backgrounds
        from rembg import remove as _rembg_remove
        out = _rembg_remove(im.convert("RGBA"))
        return out.crop(out.getbbox())
    except Exception:
        pass
    # Flood-fill only light pixels connected to the edges (scipy-free,
    # so it works on Arafat's Windows PC with just Pillow + numpy).
    try:
        from scipy import ndimage as _ndi
        lab, _ = _ndi.label(light)
        border = set(np.unique(np.concatenate(
            [lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
        bg = np.isin(lab, list(border))
    except Exception:
        from collections import deque
        h, w = light.shape
        bg = np.zeros_like(light)
        q = deque()
        for x in range(w):
            for y in (0, h - 1):
                if light[y, x] and not bg[y, x]:
                    bg[y, x] = True; q.append((y, x))
        for y in range(h):
            for x in (0, w - 1):
                if light[y, x] and not bg[y, x]:
                    bg[y, x] = True; q.append((y, x))
        while q:
            y, x = q.popleft()
            for ny, nx in ((y-1, x), (y+1, x), (y, x-1), (y, x+1)):
                if 0 <= ny < h and 0 <= nx < w and light[ny, nx] \
                        and not bg[ny, nx]:
                    bg[ny, nx] = True; q.append((ny, nx))
    alpha = np.where(bg, 0, 255).astype(np.uint8)
    al = Image.fromarray(alpha)
    al = al.filter(ImageFilter.MinFilter(5))       # erode white fringe
    al = al.filter(ImageFilter.GaussianBlur(1.2))  # feather edge
    out = im.convert("RGBA")
    out.putalpha(al)
    return out.crop(out.getbbox())


def base_sprite(cut: Image.Image) -> tuple[Image.Image, tuple]:
    """Character centred on the 400x520 canvas; returns (img, char_box)."""
    w = round(cut.width * CHAR_H / cut.height)
    char = cut.resize((w, CHAR_H), Image.LANCZOS)
    img = Image.new("RGBA", CANVAS, (0, 0, 0, 0))
    x, y = (CANVAS[0] - w) // 2, CANVAS[1] - CHAR_H - 8
    img.alpha_composite(char, (x, y))
    return img, (x, y, w, CHAR_H)


# ---------------------------------------------------------------- helpers
def pt(box, fx, fy):
    return box[0] + fx * box[2], box[1] + fy * box[3]


def soft_patch(img, cx, cy, rx, ry, color=SKIN):
    """Cover an eye / the mouth by inpainting from surrounding skin.

    Laplace diffusion from the ellipse boundary inward, so the fill
    follows the face shading instead of a flat skin-coloured oval.
    """
    arr = np.asarray(img).astype(np.float32)
    h, w = arr.shape[:2]
    x0, x1 = max(0, int(cx - rx - 3)), min(w, int(cx + rx + 4))
    y0, y1 = max(0, int(cy - ry - 3)), min(h, int(cy + ry + 4))
    crop = arr[y0:y1, x0:x1].copy()
    yy, xx = np.mgrid[y0:y1, x0:x1]
    mask = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1.0
    # seed with skin colour, then diffuse boundary colours inward
    crop[mask, :3] = np.array(color[:3], dtype=np.float32)
    known = ~mask
    for _ in range(300):
        avg = (np.roll(crop, 1, 0) + np.roll(crop, -1, 0)
               + np.roll(crop, 1, 1) + np.roll(crop, -1, 1)) / 4.0
        crop[mask] = avg[mask]
        crop[known] = arr[y0:y1, x0:x1][known]
    arr[y0:y1, x0:x1] = crop
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    img.paste(out, (0, 0))
    return img


def sway(img, amp=3.0, y0_frac=0.45, phase=0.0):
    """Gentle sinusoidal horizontal warp growing toward the hem.

    Simulates kimono cloth / hair swaying in a light breeze: the head
    stays put, sleeves and hem drift sideways.
    """
    arr = np.asarray(img)
    h, w = arr.shape[:2]
    out = np.zeros_like(arr)
    ys = np.arange(h)
    t = np.clip((ys / h - y0_frac) / (1 - y0_frac), 0, 1) ** 1.5
    shift = np.round(amp * t * np.sin(phase + ys / h * 2.2)).astype(int)
    for y in range(h):
        s = shift[y]
        if s > 0:
            out[y, s:] = arr[y, :-s]
        elif s < 0:
            out[y, :s] = arr[y, -s:]
        else:
            out[y] = arr[y]
    return Image.fromarray(out, "RGBA")


def transform(img, angle=0.0, sx=1.0, sy=1.0, dx=0, dy=0, anchor_bottom=True):
    w, h = CANVAS
    nw, nh = max(1, round(w * sx)), max(1, round(h * sy))
    scaled = img.resize((nw, nh), Image.LANCZOS)
    if angle:
        scaled = scaled.rotate(angle, resample=Image.BICUBIC, expand=False)
    out = Image.new("RGBA", CANVAS, (0, 0, 0, 0))
    x = (w - nw) // 2 + dx
    y = (h - nh - 8 if anchor_bottom else (h - nh) // 2) + dy
    out.alpha_composite(scaled, (x, y))
    return out


def sparkle(d, cx, cy, r, color=GOLD):
    d.polygon([(cx, cy - r), (cx + r * 0.28, cy - r * 0.28),
               (cx + r, cy), (cx + r * 0.28, cy + r * 0.28),
               (cx, cy + r), (cx - r * 0.28, cy + r * 0.28),
               (cx - r, cy), (cx - r * 0.28, cy - r * 0.28)], fill=color)


def heart(d, cx, cy, r, color=PINK):
    d.ellipse([cx - r, cy - r * 0.9, cx, cy + r * 0.1], fill=color)
    d.ellipse([cx, cy - r * 0.9, cx + r, cy + r * 0.1], fill=color)
    d.polygon([(cx - r * 0.92, cy - r * 0.25), (cx + r * 0.92, cy - r * 0.25),
               (cx, cy + r * 1.15)], fill=color)


def closed_eye(d, cx, cy, rx, happy=False):
    """Cute closed-eye arc: ∪ for blink, ∩ for happy."""
    box = [cx - rx, cy - rx * 0.62, cx + rx, cy + rx * 0.62]
    if happy:
        d.arc(box, 200, 340, fill=LASH, width=5)
    else:
        d.arc(box, 25, 155, fill=LASH, width=5)
        d.line([cx - rx, cy + 2, cx - rx - 5, cy - 3], fill=LASH, width=4)
        d.line([cx + rx, cy + 2, cx + rx + 5, cy - 3], fill=LASH, width=4)


def eyes_closed(img, box, happy=False):
    img = img.copy()
    for fx, fy in (EYE_L, EYE_R):
        cx, cy = pt(box, fx, fy)
        soft_patch(img, cx, cy, EYE_RX * box[2] + 5, EYE_RY * box[3] + 5)
    d = ImageDraw.Draw(img)
    for fx, fy in (EYE_L, EYE_R):
        cx, cy = pt(box, fx, fy)
        closed_eye(d, cx, cy, EYE_RX * box[2] * 0.92, happy=happy)
    return img


def mouth(img, box, kind):
    """kind: 'closed' smile, 'small' (source), 'big' open, 'sad'."""
    if kind == "small":
        return img.copy()
    img = img.copy()
    cx, cy = pt(box, *MOUTH)
    ms = max(0.35, EYE_RX * box[2] / 20.0)
    soft_patch(img, cx, cy, 17 * ms, 13 * ms)
    d = ImageDraw.Draw(img)
    if kind == "closed":
        d.arc([cx - 11 * ms, cy - 9 * ms, cx + 11 * ms, cy + 9 * ms], 20, 160, fill=LASH, width=max(2, round(4 * ms)))
    elif kind == "big":
        d.ellipse([cx - 12 * ms, cy - 11 * ms, cx + 12 * ms, cy + 15 * ms], fill=(146, 44, 54, 255))
        d.ellipse([cx - 8 * ms, cy + 3 * ms, cx + 8 * ms, cy + 15 * ms], fill=(244, 130, 140, 255))
    elif kind == "sad":
        d.arc([cx - 10 * ms, cy - 2 * ms, cx + 10 * ms, cy + 16 * ms], 200, 340, fill=LASH, width=max(2, round(4 * ms)))
    return img


def save(img, rel):
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    img.save(p, optimize=True)
    return p


# ---------------------------------------------------------------- build
def build(src, out_dir=None, landmarks=None) -> list[str]:
    """Generate all frames for one character picture into out_dir."""
    global OUT, EYE_L, EYE_R, EYE_RX, EYE_RY, MOUTH
    if out_dir is not None:
        OUT = Path(out_dir)
    cut = cutout(Path(src))
    lm = landmarks or auto_landmarks(cut)
    EYE_L, EYE_R = lm["eye_l"], lm["eye_r"]
    EYE_RX, EYE_RY, MOUTH = lm["eye_rx"], lm["eye_ry"], lm["mouth"]
    base, box = base_sprite(cut)
    made = []

    def S(img, rel):
        save(img, rel)
        made.append(rel)

    S(base, "ayesha.png")
    S(base, "images/ayesha.png")
    S(base, "images/neutral.png")

    # blink / half-blink / look sideways
    blink = eyes_closed(base, box)
    S(blink, "blink.png")
    S(blink, "images/blink.png")
    half = base.copy()
    for fx, fy in (EYE_L, EYE_R):
        cx, cy = pt(box, fx, fy)
        soft_patch(half, cx, cy - EYE_RY * box[3] * 0.55,
                   EYE_RX * box[2] + 4, EYE_RY * box[3] * 0.62)
        d = ImageDraw.Draw(half)
        d.arc([cx - EYE_RX * box[2], cy - 12, cx + EYE_RX * box[2], cy + 14],
              25, 155, fill=LASH, width=4)
    S(half, "blink_half.png")
    for name, dx in (("look_left.png", -5), ("look_right.png", 5)):
        img = base.copy()
        for fx, fy in (EYE_L, EYE_R):
            cx, cy = pt(box, fx, fy)
            rx, ry = EYE_RX * box[2], EYE_RY * box[3]
            eye = base.crop((int(cx - rx), int(cy - ry),
                             int(cx + rx), int(cy + ry)))
            soft_patch(img, cx, cy, rx + 3, ry + 3)
            img.alpha_composite(eye, (int(cx - rx) + dx, int(cy - ry)))
        S(img, name)

    # talking mouths (lipsync)
    S(mouth(base, box, "closed"), "talk1.png")
    S(mouth(base, box, "small"), "talk2.png")
    S(mouth(base, box, "big"), "talk3.png")

    # idle: breathing bob + cloth/hair sway, one frame blinks
    for i in range(6):
        ph = i / 6 * 2 * math.pi
        frame = sway(base, amp=3.2, phase=ph)
        frame = transform(frame, sy=1 + 0.006 * math.sin(ph),
                          dy=round(2 * math.sin(ph)))
        if i == 4:
            frame = eyes_closed(frame, box)
        S(frame, f"idle/{i + 1}.png")

    # wave: tilt side to side, sparkles by her head, happy eyes
    for i, ang in enumerate((-5, 0, 5), 1):
        frame = eyes_closed(sway(base, amp=4, phase=i), box, happy=True)
        frame = transform(frame, angle=ang, dy=-3 if i == 2 else 0)
        d = ImageDraw.Draw(frame)
        for cx, cy, r in ((52, 120, 11), (348, 100, 13), (330, 170, 8)):
            sparkle(d, cx, cy + (i - 2) * 6, r)
        S(frame, f"wave{i}.png")

    # dance: bounce, tilt, sway, music notes + sparkles
    for i in range(1, 5):
        ph = (i - 1) / 4 * 2 * math.pi
        frame = sway(base, amp=7, phase=ph)
        frame = transform(frame, angle=6 * math.sin(ph),
                          sy=1 + 0.02 * abs(math.cos(ph)),
                          dy=-round(9 * abs(math.sin(ph))))
        d = ImageDraw.Draw(frame)
        for cx, cy in ((46, 150), (354, 130)):
            d.ellipse([cx - 7, cy + 8, cx + 7, cy + 20], fill=PINK)
            d.rectangle([cx + 4, cy - 16, cx + 8, cy + 14], fill=PINK)
            d.polygon([(cx + 4, cy - 16), (cx + 20, cy - 10),
                       (cx + 20, cy - 2), (cx + 4, cy - 8)], fill=PINK)
        sparkle(d, 70, 80, 10)
        sparkle(d, 335, 70, 12)
        S(frame, f"dance{i}.png")

    # walk / run: lean + hem sway; run adds speed lines
    for gait, amp, lean in (("walk", 5, 2.5), ("run", 9, 5.0)):
        for i in range(1, 5):
            ph = (i - 1) / 4 * 2 * math.pi
            frame = sway(base, amp=amp, phase=ph, y0_frac=0.35)
            frame = transform(frame, angle=lean * math.sin(ph),
                              dy=-round(4 * abs(math.sin(ph))))
            if gait == "run":
                d = ImageDraw.Draw(frame)
                for cy in (180, 260, 340):
                    d.line([18, cy, 62, cy], fill=(150, 190, 235, 200), width=5)
                    d.line([338, cy + 30, 382, cy + 30],
                           fill=(150, 190, 235, 200), width=5)
            S(frame, f"{gait}{i}.png")

    # jump / sit / sleep / pain
    jump = transform(sway(base, amp=6, phase=1.2), sy=1.04, sx=0.97, dy=-14)
    d = ImageDraw.Draw(jump)
    for cx in (110, 200, 290):
        sparkle(d, cx, 505, 9)
    S(jump, "jump.png")
    S(transform(base, sy=0.88, sx=1.05), "sit.png")
    sleep = transform(eyes_closed(base, box), angle=3, dy=4)
    d = ImageDraw.Draw(sleep)
    for i, (cx, cy, r) in enumerate(((320, 90, 13), (348, 58, 17), (378, 22, 21))):
        d.text((cx, cy), "Z", fill=(120, 140, 220, 255))
        d.ellipse([cx - 2, cy + r + 6, cx + 3, cy + r + 11],
                  fill=(120, 140, 220, 160))
    S(sleep, "sleep.png")

    pain = base.copy()
    for fx, fy in (EYE_L, EYE_R):
        cx, cy = pt(box, fx, fy)
        soft_patch(pain, cx, cy, EYE_RX * box[2] + 4, EYE_RY * box[3] + 4)
    d = ImageDraw.Draw(pain)
    for fx, fy, sgn in ((EYE_L[0], EYE_L[1], 1), (EYE_R[0], EYE_R[1], -1)):
        cx, cy = pt(box, fx, fy)
        r = EYE_RX * box[2] * 0.85
        d.line([cx - r, cy - 9, cx + r * sgn * 0.4, cy + 2], fill=LASH, width=5)
        d.line([cx - r, cy + 11, cx + r * sgn * 0.4, cy + 2], fill=LASH, width=5)
    pain = mouth(pain, box, "sad")
    d = ImageDraw.Draw(pain)
    d.polygon([(338, 118), (326, 146), (350, 146)], fill=(125, 200, 245, 255))
    d.ellipse([326, 138, 350, 162], fill=(125, 200, 245, 255))
    S(pain, "pain.png")
    S(pain, "images/pain.png")

    # emotions
    happy = eyes_closed(mouth(base, box, "big"), box, happy=True)
    d = ImageDraw.Draw(happy)
    heart(d, 56, 130, 13)
    heart(d, 346, 110, 15)
    sparkle(d, 330, 180, 9)
    S(happy, "images/happy.png")

    love = base.copy()
    for fx, fy in (EYE_L, EYE_R):
        cx, cy = pt(box, fx, fy)
        soft_patch(love, cx, cy, EYE_RX * box[2] + 4, EYE_RY * box[3] + 4)
    d = ImageDraw.Draw(love)
    for fx, fy in (EYE_L, EYE_R):
        cx, cy = pt(box, fx, fy)
        heart(d, cx, cy, 17, color=RED)
    heart(d, 52, 110, 12)
    heart(d, 350, 140, 14)
    heart(d, 330, 80, 9)
    S(love, "images/love.png")

    excited = mouth(base, box, "big")
    d = ImageDraw.Draw(excited)
    for cx, cy, r in ((48, 100, 12), (352, 90, 14), (60, 200, 9), (345, 210, 10)):
        sparkle(d, cx, cy, r)
    S(excited, "images/excited.png")

    for name, symbol, color in (("thinking", "?", (90, 120, 220, 255)),
                                ("confused", "?", (160, 90, 200, 255))):
        img = mouth(base, box, "closed") if name == "thinking" else base.copy()
        d = ImageDraw.Draw(img)
        d.ellipse([316, 34, 376, 94], fill=(255, 255, 255, 235),
                  outline=color, width=4)
        d.polygon([(330, 88), (318, 112), (348, 92)], fill=(255, 255, 255, 235))
        try:
            from PIL import ImageFont
            font = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 42)
            d.text((346, 64), symbol, fill=color, font=font, anchor="mm")
        except Exception:
            d.text((340, 48), symbol, fill=color)
        S(img, f"images/{name}.png")

    sad = mouth(base, box, "sad")
    d = ImageDraw.Draw(sad)
    cx, cy = pt(box, *EYE_L)
    d.polygon([(cx - 14, cy + 22), (cx - 22, cy + 44), (cx - 6, cy + 44)],
              fill=(125, 200, 245, 255))
    d.ellipse([cx - 22, cy + 36, cx - 6, cy + 56], fill=(125, 200, 245, 255))
    S(sad, "images/sad.png")

    angry = mouth(base, box, "sad")
    d = ImageDraw.Draw(angry)
    for fx, fy, sgn in ((EYE_L[0], EYE_L[1], 1), (EYE_R[0], EYE_R[1], -1)):
        cx, cy = pt(box, fx, fy)
        d.line([cx - 20 * sgn, cy - 34, cx + 16 * sgn, cy - 20],
               fill=LASH, width=6)
    # anger vein 💢
    vx, vy = 332, 84
    for ang in (45, 135, 225, 315):
        dx, dy = 13 * math.cos(math.radians(ang)), 13 * math.sin(math.radians(ang))
        d.line([vx + dx * 0.4, vy + dy * 0.4, vx + dx, vy + dy],
               fill=RED, width=7)
    S(angry, "images/angry.png")

    return made


def add_custom_character(image_path, name_bn: str,
                         variants_dir=None) -> tuple[str, Path]:
    """'আমার ছবি যোগ করো': turn Arafat's picture into a new character.

    Returns (variant_key, variant_dir).  The character appears in the
    সাজ/ক্যারেক্টার menu immediately (available_variants scans disk).
    """
    import re as _re
    import time as _time
    variants_dir = Path(variants_dir or (ROOT / "assets" / "variants"))
    slug = _re.sub(r"[^a-z0-9]+", "_", name_bn.lower()).strip("_")
    key = f"custom_{slug}" if slug else f"custom_{int(_time.time())}"
    out_dir = variants_dir / key
    build(image_path, out_dir=out_dir)
    (out_dir / "label.txt").write_text(name_bn.strip() or key,
                                       encoding="utf-8")
    return key, out_dir
