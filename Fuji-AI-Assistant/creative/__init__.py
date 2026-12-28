"""Ayesha creative/editing capabilities.

Photo editing, video editing, documents, poster/banner/thumbnail design
and code help — everything a human can do on a computer, from design to
editing. Core is stdlib + PIL; rembg / ffmpeg / python-docx / openpyxl /
python-pptx are optional and loaded lazily with a clear Bengali install
message when missing. Nothing here crashes on a missing optional tool,
and importing this package is headless-safe on Linux and Windows.

Outputs land in ``Documents/Ayesha-Output`` (fallback ``~/Ayesha-Output``,
override with the ``AYESHA_OUTPUT_DIR`` environment variable) and are
opened for the user after a successful command.
"""
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

__all__ = [
    "output_dir",
    "unique_output_path",
    "sanitize_filename",
    "find_font",
    "open_result",
    "parse_creative_command",
    "execute_creative_command",
]


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def output_dir() -> Path:
    """Folder where every creative output is saved (created on demand)."""
    override = os.environ.get("AYESHA_OUTPUT_DIR")
    candidates = []
    if override:
        candidates.append(Path(override).expanduser())
    candidates.append(Path.home() / "Documents" / "Ayesha-Output")
    candidates.append(Path.home() / "Ayesha-Output")
    for folder in candidates:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            return folder
        except OSError:
            continue
    return Path.home()


def sanitize_filename(name: str, fallback: str = "ayesha-output") -> str:
    """Filesystem-safe file stem; Bangla letters AND vowel signs are kept."""
    import unicodedata

    kept = [ch for ch in str(name or "")
            if ch.isalnum() or ch in " -_"
            or unicodedata.category(ch).startswith("M")]
    cleaned = re.sub(r"\s+", "_", "".join(kept).strip(" ._-"))
    return cleaned[:60] or fallback


def strip_emoji(text: str) -> str:
    """Drop emoji/symbols PIL fonts render as tofu boxes (for drawing)."""
    import unicodedata

    kept = [ch for ch in str(text or "")
            if unicodedata.category(ch) not in ("So", "Sk")
            and ord(ch) < 0x1F000 and ch not in "️‍"]
    return re.sub(r"\s+", " ", "".join(kept)).strip()


def unique_output_path(stem: str, ext: str) -> Path:
    """A non-colliding path inside output_dir(), e.g. poster_20261228_143000.png."""
    ext = ext if ext.startswith(".") else "." + ext
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"{sanitize_filename(stem)}_{stamp}"
    path = output_dir() / f"{base}{ext}"
    counter = 2
    while path.exists():
        path = output_dir() / f"{base}_{counter}{ext}"
        counter += 1
    return path


# Bengali-capable fonts first (Windows Nirmala UI / Vrinda, Linux Noto /
# Hind Siliguri), then general fallbacks.
_FONT_CANDIDATES_BOLD = [
    r"C:\Windows\Fonts\NirmalaB.ttf",
    r"C:\Windows\Fonts\vrindab.ttf",
    r"C:\Windows\Fonts\HindSiliguri-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSerifBengali-Bold.ttf",
    "/usr/share/fonts/truetype/hind-siliguri/HindSiliguri-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\segoeuib.ttf",
]
_FONT_CANDIDATES_REGULAR = [
    r"C:\Windows\Fonts\Nirmala.ttf",
    r"C:\Windows\Fonts\vrinda.ttf",
    r"C:\Windows\Fonts\HindSiliguri-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSerifBengali-Regular.ttf",
    "/usr/share/fonts/truetype/hind-siliguri/HindSiliguri-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
]
_FONT_SEARCH_DIRS = [
    Path(r"C:\Windows\Fonts"),
    Path("/usr/share/fonts"),
    Path.home() / ".fonts",
    Path.home() / "Library" / "Fonts",
]


def _find_font_file(bold: bool):
    for candidate in (_FONT_CANDIDATES_BOLD if bold else _FONT_CANDIDATES_REGULAR):
        if Path(candidate).is_file():
            return candidate
    # Glob fallback: any Bengali/Hind Siliguri/Nirmala font on the system.
    for folder in _FONT_SEARCH_DIRS:
        if not folder.is_dir():
            continue
        for pattern in ("*Bengali*Bold*.ttf", "*Bengali*.ttf",
                        "*HindSiliguri*.ttf", "*Nirmala*.ttf"):
            try:
                hits = sorted(folder.rglob(pattern))
            except OSError:
                hits = []
            if hits:
                if bold:
                    for hit in hits:
                        if "bold" in hit.name.lower():
                            return str(hit)
                return str(hits[0])
    return None


def find_font(size: int = 48, bold: bool = False):
    """Best available Bengali-capable PIL font at ``size`` (never raises)."""
    from PIL import ImageFont

    font_file = _find_font_file(bold) or _find_font_file(not bold)
    if font_file:
        try:
            return ImageFont.truetype(font_file, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old PIL
        return ImageFont.load_default()


def open_result(path) -> bool:
    """Open a finished file for the user (guarded; never raises)."""
    if os.environ.get("AYESHA_NO_OPEN") == "1":
        return False
    try:
        target = str(path)
        if sys.platform.startswith("win"):
            os.startfile(target)  # noqa: S606 - intentional, user's own file
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(["xdg-open", target],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def _to_ascii_digits(text: str) -> str:
    return str(text).translate(_BN_DIGITS)


def _extract_after_colon(text: str) -> str:
    for sep in (":", "ঃ"):
        if sep in text:
            return text.split(sep, 1)[1].strip(" \"'।")
    return ""


def _extract_path(text: str, extensions):
    """Pull a file path (quoted or bare) with a known extension from text."""
    quoted = re.findall(r"[\"']([^\"']+)[" + r"\"]", text)
    candidates = quoted + re.findall(r"(\S+)", text)
    for cand in candidates:
        cand = cand.strip(" ,।")
        if Path(cand).suffix.lower() in extensions and (
                "/" in cand or "\\" in cand or Path(cand).exists()):
            return cand
    return None


def _strip_keywords(text: str, keywords) -> str:
    result = text
    for word in keywords:
        result = result.replace(word, " ")
    result = re.sub(r"\s+", " ", result).strip(" :ঃ,।\"'")
    return result


_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
_VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm"}


def _latest_picture():
    """Most recently modified image in Pictures/Downloads/Desktop, if any."""
    best = None
    for folder_name in ("Pictures", "Downloads", "Desktop"):
        folder = Path.home() / folder_name
        if not folder.is_dir():
            continue
        try:
            for entry in folder.iterdir():
                if entry.is_file() and entry.suffix.lower() in _IMAGE_EXTS:
                    mtime = entry.stat().st_mtime
                    if best is None or mtime > best[0]:
                        best = (mtime, str(entry))
        except OSError:
            continue
    return best[1] if best else None


# ---------------------------------------------------------------------------
# Bangla command parsing
# ---------------------------------------------------------------------------

def _cmd(action, params, description_bn):
    return {
        "action": action,
        "params": params,
        "description_bn": description_bn,
        "consequential": False,
    }


_FILTER_WORDS = [
    ("grayscale", ("সাদা-কালো", "সাদাকালো", "গ্রেস্কেল", "grayscale", "black and white")),
    ("sepia", ("সেপিয়া", "sepia")),
    ("blur", ("ব্লার", "ঝাপসা", "blur")),
    ("sharpen", ("শার্প", "ঝকঝকে", "sharpen")),
    ("brighten", ("উজ্জ্বল", "ব্রাইট", "brighten", "bright")),
    ("darken", ("অন্ধকার", "ডার্ক করো", "darken")),
    ("vintage", ("ভিনটেজ", "পুরনো দিনের", "vintage", "retro")),
]


def parse_creative_command(text):
    """Parse a Bangla (or mixed) creative request.

    Returns ``{action, params, description_bn, consequential: False}``
    or ``None`` when the text is not a creative command, so other parsers
    can handle it.
    """
    if not text or not str(text).strip():
        return None
    raw = str(text).strip()
    low = _to_ascii_digits(raw).lower()
    after_colon = _extract_after_colon(raw)
    image_path = _extract_path(raw, _IMAGE_EXTS)
    video_path = _extract_path(raw, _VIDEO_EXTS)

    # --- design ---------------------------------------------------------
    if "থাম্বনেইল" in raw or "thumbnail" in low:
        title = after_colon or _strip_keywords(
            raw, ["থাম্বনেইল", "বানাও", "বানিয়ে দাও", "তৈরি করো", "একটা", "thumbnail"])
        return _cmd("make_thumbnail", {"title": title},
                    "YouTube থাম্বনেইল বানাচ্ছি 🎬")
    if "পোস্টার" in raw or "poster" in low:
        title = after_colon or _strip_keywords(
            raw, ["পোস্টার", "বানাও", "বানিয়ে দাও", "তৈরি করো", "একটা", "poster",
                  "উৎসবের", "মিনিমাল", "ডার্ক", "কালো"])
        template = "gradient"
        if any(w in raw for w in ("উৎসব", "ঈদ", "পূজা", "festive")) or "festive" in low:
            template = "festive"
        elif "মিনিমাল" in raw or "minimal" in low or "সাধারণ" in raw:
            template = "minimal"
        elif "ডার্ক" in raw or "কালো" in raw or "dark" in low:
            template = "dark"
        return _cmd("make_poster", {"title": title, "template": template},
                    "পোস্টার বানাচ্ছি 🎨")
    if "ব্যানার" in raw or "banner" in low:
        title = after_colon or _strip_keywords(
            raw, ["ব্যানার", "বানাও", "বানিয়ে দাও", "তৈরি করো", "একটা", "banner"])
        return _cmd("make_banner", {"text": title}, "ব্যানার বানাচ্ছি 🎨")

    # --- photo editing ----------------------------------------------------
    if "ব্যাকগ্রাউন্ড" in raw or "background" in low:
        if any(w in raw for w in ("ব্লার", "ঝাপসা")) or "blur" in low:
            return _cmd("blur_background", {"path": image_path},
                        "ছবির ব্যাকগ্রাউন্ড ঝাপসা করছি 🖼️")
        if any(w in raw for w in ("সরাও", "মুছো", "মুছে", "রিমুভ", "বাদ")) \
                or "remove" in low:
            return _cmd("remove_background", {"path": image_path},
                        "ছবির ব্যাকগ্রাউন্ড সরাচ্ছি 🖼️")
    if ("ছবি" in raw or "photo" in low or "image" in low) and \
            any(w in raw for w in ("লেখা", "টেক্সট")) or "ছবিতে লেখা" in raw:
        caption = after_colon or _strip_keywords(
            raw, ["ছবিতে", "ছবিটাতে", "লেখা", "টেক্সট", "বসাও", "লিখো", "লেখো", "দাও"])
        if image_path:
            caption = caption.replace(image_path, "").strip(" :ঃ,।\"'")
        return _cmd("add_text", {"path": image_path, "text": caption},
                    "ছবিতে লেখা বসাচ্ছি ✍️")
    if "ক্রপ" in raw or "crop" in low:
        return _cmd("crop_image", {"path": image_path}, "ছবিটা ক্রপ করছি ✂️")
    if "রিসাইজ" in raw or "resize" in low or ("ছবি" in raw and "ছোট করো" in raw):
        numbers = re.findall(r"\d+", low)
        width = int(numbers[0]) if numbers else 800
        height = int(numbers[1]) if len(numbers) > 1 else None
        return _cmd("resize_image",
                    {"path": image_path, "width": width, "height": height},
                    "ছবিটা রিসাইজ করছি 🖼️")
    if "ফিল্টার" in raw or "filter" in low or \
            ("ছবি" in raw and any(w in raw for _, words in _FILTER_WORDS for w in words)):
        filter_name = "vintage"
        for name, words in _FILTER_WORDS:
            if any(w in raw or w in low for w in words):
                filter_name = name
                break
        return _cmd("apply_filter", {"path": image_path, "filter_name": filter_name},
                    "ছবিতে ফিল্টার দিচ্ছি ✨")

    # --- video editing ----------------------------------------------------
    if "ভিডিও" in raw or "video" in low:
        if any(w in raw for w in ("জোড়া", "মার্জ", "এক করো")) or "merge" in low:
            return _cmd("merge_videos", {"paths": [video_path] if video_path else []},
                        "ভিডিওগুলো জোড়া দিচ্ছি 🎬")
        if "সাবটাইটেল" in raw or "subtitle" in low:
            srt = _extract_path(raw, {".srt"})
            return _cmd("add_subtitles", {"path": video_path, "srt_path": srt},
                        "ভিডিওতে সাবটাইটেল বসাচ্ছি 🎬")
        if any(w in raw for w in ("অডিও", "গান বের", "শব্দ বের")) or "audio" in low:
            return _cmd("extract_audio", {"path": video_path},
                        "ভিডিও থেকে অডিও বের করছি 🎵")
        if any(w in raw for w in ("কাটো", "কেটে", "ট্রিম")) or "trim" in low or "cut" in low:
            numbers = re.findall(r"\d+(?:\.\d+)?", low)
            start = float(numbers[0]) if numbers else 0
            end = float(numbers[1]) if len(numbers) > 1 else None
            return _cmd("trim_video",
                        {"path": video_path, "start": start, "end": end},
                        "ভিডিওটা কাটছি ✂️🎬")

    # --- documents ---------------------------------------------------------
    if "চিঠি" in raw or "letter" in low:
        subject = after_colon or _strip_keywords(
            raw, ["চিঠি", "লেখো", "লিখো", "বানাও", "একটা", "letter"])
        return _cmd("write_letter", {"subject": subject}, "চিঠি লিখছি 💌")
    if any(w in raw for w in ("এক্সেল", "স্প্রেডশীট", "স্প্রেডশিট")) or \
            "excel" in low or "spreadsheet" in low:
        title = after_colon or _strip_keywords(
            raw, ["এক্সেল", "স্প্রেডশীট", "স্প্রেডশিট", "বানাও", "তৈরি করো", "একটা"])
        return _cmd("make_spreadsheet", {"title": title},
                    "এক্সেল শিট বানাচ্ছি 📊")
    if "প্রেজেন্টেশন" in raw or "স্লাইড" in raw or "presentation" in low:
        title = after_colon or _strip_keywords(
            raw, ["প্রেজেন্টেশন", "স্লাইড", "বানাও", "তৈরি করো", "একটা"])
        return _cmd("make_presentation", {"title": title},
                    "প্রেজেন্টেশন বানাচ্ছি 📽️")
    if "ডকুমেন্ট" in raw or "document" in low or "দলিল" in raw:
        title = after_colon or _strip_keywords(
            raw, ["ডকুমেন্ট", "দলিল", "বানাও", "লেখো", "তৈরি করো", "একটা", "document"])
        return _cmd("write_document", {"title": title}, "ডকুমেন্ট বানাচ্ছি 📄")

    # --- code help ---------------------------------------------------------
    if "প্রজেক্ট" in raw or "project" in low:
        kind = "html" if any(w in raw for w in ("ওয়েব", "html", "HTML", "ওয়েবসাইট")) \
            or "html" in low or "website" in low else "python"
        name = after_colon or _strip_keywords(
            raw, ["প্রজেক্ট", "পাইথন", "ওয়েবসাইট", "ওয়েব", "বানাও", "তৈরি করো",
                  "একটা", "project", "python", "html"])
        return _cmd("create_project_scaffold",
                    {"name": name or "my_project", "kind": kind},
                    "প্রজেক্টের কাঠামো বানাচ্ছি 💻")

    return None


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def _need_image(params):
    path = params.get("path") or _latest_picture()
    if not path:
        return None, {
            "ok": False,
            "message": "কোন ছবিটা এডিট করবো বুঝতে পারিনি 😅 ছবির ফাইল পাথটা বলো, "
                       "বা ছবিটা Pictures ফোল্ডারে রেখে আবার বলো।",
            "output_path": None,
        }
    return path, None


def _need_video(params):
    path = params.get("path")
    if not path:
        return None, {
            "ok": False,
            "message": "কোন ভিডিওটা এডিট করবো বুঝতে পারিনি 😅 ভিডিওর ফাইল পাথটা বলো।",
            "output_path": None,
        }
    return path, None


def execute_creative_command(cmd, open_after=True):
    """Run a parsed creative command and open the result for the user.

    Returns ``{ok, message, output_path}``; never raises.
    """
    if not cmd or not isinstance(cmd, dict):
        return {"ok": False, "message": "কমান্ডটা বুঝতে পারিনি 😅", "output_path": None}
    action = cmd.get("action")
    params = cmd.get("params") or {}
    try:
        result = _dispatch(action, params)
    except Exception as exc:  # a creative command must never crash Ayesha
        return {"ok": False,
                "message": f"দুঃখিত, কাজটা করতে গিয়ে সমস্যা হলো: {exc}",
                "output_path": None}
    if open_after and result.get("ok") and result.get("output_path"):
        open_result(result["output_path"])
    return result


def _dispatch(action, params):
    from . import code_help, design, documents, photo_edit, video_edit

    if action == "make_poster":
        return design.make_poster(params.get("title") or "শুভেচ্ছা 🌸",
                                  params.get("subtitle", ""),
                                  template=params.get("template", "gradient"))
    if action == "make_banner":
        return design.make_banner(params.get("text") or "স্বাগতম 🌸")
    if action == "make_thumbnail":
        return design.make_thumbnail(params.get("title") or "নতুন ভিডিও 🎬")

    if action in ("crop_image", "resize_image", "apply_filter", "add_text",
                  "blur_background", "remove_background"):
        path, error = _need_image(params)
        if error:
            return error
        if action == "crop_image":
            return photo_edit.crop_image(path, box=params.get("box"))
        if action == "resize_image":
            return photo_edit.resize_image(path, params.get("width", 800),
                                           params.get("height"))
        if action == "apply_filter":
            return photo_edit.apply_filter(path, params.get("filter_name", "vintage"))
        if action == "add_text":
            text = params.get("text") or ""
            if not text:
                return {"ok": False,
                        "message": "ছবিতে কী লেখা বসাবো? যেমন বলো: "
                                   "‘ছবিতে লেখা বসাও: ঈদ মোবারক’ ✍️",
                        "output_path": None}
            return photo_edit.add_text(path, text)
        if action == "blur_background":
            return photo_edit.blur_background(path)
        return photo_edit.remove_background(path)

    if action in ("trim_video", "merge_videos", "add_subtitles", "extract_audio"):
        if action == "merge_videos":
            paths = [p for p in (params.get("paths") or []) if p]
            if len(paths) < 2:
                return {"ok": False,
                        "message": "জোড়া দিতে অন্তত দুটো ভিডিওর পাথ লাগবে 🎬",
                        "output_path": None}
            return video_edit.merge_videos(paths)
        path, error = _need_video(params)
        if error:
            return error
        if action == "trim_video":
            end = params.get("end")
            if end is None:
                return {"ok": False,
                        "message": "কত সেকেন্ড থেকে কত সেকেন্ড পর্যন্ত কাটবো বলো, "
                                   "যেমন: ‘ভিডিও কাটো ১০ থেকে ২০ সেকেন্ড’ ✂️",
                        "output_path": None}
            return video_edit.trim_video(path, params.get("start", 0), end)
        if action == "add_subtitles":
            if not params.get("srt_path"):
                return {"ok": False,
                        "message": "সাবটাইটেলের .srt ফাইলের পাথটা বলো 🎬",
                        "output_path": None}
            return video_edit.add_subtitles(path, params["srt_path"])
        return video_edit.extract_audio(path)

    if action == "write_letter":
        subject = params.get("subject") or "আবেদনপত্র"
        return documents.write_letter(
            params.get("to", "[প্রাপকের নাম/ঠিকানা]"), subject,
            params.get("body") or
            "সবিনয় নিবেদন এই যে, [এখানে চিঠির মূল কথা লিখুন।]\n\n"
            "অতএব, মহোদয়ের নিকট আকুল আবেদন, বিষয়টি বিবেচনা করে "
            "প্রয়োজনীয় ব্যবস্থা গ্রহণ করলে কৃতজ্ঞ থাকবো।")
    if action == "write_document":
        title = params.get("title") or "আমার ডকুমেন্ট"
        return documents.write_document(
            title, params.get("body") or f"{title}\n\n[এখানে লেখা শুরু করুন…]",
            fmt=params.get("fmt", "docx"))
    if action == "make_spreadsheet":
        title = params.get("title") or "আমার শিট"
        rows = params.get("rows") or [["নাম", "পরিমাণ", "মন্তব্য"],
                                      ["উদাহরণ", 1, "এখানে তথ্য বসাও"]]
        return documents.make_spreadsheet(title, rows, fmt=params.get("fmt", "xlsx"))
    if action == "make_presentation":
        title = params.get("title") or "আমার প্রেজেন্টেশন"
        slides = params.get("slides") or [
            (title, ["স্বাগতম 🌸"]),
            ("মূল বিষয়", ["প্রথম পয়েন্ট", "দ্বিতীয় পয়েন্ট", "তৃতীয় পয়েন্ট"]),
            ("ধন্যবাদ", ["প্রশ্ন থাকলে বলুন 😊"]),
        ]
        return documents.make_presentation(title, slides)

    if action == "create_project_scaffold":
        return code_help.create_project_scaffold(
            params.get("name") or "my_project", kind=params.get("kind", "python"))
    if action == "write_code_file":
        return code_help.write_code_file(
            params.get("filename") or "code.py", params.get("code", ""),
            open_in=params.get("open_in"))

    return {"ok": False,
            "message": f"এই কাজটা এখনো শিখিনি: {action} 😅",
            "output_path": None}
