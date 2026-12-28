"""Screen vision package for Ayesha (screenshot + OCR + Ollama vision).

Headless-safe to import: PIL/pyautogui/pytesseract are only touched
inside the functions.  ``describe_screen`` is privacy-gated — it never
captures the screen without ``confirm_callback`` approval.
"""

from .screen_vision import (
    CONFIRM_MESSAGE,
    ScreenVisionError,
    capture_screenshot,
    describe_screen,
    is_screen_query,
    ocr_image,
)

__all__ = [
    "CONFIRM_MESSAGE",
    "ScreenVisionError",
    "capture_screenshot",
    "describe_screen",
    "is_screen_query",
    "ocr_image",
]
