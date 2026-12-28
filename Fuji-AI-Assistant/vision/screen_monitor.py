# -*- coding: utf-8 -*-
"""👁️ Always screen monitor (low GPU) + click/type exactly where told.

Low-GPU design (GPU use = zero; CPU only, tiny):
- Every ``interval`` seconds (default 2.5s) grab the screen, shrink
  it to a 320px-wide grayscale thumbnail IN MEMORY (never saved),
  and compare a cheap average-hash with the previous one.
- OCR (the expensive part) runs ONLY when the screen actually
  changed AND at most once per ``ocr_min_gap`` seconds (default
  15s).  Cached OCR elements (text + centre x/y) are kept in RAM
  so "X-এ ক্লিক করো" can click instantly, exactly on that element.
- No animation, no video, no GPU model.  Toggle in the side
  settings panel ("👁️ সবসময় স্ক্রিন দেখা"); choice is remembered.

Click/type exactly where told (``parse_screen_command``):
- "Send-এ ক্লিক করো" / "সার্চ বাক্সে ক্লিক করো" / "click Send"
- "মাঝখানে ক্লিক করো", "উপরে ডানে ক্লিক করো" (9-zone grid)
- "500 300-এ ক্লিক করো" (exact coordinates)
- "সার্চ বাক্সে লিখো: লালন গান" / "এখানে লিখো হ্যালো"
  (clicks the named box first, then types; Enter only if he also
  says পাঠাও/এন্টার, and consequential targets still need his হ্যাঁ)
Ambiguous or missing target -> NO click, she says so.  Never guesses.
Passwords/OTP are never typed (existing ScreenAgent guards).
"""
from __future__ import annotations

import re
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

__all__ = ["ScreenMonitor", "parse_screen_command", "zone_point",
           "find_unique"]

# 9-zone grid words -> (x fraction, y fraction)
_ZONES = [
    (("উপরে বামে", "উপরের বামে", "top left"), (0.15, 0.15)),
    (("উপরে ডানে", "উপরের ডানে", "top right"), (0.85, 0.15)),
    (("নিচে বামে", "নিচের বামে", "bottom left"), (0.15, 0.85)),
    (("নিচে ডানে", "নিচের ডানে", "bottom right"), (0.85, 0.85)),
    (("মাঝখানে", "মাঝে", "center", "centre"), (0.5, 0.5)),
    (("উপরে", "উপরের দিকে", "top"), (0.5, 0.12)),
    (("নিচে", "নিচের দিকে", "bottom"), (0.5, 0.88)),
    (("বামে", "বাম দিকে", "left"), (0.12, 0.5)),
    (("ডানে", "ডান দিকে", "right"), (0.88, 0.5)),
]

_CLICK_RE = re.compile(
    r"^(?:স্ক্রিনে\s*)?(?P<target>.+?)\s*(?:-?এ|-?তে|-?য়)?\s*"
    r"(?:ক্লিক\s*(?:করো|কর|দাও)|click)\s*$", re.IGNORECASE)
_CLICK_EN_RE = re.compile(r"^click\s+(?:on\s+)?(?P<target>.+)$",
                          re.IGNORECASE)
_TYPE_RE = re.compile(
    r"^(?:(?P<target>.+?(?:বাক্স|ঘর)?)\s*(?:-?এ|-?তে)\s*)?"
    r"(?:লিখো|লেখো|টাইপ\s*করো)\s*[:ঃ]?\s*(?P<text>.+)$")
_COORD_RE = re.compile(r"(\d{2,5})\s*[, ]\s*(\d{2,5})")


def zone_point(text: str, width: int, height: int
               ) -> Optional[Tuple[int, int]]:
    low = (text or "").strip().lower()
    for words, (fx, fy) in _ZONES:
        if any(w in low for w in words):
            return int(width * fx), int(height * fy)
    return None


def parse_screen_command(text: str) -> Optional[Dict]:
    """{'action':'click'|'type','target':str,'text':str|None,
    'coords':(x,y)|None,'zone':str|None,'send':bool} or None."""
    t = (text or "").strip().strip("।.!?")
    if not t:
        return None
    send = any(w in t for w in ("পাঠিয়ে দাও", "পাঠাও", "এন্টার দাও",
                                 "enter দাও"))
    for verb in ("লিখো", "লেখো", "টাইপ করো"):
        if verb in t:
            left, _, body = t.partition(verb)
            body = body.strip(" :ঃ")
            for w in ("পাঠিয়ে দাও", "পাঠাও", "এন্টার দাও",
                      "enter দাও"):
                body = body.replace(w, "").strip(" ,।")
            target = left.strip()
            for suf in ("বাক্সে", "ঘরে", "-এ", "-তে", "এ", "তে"):
                if target.endswith(suf) and len(target) > len(suf):
                    target = target[: -len(suf)].strip()
                    if suf in ("বাক্সে", "ঘরে"):
                        target = target + " " + suf[:-1]
                    break
            if target in ("এখানে", "এইখানে", "এখান", ""):
                target = ""
            if body:
                return {"action": "type", "target": target or None,
                        "text": body, "coords": None, "zone": None,
                        "send": send}
            return None
    m = _CLICK_EN_RE.match(t) or _CLICK_RE.match(t)
    if m:
        target = (m.group("target") or "").strip(" -এতেয়")
        if not target or target in ("ক্লিক",):
            return None
        coord = _COORD_RE.search(target)
        if coord:
            return {"action": "click", "target": None, "text": None,
                    "coords": (int(coord.group(1)), int(coord.group(2))),
                    "zone": None, "send": False}
        for words, _ in _ZONES:
            if any(target == w or target.startswith(w)
                   or (w + "এ") == target or target + "ে" == w
                   or target + "এ" == w for w in words):
                return {"action": "click", "target": None, "text": None,
                        "coords": None, "zone": target, "send": False}
        return {"action": "click", "target": target, "text": None,
                "coords": None, "zone": None, "send": False}
    return None


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def find_unique(elements: List[Dict], target: str
                ) -> Tuple[Optional[Dict], List[Dict]]:
    """Unique element containing target; (None, matches) if not 1."""
    q = _norm(target)
    if not q:
        return None, []
    exact = [e for e in elements if _norm(e.get("text", "")) == q]
    if len(exact) == 1:
        return exact[0], exact
    matches = [e for e in elements if q in _norm(e.get("text", ""))]
    if len(matches) == 1:
        return matches[0], matches
    return None, matches


def _thumb_hash() -> Optional[int]:
    """64-bit average hash of a 320px grayscale thumbnail (RAM only)."""
    try:
        from PIL import Image, ImageGrab
        img = ImageGrab.grab()
        if img is None:
            return None
        img = img.convert("L").resize((320, 180), Image.BILINEAR)
        small = img.resize((8, 8), Image.BILINEAR)
        pixels = list(small.getdata())
        avg = sum(pixels) / len(pixels)
        bits = 0
        for i, px in enumerate(pixels):
            if px >= avg:
                bits |= 1 << i
        return bits
    except Exception:
        return None


def _hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


class ScreenMonitor:
    """Background, low-CPU, zero-GPU screen watcher.

    ``on_change(elements)`` optional.  ``elements()`` returns the
    cached OCR elements [{'text','x','y'}...] (centre coordinates)
    and how old they are, for instant exact clicking.
    """

    def __init__(self, interval: float = 2.5, ocr_min_gap: float = 15.0,
                 on_change: Optional[Callable[[List[Dict]], None]] = None):
        self.interval = max(1.0, float(interval))
        self.ocr_min_gap = max(5.0, float(ocr_min_gap))
        self.on_change = on_change
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._elements: List[Dict] = []
        self._elements_at = 0.0
        self._last_hash: Optional[int] = None
        self._last_ocr = 0.0
        self.ocr_runs = 0
        self.checks = 0

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        if self.running:
            return True
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="ayesha-screen-monitor")
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        self._thread = None

    def elements(self) -> Tuple[List[Dict], float]:
        return list(self._elements), (time.time() - self._elements_at
                                       if self._elements_at else 1e9)

    def refresh_now(self) -> List[Dict]:
        """Force one OCR pass now (used right before a click if the
        cache is stale, so the click lands exactly where told)."""
        self._ocr()
        return list(self._elements)

    def _ocr(self) -> None:
        try:
            from automation.screen_agent import ocr_screen_elements
            els = ocr_screen_elements() or []
        except Exception:
            els = []
        self.ocr_runs += 1
        self._last_ocr = time.time()
        if els:
            self._elements = els
            self._elements_at = time.time()
            if self.on_change:
                try:
                    self.on_change(list(els))
                except Exception:
                    pass

    def _run(self) -> None:
        while not self._stop.is_set():
            self.checks += 1
            h = _thumb_hash()
            now = time.time()
            changed = (h is not None and self._last_hash is not None
                       and _hamming(h, self._last_hash) >= 6)
            first = self._last_hash is None and h is not None
            if h is not None:
                self._last_hash = h
            if (first or changed) and now - self._last_ocr >= \
                    self.ocr_min_gap:
                self._ocr()
            self._stop.wait(self.interval)
