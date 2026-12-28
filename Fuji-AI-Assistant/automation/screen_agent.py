"""Screen agent for Ayesha — see the screen, click/type, with hard gates.

Ayesha acts only inside Arafat's *already logged-in* session.  She
NEVER asks for, types, or stores passwords / OTP / PINs: goals or
typing requests that mention them (or look like a bare OTP) are
refused outright.  Logging in (including the WhatsApp Web QR scan)
is always done by Arafat himself, once.

Safety model
------------
* Consequential steps (send / delete / submit / pay / buy keywords,
  in Bangla or English) require ``confirm_callback(prompt) -> bool``
  to return True first.  No callback, or a "no", means stop — the
  step is never executed.
* Hard step limit (``max_steps``) and loop detection.
* Uncertainty (target not found, or several equally good matches)
  aborts with a Bengali explanation instead of guessing a click.
* Every executed step is appended to ``ayesha_actions.log``
  (override with ``AYESHA_ACTIONS_LOG``).  Message bodies are not
  logged, only the action/target.

Everything is lazy/headless-safe: importing this module needs no
pyautogui, pytesseract, PIL, or display.  On a machine without them
every entry point returns a clear Bengali "not available" result
instead of crashing.

Honest limitation: OCR + coordinate clicking is fragile.  Layout
changes, a differently-spelled contact name, or a slow page can make
a step fail; the agent then stops and says so rather than clicking
blindly.
"""

from __future__ import annotations

import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

__all__ = [
    "ScreenAgent",
    "decide_next_step",
    "ocr_screen_elements",
    "is_consequential_text",
    "log_action",
    "NOT_AVAILABLE_BN",
]

NOT_AVAILABLE_BN = (
    "স্ক্রিন অটোমেশন এই মুহূর্তে পাওয়া যাচ্ছে না — ডিসপ্লেসহ "
    "Windows পিসিতে pyautogui ইনস্টল থাকতে হবে "
    "(pip install pyautogui pytesseract Pillow)। "
    "লগইনটা তোমাকেই একবার নিজে করে রাখতে হবে; "
    "আমি পাসওয়ার্ড বা OTP কখনো চাইবো না, লিখবোও না।"
)

# Words that make a step consequential (send/delete/submit/pay/...).
_CONSEQUENTIAL_WORDS = [
    "send", "পাঠাও", "পাঠিয়ে", "সেন্ড",
    "delete", "ডিলিট", "মুছে", "মুছো", "remove",
    "submit", "সাবমিট", "জমা দাও",
    "pay", "পেমেন্ট", "টাকা দাও", "payment",
    "buy", "কিনো", "কিনে", "order", "অর্ডার করো",
    "confirm", "নিশ্চিত করো", "approve", "অনুমোদন",
    "post", "পোস্ট করো", "publish", "প্রকাশ করো",
    "transfer", "ট্রান্সফার", "withdraw", "উত্তোলন",
]

# Ayesha never touches credentials.  Any goal/typing mentioning these
# is refused, full stop.
_SECRET_WORDS = [
    "password", "পাসওয়ার্ড", "পাসওয়ার্ড", "passwd",
    "otp", "ওটিপি", "one-time code", "verification code",
    "ভেরিফিকেশন কোড", "pin code", "পিন কোড", "পিনকোড",
    "cvv", "secret key", "গোপন কোড",
]

_INPUT_HINTS = [
    "search", "খুঁজুন", "খোঁজ", "type a message", "message",
    "মেসেজ লিখুন", "লিখুন", "type here", "aa", "write",
    "কমেন্ট লিখুন", "comment", "search or start",
]

_COMMAND_WORDS = {
    "ক্লিক", "করো", "করুন", "খোলো", "খুলো", "খুলুন", "ঢুকো",
    "যাও", "টাইপ", "লেখো", "লিখো", "লিখুন", "পাঠাও", "দাও",
    "বলো", "জানাও", "চালাও", "বাজাও", "খোঁজো", "খুঁজো",
    "click", "open", "go", "to", "type", "write",
    "press", "the", "a", "an", "please", "আর", "এবং", "একটা",
    "বাটন", "বাটনে", "বাটনটা", "button", "এ", "তে", "য়", "on", "in",
    # NB: "send"/"delete" stay keywords — they are usually the
    # literal label of the button being targeted.
}


def is_consequential_text(text: str) -> bool:
    """True if *text* mentions a send/delete/submit/pay-style action."""
    lowered = (text or "").lower()
    return any(word in lowered for word in _CONSEQUENTIAL_WORDS)


def _mentions_secret(text: str) -> bool:
    lowered = (text or "").lower()
    return any(word in lowered for word in _SECRET_WORDS)


def _looks_like_otp(text: str) -> bool:
    """A bare 4–8 digit string is treated as a possible OTP/PIN."""
    stripped = (text or "").strip().replace(" ", "").replace("-", "")
    return stripped.isdigit() and 4 <= len(stripped) <= 8


def log_action(action: str, detail: str = "") -> None:
    """Append one line to ayesha_actions.log; never raise, never log
    message bodies (callers pass action/target only)."""
    try:
        path = Path(os.environ.get("AYESHA_ACTIONS_LOG")
                    or (Path.cwd() / "ayesha_actions.log"))
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"[{stamp}] {action} {detail}\n".rstrip() + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Lazy platform helpers (patch points for tests)
# ---------------------------------------------------------------------------

def _load_pyautogui():
    """Return the pyautogui module, or None when unavailable/headless."""
    try:
        import pyautogui
    except Exception:
        return None
    try:
        # A headless import can succeed but fail on first use.
        pyautogui.size()
    except Exception:
        return None
    return pyautogui


def _clipboard_copy(text: str) -> bool:
    """Copy *text* to the clipboard; False when no mechanism works."""
    try:
        import pyperclip

        pyperclip.copy(text)
        return True
    except Exception:
        pass
    try:  # tkinter ships with CPython on Windows
        import tkinter

        root = tkinter.Tk()
        root.withdraw()
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()
        root.destroy()
        return True
    except Exception:
        return False


def _paste_text(pag, text: str) -> bool:
    """Type *text* reliably, including Bangla, via clipboard paste.

    pyautogui.write() cannot produce most Unicode, so paste is the
    primary path; plain ASCII falls back to write().  Never presses
    Enter — sending is always a separate, gated step.
    """
    if _clipboard_copy(text):
        pag.hotkey("ctrl", "v")
        return True
    if text.isascii():
        pag.write(text, interval=0.01)
        return True
    return False


def ocr_screen_elements() -> List[Dict]:
    """OCR the current screen into phrase elements with centres.

    Returns ``[{text, x, y, width, height, center: (cx, cy)}]``.
    Returns ``[]`` on any failure (no display, no OCR stack) — the
    caller must treat "nothing found" as uncertainty and stop.
    Reuses ``vision.screen_vision.capture_screenshot`` when importable.
    """
    shot_path = None
    try:
        try:
            from vision.screen_vision import capture_screenshot
        except Exception:
            from ..vision.screen_vision import capture_screenshot  # type: ignore

        shot_path = Path(capture_screenshot())
    except Exception:
        pag = _load_pyautogui()
        if pag is None:
            return []
        try:
            import tempfile

            fd, name = tempfile.mkstemp(prefix="ayesha_screen_",
                                         suffix=".png")
            os.close(fd)
            shot_path = Path(name)
            pag.screenshot(str(shot_path))
        except Exception:
            return []

    try:
        import pytesseract
        from PIL import Image

        cmd = os.environ.get("AYESHA_TESSERACT_CMD")
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
        with Image.open(shot_path) as image:
            data = pytesseract.image_to_data(
                image, lang="ben+eng",
                output_type=pytesseract.Output.DICT)
    except Exception:
        return []
    finally:
        if shot_path is not None and \
                os.environ.get("AYESHA_KEEP_SCREENSHOTS") != "1":
            try:
                shot_path.unlink(missing_ok=True)
            except Exception:
                pass

    # Group words into lines so "Type a message" is one element.
    lines: Dict[Tuple, Dict] = {}
    count = len(data.get("text", []))
    for i in range(count):
        word = (data["text"][i] or "").strip()
        if not word:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if conf < 0:
            continue
        key = (data["block_num"][i], data["par_num"][i],
               data["line_num"][i])
        x, y = int(data["left"][i]), int(data["top"][i])
        w, h = int(data["width"][i]), int(data["height"][i])
        entry = lines.get(key)
        if entry is None:
            lines[key] = {"words": [word], "x": x, "y": y,
                          "x2": x + w, "y2": y + h}
        else:
            entry["words"].append(word)
            entry["x"] = min(entry["x"], x)
            entry["y"] = min(entry["y"], y)
            entry["x2"] = max(entry["x2"], x + w)
            entry["y2"] = max(entry["y2"], y + h)

    elements = []
    for entry in lines.values():
        width = entry["x2"] - entry["x"]
        height = entry["y2"] - entry["y"]
        elements.append({
            "text": " ".join(entry["words"]),
            "x": entry["x"], "y": entry["y"],
            "width": width, "height": height,
            "center": (entry["x"] + width // 2,
                       entry["y"] + height // 2),
        })
    return elements


# ---------------------------------------------------------------------------
# Pure decision helper (unit-testable without a screen)
# ---------------------------------------------------------------------------

def _normalize(text: str) -> str:
    return re.sub(r"[^\w\s\u0980-\u09FF]", " ", (text or "").lower()).strip()


def _element_center(element: Dict) -> Tuple[int, int]:
    center = element.get("center")
    if center:
        return int(center[0]), int(center[1])
    return (int(element.get("x", 0)) + int(element.get("width", 0)) // 2,
            int(element.get("y", 0)) + int(element.get("height", 0)) // 2)


def _goal_keywords(goal: str) -> List[str]:
    tokens = [t for t in _normalize(goal).split()
              if t not in _COMMAND_WORDS and len(t) > 1]
    return tokens


def _extract_type_text(goal: str) -> Optional[str]:
    quoted = re.search(r"[\"“](.+?)[\"”]|'(.+?)'", goal or "")
    if quoted:
        return (quoted.group(1) or quoted.group(2) or "").strip() or None
    match = re.search(
        r"(?:টাইপ করো|টাইপ|লেখো|লিখো|লিখুন|type|write)\s*[:：]?\s+(.+)$",
        goal or "", flags=re.IGNORECASE)
    if match:
        text = match.group(1).strip().strip("।")
        # "…লেখো আর পাঠাও" — the send part is not message text.
        text = re.split(r"\s+(?:আর|এবং)\s+(?:পাঠাও|সেন্ড|send)\b",
                        text)[0].strip()
        return text or None
    return None


def decide_next_step(goal: str, ocr_elements: List[Dict]) -> Dict:
    """Decide one step toward *goal* from OCR *ocr_elements*.  Pure.

    Returns ``{action, x, y, target_text, text, consequential,
    reason_bn, message}`` where action is ``click`` / ``type`` /
    ``stop``.  ``stop`` always carries a Bengali reason: not found,
    ambiguous, or a refused credential request.  Consequential steps
    are flagged, never silently approved — the caller must confirm.
    """
    def stop(reason: str) -> Dict:
        return {"action": "stop", "x": None, "y": None,
                "target_text": None, "text": None,
                "consequential": False,
                "reason_bn": reason, "message": reason}

    goal = (goal or "").strip()
    if not goal:
        return stop("কী করতে হবে সেটা বুঝতে পারিনি — আবার বলো।")
    if _mentions_secret(goal):
        return stop(
            "পাসওয়ার্ড বা OTP আমি কখনো চাইবো না, লিখবোও না — "
            "ওটা তোমাকেই নিজে দিতে হবে।")
    elements = [e for e in (ocr_elements or []) if e.get("text")]
    if not elements:
        return stop(
            "স্ক্রিনে কোনো লেখা পড়তে পারলাম না (OCR পাওয়া যাচ্ছে না "
            "বা স্ক্রিন খালি) — অনুমান করে ক্লিক করবো না, থামলাম।")

    # Typing goal: find an input-like element, never type blindly.
    type_text = _extract_type_text(goal)
    if type_text is not None:
        if _looks_like_otp(type_text) or _mentions_secret(type_text):
            return stop(
                "এটা OTP/PIN-এর মতো লাগছে — আমি ওসব লিখি না, "
                "তুমি নিজে লেখো।")
        inputs = [e for e in elements
                  if any(hint in _normalize(e["text"])
                         for hint in _INPUT_HINTS)]
        if not inputs:
            return stop(
                "লেখার জায়গাটা (ইনপুট বক্স) স্ক্রিনে খুঁজে পেলাম না — "
                "থামলাম, ভুল জায়গায় লিখবো না।")
        target = inputs[0]
        cx, cy = _element_center(target)
        return {"action": "type", "x": cx, "y": cy,
                "target_text": target["text"], "text": type_text,
                "consequential": is_consequential_text(goal),
                "reason_bn": f"'{target['text']}' বক্সে লিখবো।",
                "message": f"'{target['text']}' বক্সে লিখবো।"}

    # Click goal: match goal keywords against element text.
    keywords = _goal_keywords(goal)
    if not keywords:
        return stop("কোথায় ক্লিক করতে হবে বুঝতে পারিনি — আবার বলো।")
    phrase = " ".join(keywords)
    scored = []
    for element in elements:
        text_norm = _normalize(element["text"])
        if phrase and phrase in text_norm:
            score = 100 + len(phrase)
        else:
            hits = [k for k in keywords if k in text_norm]
            if not hits:
                continue
            score = sum(len(k) for k in hits)
        scored.append((score, element))
    if not scored:
        return stop(
            f"স্ক্রিনে '{phrase}' লেখাটা খুঁজে পেলাম না — "
            "অনুমান করে ক্লিক করবো না, থামলাম।")
    scored.sort(key=lambda pair: pair[0], reverse=True)
    best_score = scored[0][0]
    best = [e for s, e in scored if s == best_score]
    centres = {_element_center(e) for e in best}
    if len(best) > 1 and len(centres) > 1:
        return stop(
            f"স্ক্রিনে '{phrase}' একাধিক জায়গায় আছে — কোনটা ঠিক "
            "নিশ্চিত না হয়ে ক্লিক করবো না, থামলাম।")
    target = best[0]
    cx, cy = _element_center(target)
    consequential = (is_consequential_text(goal)
                     or is_consequential_text(target["text"]))
    return {"action": "click", "x": cx, "y": cy,
            "target_text": target["text"], "text": None,
            "consequential": consequential,
            "reason_bn": f"'{target['text']}'-এ ক্লিক করবো।",
            "message": f"'{target['text']}'-এ ক্লিক করবো।"}


# ---------------------------------------------------------------------------
# ScreenAgent
# ---------------------------------------------------------------------------

class ScreenAgent:
    """Bounded screenshot -> OCR -> decide -> act loop.

    ``confirm_callback(prompt_bn) -> bool`` is required before any
    consequential step; without it such steps stop the run.
    """

    def __init__(self, confirm_callback: Optional[Callable[[str], bool]] = None,
                 max_steps: int = 10, step_delay: float = 0.8):
        self.confirm_callback = confirm_callback
        self.max_steps = max(1, int(max_steps))
        self.step_delay = step_delay

    # -- primitives ---------------------------------------------------------

    def find_text_on_screen(self, query: str) -> Optional[Tuple[int, int]]:
        """Centre (x, y) of the element containing *query*, else None."""
        if not query or _load_pyautogui() is None:
            return None
        query_norm = _normalize(query)
        matches = [e for e in ocr_screen_elements()
                   if query_norm and query_norm in _normalize(e["text"])]
        if len(matches) != 1:
            return None  # missing or ambiguous: never guess
        return _element_center(matches[0])

    def click_text(self, query: str, confirmed: bool = False) -> Dict:
        """Click the unique on-screen element containing *query*."""
        if is_consequential_text(query) and not confirmed:
            return {"ok": False, "blocked": True,
                    "message": (f"'{query}'-এ ক্লিক করাটা গুরুত্বপূর্ণ কাজ — "
                                "আগে তোমার হ্যাঁ শুনতে হবে।")}
        pag = _load_pyautogui()
        if pag is None:
            return {"ok": False, "message": NOT_AVAILABLE_BN}
        point = self.find_text_on_screen(query)
        if point is None:
            return {"ok": False,
                    "message": (f"স্ক্রিনে '{query}' নিশ্চিতভাবে খুঁজে "
                                "পেলাম না — ক্লিক করলাম না।")}
        try:
            pag.click(point[0], point[1])
        except Exception as exc:
            return {"ok": False,
                    "message": f"ক্লিক করতে গিয়ে সমস্যা হলো: {exc}"}
        log_action("click_text", f"target={query!r} at={point}")
        return {"ok": True, "message": f"'{query}'-এ ক্লিক করলাম।"}

    def type_into_focused(self, text: str, confirmed: bool = False) -> Dict:
        """Type *text* into the focused field.  Never presses Enter.

        Typing alone sends nothing, so ordinary text needs no
        confirmation; text that itself reads like a consequential
        command, and anything OTP/PIN/password-like, is refused or
        gated.  Bangla is pasted via the clipboard.
        """
        if _mentions_secret(text) or _looks_like_otp(text):
            return {"ok": False, "blocked": True,
                    "message": ("পাসওয়ার্ড/OTP/PIN আমি লিখি না — "
                                "ওটা তুমি নিজে লেখো।")}
        if is_consequential_text(text) and not confirmed:
            return {"ok": False, "blocked": True,
                    "message": ("এই লেখাটা গুরুত্বপূর্ণ কাজের মতো শোনাচ্ছে — "
                                "আগে তোমার হ্যাঁ শুনতে হবে।")}
        pag = _load_pyautogui()
        if pag is None:
            return {"ok": False, "message": NOT_AVAILABLE_BN}
        try:
            if not _paste_text(pag, text):
                return {"ok": False,
                        "message": ("বাংলা লেখাটা বসাতে পারলাম না "
                                    "(ক্লিপবোর্ড পাওয়া যাচ্ছে না) — "
                                    "নিজে লিখে দাও।")}
        except Exception as exc:
            return {"ok": False,
                    "message": f"লিখতে গিয়ে সমস্যা হলো: {exc}"}
        log_action("type_into_focused", f"chars={len(text)}")
        return {"ok": True, "message": "লিখলাম (এখনো পাঠাইনি)।"}

    # -- goal loop ----------------------------------------------------------

    def run_goal(self, goal_bn: str) -> Dict:
        """Work toward *goal_bn* in at most ``max_steps`` steps.

        Returns ``{ok, message, steps}``.  ``ok`` is only True when a
        step was executed and the goal then looked satisfied; every
        uncertainty, refusal, or missing confirmation stops the run
        with a Bengali explanation.
        """
        goal = (goal_bn or "").strip()
        if _mentions_secret(goal):
            return {"ok": False, "steps": [],
                    "message": ("পাসওয়ার্ড বা OTP আমি কখনো চাইবো না, "
                                "লিখবোও না — ওটা তোমাকেই নিজে দিতে হবে।")}
        pag = _load_pyautogui()
        if pag is None:
            return {"ok": False, "steps": [], "message": NOT_AVAILABLE_BN}

        steps: List[Dict] = []
        seen: Dict[Tuple, int] = {}
        for _ in range(self.max_steps):
            decision = decide_next_step(goal, ocr_screen_elements())
            if decision["action"] == "stop":
                if steps:
                    return {"ok": True, "steps": steps,
                            "message": ("কাজটা করা হয়েছে বলে মনে হচ্ছে — "
                                        "তুমি একবার নিজে দেখে নাও। "
                                        f"({decision['reason_bn']})")}
                return {"ok": False, "steps": steps,
                        "message": decision["reason_bn"]}

            signature = (decision["action"], decision["target_text"],
                         decision["x"], decision["y"])
            seen[signature] = seen.get(signature, 0) + 1
            if seen[signature] > 1:
                # Same step offered again: the click/type already
                # happened; repeating it would loop or double-send.
                return {"ok": bool(steps), "steps": steps,
                        "message": ("কাজটা করা হয়েছে বলে মনে হচ্ছে — "
                                    "একই জায়গায় আবার ক্লিক করলাম না। "
                                    "তুমি একবার নিজে দেখে নাও।")}

            if decision["consequential"]:
                prompt = (f"গুরুত্বপূর্ণ কাজ: {decision['reason_bn']} "
                          f"(লক্ষ্য: {goal}) — করবো?")
                if self.confirm_callback is None or \
                        not self.confirm_callback(prompt):
                    log_action("run_goal_blocked",
                               f"target={decision['target_text']!r}")
                    return {"ok": False, "steps": steps, "blocked": True,
                            "message": ("তোমার হ্যাঁ ছাড়া এই গুরুত্বপূর্ণ "
                                        "কাজটা করবো না — থামলাম।")}

            try:
                if decision["action"] == "click":
                    pag.click(decision["x"], decision["y"])
                elif decision["action"] == "type":
                    pag.click(decision["x"], decision["y"])
                    time.sleep(min(self.step_delay, 0.3))
                    if not _paste_text(pag, decision["text"] or ""):
                        return {"ok": False, "steps": steps,
                                "message": ("লেখাটা বসাতে পারলাম না "
                                            "(ক্লিপবোর্ড পাওয়া যাচ্ছে না) — "
                                            "থামলাম।")}
                    if is_consequential_text(goal):
                        # Confirmed above; only now may Enter be sent.
                        pag.press("enter")
            except Exception as exc:
                return {"ok": False, "steps": steps,
                        "message": f"কাজটা করতে গিয়ে সমস্যা হলো: {exc}"}

            steps.append(decision)
            log_action("run_goal_step",
                       f"action={decision['action']} "
                       f"target={decision['target_text']!r}")
            if decision["action"] == "type":
                return {"ok": True, "steps": steps,
                        "message": ("লেখা হয়েছে"
                                    + (" আর পাঠিয়েও দিয়েছি।"
                                       if is_consequential_text(goal)
                                       else " (পাঠাইনি)।"))}
            if self.step_delay:
                time.sleep(self.step_delay)

        return {"ok": False, "steps": steps,
                "message": (f"{self.max_steps} ধাপের সীমা শেষ — "
                            "কাজটা শেষ হয়েছে কিনা নিশ্চিত না, থামলাম। "
                            "তুমি একবার দেখে নাও।")}
