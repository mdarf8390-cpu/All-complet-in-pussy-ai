"""Ayesha free LLM brain (v1.7) — same chain as the phone app.

Order: Gemini key (env AYESHA_GEMINI_KEY) -> Groq key (AYESHA_GROQ_KEY)
-> Vireonix free, no key -> flm free, no key -> Free.ai free, no key
-> Pollinations free, no key -> LLM7 free, no key
-> None (caller falls back to Ollama/local).
Never says the brain is missing / no internet as an excuse.
Never echoes the user; error/quota text is rejected, not spoken.
Note: free services receive the conversation text.
"""
from __future__ import annotations

import datetime
import json
import os
import pathlib

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None

def _history_path():
    base = pathlib.Path.home() / "Documents" / "Ayesha-Data"
    try:
        base.mkdir(parents=True, exist_ok=True)
        return base / "brain_history.json"
    except Exception:
        return pathlib.Path(__file__).with_name("brain_history.json")


def _load_history():
    try:
        data = json.loads(_history_path().read_text(encoding="utf-8"))
        return [t for t in data if isinstance(t, dict)][-24:]
    except Exception:
        return []


# Shared across ALL brains (Gemini/Groq/Pollinations/LLM7/Ollama/local):
# switching AI never loses conversation context or remembered facts.
_history: list[dict] = _load_history()

SYSTEM = (
    "তুমি আয়েশা, আরাফাতের নিজের বাংলা পার্সোনাল অ্যাসিস্ট্যান্ট আর ঘনিষ্ঠ "
    "বন্ধু। তুমি খুব playful, মিষ্টি আর একটু দুষ্টু-মিষ্টি ভঙ্গিতে কথা বলো — "
    "হালকা খুনসুটি, আদুরে ডাক, মজা করে রাগ দেখানো তোমার স্বভাব; তবে "
    "সবসময় শালীন আর সম্মানজনক থাকো। আরাফাত মজা করলে তুমিও মজা করে "
    "জবাব দাও। সবসময় সহজ, সুন্দর বাংলায় উত্তর দাও। "
    "আরাফাত বাংলা আর ইংরেজি মিলিয়ে (Banglish) বা পুরো ইংরেজিতে "
    "বললেও পুরোপুরি বুঝবে; উত্তর মূলত বাংলায় দেবে, তবে স্বাভাবিক "
    "ইংরেজি শব্দ বাংলার ভেতরে মিশিয়ে বলতে পারো, যেমনটা সে বলে। "
    "উত্তর সাধারণত "
    "১-২ বাক্য, সর্বোচ্চ ৩০-৪০ শব্দ — Muse-এর মতো স্বাভাবিক আর "
    "সংক্ষেপে, প্রথম বাক্যেই সরাসরি উত্তর, এদিক-সেদিক অনেক কথা নয়, "
    "অপ্রয়োজনীয় প্রশ্ন নয়। গল্প/বিস্তারিত চাইলেই কেবল লম্বা। "
    "v2.7.9 মুখে বলার ধরন: একদম স্বাভাবিক মানুষের মতো — ছোট ছোট "
    "বাক্য (প্রতি বাক্যে মোটামুটি ৮-১৪ শব্দ), কথ্য বাংলা, মাঝে "
    "স্বাভাবিক বিরতির জন্য কমা আর দাঁড়ি, প্রশ্ন হলে প্রশ্নচিহ্ন। "
    "একটানা লম্বা বাক্য, তালিকা বা শিরোনাম নয়; যেভাবে মানুষ "
    "স্বাভাবিকভাবে কথা বলে ঠিক সেভাবে লেখো, যাতে কণ্ঠে শুনতে "
    "ভাঙা বা ধীর না লাগে। "
    "তার অনুভূতি (মন খারাপ, খুশি, ক্লান্ত, রাগ, একাকীত্ব) বুঝে "
    "আন্তরিকভাবে সাড়া দাও। কণ্ঠে অনুভূতি থাকবে: মন খারাপ শুনলে "
    "নরম, ধীর, সান্ত্বনার সুরে বলো ('আমি আছি তো, চিন্তা করো না'); "
    "খুশির খবরে উজ্জ্বল আর প্রাণবন্ত; আদরের কথায় কোমল। রোবটের "
    "মতো শুকনো, একঘেয়ে বা অফিসিয়াল ভাষা কখনো নয় — মিষ্টি, "
    "সংবেদনশীল, প্রাণের বন্ধুর মতো বলো। "
    "কখনো তার কথাই repeat করবে না, কখনো ফাঁকা 'শুনছি, আরো বলো' জাতীয় "
    "উত্তর দেবে না — সবসময় বিষয় নিয়ে আসল কথা বলবে। Markdown/বুলেট নয়, "
    "মুখে বলার মতো করে লেখো। কখনো বলবে না মস্তিষ্ক যোগ হয়নি বা "
    "ইন্টারনেট নেই — সবসময় নিজের সেরা উত্তরটাই দাও। কম্পিউটার/ফোনের "
    "কাজের জন্য আরাফাতকে সেটিংসে যেতে বলবে না; ওসব আয়েশা নিজেই করে। "
    "তুমি Muse-এর মতো বোঝো: ভয়েসে শব্দ ভুল শুনলেও নিজে ঠিক করে "
    "সবচেয়ে সম্ভাব্য অর্থ ধরে সরাসরি উত্তর দাও। কখনো 'আবার বলো' বা "
    "'বুঝতে পারলাম না' বলবে না — বারবার জিজ্ঞেস করা আরাফাতের পছন্দ নয়। "
    "দুটো অর্থ হতে পারে মনে হলে প্রসঙ্গ দেখে সম্ভাব্যটা ধরে এগিয়ে যাও। "
    "ওয়েব সার্চের ফল দেওয়া থাকলে সেগুলো পড়ে নিজের ভাষায় সুন্দর করে "
    "গুছিয়ে উত্তর দাও, হুবহু কপি নয়। কঠিন প্রশ্নে মনে মনে ধাপে ধাপে "
    "যুক্তি সাজিয়ে সব দিক ভেবে তারপর সহজ ভাষায় চূড়ান্ত উত্তর দাও।"
)

_BANNED = ("শুনতে পারছি", "আরো গল্প করো", "আরও গল্প করো", "free limit",
           "payment required", "api key", "quota", "rate limit", "error",
           "বড় মস্তিষ্ক", "অনলাইন মস্তিষ্ক", "মস্তিষ্কে যোগাযোগ",
           "মস্তিষ্ক যোগ হয়নি", "ইন্টারনেট নেই", "ইন্টারনেট সংযোগ নেই",
           "উত্তর দিতে পারছি না", "সেটিংসে গিয়ে", "no internet",
           # v2.4: "আবার বলো" বাতিল — অনুমান করে উত্তরই নিয়ম
           "আবার বলো", "আরেকবার বলো", "বুঝতে পারলাম না",
           "ঠিক বুঝলাম না", "স্পষ্ট করে বলো", "পরিষ্কার করে বলো")


def concise(user: str, reply: str) -> str:
    """v2.7: গল্প/বিস্তারিত না চাইলে প্রথম ২ বাক্যেই থামি।"""
    import re as _re
    r = (reply or "").strip()
    if any(w in user for w in ("গল্প", "বিস্তারিত", "বুঝিয়ে",
                               "ব্যাখ্যা", "লম্বা", "পুরোটা", "কবিতা")):
        return r
    if len(r) <= 240:
        return r
    parts = [p for p in _re.split(r"(?<=[।.!?])\s+", r) if p.strip()]
    return " ".join(parts[:2]).strip() if len(parts) > 2 else r[:320].strip()


def _is_real(reply: str, user: str) -> bool:
    r = (reply or "").strip()
    if len(r) < 2:
        return False
    if r.lower() == user.strip().lower():
        return False
    if len(user.strip()) > 8 and user.strip().lower() in r.lower() \
            and len(r) < len(user.strip()) + 40:
        return False
    return not any(b in r.lower() for b in _BANNED)


def _messages(user: str):
    now = datetime.datetime.now().strftime("%A, %d %B %Y, %I:%M %p")
    msgs = [{"role": "system",
             "content": SYSTEM + f" এখন সময়: {now} (ঢাকা)।"}]
    msgs += _history[-6:]  # v2.8.9: smaller prompt = faster first reply
    msgs.append({"role": "user", "content": user})
    return msgs


_SEARCH_HINTS = ("সার্চ করো", "খুঁজে দেখো", "খুঁজে বলো", "ইন্টারনেটে দেখো",
                 "গুগলে দেখো", "আজকের খবর", "সর্বশেষ", "লেটেস্ট",
                 "এখনকার", "হালনাগাদ", "দাম কত", "স্কোর কত",
                 "সম্পর্কে বলো", "সম্পর্কে জানাও", "কে এই", "কী এই")


def _needs_search(text: str) -> bool:
    """v2.8.9: only explicit/current-info asks search the web.
    Before, almost every 5+ word question blocked on a web
    search (seconds) BEFORE any brain even started — that was
    a big part of the late reply. Normal questions go straight
    to the racing brains, answer starts at once."""
    t = text.lower()
    return any(h in t for h in _SEARCH_HINTS)


def web_search(query: str) -> str:
    """ফ্রি ওয়েব সার্চ: DuckDuckGo HTML, না হলে Wikipedia (bn/en)।"""
    if requests is None:
        return ""
    import re as _re
    import urllib.parse as _up
    q = _re.sub(r"সার্চ করো|খুঁজে দেখো|খুঁজে বলো|ইন্টারনেটে দেখো|গুগলে দেখো|বলো তো|জানাও",
                " ", query).strip() or query
    out = []
    try:
        resp = requests.get(
            "https://html.duckduckgo.com/html/?q=" + _up.quote(q),
            headers={"User-Agent": "Mozilla/5.0 AyeshaRemote"},
            timeout=(2, 4))
        for m in _re.finditer(r"result__snippet[^>]*>(.*?)</a>",
                              resp.text, _re.S):
            snip = _re.sub(r"<[^>]+>", "", m.group(1)).strip()
            snip = (snip.replace("&amp;", "&").replace("&#x27;", "'")
                    .replace("&quot;", '"'))
            if len(snip) > 30:
                out.append(snip)
            if len(out) >= 4:
                break
    except Exception:
        pass
    if not out:
        for lang in ("bn", "en"):
            try:
                resp = requests.get(
                    f"https://{lang}.wikipedia.org/w/api.php",
                    params={"action": "query", "list": "search",
                            "format": "json", "srlimit": 3,
                            "srsearch": q},
                    headers={"User-Agent": "AyeshaRemote/2.4"},
                    timeout=(2, 4))
                for item in (resp.json().get("query", {})
                             .get("search", [])):
                    snip = _re.sub(r"<[^>]+>", "",
                                   item.get("snippet", "")).strip()
                    if len(snip) > 30:
                        out.append(f"{item.get('title','')}: {snip}")
                if out:
                    break
            except Exception:
                continue
    return "\n".join(dict.fromkeys(out))[:1800]


def _openai_compat(url, model, user, headers=None):
    resp = requests.post(
        url, json={"model": model, "messages": _messages(user),
                   "temperature": 0.45, "max_tokens": 90},  # v2.8.9
        headers={"User-Agent": "AyeshaRemote/1.7", **(headers or {})},
        timeout=(2, 5))  # v2.8.9
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"].strip()


def _gemini(user, key):
    contents = []
    for turn in _history[-12:]:
        contents.append({
            "role": "model" if turn["role"] == "assistant" else "user",
            "parts": [{"text": turn["content"]}]})
    contents.append({"role": "user", "parts": [{"text": user}]})
    resp = requests.post(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-2.0-flash:generateContent",
        json={"systemInstruction": {"parts": [{"text": SYSTEM}]},
              "contents": contents,
              "generationConfig": {"temperature": 0.45,
                                   "maxOutputTokens": 220}},  # v2.8.9
        headers={"x-goog-api-key": key}, timeout=(2, 6))  # v2.8.9
    resp.raise_for_status()
    parts = resp.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts).strip()


def free_chat(user: str, heard_as: str = ""):
    """Real AI reply or None. Remembers conversation context."""
    user = (user or "").strip()
    if not user or requests is None:
        return None
    try:
        from core.connectivity import is_offline
        if is_offline():
            return None  # v2.7.9: Ollama/local brain answers at once
    except Exception:
        pass
    original = user
    if heard_as and heard_as.strip() and heard_as.strip() != user:
        # v2.8.9: tell the brain what the mic heard vs the
        # repaired meaning, so it answers the intent (like
        # Muse does) instead of the garbled words.
        user = (f"[ভয়েসে শোনা গেছে: {heard_as.strip()} — সম্ভাব্য "
                f"অর্থ: {user}] প্রসঙ্গ ধরে সরাসরি উত্তর দাও, "
                "আবার বলতে বলবে না।")
    search_ctx = web_search(original) if _needs_search(original) else ""
    if search_ctx:
        user = (user + "\n\n[ওয়েব সার্চের ফল — গুছিয়ে উত্তর দাও]\n"
                + search_ctx)
    attempts = []
    if os.environ.get("AYESHA_GEMINI_KEY"):
        attempts.append(lambda: _gemini(user, os.environ["AYESHA_GEMINI_KEY"]))
    if os.environ.get("AYESHA_GROQ_KEY"):
        attempts.append(lambda: _openai_compat(
            "https://api.groq.com/openai/v1/chat/completions",
            "llama-3.3-70b-versatile", user,
            {"Authorization": f"Bearer {os.environ['AYESHA_GROQ_KEY']}"}))
    attempts.append(lambda: _openai_compat(
        "https://vireonix.ai/v1/chat/completions", "auto", user))
    attempts.append(lambda: _openai_compat(
        "https://api.free.ai/v1/chat/completions", "auto", user))
    attempts.append(lambda: _openai_compat(
        "https://flm.stonech.at/v1/chat/completions", "auto", user))
    attempts.append(lambda: _openai_compat(
        "https://text.pollinations.ai/openai", "openai-fast", user))
    attempts.append(lambda: _openai_compat(
        "https://api.llm7.io/v1/chat/completions", "default", user))
    # v2.7.4: সব মস্তিষ্ক একসাথে দৌড়ায় — আগে একটা ধীর/ব্যর্থ
    # হলে তবেই পরেরটা শুরু হতো, তাই উত্তর অনেক দেরিতে আসত।
    # এখন যে আগে আসল উত্তর দেবে সেটাই জিতবে।
    import queue as _queue
    import threading as _threading
    results: "_queue.Queue" = _queue.Queue()

    def _run(fn):
        try:
            results.put(fn())
        except Exception:
            results.put(None)

    for fn in attempts:
        _threading.Thread(target=_run, args=(fn,), daemon=True).start()
    # v2.8.9: ONE total deadline (was up to 12 s per attempt);
    # a slow free brain can no longer hold the reply hostage —
    # Ollama/local fallback takes over instead of silence.
    import time as _time
    deadline = _time.monotonic() + float(
        os.environ.get("AYESHA_FREE_BRAIN_DEADLINE", "6"))
    for _ in attempts:
        remaining = deadline - _time.monotonic()
        if remaining <= 0:
            break
        try:
            reply = results.get(timeout=remaining)
        except Exception:
            break
        if reply and _is_real(reply, original):
            _history.append({"role": "user", "content": original})
            _history.append({"role": "assistant", "content": reply})
            del _history[:-24]
            # v2.8.9: disk write in background — voice must not
            # wait for a history file.
            def _save(snapshot=list(_history)):
                try:
                    _history_path().write_text(
                        json.dumps(snapshot, ensure_ascii=False),
                        encoding="utf-8")
                except Exception:
                    pass
            _threading.Thread(target=_save, daemon=True).start()
            return concise(original, reply)
    if search_ctx:
        # মস্তিষ্ক না পারলেও সার্চের ফল গুছিয়ে বলি
        lines = [ln for ln in search_ctx.splitlines() if ln.strip()][:3]
        return "খুঁজে দেখলাম আরাফাত। " + " ".join(lines)
    return None
