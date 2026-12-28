"""Poster / banner / thumbnail design with PIL templates.

Real rendering, no external assets: gradients, translucent bokeh circles,
sparkles, bunting, rounded cards and auto-fitted Bangla text (system
Bengali font via creative.find_font). Every function returns
``{ok, message, output_path}`` and never raises.
"""
import math
import random

from PIL import Image, ImageDraw, ImageFilter

from . import find_font, sanitize_filename, strip_emoji, unique_output_path

__all__ = ["make_poster", "make_banner", "make_thumbnail", "TEMPLATES"]

TEMPLATES = ("gradient", "festive", "minimal", "dark")

# (gradient top, gradient bottom, title colour, subtitle colour, accent)
_PALETTES = {
    "gradient": ((88, 28, 135), (219, 39, 119), (255, 255, 255),
                 (255, 228, 240), (251, 191, 36)),
    "festive": ((0, 106, 78), (0, 64, 46), (255, 255, 255),
                (255, 236, 190), (244, 42, 65)),
    "minimal": ((250, 248, 243), (238, 233, 224), (31, 41, 55),
                (100, 116, 139), (219, 39, 119)),
    "dark": ((10, 14, 39), (30, 27, 75), (255, 255, 255),
             (191, 219, 254), (56, 189, 248)),
}


def _fail(message):
    return {"ok": False, "message": message, "output_path": None}


def _gradient(size, top, bottom, horizontal=False):
    """Smooth two-colour gradient (built small, upscaled)."""
    width, height = size
    steps = 256
    strip = Image.new("RGB", (steps, 1) if horizontal else (1, steps))
    pixels = []
    for i in range(steps):
        t = i / (steps - 1)
        # ease for a richer blend
        t = t * t * (3 - 2 * t)
        pixels.append(tuple(int(top[c] + (bottom[c] - top[c]) * t)
                            for c in range(3)))
    strip.putdata(pixels)
    return strip.resize((width, height), Image.BILINEAR)


def _bokeh(image, rng, accent, count=14):
    """Soft translucent circles for depth."""
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    width, height = image.size
    for _ in range(count):
        radius = rng.randint(width // 14, width // 4)
        x, y = rng.randint(-radius, width), rng.randint(-radius, height)
        alpha = rng.randint(18, 52)
        colour = accent if rng.random() < 0.4 else (255, 255, 255)
        draw.ellipse([x - radius, y - radius, x + radius, y + radius],
                     fill=colour + (alpha,))
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=6))
    image.alpha_composite(overlay)


def _sparkle(draw, cx, cy, radius, colour):
    """Four-point star sparkle."""
    points = []
    for i in range(8):
        angle = math.pi / 4 * i - math.pi / 2
        r = radius if i % 2 == 0 else radius * 0.28
        points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    draw.polygon(points, fill=colour)


def _sparkles(image, rng, colour, count=26):
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    width, height = image.size
    for _ in range(count):
        x, y = rng.randint(0, width), rng.randint(0, height)
        radius = rng.randint(6, max(10, width // 45))
        _sparkle(draw, x, y, radius, colour + (rng.randint(120, 230),))
    image.alpha_composite(overlay)


def _bunting(image, rng):
    """Festive triangle bunting across the top (two swags)."""
    draw = ImageDraw.Draw(image, "RGBA")
    width, _ = image.size
    colours = [(244, 42, 65), (251, 191, 36), (255, 255, 255),
               (56, 189, 248), (244, 114, 182)]
    for swag in range(2):
        y0 = 10 + swag * 46
        sag = 90 - swag * 22
        points = [(x, y0 + sag * math.sin(math.pi * x / width))
                  for x in range(0, width + 1, 12)]
        draw.line(points, fill=(255, 255, 255, 190), width=3)
        flag_w = width // 11
        for i in range(11):
            x = i * flag_w + 6
            y = y0 + sag * math.sin(math.pi * (x + flag_w / 2) / width)
            draw.polygon([(x, y), (x + flag_w - 12, y),
                          (x + (flag_w - 12) / 2, y + 64)],
                         fill=colours[i % len(colours)] + (235,))


def _wrap(draw, text, font, max_width):
    lines, current = [], ""
    for word in str(text).split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [str(text)]


def _fit_wrapped(draw, text, max_width, max_height, start_size):
    """Largest bold font whose wrapped text fits the box."""
    size = start_size
    while size > 20:
        font = find_font(size, bold=True)
        lines = _wrap(draw, text, font, max_width)
        if len(lines) * size * 1.3 <= max_height and \
                all(draw.textlength(line, font=font) <= max_width
                    for line in lines):
            return font, lines, size
        size = int(size * 0.9)
    font = find_font(20, bold=True)
    return font, _wrap(draw, text, font, max_width), 20


def _draw_centered(draw, lines, font, size, center_x, top, colour,
                   stroke=0, stroke_colour=(0, 0, 0)):
    y = top
    for line in lines:
        width = draw.textlength(line, font=font)
        draw.text((center_x - width / 2, y), line, font=font, fill=colour,
                  stroke_width=stroke, stroke_fill=stroke_colour)
        y += size * 1.3
    return y


def _save(image, stem, message):
    try:
        target = unique_output_path(sanitize_filename(stem, "design"), ".png")
        image.convert("RGB").save(target)
        return {"ok": True, "message": f"{message} সেভ করেছি: {target}",
                "output_path": str(target)}
    except Exception as exc:
        return _fail(f"ডিজাইনটা সেভ করতে পারলাম না ({exc}) 😔")


def make_poster(title, subtitle="", template="gradient", size=(1080, 1350)):
    """Render a poster. Templates: gradient / festive / minimal / dark."""
    title = strip_emoji(title) or "শুভেচ্ছা"
    subtitle = strip_emoji(subtitle)
    template = str(template or "gradient").lower()
    if template not in _PALETTES:
        template = "gradient"
    try:
        width, height = int(size[0]), int(size[1])
    except (TypeError, ValueError, IndexError):
        width, height = 1080, 1350
    top_c, bottom_c, title_c, sub_c, accent = _PALETTES[template]
    rng = random.Random(hash((title, template)) & 0xFFFFFFFF)

    image = _gradient((width, height), top_c, bottom_c).convert("RGBA")
    if template != "minimal":
        _bokeh(image, rng, accent)
        _sparkles(image, rng, accent if template != "festive" else (251, 191, 36))
    if template == "festive":
        _bunting(image, rng)
    draw = ImageDraw.Draw(image, "RGBA")

    margin = int(width * 0.09)
    card_top = int(height * (0.30 if template == "festive" else 0.24))
    card_bottom = int(height * 0.78)
    if template == "minimal":
        # Airy: no card, just an accent rule above the title.
        rule_y = int(height * 0.30)
        draw.rounded_rectangle(
            [width // 2 - 70, rule_y, width // 2 + 70, rule_y + 10],
            radius=5, fill=accent + (255,))
        text_top = rule_y + 60
        text_bottom = int(height * 0.72)
    else:
        # Translucent rounded card with a soft shadow.
        shadow = Image.new("RGBA", image.size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle(
            [margin, card_top + 16, width - margin, card_bottom + 16],
            radius=48, fill=(0, 0, 0, 90))
        image.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18)))
        card = Image.new("RGBA", image.size, (0, 0, 0, 0))
        ImageDraw.Draw(card).rounded_rectangle(
            [margin, card_top, width - margin, card_bottom],
            radius=48, fill=(255, 255, 255, 30),
            outline=(255, 255, 255, 100), width=3)
        image.alpha_composite(card)
        draw = ImageDraw.Draw(image, "RGBA")
        # Accent bar at the top of the card.
        bar_w = int(width * 0.22)
        draw.rounded_rectangle(
            [width // 2 - bar_w // 2, card_top + 44,
             width // 2 + bar_w // 2, card_top + 58],
            radius=7, fill=accent + (255,))
        text_top = card_top + 100
        text_bottom = card_bottom - 50

    subtitle_reserve = int(height * 0.10) if subtitle else 0
    font, lines, font_size = _fit_wrapped(
        draw, title, width - margin * 2 - 60,
        text_bottom - text_top - subtitle_reserve,
        start_size=int(width * 0.115))
    block_height = len(lines) * font_size * 1.3
    y = text_top + max(0, (text_bottom - text_top - subtitle_reserve
                           - block_height) / 2)
    y = _draw_centered(draw, lines, font, font_size, width / 2, y,
                       title_c + (255,),
                       stroke=2 if template != "minimal" else 0,
                       stroke_colour=(0, 0, 0, 90))
    if subtitle:
        sub_size = max(26, int(width * 0.042))
        sub_font = find_font(sub_size)
        sub_lines = _wrap(draw, subtitle, sub_font, width - margin * 2 - 60)
        _draw_centered(draw, sub_lines, sub_font, sub_size, width / 2,
                       y + 26, sub_c + (255,))

    # Small credit line.
    credit_font = find_font(max(20, int(width * 0.026)))
    credit = "আয়েশা দিয়ে বানানো"
    credit_w = draw.textlength(credit, font=credit_font)
    credit_colour = (100, 116, 139, 200) if template == "minimal" \
        else (255, 255, 255, 170)
    draw.text(((width - credit_w) / 2, height - int(height * 0.055)),
              credit, font=credit_font, fill=credit_colour)
    return _save(image, f"poster_{title}",
                 f"পোস্টার বানিয়ে দিয়েছি 🎨 ({template} টেমপ্লেট)")


def make_banner(text, size=(1500, 500)):
    """Wide gradient banner with big centered text."""
    text = strip_emoji(text) or "স্বাগতম"
    try:
        width, height = int(size[0]), int(size[1])
    except (TypeError, ValueError, IndexError):
        width, height = 1500, 500
    rng = random.Random(hash(text) & 0xFFFFFFFF)
    image = _gradient((width, height), (30, 64, 175), (147, 51, 234),
                      horizontal=True).convert("RGBA")
    _bokeh(image, rng, (251, 191, 36), count=10)
    _sparkles(image, rng, (251, 191, 36), count=18)
    draw = ImageDraw.Draw(image, "RGBA")
    # Accent stripes top and bottom.
    draw.rectangle([0, 0, width, 12], fill=(251, 191, 36, 255))
    draw.rectangle([0, height - 12, width, height], fill=(251, 191, 36, 255))
    font, lines, font_size = _fit_wrapped(
        draw, text, width - 160, height - 120, start_size=int(height * 0.34))
    block_height = len(lines) * font_size * 1.3
    _draw_centered(draw, lines, font, font_size, width / 2,
                   (height - block_height) / 2, (255, 255, 255, 255),
                   stroke=3, stroke_colour=(0, 0, 0, 110))
    return _save(image, f"banner_{text}", "ব্যানার বানিয়ে দিয়েছি 🎨")


def make_thumbnail(title, size=(1280, 720)):
    """Bold YouTube-style thumbnail: huge text, accent bar, glow shapes."""
    title = strip_emoji(title) or "নতুন ভিডিও"
    try:
        width, height = int(size[0]), int(size[1])
    except (TypeError, ValueError, IndexError):
        width, height = 1280, 720
    rng = random.Random(hash(title) & 0xFFFFFFFF)
    image = _gradient((width, height), (17, 24, 39), (76, 29, 149),
                      horizontal=True).convert("RGBA")
    _bokeh(image, rng, (244, 42, 65), count=10)
    _sparkles(image, rng, (251, 191, 36), count=16)
    draw = ImageDraw.Draw(image, "RGBA")
    # Red accent bar on the left + play-button circle on the right.
    draw.rectangle([0, 0, 26, height], fill=(244, 42, 65, 255))
    cx, cy, r = int(width * 0.86), height // 2, int(height * 0.17)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(244, 42, 65, 235))
    draw.polygon([(cx - r * 0.35, cy - r * 0.5), (cx - r * 0.35, cy + r * 0.5),
                  (cx + r * 0.55, cy)], fill=(255, 255, 255, 255))

    text_left = int(width * 0.07)
    font, lines, font_size = _fit_wrapped(
        draw, title, int(width * 0.68), int(height * 0.72),
        start_size=int(height * 0.24))
    block_height = len(lines) * font_size * 1.25
    y = (height - block_height) / 2
    for index, line in enumerate(lines):
        colour = (251, 191, 36, 255) if index == 0 else (255, 255, 255, 255)
        # Drop shadow, then the text itself.
        draw.text((text_left + 5, y + 5), line, font=font,
                  fill=(0, 0, 0, 160), stroke_width=6,
                  stroke_fill=(0, 0, 0, 160))
        draw.text((text_left, y), line, font=font, fill=colour,
                  stroke_width=4, stroke_fill=(0, 0, 0, 200))
        y += font_size * 1.25
    return _save(image, f"thumbnail_{title}", "থাম্বনেইল বানিয়ে দিয়েছি 🎬")
