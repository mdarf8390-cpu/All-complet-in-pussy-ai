"""App/browser messaging for Ayesha — WhatsApp, Messenger, Facebook,
Gmail, YouTube, inside Arafat's *already logged-in* session only.

"WhatsApp-এ ঢুকো, ওকে মেসেজ দাও" — she opens WhatsApp Web, finds
the person, types, and sends.  Hard safety rules:

* She NEVER asks for, types, or stores passwords / OTP.  Logging in
  (including scanning the WhatsApp Web QR code with his phone) is
  done by Arafat himself, once; after that the browser session is
  reused.
* Sending ALWAYS requires the exact recipient + exact message to be
  read back (:func:`confirmation_text`) and an explicit হ্যাঁ/yes
  first.  :func:`send_message` with ``confirmed=False`` opens
  nothing and sends nothing.
* If the recipient cannot be verified on screen by OCR, she stops
  and reports instead of pressing Enter — messaging the wrong
  person is worse than not sending.
* Every step is appended to ``ayesha_actions.log`` (message bodies
  are not logged).

Headless-safe: stdlib only at import time; pyautogui / pytesseract /
PIL / pyperclip are lazy.  Without pyautogui she still opens the
service, copies the message to the clipboard when possible, and
gives Bengali instructions to paste it manually.

Honest limitation: web UIs change and OCR misreads.  A contact saved
under a different spelling than the spoken name will not verify, and
she will stop and ask rather than guess.
"""

from __future__ import annotations

import re
import time
import webbrowser
from typing import Dict, List, Optional
from urllib.parse import quote_plus

__all__ = [
    "SERVICE_URLS",
    "SERVICE_NAMES",
    "parse_message_command",
    "confirmation_text",
    "open_service",
    "send_message",
]

SERVICE_URLS = {
    "whatsapp": "https://web.whatsapp.com",
    "messenger": "https://www.messenger.com",
    "facebook": "https://www.facebook.com",
    "gmail": "https://mail.google.com",
    "youtube": "https://www.youtube.com",
}

SERVICE_NAMES = {
    "whatsapp": "WhatsApp",
    "messenger": "Messenger",
    "facebook": "Facebook",
    "gmail": "Gmail",
    "youtube": "YouTube",
}

_SERVICE_PATTERNS = [
    ("whatsapp", r"whats\s*app|হোয়াটস\s*অ্যাপ|ওয়াটস\s*অ্যাপ|হোয়াটসঅ্যাপ"),
    ("messenger", r"messenger|মেসেঞ্জার"),
    ("gmail", r"gmail|জিমেইল|জি-মেইল"),
    ("youtube", r"you\s*tube|ইউটিউব"),
    ("facebook", r"facebook|ফেসবুক|\bfb\b"),
]

_SEND_VERB_RE = re.compile(
    r"(?:মেসেজ\s*)?(?:পাঠিয়ে\s*দাও|পাঠাও|লেখো|লিখো|লিখুন|বলো|বলুন|"
    r"জানাও|দাও|send|message|text|write|tell)",
    re.IGNORECASE)
_OPEN_VERB_RE = re.compile(
    r"খোলো|খুলো|খুলুন|ঢুকো|ঢোকো|যাও|চালু\s*করো|\bopen\b",
    re.IGNORECASE)
_PLAY_VERB_RE = re.compile(
    r"চালাও|বাজাও|খোঁজো|খুঁজো|দেখাও|\bplay\b|\bsearch\b",
    re.IGNORECASE)

# Pronouns are not a verifiable recipient: "ওকে মেসেজ দাও" must make
# the coordinator ask *who*, never guess.
_PRONOUN_STEMS = {"ও", "তা", "তাঁ", "উনি", "আমা", "তোমা", "আপনা",
                  "যা", "কা", "নিজে", "সবাই", "একে", "তাকে"}
# Words ending in কে that are not "name + কে".
_NOT_RECIPIENT_WORDS = {"থেকে", "দেখে", "রেখে", "শিখে", "লিখে",
                        "বুঝে", "এসে", "গিয়ে", "করে", "হয়ে"}
_NAME_LEAD_STOPWORDS = {"কাল", "আজ", "এখন", "তারপর", "আর", "এবং",
                        "একটা", "মেসেজ", "ইমেইল", "please"}
_LEFTOVER_STOPWORDS = {
    "মেসেজ", "ইমেইল", "email", "message", "দাও", "পাঠাও", "লেখো",
    "লিখো", "খোলো", "খুলো", "ঢুকো", "যাও", "করো", "করে", "আর",
    "এবং", "একটা", "please", "the", "a", "to", "on", "এ", "তে",
}

_SEARCH_PLACEHOLDERS = {
    "whatsapp": ["search or start new chat", "search"],
    "messenger": ["search messenger", "search"],
    "facebook": ["search facebook", "search"],
    "gmail": ["search mail", "search"],
}
_MESSAGE_PLACEHOLDERS = {
    "whatsapp": ["type a message"],
    "messenger": ["aa", "type a message", "message"],
    "facebook": ["aa", "type a message", "message"],
}
# Fixed-ratio fallbacks (fraction of screen size) used ONLY to click
# the search / message box when OCR cannot see its placeholder.
# The recipient result itself is always OCR-verified before sending.
_SEARCH_BOX_RATIO = {
    "whatsapp": (0.17, 0.13),
    "messenger": (0.16, 0.12),
    "facebook": (0.13, 0.05),
    "gmail": (0.45, 0.06),
}
_MESSAGE_BOX_RATIO = {
    "whatsapp": (0.55, 0.95),
    "messenger": (0.60, 0.95),
    "facebook": (0.60, 0.95),
}


# ---------------------------------------------------------------------------
# Lazy platform helpers (patch points for tests)
# ---------------------------------------------------------------------------

def _screen_agent():
    try:
        from . import screen_agent
    except Exception:
        from automation import screen_agent  # type: ignore
    return screen_agent


def _load_pyautogui():
    return _screen_agent()._load_pyautogui()


def _ocr_screen_elements() -> List[Dict]:
    return _screen_agent().ocr_screen_elements()


def _clipboard_copy(text: str) -> bool:
    return _screen_agent()._clipboard_copy(text)


def _paste_text(pag, text: str) -> bool:
    return _screen_agent()._paste_text(pag, text)


def _log(action: str, detail: str = "") -> None:
    try:
        _screen_agent().log_action(action, detail)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def _detect_service(text: str) -> Optional[str]:
    lowered = text.lower()
    for service, pattern in _SERVICE_PATTERNS:
        if re.search(pattern, lowered):
            return service
    # A bare "ইমেইল পাঠাও …" is a Gmail send.
    if re.search(r"ইমেইল|\bemail\b", lowered) and \
            _SEND_VERB_RE.search(text):
        return "gmail"
    return None


def _strip_service_mention(text: str, service: str) -> str:
    pattern = dict(_SERVICE_PATTERNS)[service]
    # Also swallow a glued locative: "WhatsApp-এ", "হোয়াটসঅ্যাপে"
    # (ে vowel sign), "মেসেঞ্জারে" (রে).
    text = re.sub(r"(?:" + pattern + r")\s*-?\s*(?:এতে|তে|রে|এ|য়|ে)?",
                  " ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip(" ,-")


def _extract_recipient(working: str):
    """Return (recipient|None, working_without_recipient)."""
    # English: "to Rahim", "message Rahim", "tell Rahim".
    match = re.search(
        r"\b(?:to|message|text|tell)\s+([A-Z][a-zA-Z]+)\b", working)
    if match:
        return match.group(1), (working[:match.start()] + " " +
                                working[match.end():]).strip()

    tokens = working.split()
    for index, token in enumerate(tokens):
        clean = token.strip(",;:।")
        if clean == "কে" and index > 0:
            stem = tokens[index - 1].strip(",;:।")
            if stem and stem not in _PRONOUN_STEMS:
                rest = tokens[:index - 1] + tokens[index + 1:]
                return stem, " ".join(rest)
            return None, " ".join(tokens[:index] + tokens[index + 1:])
        if clean.endswith("কে") and len(clean) > 2 and \
                clean not in _NOT_RECIPIENT_WORDS:
            stem = clean[:-2]
            if stem in _PRONOUN_STEMS:
                rest = tokens[:index] + tokens[index + 1:]
                return None, " ".join(rest)
            recipient = stem
            start = index
            # "রহিম উদ্দিনকে …" at the start: two-word name.
            if index == 1 and tokens[0].strip(",;:।") \
                    not in _NAME_LEAD_STOPWORDS:
                recipient = tokens[0].strip(",;:।") + " " + stem
                start = 0
            rest = tokens[:start] + tokens[index + 1:]
            return recipient, " ".join(rest)
    return None, working


def _clean_message(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    saying = re.search(r"\bsaying\s+(.+)$", text, flags=re.IGNORECASE)
    if saying:
        text = saying.group(1)
    text = text.strip(" \t,;:।-")
    text = re.sub(r"^(?:যে|মেসেজটা|মেসেজ|ইমেইলটা|ইমেইল|"
                  r"a\s+message|message|an\s+email|email|on)\s+", "",
                  text, flags=re.IGNORECASE)
    text = text.strip(" \t,;:।-")
    if not text or text.lower() in _LEFTOVER_STOPWORDS:
        return None
    return text


def parse_message_command(text: str) -> Optional[Dict]:
    """Parse a Bangla/English messaging command, or return None.

    Returns ``{service, recipient, message, description_bn,
    consequential}``.  Missing recipient/message come back as None
    (still a dict) so the coordinator can ask for them.  Opening a
    service and YouTube play/search are ``consequential=False``;
    sending a message/email is always ``consequential=True``.
    """
    if not text or not text.strip():
        return None
    original = text.strip()
    service = _detect_service(original)
    if service is None:
        return None
    name = SERVICE_NAMES[service]

    working = original
    message = None

    quoted = re.search(r"[\"“](.+?)[\"”]|'(.+?)'", working)
    if quoted:
        message = _clean_message(quoted.group(1) or quoted.group(2))
        working = (working[:quoted.start()] + " " +
                   working[quoted.end():]).strip()

    if message is None and ":" in working:
        before, _, after = working.partition(":")
        if after.strip() and (_SEND_VERB_RE.search(before)
                               or "কে" in before):
            message = _clean_message(after)
            working = before.strip()

    working = _strip_service_mention(working, service)
    recipient, working = _extract_recipient(working)

    has_send_verb = bool(_SEND_VERB_RE.search(working)) or \
        bool(re.search(r"মেসেজ|ইমেইল", original))
    has_open_verb = bool(_OPEN_VERB_RE.search(original))
    has_play_verb = bool(_PLAY_VERB_RE.search(original))

    if message is None:
        verb = _SEND_VERB_RE.search(working)
        if verb and verb.end() < len(working):
            message = _clean_message(working[verb.end():])
        if message is None:
            leftover = [t.strip(",;:।") for t in working.split()
                        if t.strip(",;:।").lower()
                        not in _LEFTOVER_STOPWORDS]
            leftover = [t for t in leftover
                        if not _PLAY_VERB_RE.fullmatch(t)
                        and not _OPEN_VERB_RE.fullmatch(t)]
            if leftover:
                message = _clean_message(" ".join(leftover))

    # Decide intent.  A send verb / named recipient beats "ঢুকো":
    # "WhatsApp-এ ঢুকো, ওকে মেসেজ দাও" is a send with unknown person.
    if service == "youtube" and recipient is None and \
            (has_play_verb or not has_send_verb):
        query = message
        return {"service": service, "recipient": None,
                "message": query,
                "description_bn": (f"YouTube-এ {query} চালানো"
                                   if query else "YouTube খোলা"),
                "consequential": False}
    if recipient is None and not has_send_verb and \
            (has_open_verb or message is None):
        return {"service": service, "recipient": None,
                "message": None,
                "description_bn": f"{name} খোলা",
                "consequential": False}

    description = f"{name}-এ {recipient + 'কে' if recipient else 'কাউকে'} " \
                  f"{'ইমেইল' if service == 'gmail' else 'মেসেজ'} পাঠানো"
    return {"service": service, "recipient": recipient,
            "message": message, "description_bn": description,
            "consequential": True}


def confirmation_text(cmd: Dict) -> str:
    """Exact Bengali readback the user must confirm with হ্যাঁ/yes."""
    if not cmd:
        return "কী পাঠাবো বুঝতে পারিনি — আবার বলো।"
    service = cmd.get("service")
    name = SERVICE_NAMES.get(service, str(service))
    if not cmd.get("consequential"):
        if service == "youtube" and cmd.get("message"):
            return f"আমি YouTube-এ \"{cmd['message']}\" চালাবো — ঠিক আছে?"
        return f"আমি {name} খুলবো — ঠিক আছে?"
    recipient = cmd.get("recipient")
    message = cmd.get("message")
    if not recipient:
        return f"{name}-এ কাকে পাঠাবো সেটা জানি না — নামটা বলো।"
    if not message:
        return f"{name}-এ {recipient}কে কী পাঠাবো সেটা বলো।"
    kind = "ইমেইলটা" if service == "gmail" else "মেসেজটা"
    return (f"আমি {name}-এ {recipient}কে এই {kind} পাঠাবো: "
            f"\"{message}\" — পাঠাবো?")


# ---------------------------------------------------------------------------
# Opening services
# ---------------------------------------------------------------------------

def open_service(service: str) -> Dict:
    """Open *service* in the default browser (existing login reused)."""
    url = SERVICE_URLS.get(service)
    if url is None:
        return {"ok": False,
                "message": f"'{service}' নামে কোনো সার্ভিস চিনি না।"}
    try:
        opened = webbrowser.open(url)
    except Exception as exc:
        return {"ok": False,
                "message": f"{SERVICE_NAMES[service]} খুলতে পারলাম না: {exc}"}
    if not opened:
        return {"ok": False,
                "message": (f"{SERVICE_NAMES[service]} খুলতে পারলাম না — "
                            "ডিফল্ট ব্রাউজার পাওয়া যাচ্ছে না।")}
    _log("open_service", f"service={service}")
    note = ""
    if service == "whatsapp":
        note = (" (ডেস্কটপ WhatsApp অ্যাপ থাকলে সেটাও ব্যবহার করা যায়; "
                "প্রথমবার QR কোডটা তোমাকেই ফোন দিয়ে স্ক্যান করতে হবে — "
                "আমি পাসওয়ার্ড/OTP কখনো চাইবো না।)")
    return {"ok": True,
            "message": f"{SERVICE_NAMES[service]} খুললাম।{note}"}


# ---------------------------------------------------------------------------
# Sending (confirmation-gated, recipient-verified)
# ---------------------------------------------------------------------------

def _find_element(elements: List[Dict], needles: List[str]) -> Optional[Dict]:
    for needle in needles:
        needle_norm = needle.lower()
        for element in elements:
            if needle_norm in (element.get("text") or "").lower():
                return element
    return None


def _element_center(element: Dict):
    center = element.get("center")
    if center:
        return int(center[0]), int(center[1])
    return (int(element.get("x", 0)) + int(element.get("width", 0)) // 2,
            int(element.get("y", 0)) + int(element.get("height", 0)) // 2)


def _click_ratio(pag, ratio) -> None:
    width, height = pag.size()
    pag.click(int(width * ratio[0]), int(height * ratio[1]))


def _manual_fallback(cmd: Dict, reason_bn: str) -> Dict:
    """No UI automation: open the service, clipboard the message."""
    opened = open_service(cmd["service"])
    copied = bool(cmd.get("message")) and _clipboard_copy(cmd["message"])
    _log("send_manual_fallback",
         f"service={cmd['service']} recipient={cmd.get('recipient')!r} "
         f"clipboard={copied}")
    paste_hint = ("মেসেজটা ক্লিপবোর্ডে কপি করে দিয়েছি — "
                  f"{cmd['recipient']}র চ্যাট খুলে Ctrl+V দিয়ে বসিয়ে "
                  "Enter চাপো।" if copied else
                  f"{cmd['recipient']}র চ্যাট খুলে এই মেসেজটা নিজে লিখে "
                  f"পাঠাও: \"{cmd['message']}\"")
    return {"ok": False, "sent": False, "manual": True,
            "message": f"{reason_bn} {opened['message']} {paste_hint}"}


def send_message(cmd: Dict, confirmed: bool = False,
                 wait_seconds: float = 5.0) -> Dict:
    """Send *cmd*'s message — only after explicit confirmation.

    ``confirmed=False`` blocks everything: nothing is opened, typed,
    or sent.  When confirmed, the recipient must be OCR-verified on
    screen before the message is typed and Enter pressed; any
    uncertainty stops the send with a Bengali report.  Returns
    ``{ok, message, blocked?, sent?, manual?}``.
    """
    if not cmd or cmd.get("service") not in SERVICE_URLS:
        return {"ok": False, "blocked": True,
                "message": "কোন সার্ভিসে পাঠাবো বুঝতে পারিনি — আবার বলো।"}
    service = cmd["service"]
    name = SERVICE_NAMES[service]

    if not cmd.get("consequential"):
        # Open / YouTube search: nothing is sent to anyone.
        if service == "youtube" and cmd.get("message"):
            # v2.5: search নয়, প্রথম ফলাফল সরাসরি বাজাই
            try:
                from automation.youtube_play import play_url
            except Exception:
                from youtube_play import play_url  # type: ignore
            url = play_url(cmd["message"])
            try:
                webbrowser.open(url)
            except Exception as exc:
                return {"ok": False,
                        "message": f"YouTube খুলতে পারলাম না: {exc}"}
            _log("youtube_search", f"query={cmd['message']!r}")
            return {"ok": True,
                    "message": f"YouTube-এ \"{cmd['message']}\" চালিয়ে দিলাম।"}
        return open_service(service)

    if not confirmed:
        _log("send_blocked_unconfirmed",
             f"service={service} recipient={cmd.get('recipient')!r}")
        return {"ok": False, "blocked": True, "sent": False,
                "message": confirmation_text(cmd)}
    if not cmd.get("recipient") or not cmd.get("message"):
        return {"ok": False, "blocked": True, "sent": False,
                "message": confirmation_text(cmd)}
    recipient = cmd["recipient"]
    message = cmd["message"]

    pag = _load_pyautogui()
    if pag is None:
        return _manual_fallback(
            cmd,
            "স্ক্রিন অটোমেশন পাওয়া যাচ্ছে না (pyautogui/ডিসপ্লে নেই), "
            "তাই নিজে পাঠাতে হবে।")

    try:
        opened = open_service(service)
        if not opened["ok"]:
            return {"ok": False, "sent": False, "message": opened["message"]}
        _log("send_step", f"service={service} step=open")
        if wait_seconds:
            time.sleep(wait_seconds)

        if service == "gmail":
            return _send_gmail(pag, cmd, wait_seconds)
        return _send_chat(pag, cmd, wait_seconds)
    except Exception as exc:
        _log("send_error", f"service={service} error={exc!r}")
        return {"ok": False, "sent": False,
                "message": (f"{name}-এ পাঠাতে গিয়ে সমস্যা হলো: {exc} — "
                            "মেসেজটা গেছে কিনা নিজে একবার দেখে নাও।")}


def _send_chat(pag, cmd: Dict, wait_seconds: float) -> Dict:
    service, recipient, message = cmd["service"], cmd["recipient"], cmd["message"]
    name = SERVICE_NAMES[service]
    settle = min(wait_seconds, 2.0) if wait_seconds else 0

    # 1) Search box: OCR placeholder first, fixed-ratio fallback.
    elements = _ocr_screen_elements()
    search_box = _find_element(elements, _SEARCH_PLACEHOLDERS.get(service, []))
    if search_box is not None:
        cx, cy = _element_center(search_box)
        pag.click(cx, cy)
        _log("send_step", f"service={service} step=search_box_ocr")
    else:
        _click_ratio(pag, _SEARCH_BOX_RATIO[service])
        _log("send_step", f"service={service} step=search_box_ratio")
    if settle:
        time.sleep(settle)

    # 2) Type the recipient name (paste, so Bangla works).
    if not _paste_text(pag, recipient):
        return {"ok": False, "sent": False,
                "message": (f"{name}-এ নামটা বসাতে পারলাম না "
                            "(ক্লিপবোর্ড পাওয়া যাচ্ছে না) — পাঠালাম না।")}
    _log("send_step", f"service={service} step=typed_recipient "
                      f"recipient={recipient!r}")
    if settle:
        time.sleep(settle)

    # 3) Verify the recipient on screen.  No verification, no send.
    elements = _ocr_screen_elements()
    matches = [e for e in elements
               if recipient.lower() in (e.get("text") or "").lower()]
    if not matches:
        _log("send_aborted_unverified",
             f"service={service} recipient={recipient!r}")
        return {"ok": False, "sent": False, "blocked": True,
                "message": (f"{name}-এ '{recipient}' নামটা স্ক্রিনে নিশ্চিত "
                            "করতে পারলাম না (নামটা হয়তো অন্যভাবে সেভ "
                            "করা, বা লগইন করা নেই) — ভুল মানুষকে পাঠানোর "
                            "ঝুঁকি নেবো না, তাই পাঠালাম না। চ্যাটটা নিজে "
                            "খুলে দিলে আবার বলো।")}
    # Prefer a result below the search box; click the first verified hit.
    target = matches[0]
    cx, cy = _element_center(target)
    pag.click(cx, cy)
    _log("send_step", f"service={service} step=clicked_recipient "
                      f"recipient={recipient!r}")
    if settle:
        time.sleep(settle)

    # 4) Re-verify the chat header still shows the recipient.
    elements = _ocr_screen_elements()
    if elements and not any(
            recipient.lower() in (e.get("text") or "").lower()
            for e in elements):
        _log("send_aborted_header_mismatch",
             f"service={service} recipient={recipient!r}")
        return {"ok": False, "sent": False, "blocked": True,
                "message": (f"চ্যাট খোলার পর '{recipient}' নামটা আর "
                            "দেখতে পেলাম না — নিশ্চিত না হয়ে পাঠাবো না, "
                            "থামলাম।")}

    # 5) Message box, type the message, only then Enter.
    message_box = _find_element(elements,
                                _MESSAGE_PLACEHOLDERS.get(service, []))
    if message_box is not None:
        cx, cy = _element_center(message_box)
        pag.click(cx, cy)
    else:
        _click_ratio(pag, _MESSAGE_BOX_RATIO[service])
    if not _paste_text(pag, message):
        return {"ok": False, "sent": False,
                "message": ("মেসেজটা বসাতে পারলাম না (ক্লিপবোর্ড পাওয়া "
                            "যাচ্ছে না) — Enter চাপলাম না, পাঠানো হয়নি।")}
    _log("send_step", f"service={service} step=typed_message "
                      f"chars={len(message)}")
    pag.press("enter")
    _log("send_done", f"service={service} recipient={recipient!r}")
    return {"ok": True, "sent": True,
            "message": f"{name}-এ {recipient}কে মেসেজটা পাঠিয়ে দিলাম।"}


def _send_gmail(pag, cmd: Dict, wait_seconds: float) -> Dict:
    recipient, message = cmd["recipient"], cmd["message"]
    settle = min(wait_seconds, 2.0) if wait_seconds else 0

    # A spoken name ("স্যার") is not an email address.  Never guess
    # one: stop and ask for the address / manual check.
    if "@" not in recipient:
        _log("send_aborted_gmail_no_address", f"recipient={recipient!r}")
        copied = _clipboard_copy(message)
        return {"ok": False, "sent": False, "blocked": True,
                "message": (f"'{recipient}'-এর ইমেইল ঠিকানা জানি না — "
                            "অনুমান করে ইমেইল পাঠাবো না। ঠিকানাটা বললে "
                            "পাঠাবো"
                            + ("; মেসেজটা ক্লিপবোর্ডে কপি করে দিয়েছি।"
                               if copied else "।"))}

    elements = _ocr_screen_elements()
    compose = _find_element(elements, ["compose"])
    if compose is None:
        return {"ok": False, "sent": False, "blocked": True,
                "message": ("Gmail-এ Compose বাটনটা খুঁজে পেলাম না "
                            "(লগইন করা আছে তো?) — পাঠালাম না।")}
    cx, cy = _element_center(compose)
    pag.click(cx, cy)
    _log("send_step", "service=gmail step=compose")
    if settle:
        time.sleep(settle)
    if not _paste_text(pag, recipient):
        return {"ok": False, "sent": False,
                "message": "ঠিকানাটা বসাতে পারলাম না — পাঠালাম না।"}
    pag.press("tab")   # confirm recipient chip
    pag.press("tab")   # subject (left empty; body carries the text)
    pag.press("tab")   # body
    if not _paste_text(pag, message):
        return {"ok": False, "sent": False,
                "message": "মেসেজটা বসাতে পারলাম না — পাঠালাম না।"}
    _log("send_step", f"service=gmail step=typed chars={len(message)}")

    # Verify the exact address is on screen before Ctrl+Enter.
    elements = _ocr_screen_elements()
    if not any(recipient.lower() in (e.get("text") or "").lower()
               for e in elements):
        _log("send_aborted_gmail_unverified", f"recipient={recipient!r}")
        return {"ok": False, "sent": False, "blocked": True,
                "message": (f"স্ক্রিনে '{recipient}' ঠিকানাটা নিশ্চিত "
                            "করতে পারলাম না — ইমেইলটা লেখা আছে, কিন্তু "
                            "পাঠালাম না। নিজে দেখে Send চাপো।")}
    pag.hotkey("ctrl", "enter")
    _log("send_done", f"service=gmail recipient={recipient!r}")
    return {"ok": True, "sent": True,
            "message": f"Gmail-এ {recipient}কে ইমেইলটা পাঠিয়ে দিলাম।"}
