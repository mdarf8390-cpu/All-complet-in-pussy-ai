"""First-class browser-control intents for Ayesha (Bangla + English).

Arafat sits at his computer and talks; Ayesha drives the browser:

    "Chrome খোলো"                          -> open_browser
    "এটা search দাও: বাংলাদেশের রাজধানী"   -> search (Google)
    "ইউটিউবে লালন গান চালাও"               -> youtube_search
    "নিচে স্ক্রল করো" / "পেজটা পড়ে শোনাও"   -> scroll_down / read_page
    "Chrome খোলো তারপর ইউটিউবে গান খুঁজো"   -> a 2-step sequence

Contract used by the coordinator (same shape as ``automation.pc_commands``):

    steps = parse_sequence(text)            # [] if not multi-step
    if steps:
        result = execute_sequence(steps, confirmed=..., status_callback=speak)
    else:
        cmd = parse_browser_command(text)   # dict or None (not browser)
        if cmd and cmd["consequential"]:    # e.g. close_tab
            speak(cmd["description_bn"] + " করবো?")   # wait for হ্যাঁ/yes
        result = execute_browser_command(cmd, confirmed=..., status_callback=speak)

    cmd    = {"action", "params", "description_bn", "consequential", "raw_text"}
    result = {"ok": bool, "message": str (Bangla, speakable),
              "blocked": bool (only when confirmation is missing),
              "needs_input": bool (only when e.g. the search query is missing)}

Notes for the coordinator:
  * Bare "এটা search দাও" parses as ``search`` with ``params["query"] is None``
    (same for bare "ইউটিউবে খুঁজো" / "ক্লিক করো" -> target None): ask Arafat
    what to search/click, fill the param in, then execute.  Executing with a
    missing query/target does nothing and returns ``needs_input=True``.
  * ``status_callback(bangla_text)`` is called once per executed step, BEFORE
    the step runs, with a brief present-tense line ("ক্রোম খুলছি…") meant for
    TTS.  It is not called for a blocked/needs-input step.
  * A consequential command (``close_tab``) executed with
    ``confirmed=False`` does nothing and returns ``blocked=True`` -- even if
    the caller hand-built the dict without the flag.
  * In a sequence, steps that are not browser commands are kept as
    ``{"action": "unknown", "params": {"text": ...}}`` so the coordinator can
    route them itself; ``execute_sequence`` falls back to
    ``automation.pc_commands`` for such steps.  A sequence is only returned
    when at least one step is a browser command, so ordinary chat containing
    "তারপর" is never hijacked.
  * If a sequence contains a consequential step, ask for confirmation for the
    whole sequence up front (check ``any(s["consequential"] for s in steps)``);
    otherwise earlier steps run and execution stops at the blocked step.

Stdlib only; ``pyautogui`` (hotkeys/clicks) and OCR (``pytesseract`` +
``Pillow`` + the Tesseract binary) are imported lazily.  Importable headless
on Linux.  Search/site/YouTube opening works without pyautogui (URL launch);
tab/nav/scroll/zoom need it and degrade with a clear Bangla message.
Hotkey actions assume the browser window is focused.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import time
import webbrowser
from pathlib import Path
from urllib.parse import quote_plus

__all__ = [
    "ACTIONS",
    "parse_browser_command",
    "execute_browser_command",
    "parse_sequence",
    "execute_sequence",
]

# ---------------------------------------------------------------------------
# Action catalogue: name -> {description_bn, consequential, example}
# ---------------------------------------------------------------------------
ACTIONS: dict[str, dict] = {
    "open_browser":   {"description_bn": "ব্রাউজার খোলা", "consequential": False, "example": "Chrome খোলো / ক্রোম খোলো"},
    "search":         {"description_bn": "গুগলে সার্চ করা", "consequential": False, "example": "এটা search দাও: বাংলাদেশের রাজধানী / গুগলে আবহাওয়া খুঁজো"},
    "youtube_search": {"description_bn": "ইউটিউবে খোঁজা/চালানো", "consequential": False, "example": "ইউটিউবে লালন গান চালাও"},
    "open_site":      {"description_bn": "ওয়েবসাইট খোলা", "consequential": False, "example": "Facebook খোলো / example.com খোলো"},
    "new_tab":        {"description_bn": "নতুন ট্যাব খোলা", "consequential": False, "example": "নতুন ট্যাব খোলো"},
    "close_tab":      {"description_bn": "ট্যাব বন্ধ করা (সেভ না করা কাজ হারাতে পারে)", "consequential": True, "example": "ট্যাব বন্ধ করো"},
    "back":           {"description_bn": "আগের পেজে ফেরা", "consequential": False, "example": "পেছনে যাও"},
    "forward":        {"description_bn": "পরের পেজে যাওয়া", "consequential": False, "example": "পরের পেজে যাও / go forward"},
    "reload":         {"description_bn": "পেজ রিলোড করা", "consequential": False, "example": "পেজটা রিফ্রেশ করো"},
    "scroll_down":    {"description_bn": "নিচে স্ক্রল করা", "consequential": False, "example": "নিচে স্ক্রল করো"},
    "scroll_up":      {"description_bn": "উপরে স্ক্রল করা", "consequential": False, "example": "উপরে স্ক্রল করো"},
    "scroll_top":     {"description_bn": "পেজের একদম উপরে যাওয়া", "consequential": False, "example": "একদম উপরে যাও"},
    "click_link":     {"description_bn": "স্ক্রিনে লেখা খুঁজে ক্লিক করা", "consequential": False, "example": "সাইন ইন লিংকে ক্লিক করো"},
    "read_page":      {"description_bn": "পেজের লেখা পড়ে শোনানো", "consequential": False, "example": "পেজটা পড়ে শোনাও"},
    "zoom_in":        {"description_bn": "পেজ বড় করা (জুম ইন)", "consequential": False, "example": "জুম ইন করো"},
    "zoom_out":       {"description_bn": "পেজ ছোট করা (জুম আউট)", "consequential": False, "example": "জুম আউট করো"},
    "bookmark_page":  {"description_bn": "পেজ বুকমার্ক করা", "consequential": False, "example": "পেজটা বুকমার্ক করো"},
    "history":        {"description_bn": "ব্রাউজিং হিস্টোরি খোলা", "consequential": False, "example": "হিস্টোরি খোলো"},
    "downloads":      {"description_bn": "ডাউনলোডের তালিকা খোলা", "consequential": False, "example": "ডাউনলোডস দেখাও"},
}

_CONSEQUENTIAL = {name for name, meta in ACTIONS.items() if meta["consequential"]}

_BROWSER_ALIASES: dict[str, str] = {
    "chrome": "chrome", "google chrome": "chrome", "ক্রোম": "chrome",
    "edge": "edge", "microsoft edge": "edge", "এজ": "edge",
    "firefox": "firefox", "ফায়ারফক্স": "firefox",
    "brave": "brave", "ব্রেভ": "brave",
    "browser": "default", "ব্রাউজার": "default", "ইন্টারনেট": "default",
}
_BROWSER_DISPLAY = {
    "chrome": "Chrome", "edge": "Edge", "firefox": "Firefox",
    "brave": "Brave", "default": "ব্রাউজার",
}

# alias -> (display name, url).  WhatsApp opens WhatsApp Web (browser intent);
# the desktop app stays with pc_commands' open_app.
_SITE_ALIASES: dict[str, tuple[str, str]] = {
    "facebook": ("Facebook", "https://www.facebook.com"),
    "ফেসবুক": ("Facebook", "https://www.facebook.com"),
    "youtube": ("YouTube", "https://www.youtube.com"),
    "ইউটিউব": ("YouTube", "https://www.youtube.com"),
    "gmail": ("Gmail", "https://mail.google.com"),
    "জিমেইল": ("Gmail", "https://mail.google.com"),
    "whatsapp": ("WhatsApp Web", "https://web.whatsapp.com"),
    "হোয়াটসঅ্যাপ": ("WhatsApp Web", "https://web.whatsapp.com"),
    "github": ("GitHub", "https://github.com"),
    "গিটহাব": ("GitHub", "https://github.com"),
    "google": ("Google", "https://www.google.com"),
    "গুগল": ("Google", "https://www.google.com"),
    "instagram": ("Instagram", "https://www.instagram.com"),
    "ইনস্টাগ্রাম": ("Instagram", "https://www.instagram.com"),
    "twitter": ("X (Twitter)", "https://x.com"),
    "টুইটার": ("X (Twitter)", "https://x.com"),
    "chatgpt": ("ChatGPT", "https://chatgpt.com"),
    "চ্যাটজিপিটি": ("ChatGPT", "https://chatgpt.com"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com"),
    "লিংকডইন": ("LinkedIn", "https://www.linkedin.com"),
    "netflix": ("Netflix", "https://www.netflix.com"),
    "নেটফ্লিক্স": ("Netflix", "https://www.netflix.com"),
    "daraz": ("Daraz", "https://www.daraz.com.bd"),
    "দারাজ": ("Daraz", "https://www.daraz.com.bd"),
    "wikipedia": ("Wikipedia", "https://bn.wikipedia.org"),
    "উইকিপিডিয়া": ("Wikipedia", "https://bn.wikipedia.org"),
    "prothom alo": ("প্রথম আলো", "https://www.prothomalo.com"),
    "প্রথম আলো": ("প্রথম আলো", "https://www.prothomalo.com"),
    "stackoverflow": ("Stack Overflow", "https://stackoverflow.com"),
}

_OPEN_VERB = (r"(?:খোলো|খুলো|খোল|খুলুন|খুলে\s+দাও|চালু\s+করো|ওপেন\s+করো|"
              r"open\s+করো|kholo|khulo|open)")
_SEARCH_VERB = (r"(?:খুঁজো|খোঁজো|খুঁজুন|খোঁজ|খুঁজে\s+দাও|খুঁজে\s+দেখো|"
                r"search\s+করো|সার্চ\s+করো|search\s+দাও|সার্চ\s+দাও|khujo|khojo)")
_PLAY_VERB = (r"(?:চালাও|চালা|চালিয়ে\s+দাও|প্লে\s+করো|play\s+করো|শোনাও|দেখাও|chalao)")
_TAIL = r"(?:\s+(?:তো|প্লিজ|please))?\s*$"
_PRONOUNS = {"এটা", "এইটা", "এটি", "ওটা", "ওইটা", "eta", "eita", "that", "it", "this"}
_DOMAIN_RE = re.compile(
    r"^(?:https?://)?((?:[a-z0-9-]+\.)+(?:com|net|org|io|dev|ai|co|bd|"
    r"info|me|tv|app|site|online|xyz|gov|edu)(?:\.[a-z]{2})?)"
    r"(/[^\s]*)?$", re.I)


def _make(action: str, params: dict, description_bn: str, raw_text: str) -> dict:
    return {
        "action": action,
        "params": params,
        "description_bn": description_bn,
        "consequential": action in _CONSEQUENTIAL,
        "raw_text": raw_text,
    }


def _clean_query(query: str | None) -> str | None:
    """Trim a spoken query; pronouns/filler alone mean 'no query yet'."""
    if not query:
        return None
    q = query.strip(" \t\"'“”‘’")
    q = re.sub(r"^(?:আমাকে|একটু)\s+", "", q, flags=re.I)
    q = re.sub(r"\s+(?:তো|প্লিজ|please)$", "", q, flags=re.I).strip()
    if not q or q.lower() in _PRONOUNS:
        return None
    # "এটা বাংলাদেশের রাজধানী" -- drop a leading pronoun, keep the rest.
    parts = q.split(None, 1)
    if len(parts) == 2 and parts[0].lower() in _PRONOUNS:
        q = parts[1].strip()
    return q or None


def _normalize(text: str) -> str:
    t = re.sub(r"\s+", " ", text.strip())
    t = re.sub(r"^(?:এই\s+)?(?:আয়েশা|ayesha)\s*[,ঃ:]*\s+", "", t, flags=re.I)
    t = t.rstrip("।.!?").strip()
    return t


# "ক্রোমে ফেসবুক খোলো" / "chrome-এ গুগলে খুঁজো ..." -- locative browser prefix.
_BROWSER_PREFIX_RE = re.compile(
    r"^(ক্রোমে|ক্রোম-এ|chrome-এ|chrome\s+এ|chrome-e|chrome\s+e|chrome\s+দিয়ে|ক্রোম\s+দিয়ে|"
    r"এজে|edge-এ|edge\s+এ|firefox-এ|firefox\s+এ|ফায়ারফক্সে|brave-এ|brave\s+এ)\s+(.+)$",
    re.I)


def _browser_from_prefix(prefix: str) -> str:
    p = prefix.lower()
    if "ক্রোম" in p or "chrome" in p:
        return "chrome"
    if "এজ" in p or "edge" in p:
        return "edge"
    if "ফায়ারফক্স" in p or "firefox" in p:
        return "firefox"
    return "brave"


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def parse_browser_command(text) -> dict | None:
    """Parse one spoken browser command, or return None if it isn't one.

    A multi-step utterance (with তারপর / and then / a comma joining two
    browser commands) returns None here -- use :func:`parse_sequence` first,
    so no step is ever silently dropped.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    if parse_sequence(text):
        return None
    return _parse_single(text)


def _parse_single(text: str) -> dict | None:
    raw = text.strip()
    t = _normalize(text)
    if not t:
        return None

    browser = None
    m = _BROWSER_PREFIX_RE.match(t)
    if m:
        browser = _browser_from_prefix(m.group(1))
        t = m.group(2).strip()

    cmd = (
        _parse_read_page(t, raw)
        or _parse_click(t, raw)
        or _parse_tab_nav(t, raw)
        or _parse_scroll_zoom(t, raw)
        or _parse_open_browser(t, raw)
        or _parse_youtube(t, raw)
        or _parse_search(t, raw)
        or _parse_open_site(t, raw)
    )
    if cmd is not None and browser is not None \
            and not cmd["params"].get("browser"):
        cmd["params"]["browser"] = browser
    return cmd


def _parse_read_page(t: str, raw: str) -> dict | None:
    patterns = [
        r"(?:পেজ|page|স্ক্রিন).{0,12}(?:পড়ে\s+শোনাও|পড়ো|পড়ে\s+দেখাও|read)",
        r"^read\s+(?:this\s+|the\s+)?page$",
        r"^(?:এই\s+)?(?:পেজে|পেজটাতে|স্ক্রিনে)\s+কী\s+(?:লেখা\s+)?আছে(?:\s+(?:পড়ো|বলো|শোনাও))?$",
        r"^(?:পড়ে\s+শোনাও|pore\s+shonao)$",
        r"page\s*টা?\s+pore\s+shonao",
    ]
    if any(re.search(p, t, re.I) for p in patterns):
        return _make("read_page", {}, "পেজের লেখা পড়ে শোনানো", raw)
    return None


def _parse_click(t: str, raw: str) -> dict | None:
    if re.fullmatch(r"(?:ক্লিক\s+করো|click\s+করো|click)", t, re.I):
        return _make("click_link", {"target": None},
                     "স্ক্রিনে কিছুতে ক্লিক করা (কীতে ক্লিক করবো জানতে হবে)", raw)
    m = (re.fullmatch(r"(.+?)\s*(?:লিংকে|লিংকটাতে|লিংকটা|link-এ|link\s+এ|বাটনে|button-এ)"
                      r"\s*(?:ক্লিক\s+করো|ক্লিক\s+কর|click\s+করো|টিপ\s+দাও|চাপ\s+দাও)", t, re.I)
         or re.fullmatch(r"(.+?)(?:-এ|তে|\s+এ)\s+ক্লিক\s+করো", t, re.I)
         or re.fullmatch(r"click\s+(?:on\s+)?(.+)", t, re.I)
         or re.fullmatch(r"(.+?)\s+click\s+করো", t, re.I))
    if m:
        target = _clean_query(m.group(1))
        if target:
            target = re.sub(r"^(?:ওই|সেই)\s+", "", target)
            return _make("click_link", {"target": target},
                         f"স্ক্রিনে '{target}' লেখাটায় ক্লিক করা", raw)
    return None


def _parse_tab_nav(t: str, raw: str) -> dict | None:
    checks: list[tuple[str, list[str], str]] = [
        ("new_tab", [
            r"^(?:নতুন|আরেকটা|আরো\s+একটা)\s+ট্যাব\s*(?:খোলো|খুলো|খোল|নাও|open\s+করো|kholo)?" + _TAIL,
            r"^ট্যাব\s+খোলো" + _TAIL,
            r"^open\s+(?:a\s+)?new\s+tab$",
            r"^new\s+tab$",
            r"^notun\s+tab\s+(?:kholo|khulo)$",
        ], "নতুন ট্যাব খোলা"),
        ("close_tab", [
            r"^(?:এই\s+)?ট্যাব(?:টা|টি)?\s*(?:বন্ধ\s+করো|বন্ধ\s+করে\s+দাও|বন্ধ|কেটে\s+দাও|close\s+করো)" + _TAIL,
            r"^close\s+(?:this\s+|the\s+)?tab$",
            r"^tab\s+bondho\s+koro$",
        ], "ট্যাব বন্ধ করা (সেভ না করা কাজ হারাতে পারে)"),
        ("history", [
            r"^(?:ব্রাউজিং\s+|ব্রাউজার\s+)?(?:হিস্টোরি|history)(?:\s+(?:খোলো|দেখাও|open|show|তে\s+যাও|পেজ\s+খোলো))?" + _TAIL,
            r"^(?:show|open)\s+(?:browsing\s+)?history$",
        ], "ব্রাউজিং হিস্টোরি খোলা"),
        ("downloads", [
            r"^(?:ডাউনলোডস|ডাউনলোড\s+লিস্ট|ডাউনলোড\s+পেজ|downloads)(?:\s+(?:খোলো|দেখাও|open|show))?" + _TAIL,
            r"^ডাউনলোড\s+করা\s+ফাইল(?:গুলো|গুলা)?\s+দেখাও" + _TAIL,
            r"^(?:show|open)\s+downloads$",
        ], "ডাউনলোডের তালিকা খোলা"),
        ("bookmark_page", [
            r"^(?:এই\s+)?(?:পেজটা|পেজ|page)?\s*বুকমার্ক\s+(?:করো|করে\s+রাখো|করে\s+দাও)" + _TAIL,
            r"^বুকমার্কে\s+(?:রাখো|যোগ\s+করো)" + _TAIL,
            r"^bookmark\s+(?:this\s+page|it|করো)$",
        ], "পেজ বুকমার্ক করা"),
        ("reload", [
            r"^(?:পেজটা|পেজ|page)?\s*(?:রিলোড|রিফ্রেশ|reload|refresh)(?:\s+করো)?" + _TAIL,
            r"^(?:পেজটা\s+)?আবার\s+লোড\s+করো" + _TAIL,
            r"^(?:reload|refresh)\s+(?:the\s+)?page$",
        ], "পেজ রিলোড করা"),
        ("back", [
            r"^(?:পেছনে|পিছনে|pechone|pichone)\s+(?:যাও|যা|ফিরে\s+যাও|jao)" + _TAIL,
            r"^আগের\s+পেজে\s+(?:যাও|ফিরো|ফিরে\s+যাও)" + _TAIL,
            r"^(?:ব্যাক\s+করো|back\s+যাও|back\s+করো)$",
            r"^go\s+back$",
        ], "আগের পেজে ফেরা"),
        ("forward", [
            r"^(?:পরের|সামনের)\s+পেজে\s+যাও" + _TAIL,
            r"^(?:সামনে|shamne)\s+(?:যাও|jao)" + _TAIL,
            r"^(?:ফরোয়ার্ড\s+করো|forward\s+যাও|forward\s+করো)$",
            r"^go\s+forward$",
        ], "পরের পেজে যাওয়া"),
    ]
    for action, patterns, description in checks:
        if any(re.search(p, t, re.I) for p in patterns):
            return _make(action, {}, description, raw)
    return None


def _scroll_amount(t: str) -> str:
    if re.search(r"একটু|অল্প|ektu", t, re.I):
        return "small"
    if re.search(r"অনেক|বেশি|onek", t, re.I):
        return "large"
    return "normal"


def _parse_scroll_zoom(t: str, raw: str) -> dict | None:
    scroll = r"(?:স্ক্রল|স্ক্রোল|scroll)"
    if re.search(rf"(?:একদম\s+উপরে|পেজের\s+শুরুতে|শুরুতে)\s*(?:{scroll}\s+করো|যাও|উঠে\s+যাও|নিয়ে\s+যাও)", t, re.I) \
            or re.fullmatch(r"scroll\s+to\s+(?:the\s+)?top", t, re.I):
        return _make("scroll_top", {}, "পেজের একদম উপরে যাওয়া", raw)
    if re.search(rf"(?:নিচে|নিচের\s+দিকে|niche)\s+{scroll}", t, re.I) \
            or re.fullmatch(r"scroll\s+down", t, re.I) \
            or re.search(r"পেজটা\s+নিচে\s+নামাও", t, re.I):
        amount = "bottom" if re.search(r"একদম\s+নিচে", t) else _scroll_amount(t)
        return _make("scroll_down", {"amount": amount}, "নিচে স্ক্রল করা", raw)
    if re.search(rf"(?:উপরে|উপরের\s+দিকে|upore)\s+{scroll}", t, re.I) \
            or re.fullmatch(r"scroll\s+up", t, re.I) \
            or re.search(r"পেজটা\s+উপরে\s+উঠাও", t, re.I):
        return _make("scroll_up", {"amount": _scroll_amount(t)},
                     "উপরে স্ক্রল করা", raw)
    if re.search(r"(?:জুম\s+ইন|zoom\s+in)", t, re.I) \
            or re.search(r"^(?:পেজটা|পেজ|লেখা|লেখাগুলো)\s+বড়\s+করো", t):
        return _make("zoom_in", {}, "পেজ বড় করা (জুম ইন)", raw)
    if re.search(r"(?:জুম\s+আউট|zoom\s+out)", t, re.I) \
            or re.search(r"^(?:পেজটা|পেজ|লেখা|লেখাগুলো)\s+ছোট\s+করো", t):
        return _make("zoom_out", {}, "পেজ ছোট করা (জুম আউট)", raw)
    return None


def _parse_open_browser(t: str, raw: str) -> dict | None:
    names = "|".join(re.escape(n) for n in sorted(_BROWSER_ALIASES, key=len, reverse=True))
    m = (re.fullmatch(rf"(?:আমাকে\s+)?({names})(?:\s+(?:ব্রাউজার|browser))?\s+{_OPEN_VERB}" + _TAIL, t, re.I)
         or re.fullmatch(rf"open\s+(?:the\s+)?({names})(?:\s+browser)?", t, re.I))
    if m:
        browser = _BROWSER_ALIASES[m.group(1).lower()]
        display = _BROWSER_DISPLAY[browser]
        return _make("open_browser", {"browser": browser},
                     f"{display} খোলা", raw)
    return None


_YT_LOC = r"(?:ইউটিউবে|ইউটিউব-এ|youtube-এ|youtube\s+এ|youtube\s+e|youtube-e)"


def _parse_youtube(t: str, raw: str) -> dict | None:
    query: str | None = None
    matched = False
    m = (re.fullmatch(rf"{_YT_LOC}\s+(.+?)\s+(?:{_SEARCH_VERB}|{_PLAY_VERB})" + _TAIL, t, re.I)
         or re.fullmatch(rf"{_YT_LOC}\s+(?:{_SEARCH_VERB}|{_PLAY_VERB})\s+(.+)", t, re.I)
         or re.fullmatch(rf"(.+?)\s+{_YT_LOC}\s+(?:{_SEARCH_VERB}|{_PLAY_VERB})" + _TAIL, t, re.I)
         or re.fullmatch(r"play\s+(.+?)\s+on\s+youtube", t, re.I)
         or re.fullmatch(r"search\s+youtube\s+for\s+(.+)", t, re.I)
         or re.fullmatch(r"youtube\s+search\s+(.+)", t, re.I)
         or re.fullmatch(r"search\s+(.+?)\s+on\s+youtube", t, re.I))
    if m:
        matched, query = True, _clean_query(m.group(1))
    elif re.fullmatch(rf"{_YT_LOC}\s+(?:{_SEARCH_VERB}|{_PLAY_VERB})" + _TAIL, t, re.I):
        matched, query = True, None          # bare "ইউটিউবে খুঁজো"
    else:
        m = re.fullmatch(rf"{_YT_LOC}\s+(.+)", t, re.I)   # elliptical: "ইউটিউবে লালন গান"
        if m and not re.fullmatch(rf"(?:যাও|চলো|{_OPEN_VERB})", m.group(1).strip(), re.I):
            matched, query = True, _clean_query(m.group(1))
    if not matched:
        return None
    description = (f"ইউটিউবে '{query}' খোঁজা" if query
                   else "ইউটিউবে খোঁজা (কী খুঁজবো জানতে হবে)")
    return _make("youtube_search", {"query": query, "browser": None},
                 description, raw)


_GOOGLE_LOC = r"(?:গুগলে|গুগল-এ|google-এ|google\s+এ|google\s+e|google-e|ওয়েবে|ইন্টারনেটে)"


def _parse_search(t: str, raw: str) -> dict | None:
    query: str | None = None
    matched = False
    m = (re.fullmatch(r"(?:এটা|এইটা|এটি|ওটা|eta|eita)?\s*(?:search|সার্চ)\s*"
                      r"(?:দাও|করো|কর|দে|dao|koro)?\s*[:：]\s*(.+)", t, re.I)
         or re.fullmatch(rf"{_GOOGLE_LOC}\s+(.+?)\s+(?:{_SEARCH_VERB}|দেখাও)" + _TAIL, t, re.I)
         or re.fullmatch(rf"{_GOOGLE_LOC}\s+(?:{_SEARCH_VERB})\s+(.+)", t, re.I)
         or re.fullmatch(r"(.+?)\s+(?:search|সার্চ)\s+(?:দাও|করো|কর|dao|koro)" + _TAIL, t, re.I)
         or re.fullmatch(r"(?:search|সার্চ)\s+(?:করো|দাও|কর|dao|koro)\s+(.+)", t, re.I)
         or re.fullmatch(r"search\s+for\s+(.+)", t, re.I)
         or re.fullmatch(r"(.+?)\s+(?:search|সার্চ)" + _TAIL, t, re.I))
    if m:
        matched, query = True, _clean_query(m.group(1))
    elif re.fullmatch(r"(?:এটা|এইটা|এটি|ওটা|eta|eita)?\s*(?:search|সার্চ)"
                      r"(?:\s+(?:দাও|করো|কর|দে|dao|koro))?" + _TAIL, t, re.I) \
            or re.fullmatch(rf"{_GOOGLE_LOC}\s+(?:{_SEARCH_VERB})" + _TAIL, t, re.I):
        matched, query = True, None          # bare "এটা search দাও"
    else:
        m = (re.fullmatch(rf"{_GOOGLE_LOC}\s+(.+)", t, re.I)   # "গুগলে আবহাওয়া"
             or re.fullmatch(r"google\s+(.+)", t, re.I))       # "google weather"
        if m and not re.fullmatch(rf"(?:যাও|চলো|{_OPEN_VERB}|chrome\s+.*)", m.group(1).strip(), re.I):
            matched, query = True, _clean_query(m.group(1))
    if not matched:
        return None
    description = (f"গুগলে '{query}' সার্চ করা" if query
                   else "গুগলে সার্চ করা (কী সার্চ করবো জানতে হবে)")
    return _make("search", {"query": query, "engine": "google", "browser": None},
                 description, raw)


def _parse_open_site(t: str, raw: str) -> dict | None:
    aliases = "|".join(re.escape(a) for a in sorted(_SITE_ALIASES, key=len, reverse=True))
    site_alt = rf"({aliases})(?:ে|-এ|তে|\s+এ|\s+e)?"
    m = (re.fullmatch(rf"(?:আমাকে\s+)?{site_alt}\s+(?:{_OPEN_VERB}|দেখাও|যাও|চলো|নিয়ে\s+যাও|jao)" + _TAIL, t, re.I)
         or re.fullmatch(rf"open\s+{site_alt}", t, re.I)
         or re.fullmatch(rf"go\s+to\s+{site_alt}", t, re.I))
    if m:
        display, url = _SITE_ALIASES[m.group(1).lower()]
        return _make("open_site", {"site": display, "url": url, "browser": None},
                     f"{display} খোলা", raw)

    # Raw domain: "example.com খোলো" / "open example.com" / bare "example.com"
    m = (re.fullmatch(rf"(.+?)\s+(?:{_OPEN_VERB}|দেখাও|যাও|চলো)" + _TAIL, t, re.I)
         or re.fullmatch(r"(?:open|go\s+to)\s+(.+)", t, re.I)
         or re.fullmatch(r"(.+)", t, re.I))
    if m:
        candidate = m.group(1).strip()
        dm = _DOMAIN_RE.match(candidate)
        if dm:
            host = dm.group(1).lower()
            url = candidate if candidate.lower().startswith("http") else "https://" + candidate
            return _make("open_site", {"site": host, "url": url, "browser": None},
                         f"{host} খোলা", raw)
    return None


# ---------------------------------------------------------------------------
# Sequences: "Chrome খোলো তারপর ইউটিউবে গান খুঁজো"
# ---------------------------------------------------------------------------

_EXPLICIT_CONNECTOR_RE = re.compile(
    r"\s*(?:তারপর|এরপর|তার\s+পরে|এর\s+পরে|and\s+then)\s*[,،]?\s*", re.I)
_SOFT_CONNECTOR_RE = re.compile(r"\s*(?:[,;।]|\.\s+)\s*")


def parse_sequence(text) -> list[dict]:
    """Split a multi-step spoken sequence into ordered steps.

    Splits on তারপর / এরপর / তার পরে / এর পরে / "and then".  Commas (and
    ; / ।) only split when *every* resulting chunk is a browser command, so
    a comma inside a search query ("search দাও: ঢাকা, বাংলাদেশ") never
    splits.  Returns [] for a single command or when no step is a browser
    command.  Non-browser steps are kept as ``action == "unknown"`` with the
    raw chunk in ``params["text"]`` (pc-agnostic; see module docstring).
    """
    if not isinstance(text, str) or not text.strip():
        return []
    chunks: list[str] = []
    for part in _EXPLICIT_CONNECTOR_RE.split(_normalize(text)):
        part = part.strip(" ,")
        if not part:
            continue
        sub = [s.strip() for s in _SOFT_CONNECTOR_RE.split(part) if s.strip()]
        if len(sub) > 1 and all(_parse_single(s) for s in sub):
            chunks.extend(sub)
        else:
            chunks.append(part)
    if len(chunks) < 2:
        return []
    steps: list[dict] = []
    for chunk in chunks:
        cmd = _parse_single(chunk)
        if cmd is None:
            cmd = _make("unknown", {"text": chunk}, chunk, chunk)
        steps.append(cmd)
    if all(step["action"] == "unknown" for step in steps):
        return []
    return steps


# ---------------------------------------------------------------------------
# Execution helpers
# ---------------------------------------------------------------------------

def _status_text(cmd: dict) -> str:
    """Brief present-tense Bangla line spoken before a step runs."""
    action, p = cmd.get("action"), cmd.get("params") or {}
    query, site = p.get("query"), p.get("site")
    browser = _BROWSER_DISPLAY.get(p.get("browser") or "default", "ব্রাউজার")
    texts = {
        "open_browser": f"{browser} খুলছি…",
        "search": f"'{query}' সার্চ করছি…" if query else "সার্চ করছি…",
        "youtube_search": f"ইউটিউবে '{query}' খুঁজছি…" if query else "ইউটিউবে খুঁজছি…",
        "open_site": f"{site} খুলছি…" if site else "ওয়েবসাইট খুলছি…",
        "new_tab": "নতুন ট্যাব খুলছি…",
        "close_tab": "ট্যাব বন্ধ করছি…",
        "back": "আগের পেজে ফিরছি…",
        "forward": "পরের পেজে যাচ্ছি…",
        "reload": "পেজ রিলোড করছি…",
        "scroll_down": "নিচে স্ক্রল করছি…",
        "scroll_up": "উপরে স্ক্রল করছি…",
        "scroll_top": "একদম উপরে যাচ্ছি…",
        "click_link": f"'{p.get('target')}'-এ ক্লিক করছি…" if p.get("target") else "ক্লিক করছি…",
        "read_page": "পেজটা পড়ছি…",
        "zoom_in": "পেজ বড় করছি…",
        "zoom_out": "পেজ ছোট করছি…",
        "bookmark_page": "বুকমার্ক করছি…",
        "history": "হিস্টোরি খুলছি…",
        "downloads": "ডাউনলোডের তালিকা খুলছি…",
    }
    return texts.get(action, "করছি…")


def _notify(status_callback, text: str) -> None:
    if status_callback is None:
        return
    try:
        status_callback(text)
    except Exception:
        pass  # a broken TTS callback must not fail the command


def _get_pyautogui():
    """Lazy pyautogui import; None when unavailable/headless."""
    try:
        import pyautogui
        return pyautogui
    except Exception:
        return None


def _no_pyautogui(what_bn: str) -> dict:
    return {"ok": False,
            "message": (f"{what_bn} করতে pyautogui লাগবে, সেটা এই কম্পিউটারে "
                        "পাচ্ছি না। pip install pyautogui করে আবার বলো।")}


def _find_browser_executable(browser: str) -> str | None:
    """Locate a browser executable on Windows/Linux/macOS, or None."""
    which_names = {
        "chrome": ["google-chrome", "google-chrome-stable", "chromium",
                   "chromium-browser", "chrome"],
        "edge": ["microsoft-edge", "microsoft-edge-stable", "msedge"],
        "firefox": ["firefox"],
        "brave": ["brave-browser", "brave"],
    }.get(browser, [])
    for name in which_names:
        found = shutil.which(name)
        if found:
            return found
    system = platform.system()
    candidates: list[Path] = []
    if system == "Windows":
        roots = [os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 os.environ.get("LocalAppData", "")]
        rel = {
            "chrome": Path("Google/Chrome/Application/chrome.exe"),
            "edge": Path("Microsoft/Edge/Application/msedge.exe"),
            "firefox": Path("Mozilla Firefox/firefox.exe"),
            "brave": Path("BraveSoftware/Brave-Browser/Application/brave.exe"),
        }.get(browser)
        if rel:
            candidates = [Path(r) / rel for r in roots if r]
    elif system == "Darwin":
        candidates = [Path(p) for p in {
            "chrome": ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"],
            "edge": ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"],
            "firefox": ["/Applications/Firefox.app/Contents/MacOS/firefox"],
            "brave": ["/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"],
        }.get(browser, [])]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def _open_url(url: str, browser: str | None = None) -> tuple[bool, str | None]:
    """Open *url*, in the named browser if found, else the default browser.

    Returns (ok, display name of the named browser actually used or None).
    Works without pyautogui.
    """
    if browser and browser != "default":
        exe = _find_browser_executable(browser)
        if exe:
            try:
                subprocess.Popen([exe, url])
                return True, _BROWSER_DISPLAY.get(browser, browser)
            except OSError:
                pass  # fall through to the default browser
    try:
        return bool(webbrowser.open(url)), None
    except Exception:
        return False, None


def _open_browser(browser: str) -> dict:
    display = _BROWSER_DISPLAY.get(browser, "ব্রাউজার")
    if browser != "default":
        exe = _find_browser_executable(browser)
        if exe:
            try:
                subprocess.Popen([exe])
                return {"ok": True, "message": f"{display} খুললাম।"}
            except OSError:
                pass
        ok, _ = _open_url("https://www.google.com")
        if ok:
            return {"ok": True,
                    "message": f"{display} খুঁজে পেলাম না, ডিফল্ট ব্রাউজার খুললাম।"}
        return {"ok": False, "message": f"{display} খুলতে পারলাম না।"}
    ok, _ = _open_url("https://www.google.com")
    if ok:
        return {"ok": True, "message": "ব্রাউজার খুললাম।"}
    return {"ok": False, "message": "ব্রাউজার খুলতে পারলাম না।"}


# Hotkey actions: action -> (kind, keys, done message).  Scroll repeats are
# handled separately because they depend on params["amount"].
_HOTKEYS: dict[str, tuple[tuple[str, ...], str]] = {
    "new_tab": (("ctrl", "t"), "নতুন ট্যাব খুললাম।"),
    "close_tab": (("ctrl", "w"), "ট্যাব বন্ধ করলাম।"),
    "back": (("alt", "left"), "আগের পেজে ফিরলাম।"),
    "forward": (("alt", "right"), "পরের পেজে গেলাম।"),
    "reload": (("ctrl", "r"), "পেজ রিলোড করলাম।"),
    "scroll_top": (("ctrl", "home"), "পেজের একদম উপরে গেলাম।"),
    "zoom_in": (("ctrl", "+"), "পেজ বড় করলাম।"),
    "zoom_out": (("ctrl", "-"), "পেজ ছোট করলাম।"),
    "bookmark_page": (("ctrl", "d"), "বুকমার্কের উইন্ডো খুললাম, Enter চাপলেই সেভ হবে।"),
    "history": (("ctrl", "h"), "হিস্টোরি খুললাম।"),
    "downloads": (("ctrl", "j"), "ডাউনলোডের তালিকা খুললাম।"),
}


def _do_hotkey(action: str, params: dict) -> dict:
    gui = _get_pyautogui()
    if gui is None:
        return _no_pyautogui(ACTIONS[action]["description_bn"])
    try:
        if action in ("scroll_down", "scroll_up"):
            amount = params.get("amount", "normal")
            down = action == "scroll_down"
            if amount == "bottom" and down:
                gui.press("end")
            elif amount == "small":
                gui.press("down" if down else "up", presses=5)
            else:
                gui.press("pagedown" if down else "pageup",
                          presses=3 if amount == "large" else 1)
            return {"ok": True,
                    "message": "নিচে স্ক্রল করলাম।" if down else "উপরে স্ক্রল করলাম।"}
        keys, done = _HOTKEYS[action]
        gui.hotkey(*keys)
        return {"ok": True, "message": done}
    except Exception:
        return {"ok": False,
                "message": f"{ACTIONS[action]['description_bn']} করতে পারলাম না। "
                           "ব্রাউজারের উইন্ডোটা সামনে আছে তো?"}


# ---------------------------------------------------------------------------
# OCR (click_link / read_page)
# ---------------------------------------------------------------------------

class _Unavailable(Exception):
    """Raised with a speakable Bangla message when OCR/screenshot is missing."""


def _grab_screenshot():
    try:
        from PIL import ImageGrab
        return ImageGrab.grab()
    except ImportError:
        gui = _get_pyautogui()
        if gui is not None:
            return gui.screenshot()
        raise _Unavailable("স্ক্রিনশট নিতে Pillow লাগবে, সেটা পাচ্ছি না। "
                           "pip install Pillow করে আবার বলো।")
    except Exception:
        raise _Unavailable("স্ক্রিনশট নিতে পারলাম না।")


def _get_tesseract():
    try:
        import pytesseract
    except ImportError:
        raise _Unavailable("স্ক্রিনের লেখা পড়তে OCR লাগবে, সেটা পাচ্ছি না। "
                           "pip install pytesseract Pillow আর Tesseract "
                           "ইনস্টল করে আবার বলো।")
    win_path = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if platform.system() == "Windows" and win_path.exists():
        pytesseract.pytesseract.tesseract_cmd = str(win_path)
    return pytesseract


def _ocr_string(image) -> str:
    tess = _get_tesseract()
    for lang in ("ben+eng", "eng"):
        try:
            return tess.image_to_string(image, lang=lang)
        except Exception:
            continue
    raise _Unavailable("স্ক্রিনের লেখা পড়তে পারলাম না। Tesseract ঠিকমতো "
                       "ইনস্টল আছে তো?")


def _ocr_read_screen() -> str:
    """OCR text of the whole screen (raises _Unavailable with Bangla msg)."""
    text = _ocr_string(_grab_screenshot())
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return "\n".join(lines)


def _summarize(text: str, max_chars: int = 600) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    if len(flat) <= max_chars:
        return flat
    cut = flat[:max_chars]
    for sep in ("। ", ". ", " "):
        idx = cut.rfind(sep)
        if idx > max_chars // 2:
            cut = cut[:idx + 1]
            break
    return cut.strip() + " …আরো আছে।"


def _match_ocr_words(words: list[dict], target: str) -> tuple[int, int, str] | None:
    """Find *target* among OCR words; return (center_x, center_y, matched).

    *words* items: {"text", "left", "top", "width", "height"}.  Prefers an
    exact consecutive multi-word match, then a word containing the target,
    then the word matching the longest target token.  The matched text is
    always reported back so Arafat hears what was actually clicked.
    """
    def norm(s: str) -> str:
        return s.strip(" \t\"'“”‘’.,;:!?()[]{}|").lower()

    tokens = [norm(tok) for tok in target.split() if norm(tok)]
    cleaned = [(norm(w.get("text", "")), w) for w in words if norm(w.get("text", ""))]
    if not tokens or not cleaned:
        return None

    def result(group: list[dict]) -> tuple[int, int, str]:
        left = min(w["left"] for w in group)
        top = min(w["top"] for w in group)
        right = max(w["left"] + w["width"] for w in group)
        bottom = max(w["top"] + w["height"] for w in group)
        matched = " ".join(w["text"] for w in group)
        return (left + right) // 2, (top + bottom) // 2, matched

    n = len(tokens)
    for i in range(len(cleaned) - n + 1):
        if [c[0] for c in cleaned[i:i + n]] == tokens:
            return result([c[1] for c in cleaned[i:i + n]])
    whole = " ".join(tokens)
    for text, word in cleaned:
        if whole in text or (len(text) >= 3 and text in whole):
            return result([word])
    for token in sorted(tokens, key=len, reverse=True):
        if len(token) < 3:
            continue
        for text, word in cleaned:
            if token in text or text in token:
                return result([word])
    return None


def _ocr_find_text(target: str) -> tuple[int, int, str] | None:
    """Screenshot + OCR + locate *target* (raises _Unavailable)."""
    image = _grab_screenshot()
    tess = _get_tesseract()
    data = None
    for lang in ("ben+eng", "eng"):
        try:
            data = tess.image_to_data(image, lang=lang,
                                      output_type=tess.Output.DICT)
            break
        except Exception:
            continue
    if data is None:
        raise _Unavailable("স্ক্রিনের লেখা পড়তে পারলাম না। Tesseract ঠিকমতো "
                           "ইনস্টল আছে তো?")
    words = []
    for i, text in enumerate(data.get("text", [])):
        if not str(text).strip():
            continue
        try:
            if float(data["conf"][i]) < 30:
                continue
        except (KeyError, IndexError, TypeError, ValueError):
            pass
        words.append({"text": str(text), "left": int(data["left"][i]),
                      "top": int(data["top"][i]), "width": int(data["width"][i]),
                      "height": int(data["height"][i])})
    return _match_ocr_words(words, target)


def _do_click(target: str) -> dict:
    gui = _get_pyautogui()
    if gui is None:
        return _no_pyautogui("ক্লিক")
    try:
        found = _ocr_find_text(target)
    except _Unavailable as exc:
        return {"ok": False, "message": str(exc)}
    if found is None:
        return {"ok": False,
                "message": f"স্ক্রিনে '{target}' লেখাটা খুঁজে পেলাম না। "
                           "পেজটা সামনে এনে আবার বলো।"}
    x, y, matched = found
    try:
        gui.click(x, y)
    except Exception:
        return {"ok": False, "message": f"'{matched}'-এ ক্লিক করতে পারলাম না।"}
    return {"ok": True, "message": f"'{matched}'-এ ক্লিক করলাম।",
            "clicked": matched, "position": (x, y)}


def _do_read_page() -> dict:
    try:
        text = _ocr_read_screen()
    except _Unavailable as exc:
        return {"ok": False, "message": str(exc)}
    if not text.strip():
        return {"ok": False,
                "message": "পেজে পড়ার মতো লেখা পেলাম না। পেজটা লোড হয়েছে তো?"}
    summary = _summarize(text)
    return {"ok": True, "message": f"পেজে লেখা আছে: {summary}",
            "text": text[:4000], "summary": summary}


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def execute_browser_command(cmd, confirmed: bool = False,
                            status_callback=None) -> dict:
    """Execute one parsed browser command.

    Consequential + unconfirmed -> ``{"ok": False, "blocked": True, ...}``
    and nothing runs.  Missing query/target -> ``needs_input=True``.
    ``status_callback`` gets one brief Bangla line before the step runs.
    """
    if not isinstance(cmd, dict) or cmd.get("action") not in ACTIONS:
        return {"ok": False, "message": "এই ব্রাউজার কমান্ডটা বুঝতে পারিনি।"}
    action = cmd["action"]
    params = cmd.get("params") or {}

    if (cmd.get("consequential") or action in _CONSEQUENTIAL) and not confirmed:
        return {"ok": False, "blocked": True,
                "message": f"{cmd.get('description_bn', ACTIONS[action]['description_bn'])} — "
                           "নিশ্চিত না হয়ে করছি না। করবো?"}
    if action in ("search", "youtube_search") and not params.get("query"):
        what = "কী সার্চ করবো" if action == "search" else "ইউটিউবে কী খুঁজবো"
        return {"ok": False, "needs_input": True,
                "message": f"{what}, বলো তো?"}
    if action == "click_link" and not params.get("target"):
        return {"ok": False, "needs_input": True,
                "message": "কীতে ক্লিক করবো, বলো তো?"}
    if action == "open_site" and not params.get("url"):
        return {"ok": False, "needs_input": True,
                "message": "কোন ওয়েবসাইট খুলবো, বলো তো?"}

    _notify(status_callback, _status_text(cmd))

    if action == "open_browser":
        return _open_browser(params.get("browser") or "default")
    if action == "search":
        query = params["query"]
        url = "https://www.google.com/search?q=" + quote_plus(query)
        ok, used = _open_url(url, params.get("browser"))
        if ok:
            where = f" {used}-এ" if used else ""
            return {"ok": True, "message": f"গুগলে{where} '{query}' সার্চ করলাম।",
                    "url": url}
        return {"ok": False, "message": "সার্চের পেজ খুলতে পারলাম না।"}
    if action == "youtube_search":
        query = params["query"]
        # v2.5: search নয়, প্রথম ফলাফল সরাসরি বাজাই (watch+autoplay)
        try:
            from automation.youtube_play import play_url
        except Exception:
            from youtube_play import play_url  # type: ignore
        url = play_url(query)
        ok, used = _open_url(url, params.get("browser"))
        if ok:
            where = f" {used}-এ" if used else ""
            return {"ok": True, "message": f"ইউটিউবে{where} '{query}' চালিয়ে দিলাম।",
                    "url": url}
        return {"ok": False, "message": "ইউটিউবের পেজ খুলতে পারলাম না।"}
    if action == "open_site":
        ok, used = _open_url(params["url"], params.get("browser"))
        site = params.get("site") or params["url"]
        if ok:
            where = f" {used}-এ" if used else ""
            return {"ok": True, "message": f"{site}{where} খুললাম।",
                    "url": params["url"]}
        return {"ok": False, "message": f"{site} খুলতে পারলাম না।"}
    if action == "click_link":
        return _do_click(params["target"])
    if action == "read_page":
        return _do_read_page()
    return _do_hotkey(action, params)


def _execute_unknown_step(step: dict, confirmed: bool, status_callback) -> dict:
    """Non-browser step: delegate to pc_commands when it understands it."""
    text = (step.get("params") or {}).get("text") or step.get("raw_text") or ""
    _notify(status_callback, f"'{text}' করছি…")
    try:
        from automation.pc_commands import execute_pc_command, parse_pc_command
    except Exception:
        try:
            from pc_commands import execute_pc_command, parse_pc_command  # type: ignore
        except Exception:
            return {"ok": False,
                    "message": f"'{text}' ধাপটা আমি বুঝতে পারিনি।"}
    pc_cmd = parse_pc_command(text)
    if pc_cmd is None:
        return {"ok": False, "message": f"'{text}' ধাপটা আমি বুঝতে পারিনি।"}
    return execute_pc_command(pc_cmd, confirmed=confirmed)


def execute_sequence(steps, confirmed: bool = False, status_callback=None,
                     step_delay: float = 0.7) -> dict:
    """Run parsed steps in order, brief Bangla status before each step.

    Stops at the first failure/blocked step and reports which step (1-based)
    it was; ``results`` holds one entry per attempted step.  ``step_delay``
    pauses between steps so a just-opened browser/page can focus/load
    (pass 0 in tests).
    """
    if not steps:
        return {"ok": False, "message": "কোনো ধাপ পাইনি।", "results": []}
    results: list[dict] = []
    for index, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            result = {"ok": False, "message": "ধাপটা বুঝতে পারিনি।"}
            action = "unknown"
        elif step.get("action") == "unknown":
            action = "unknown"
            result = _execute_unknown_step(step, confirmed, status_callback)
        else:
            action = step.get("action", "unknown")
            result = execute_browser_command(
                step, confirmed=confirmed, status_callback=status_callback)
        entry = {"step": index, "action": action,
                 "ok": bool(result.get("ok")),
                 "message": result.get("message", "")}
        if result.get("blocked"):
            entry["blocked"] = True
        if result.get("needs_input"):
            entry["needs_input"] = True
        results.append(entry)
        if not entry["ok"]:
            out = {"ok": False,
                   "message": f"{index} নম্বর ধাপে আটকে গেলাম: {entry['message']}",
                   "results": results, "failed_step": index}
            if entry.get("blocked"):
                out["blocked"] = True
            if entry.get("needs_input"):
                out["needs_input"] = True
            return out
        if step_delay and index < len(steps):
            time.sleep(step_delay)
    return {"ok": True,
            "message": f"হয়ে গেছে, {len(steps)}টা ধাপই শেষ করলাম।",
            "results": results}
