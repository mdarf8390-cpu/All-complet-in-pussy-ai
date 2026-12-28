"""Photo editing with PIL (stdlib + Pillow only).

Every function returns ``{ok, message, output_path}`` and never raises.
Edited copies are saved to the Ayesha output folder; the original photo
is never overwritten unless an explicit ``out`` path is given.
``remove_background`` uses the optional ``rembg`` package when installed
and explains honestly (in Bengali) when it is not.
"""
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageEnhance, ImageFilter

from . import find_font, sanitize_filename, strip_emoji, unique_output_path

__all__ = [
    "crop_image",
    "resize_image",
    "apply_filter",
    "add_text",
    "blur_background",
    "remove_background",
    "FILTERS",
]

FILTERS = ("grayscale", "sepia", "blur", "sharpen",
           "brighten", "darken", "vintage")


def _fail(message):
    return {"ok": False, "message": message, "output_path": None}


def _load(path):
    """Return (image, None) or (None, error-dict)."""
    source = Path(str(path)).expanduser() if path else None
    if not source or not source.is_file():
        return None, _fail(f"ছবিটা খুঁজে পেলাম না: {path} 😅 পাথটা ঠিক আছে তো?")
    try:
        image = Image.open(source)
        image.load()
        return image, None
    except Exception as exc:
        return None, _fail(f"ছবিটা খুলতে পারলাম না ({exc}) 😔")


def _save(image, source_path, suffix, out=None, message="হয়ে গেছে! 🎉"):
    try:
        if out:
            target = Path(str(out)).expanduser()
            target.parent.mkdir(parents=True, exist_ok=True)
        else:
            stem = sanitize_filename(Path(str(source_path)).stem, "photo")
            ext = ".png" if image.mode in ("RGBA", "LA", "P") else ".jpg"
            target = unique_output_path(f"{stem}_{suffix}", ext)
        to_save = image
        if target.suffix.lower() in (".jpg", ".jpeg") and image.mode != "RGB":
            background = Image.new("RGB", image.size, (255, 255, 255))
            if image.mode in ("RGBA", "LA"):
                background.paste(image, mask=image.split()[-1])
            else:
                background.paste(image.convert("RGB"))
            to_save = background
        to_save.save(target)
        return {"ok": True,
                "message": f"{message} সেভ করেছি: {target}",
                "output_path": str(target)}
    except Exception as exc:
        return _fail(f"ছবিটা সেভ করতে পারলাম না ({exc}) 😔")


def crop_image(path, box=None, out=None):
    """Crop ``box=(left, top, right, bottom)``; no box = center square."""
    image, error = _load(path)
    if error:
        return error
    width, height = image.size
    if box is None:
        side = min(width, height)
        left, top = (width - side) // 2, (height - side) // 2
        box = (left, top, left + side, top + side)
        note = "মাঝখান থেকে বর্গাকার (square) করে ক্রপ করেছি ✂️"
    else:
        try:
            left, top, right, bottom = (int(v) for v in box)
        except (TypeError, ValueError):
            return _fail("ক্রপের মাপ বুঝতে পারিনি 😅 box=(left, top, right, bottom) দাও।")
        left, top = max(0, left), max(0, top)
        right, bottom = min(width, right), min(height, bottom)
        if right <= left or bottom <= top:
            return _fail("ক্রপের জায়গাটা ছবির বাইরে পড়ে গেছে 😅")
        box = (left, top, right, bottom)
        note = "ছবিটা ক্রপ করেছি ✂️"
    return _save(image.crop(box), path, "cropped", out, note)


def resize_image(path, width, height=None):
    """Resize to ``width`` (height auto, keeping aspect, unless given)."""
    image, error = _load(path)
    if error:
        return error
    try:
        width = int(width)
        height = int(height) if height else None
    except (TypeError, ValueError):
        return _fail("রিসাইজের মাপ বুঝতে পারিনি 😅")
    if width <= 0 or (height is not None and height <= 0):
        return _fail("রিসাইজের মাপ শূন্যের বেশি হতে হবে 😅")
    if height is None:
        height = max(1, round(image.height * width / image.width))
    resized = image.resize((width, height), Image.LANCZOS)
    return _save(resized, path, f"{width}x{height}",
                 message=f"ছবিটা {width}×{height} সাইজে রিসাইজ করেছি 🖼️")


def _sepia(image):
    gray = image.convert("L")
    return Image.merge("RGB", (
        gray.point(lambda v: min(255, int(v * 1.07))),
        gray.point(lambda v: min(255, int(v * 0.90))),
        gray.point(lambda v: min(255, int(v * 0.68))),
    ))


def _vintage(image):
    result = _sepia(image.convert("RGB"))
    result = ImageEnhance.Contrast(result).enhance(0.88)
    result = ImageEnhance.Color(result).enhance(0.75)
    # Soft vignette: darken the corners.
    width, height = result.size
    mask = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    margin_x, margin_y = width // 6, height // 6
    draw.ellipse([-margin_x, -margin_y, width + margin_x, height + margin_y],
                 fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(10, width // 12)))
    dark = ImageEnhance.Brightness(result).enhance(0.55)
    return Image.composite(result, dark, mask)


_FILTER_FUNCS = {
    "grayscale": lambda im: im.convert("L").convert("RGB"),
    "sepia": lambda im: _sepia(im.convert("RGB")),
    "blur": lambda im: im.convert("RGB").filter(ImageFilter.GaussianBlur(5)),
    "sharpen": lambda im: im.convert("RGB")
        .filter(ImageFilter.UnsharpMask(radius=2, percent=180, threshold=2))
        .filter(ImageFilter.SHARPEN),
    "brighten": lambda im: ImageEnhance.Brightness(im.convert("RGB")).enhance(1.35),
    "darken": lambda im: ImageEnhance.Brightness(im.convert("RGB")).enhance(0.65),
    "vintage": _vintage,
}

_FILTER_BN = {
    "grayscale": "সাদা-কালো", "sepia": "সেপিয়া", "blur": "ঝাপসা (blur)",
    "sharpen": "ঝকঝকে (sharpen)", "brighten": "উজ্জ্বল", "darken": "গাঢ়",
    "vintage": "ভিনটেজ",
}


def apply_filter(path, filter_name):
    """Apply one of FILTERS: grayscale/sepia/blur/sharpen/brighten/darken/vintage."""
    name = str(filter_name or "").strip().lower()
    if name not in _FILTER_FUNCS:
        options = ", ".join(FILTERS)
        return _fail(f"‘{filter_name}’ নামে ফিল্টার চিনি না 😅 এগুলো পারি: {options}")
    image, error = _load(path)
    if error:
        return error
    try:
        filtered = _FILTER_FUNCS[name](image)
    except Exception as exc:
        return _fail(f"ফিল্টার দিতে গিয়ে সমস্যা হলো ({exc}) 😔")
    return _save(filtered, path, name,
                 message=f"ছবিতে {_FILTER_BN[name]} ফিল্টার দিয়েছি ✨")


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


def add_text(path, text, position="bottom", size=48, color="white"):
    """Write ``text`` (Bangla supported) on the photo.

    ``position`` is 'top', 'bottom' or 'center'. A soft dark band behind
    top/bottom text keeps it readable on any photo.
    """
    if not str(text or "").strip():
        return _fail("ছবিতে কী লিখবো, লেখাটা বলো তো ✍️")
    image, error = _load(path)
    if error:
        return error
    try:
        rgb = ImageColor.getrgb(str(color))[:3]
    except (ValueError, AttributeError):
        rgb = (255, 255, 255)
    canvas = image.convert("RGBA")
    width, height = canvas.size
    size = max(12, int(size))
    font = find_font(size, bold=True)
    probe = ImageDraw.Draw(canvas)
    lines = _wrap(probe, strip_emoji(text) or text, font, width - 40)
    line_height = int(size * 1.35)
    block_height = line_height * len(lines)
    pad = max(14, size // 3)
    position = str(position or "bottom").lower()
    if position == "top":
        block_top = pad
    elif position == "center":
        block_top = max(pad, (height - block_height) // 2)
    else:
        position = "bottom"
        block_top = max(pad, height - block_height - pad)

    if position in ("top", "bottom"):
        band = Image.new("RGBA", (width, block_height + pad * 2), (0, 0, 0, 110))
        canvas.alpha_composite(band, (0, max(0, block_top - pad)))
    draw = ImageDraw.Draw(canvas)
    y = block_top
    for line in lines:
        text_width = draw.textlength(line, font=font)
        draw.text(((width - text_width) / 2, y), line, font=font,
                  fill=rgb + (255,), stroke_width=max(1, size // 16),
                  stroke_fill=(0, 0, 0, 200))
        y += line_height
    return _save(canvas.convert("RGB"), path, "text",
                 message=f"ছবিতে ‘{text}’ লিখে দিয়েছি ✍️")


def blur_background(path):
    """Portrait-style approximation: sharp center, blurred edges.

    This is a PIL approximation (no person detection) — for a real
    cut-out use remove_background() with rembg installed.
    """
    image, error = _load(path)
    if error:
        return error
    sharp = image.convert("RGB")
    width, height = sharp.size
    blurred = sharp.filter(ImageFilter.GaussianBlur(radius=max(8, width // 40)))
    blurred = ImageEnhance.Brightness(blurred).enhance(0.92)
    mask = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    margin_x, margin_y = int(width * 0.16), int(height * 0.10)
    draw.ellipse([margin_x, margin_y, width - margin_x, height - margin_y],
                 fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(10, width // 18)))
    result = Image.composite(sharp, blurred, mask)
    return _save(result, path, "blur_bg",
                 message="ব্যাকগ্রাউন্ড ঝাপসা করে দিয়েছি (মাঝখানটা স্পষ্ট) 🖼️ "
                         "এটা আনুমানিক পোর্ট্রেট ইফেক্ট; আসল ব্যাকগ্রাউন্ড সরাতে "
                         "rembg লাগবে।")


def remove_background(path):
    """Remove the background with rembg (optional dependency).

    Without rembg this returns ok=False with a Bengali install message
    instead of crashing. First rembg run downloads its model (~170 MB).
    """
    image, error = _load(path)
    if error:
        return error
    try:
        from rembg import remove
    except Exception:
        return _fail(
            "ব্যাকগ্রাউন্ড পুরোপুরি সরাতে ‘rembg’ লাগবে, যেটা এখন ইনস্টল নেই 😔 "
            "ইনস্টল করতে টার্মিনালে চালাও: pip install rembg "
            "(প্রথমবার প্রায় ১৭০ MB মডেল ডাউনলোড হবে, ইন্টারনেট লাগবে)। "
            "ততক্ষণ চাইলে ‘ব্যাকগ্রাউন্ড ব্লার করো’ বলো — সেটা এখনই পারি 🖼️")
    try:
        cutout = remove(image.convert("RGBA"))
        if not isinstance(cutout, Image.Image):
            import io
            cutout = Image.open(io.BytesIO(cutout))
        target = unique_output_path(
            f"{sanitize_filename(Path(str(path)).stem, 'photo')}_no_bg", ".png")
        cutout.save(target)
        return {"ok": True,
                "message": f"ব্যাকগ্রাউন্ড সরিয়ে দিয়েছি 🎉 সেভ করেছি: {target}",
                "output_path": str(target)}
    except Exception as exc:
        return _fail(f"ব্যাকগ্রাউন্ড সরাতে গিয়ে সমস্যা হলো ({exc}) 😔")
