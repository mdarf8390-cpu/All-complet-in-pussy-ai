"""Screen vision for Ayesha — screenshot + OCR + optional Ollama vision.

PRIVACY: :func:`describe_screen` never touches the screen until the
user confirms through ``confirm_callback`` (same ``Callable[[str], bool]``
contract as ``core.assistant``).  The temporary screenshot is deleted
afterwards unless ``AYESHA_KEEP_SCREENSHOTS=1``.

Everything is lazy/headless-safe: importing this module needs no PIL,
pyautogui, pytesseract, display, or network.  Missing pieces raise
:class:`ScreenVisionError` with install instructions — OCR text is
never faked.

Environment:
    AYESHA_VISION_MODEL      e.g. ``llava`` / ``qwen2.5vl`` (Ollama vision
                             model; unset = OCR-only description)
    AYESHA_OLLAMA_URL        default ``http://127.0.0.1:11434``
    AYESHA_KEEP_SCREENSHOTS  ``1`` keeps the temp screenshot file
    AYESHA_TESSERACT_CMD     path to tesseract.exe if not on PATH
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Optional, Union

__all__ = [
    "ScreenVisionError",
    "CONFIRM_MESSAGE",
    "capture_screenshot",
    "ocr_image",
    "describe_screen",
    "is_screen_query",
]

CONFIRM_MESSAGE = "স্ক্রিনের ছবি তুলে বিশ্লেষণ করতে চাও?"

_OCR_INSTALL_HINT = (
    "OCR পাওয়া যাচ্ছে না। চালু করতে: "
    "(1) pip install pytesseract, "
    "(2) Tesseract binary ইনস্টল করো — Windows: "
    "https://github.com/UB-Mannheim/tesseract/wiki থেকে ইনস্টলার নিয়ে "
    "ইনস্টলের সময় Bengali ভাষার ডেটা (ben) টিক দাও, "
    "(3) tesseract PATH-এ না থাকলে AYESHA_TESSERACT_CMD env-এ "
    "tesseract.exe-র পুরো পথ দাও।"
)


class ScreenVisionError(RuntimeError):
    """Screenshot/OCR/vision unavailable — message says how to fix it."""


# ---------------------------------------------------------------------------
# is_screen_query
# ---------------------------------------------------------------------------

_SCREEN_PATTERNS = [
    r"স্ক্রিনে\s*(?:কী|কি)\s*আছে",
    r"স্ক্রিন\s*(?:দেখো|দেখ|দেখাও|পড়ো|পড়ো)",
    r"আমার\s*স্ক্রিন",
    r"পর্দায়\s*(?:কী|কি)\s*আছে",
    r"স্ক্রিনশট\s*(?:নাও|তোলো|তুলো|দাও)",
    r"\bscreen\s*e\s*(?:ki|kee)\s*ache\b",
    r"\bscreen\s*(?:dekho|dekha|poro)\b",
    r"\bwhat(?:'s| is)\s+on\s+(?:my\s+)?screen\b",
    r"\bdescribe\s+(?:my\s+)?screen\b",
    r"\blook\s+at\s+(?:my\s+)?screen\b",
    r"\bread\s+(?:my\s+)?screen\b",
    r"\btake\s+a\s+screenshot\b",
]


def is_screen_query(text: str) -> bool:
    """True for 'স্ক্রিনে কী আছে', 'screen e ki ache',
    'what is on my screen', 'স্ক্রিন দেখো', ..."""
    if not text or not text.strip():
        return False
    lowered = text.strip().lower()
    return any(re.search(p, lowered) for p in _SCREEN_PATTERNS)


# ---------------------------------------------------------------------------
# Screenshot
# ---------------------------------------------------------------------------

def capture_screenshot(path: Optional[Union[str, Path]] = None) -> Path:
    """Capture the screen to a PNG and return its path.

    Tries PIL ``ImageGrab`` first, then ``pyautogui``.  Raises
    :class:`ScreenVisionError` when neither works (headless, no
    display, missing libraries) instead of returning a fake path.
    """
    if path is None:
        fd, tmp_name = tempfile.mkstemp(
            prefix="ayesha_screen_", suffix=".png")
        os.close(fd)
        target = Path(tmp_name)
    else:
        target = Path(path).expanduser()
        if target.parent and str(target.parent):
            target.parent.mkdir(parents=True, exist_ok=True)

    errors = []

    # 1) PIL ImageGrab (Windows/macOS; X11 on some Linux builds)
    try:
        from PIL import ImageGrab

        image = ImageGrab.grab()
        if image is None:
            raise RuntimeError("ImageGrab returned no image")
        image.save(str(target), format="PNG")
        return target
    except Exception as exc:  # ImportError, OSError (headless), ...
        errors.append(f"PIL ImageGrab: {exc}")

    # 2) pyautogui fallback
    try:
        import pyautogui

        image = pyautogui.screenshot()
        if image is None:
            raise RuntimeError("pyautogui returned no image")
        image.save(str(target), format="PNG")
        return target
    except Exception as exc:
        errors.append(f"pyautogui: {exc}")

    # Clean up the empty temp file we may have created.
    try:
        if target.exists() and target.stat().st_size == 0:
            target.unlink()
    except OSError:
        pass
    raise ScreenVisionError(
        "স্ক্রিনের ছবি তোলা গেল না (ডিসপ্লে নেই, অথবা Pillow/pyautogui "
        "ইনস্টল নেই)। বিস্তারিত: " + "; ".join(errors))


# ---------------------------------------------------------------------------
# OCR
# ---------------------------------------------------------------------------

def ocr_image(path: Union[str, Path], lang: str = "ben+eng") -> str:
    """OCR an image with pytesseract + the tesseract binary.

    ``lang='ben+eng'`` reads Bengali and English.  Raises
    :class:`ScreenVisionError` with install instructions when
    pytesseract, the binary, or the language data is missing —
    never returns invented text.
    """
    image_path = Path(path).expanduser()
    if not image_path.is_file():
        raise ScreenVisionError(f"ছবির ফাইল পাওয়া গেল না: {image_path}")

    try:
        import pytesseract
    except ImportError as exc:
        raise ScreenVisionError(_OCR_INSTALL_HINT) from exc

    tesseract_cmd = os.environ.get("AYESHA_TESSERACT_CMD")
    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    elif shutil.which("tesseract") is None:
        # pytesseract would fail anyway; give the clear message first.
        # (On Windows the binary is often installed but not on PATH.)
        raise ScreenVisionError(_OCR_INSTALL_HINT)

    try:
        from PIL import Image
    except ImportError as exc:
        raise ScreenVisionError(
            "Pillow ইনস্টল নেই — pip install Pillow") from exc

    try:
        with Image.open(image_path) as image:
            text = pytesseract.image_to_string(image, lang=lang)
    except Exception as exc:
        name = type(exc).__name__
        if name == "TesseractNotFoundError":
            raise ScreenVisionError(_OCR_INSTALL_HINT) from exc
        if name == "TesseractError" and (
                "language" in str(exc).lower()
                or "traineddata" in str(exc).lower()
                or "data file" in str(exc).lower()):
            raise ScreenVisionError(
                f"'{lang}' ভাষার ডেটা পাওয়া যাচ্ছে না। Tesseract-এর "
                "tessdata ফোল্ডারে ben.traineddata আছে কিনা দেখো "
                "(ইনস্টলের সময় Bengali টিক দিতে হয়)। "
                f"মূল ত্রুটি: {exc}") from exc
        raise ScreenVisionError(f"OCR ব্যর্থ: {exc}") from exc
    return (text or "").strip()


# ---------------------------------------------------------------------------
# Ollama vision model
# ---------------------------------------------------------------------------

def _ollama_describe(image_path: Path, model: str, ollama_url: str,
                     timeout: float = 120.0) -> str:
    """Send the screenshot (base64) to Ollama /api/generate."""
    encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
    payload = json.dumps({
        "model": model,
        "prompt": (
            "এই স্ক্রিনশটে কী আছে বাংলায় সংক্ষেপে বর্ণনা করো। "
            "গুরুত্বপূর্ণ লেখা থাকলে সেটাও উল্লেখ করো।"),
        "images": [encoded],
        "stream": False,
    }).encode("utf-8")
    request = urllib.request.Request(
        ollama_url.rstrip("/") + "/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ScreenVisionError(
            f"ভিশন মডেল '{model}' থেকে উত্তর পাওয়া গেল না "
            f"({ollama_url})। Ollama চলছে কিনা আর মডেলটা টানা আছে কিনা "
            f"দেখো: ollama pull {model}। মূল ত্রুটি: {exc}") from exc
    description = (data.get("response") or "").strip()
    if not description:
        raise ScreenVisionError(
            f"ভিশন মডেল '{model}' খালি উত্তর দিয়েছে।")
    return description


def _default_ollama_url() -> str:
    env_url = os.environ.get("AYESHA_OLLAMA_URL")
    if env_url:
        return env_url
    try:
        import config

        if getattr(config, "OLLAMA_URL", None):
            return str(config.OLLAMA_URL)
    except Exception:
        pass
    return "http://127.0.0.1:11434"


def _keep_screenshots() -> bool:
    return os.environ.get(
        "AYESHA_KEEP_SCREENSHOTS", "").strip().lower() in {
            "1", "true", "yes", "on"}


# ---------------------------------------------------------------------------
# describe_screen — privacy-gated entry point
# ---------------------------------------------------------------------------

def describe_screen(
    confirm_callback: Optional[Callable[[str], bool]] = None,
    ollama_url: Optional[str] = None,
    vision_model: Optional[str] = None,
    *,
    lang: str = "ben+eng",
    timeout: float = 120.0,
) -> dict:
    """Look at the screen — only after explicit user confirmation.

    ``confirm_callback`` is called with
    ``'স্ক্রিনের ছবি তুলে বিশ্লেষণ করতে চাও?'``; if it is ``None``,
    returns falsy, or raises, nothing is captured.

    Then: screenshot -> OCR (``ben+eng``) -> if a vision model is set
    (``vision_model`` arg or ``AYESHA_VISION_MODEL``, e.g. ``llava`` /
    ``qwen2.5vl``) the image goes to Ollama for a Bengali description;
    otherwise the OCR text is summarized.  The temp screenshot is
    deleted unless ``AYESHA_KEEP_SCREENSHOTS=1``.

    Returns ``{"ok", "text", "ocr_text", "message", "screenshot_path"}``
    — ``text`` is the speakable Bengali answer, ``message`` carries
    status/error detail for the caller.
    """
    result = {"ok": False, "text": "", "ocr_text": "",
              "message": "", "screenshot_path": None}

    # --- PRIVACY GATE: no confirmation, no screenshot. -------------------
    if confirm_callback is None:
        result["message"] = (
            "স্ক্রিন দেখার অনুমতি পাইনি, তাই ছবি তুলিনি।")
        return result
    try:
        approved = bool(confirm_callback(CONFIRM_MESSAGE))
    except Exception as exc:
        result["message"] = (
            f"অনুমতি নেওয়ার সময় সমস্যা হয়েছে, স্ক্রিন দেখিনি: {exc}")
        return result
    if not approved:
        result["message"] = "ঠিক আছে, স্ক্রিন দেখলাম না।"
        return result

    model = vision_model or os.environ.get("AYESHA_VISION_MODEL") or None
    url = ollama_url or _default_ollama_url()

    screenshot_path: Optional[Path] = None
    try:
        try:
            screenshot_path = capture_screenshot()
        except ScreenVisionError as exc:
            result["message"] = str(exc)
            return result

        # OCR is best-effort when a vision model can describe the image;
        # without a model it is the only source, so its error matters.
        ocr_text = ""
        ocr_error = ""
        try:
            ocr_text = ocr_image(screenshot_path, lang=lang)
        except ScreenVisionError as exc:
            ocr_error = str(exc)
        result["ocr_text"] = ocr_text

        if model:
            try:
                description = _ollama_describe(
                    screenshot_path, model, url, timeout=timeout)
                result.update(ok=True, text=description,
                              message=f"ভিশন মডেল '{model}' দিয়ে বর্ণনা।")
                return result
            except ScreenVisionError as exc:
                if not ocr_text:
                    result["message"] = str(exc)
                    if ocr_error:
                        result["message"] += f" OCR-ও ব্যর্থ: {ocr_error}"
                    return result
                # Degrade to OCR text rather than failing outright.
                result.update(
                    ok=True,
                    text=_ocr_summary(ocr_text),
                    message=f"ভিশন মডেল ব্যর্থ ({exc}); OCR লেখা দেখাচ্ছি।")
                return result

        if ocr_error:
            result["message"] = ocr_error
            return result
        result.update(ok=True, text=_ocr_summary(ocr_text),
                      message="OCR দিয়ে স্ক্রিনের লেখা পড়লাম।")
        return result
    finally:
        if screenshot_path is not None:
            if _keep_screenshots():
                result["screenshot_path"] = str(screenshot_path)
            else:
                try:
                    screenshot_path.unlink(missing_ok=True)
                except OSError:
                    pass


def _ocr_summary(ocr_text: str) -> str:
    if not ocr_text.strip():
        return "স্ক্রিনে কোনো লেখা পড়তে পারলাম না।"
    return f"স্ক্রিনে এই লেখাগুলো দেখতে পাচ্ছি:\n{ocr_text.strip()}"
