"""Build bundled characters: কিমোনো আয়েশা + কালো ড্রেসের নীলা.

Usage:
    python tools/build_characters.py <kimono-image> <neela-image>

They are SEPARATE characters (like changing avatar in apps): switching
character changes look/name/personality greeting; brain and memory
stay shared.  Frames land in assets/variants/kimono/ and
assets/variants/neela/; previews in assets/previews/.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from core.avatar_builder import LANDMARKS, build  # noqa: E402

VARIANTS = ROOT / "assets" / "variants"
PREVIEWS = ROOT / "assets" / "previews"


def _font(size=20):
    for path in ("/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf",
                 "C:/Windows/Fonts/Nirmala.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return None


def _cell(img, w=440, h=600):
    c = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    d = ImageDraw.Draw(c)
    for gx in range(0, w, 22):
        for gy in range(0, h, 22):
            if (gx // 22 + gy // 22) % 2:
                d.rectangle([gx, gy, gx + 22, gy + 22],
                            fill=(228, 231, 238, 255))
    scale = min(w / 400, h / 520)
    nw, nh = round(400 * scale), round(520 * scale)
    c.alpha_composite(img.resize((nw, nh), Image.LANCZOS),
                      ((w - nw) // 2, (h - nh) // 2))
    return c


def previews() -> None:
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    # preview strip: both characters, idle/blink/wave/dance
    cols = []
    for key, label in (("kimono", "কিমোনো আয়েশা"), ("neela", "কালো ড্রেসের নীলা")):
        for frame, flabel in (("ayesha.png", "দাঁড়িয়ে"),
                              ("blink.png", "চোখ পিটপিট"),
                              ("wave2.png", "হাত নাড়ো"),
                              ("dance2.png", "নাচো")):
            cols.append((VARIANTS / key / frame, f"{label} — {flabel}"))
    pw, ph = 300, 390
    strip = Image.new("RGBA", (pw * len(cols), ph + 34), (255, 255, 255, 255))
    d = ImageDraw.Draw(strip)
    for i, (path, label) in enumerate(cols):
        cell = _cell(Image.open(path).convert("RGBA"), pw, ph)
        strip.alpha_composite(cell, (i * pw, 0))
        d.text((i * pw + pw / 2, ph + 17), label, fill=(40, 40, 60, 255),
               font=_font(17), anchor="mm")
    strip.save(PREVIEWS / "kimono_ayesha.png", optimize=True)
    strip.save(ROOT.parent / "kimono-ayesha-preview.png", optimize=True)
    # single + all variants sheets
    order = ("kimono", "neela", "classic", "rose", "sky", "festive")
    sheet = Image.new("RGBA", (440 * len(order), 600), (255, 255, 255, 255))
    for i, name in enumerate(order):
        path = VARIANTS / name / "ayesha.png"
        if path.is_file():
            cell = _cell(Image.open(path).convert("RGBA"))
            cell.save(PREVIEWS / f"variant_{name}.png", optimize=True)
            sheet.alpha_composite(cell, (i * 440, 0))
    sheet.save(PREVIEWS / "all_variants.png", optimize=True)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    for key, src in (("kimono", sys.argv[1]), ("neela", sys.argv[2])):
        files = build(src, out_dir=VARIANTS / key,
                      landmarks=LANDMARKS[key])
        print(f"{key}: {len(files)} frames")
    previews()
    print("previews done")
