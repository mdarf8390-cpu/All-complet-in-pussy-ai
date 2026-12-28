# -*- coding: utf-8 -*-
"""core/mixed_language.py — Bangla + English mixed understanding (v2.8.3).

Arafat often mixes languages in one breath:
  * Bangla script + English words   "আয়েশা, YouTube-এ একটা song play করো"
  * Roman Bangla (Banglish)         "Ayesha, gan bajao please"
  * English + Bangla                "open Chrome খোলো, volume বাড়াও"
  * Pure English commands           "play a song", "what time is it"

Every downstream parser (PC commands, messaging, movement, memory,
reasoning) was written for Bangla script, so this layer rewrites the
known command/function words of a mixed utterance into canonical
Bangla BEFORE those parsers see it.  Unknown words (song names, app
names, search terms, people's names) are preserved exactly as spoken,
so "play lalon song" -> "চালাও lalon গান" and the song name survives.

Pure Bangla text passes through untouched.  Nothing is deleted.
"""

from __future__ import annotations

import re

__all__ = ["normalize_mixed", "is_mixed", "MIXED_REPLY_RULE"]

#: Instruction added to brain prompts so replies match his mix:
#: Bangla is the home language, English words sit naturally inside.
MIXED_REPLY_RULE = (
    "আরাফাত বাংলা আর ইংরেজি মিলিয়ে (Banglish) বললেও পুরোপুরি বুঝবে। "
    "উত্তর দেবে মূলত বাংলায়, তবে স্বাভাবিক ইংরেজি শব্দ (song, please, "
    "sorry, thank you, app-এর নাম) বাংলার ভেতরে মিশিয়ে বলতে পারো — "
    "যেমনটা সে নিজে বলে। পুরো ইংরেজিতে বললে সহজ ইংরেজি-মেশানো "
    "বাংলায় উত্তর দেবে, যাতে সে সবসময় বোঝে। "
)

# Multi-word phrases first (longest match wins).
_PHRASES = {
    "kemon acho": "কেমন আছো", "kemon aso": "কেমন আছো",
    "how are you": "কেমন আছো", "how r you": "কেমন আছো",
    "ki korcho": "কী করছো", "ki koro": "কী করছো",
    "what are you doing": "কী করছো",
    "mon kharap": "মন খারাপ", "mon valo": "মন ভালো",
    "mon bhalo": "মন ভালো", "i am sad": "মন খারাপ",
    "i'm sad": "মন খারাপ", "i am happy": "খুশি",
    "gan bajao": "গান বাজাও", "gaan bajao": "গান বাজাও",
    "gan chalao": "গান চালাও", "song play koro": "গান চালাও",
    "play a song": "গান বাজাও", "play song": "গান বাজাও",
    "play music": "গান বাজাও", "ekta gan": "একটা গান",
    "ekta golpo": "একটা গল্প", "golpo bolo": "গল্প বলো",
    "tell me a story": "একটা গল্প বলো", "tell a story": "গল্প বলো",
    "volume barao": "ভলিউম বাড়াও", "volume komao": "ভলিউম কমাও",
    "volume up": "ভলিউম বাড়াও", "volume down": "ভলিউম কমাও",
    "sound barao": "ভলিউম বাড়াও", "sound komao": "ভলিউম কমাও",
    "what time is it": "সময় কত", "time koto": "সময় কত",
    "shomoy koto": "সময় কত", "somoy koto": "সময় কত",
    "ajke ki bar": "আজকে কি বার", "what day is it": "আজকে কি বার",
    "screen dekho": "স্ক্রিন দেখো", "screenshot nao": "স্ক্রিনশট নাও",
    "take a screenshot": "স্ক্রিনশট নাও",
    "bondho koro": "বন্ধ করো", "chalu koro": "চালু করো",
    "khule dao": "খুলে দাও", "khule daw": "খুলে দাও",
    "open koro": "খোলো", "close koro": "বন্ধ করো",
    "mone koriye dio": "মনে করিয়ে দিও",
    "remind me": "মনে করিয়ে দিও",
    "dhonnobad": "ধন্যবাদ", "thank you": "ধন্যবাদ",
    "thanks": "ধন্যবাদ",
    "bhalo acho": "ভালো আছো", "valo acho": "ভালো আছো",
    "ami valo achi": "আমি ভালো আছি",
    "ami bhalo achi": "আমি ভালো আছি",
    "tumi kothay": "তুমি কোথায়", "where are you": "তুমি কোথায়",
    "amar nam": "আমার নাম", "my name is": "আমার নাম",
    "tomar nam ki": "তোমার নাম কী", "what is your name": "তোমার নাম কী",
    "what's your name": "তোমার নাম কী",
    "shune nao": "শুনে নাও", "likhe dao": "লিখে দাও",
    "pathiye dao": "পাঠিয়ে দাও", "send koro": "পাঠাও",
    "call koro": "কল করো", "phone koro": "কল করো",
    "niche scroll": "নিচে স্ক্রল", "upore scroll": "উপরে স্ক্রল",
    "scroll down": "নিচে স্ক্রল", "scroll up": "উপরে স্ক্রল",
    "taskbar e bosho": "টাস্কবারে বসো",
    "janlay bosho": "জানালায় বসো", "window te bosho": "জানালায় বসো",
    "pa dolao": "পা দোলাও", "hat narao": "হাত নাড়ো",
    "voice bodlao": "কণ্ঠ বদলাও", "change voice": "কণ্ঠ বদলাও",
    "memory dekhao": "মেমোরি দেখাও", "show memory": "মেমোরি দেখাও",
    "good morning": "শুভ সকাল", "good night": "শুভ রাত্রি",
    "shuvo shokal": "শুভ সকাল", "shuvo ratri": "শুভ রাত্রি",
}

# Single words: Roman Bangla + English command/function words.
_WORDS = {
    # Roman Bangla pronouns / verbs / common words
    "ami": "আমি", "tumi": "তুমি", "apni": "আপনি", "amar": "আমার",
    "tomar": "তোমার", "kemon": "কেমন", "acho": "আছো", "achi": "আছি",
    "ache": "আছে", "ase": "আছে", "ki": "কী", "kothay": "কোথায়",
    "kokhon": "কখন", "keno": "কেন", "kivabe": "কীভাবে",
    "bolo": "বলো", "shono": "শোনো", "sono": "শোনো", "dekho": "দেখো",
    "dekhao": "দেখাও", "kholo": "খোলো", "khulo": "খোলো",
    "bondho": "বন্ধ", "chalu": "চালু", "chalao": "চালাও",
    "bajao": "বাজাও", "bajiye": "বাজিয়ে", "shonao": "শোনাও",
    "koro": "করো", "korcho": "করছো", "dao": "দাও", "daw": "দাও",
    "nao": "নাও", "likho": "লিখো", "lekho": "লিখো",
    "pathao": "পাঠাও", "khojo": "খোঁজো", "khujo": "খোঁজো",
    "gan": "গান", "gaan": "গান", "golpo": "গল্প", "koutuk": "কৌতুক",
    "joke": "কৌতুক", "jokes": "কৌতুক", "khobor": "খবর",
    "abohawa": "আবহাওয়া", "shomoy": "সময়", "somoy": "সময়",
    "ajke": "আজকে", "aj": "আজ", "kalke": "কালকে", "ekhon": "এখন",
    "pore": "পরে", "age": "আগে", "bhalo": "ভালো", "valo": "ভালো",
    "kharap": "খারাপ", "khushi": "খুশি", "rag": "রাগ",
    "klanto": "ক্লান্ত", "eka": "একা", "mon": "মন",
    "ekta": "একটা", "akta": "একটা", "duita": "দুইটা",
    "barao": "বাড়াও", "komao": "কমাও", "thamо": "থামো",
    "thamo": "থামো", "bosho": "বসো", "boso": "বসো",
    "ghumao": "ঘুমাও", "nacho": "নাচো", "dourao": "দৌড়াও",
    "hato": "হাঁটো", "laaf": "লাফ", "laf": "লাফ", "ghuro": "ঘুরো",
    "ayesha": "আয়েশা", "aisha": "আয়েশা", "ayesa": "আয়েশা",
    "neela": "নীলা", "nila": "নীলা",
    "please": "দয়া করে", "plz": "দয়া করে", "pls": "দয়া করে",
    "sorry": "সরি", "hello": "হ্যালো", "hi": "হাই", "hey": "হেই",
    "yes": "হ্যাঁ", "no": "না", "ha": "হ্যাঁ", "na": "না",
    "accha": "আচ্ছা", "acha": "আচ্ছা", "thik": "ঠিক",
    "hobe": "হবে", "lagbe": "লাগবে", "chai": "চাই",
    "chao": "চাও", "parba": "পারবে", "parbe": "পারবে",
    # English command verbs -> Bangla canonical verbs
    "open": "খোলো", "close": "বন্ধ করো", "play": "চালাও",
    "pause": "থামো", "stop": "থামো", "search": "খোঁজো",
    "find": "খোঁজো", "show": "দেখাও", "tell": "বলো",
    "write": "লিখো", "type": "লিখো", "send": "পাঠাও",
    "call": "কল করো", "read": "পড়ো", "click": "ক্লিক করো",
    "scroll": "স্ক্রল", "increase": "বাড়াও", "decrease": "কমাও",
    "turn": "করো", "start": "চালু করো", "restart": "রিস্টার্ট করো",
    "shutdown": "বন্ধ করো", "lock": "লক করো", "unlock": "আনলক করো",
    "remind": "মনে করিয়ে দিও", "remember": "মনে রাখো",
    "forget": "ভুলে যাও", "delete": "ডিলিট করো",
    "dance": "নাচো", "run": "দৌড়াও", "walk": "হাঁটো",
    "jump": "লাফ দাও", "wave": "হাত নাড়ো", "sit": "বসো",
    "sleep": "ঘুমাও", "wake": "ওঠো", "listen": "শোনো",
    "speak": "বলো", "talk": "কথা বলো", "sing": "গান গাও",
    # English nouns that have Bangla parser keywords
    "song": "গান", "songs": "গান", "music": "গান",
    "story": "গল্প", "stories": "গল্প", "news": "খবর",
    "weather": "আবহাওয়া", "time": "সময়", "date": "তারিখ",
    "battery": "ব্যাটারি", "volume": "ভলিউম", "sound": "শব্দ",
    "screen": "স্ক্রিন", "screenshot": "স্ক্রিনশট",
    "camera": "ক্যামেরা", "photo": "ছবি", "picture": "ছবি",
    "video": "ভিডিও", "message": "মেসেজ", "call": "কল করো",
    "alarm": "আলার্ম", "reminder": "রিমাইন্ডার",
    "memory": "মেমোরি", "voice": "কণ্ঠ", "mic": "মাইক",
    "computer": "কম্পিউটার", "phone": "ফোন", "mobile": "মোবাইল",
    "file": "ফাইল", "folder": "ফোল্ডার", "app": "অ্যাপ",
    "browser": "ব্রাউজার", "internet": "ইন্টারনেট",
    "light": "আলো", "torch": "টর্চ", "flashlight": "ফ্ল্যাশলাইট",
    "name": "নাম", "today": "আজকে", "tomorrow": "কালকে",
    "yesterday": "গতকাল", "morning": "সকাল", "night": "রাত",
    "cinematic": "সিনেমাটিক", "mode": "মোড",
    "love": "ভালোবাসা", "friend": "বন্ধু", "sad": "মন খারাপ",
    "happy": "খুশি", "tired": "ক্লান্ত", "angry": "রাগ",
    "lonely": "একা", "alone": "একা",
}

# English words that are app/site names: keep Latin (parsers know
# them) but normalise capitalisation variants.
_KEEP = {
    "youtube": "youtube", "google": "google", "chrome": "chrome",
    "facebook": "facebook", "whatsapp": "whatsapp",
    "messenger": "messenger", "instagram": "instagram",
    "telegram": "telegram", "spotify": "spotify",
    "notepad": "notepad", "discord": "discord",
}

_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z']*")


def is_mixed(text: str) -> bool:
    """True when the utterance mixes Bangla script with Latin words,
    or is Roman Bangla / English that we can translate."""
    t = text or ""
    has_bn = any("\u0980" <= ch <= "\u09ff" for ch in t)
    latin_words = [w.lower() for w in _TOKEN_RE.findall(t)]
    if not latin_words:
        return False
    known = sum(1 for w in latin_words if w in _WORDS or w in _KEEP)
    if has_bn:
        return known > 0
    return known >= max(1, len(latin_words) // 2)


def normalize_mixed(text: str) -> str:
    """Rewrite known mixed-language command words to Bangla canonical.

    Pure Bangla is returned unchanged.  Unknown Latin words (song /
    person / search names) are preserved as spoken.
    """
    original = (text or "").strip()
    if not original:
        return original
    if not _TOKEN_RE.search(original):
        return original  # pure Bangla script: nothing to do

    out = original
    # Phrases first, case-insensitive, whole-phrase boundaries.
    for phrase in sorted(_PHRASES, key=len, reverse=True):
        pattern = re.compile(r"(?i)(?<![A-Za-z])" + re.escape(phrase)
                             + r"(?![A-Za-z])")
        out = pattern.sub(_PHRASES[phrase], out)

    def _word(match: re.Match) -> str:
        word = match.group(0)
        low = word.lower()
        if low in _KEEP:
            return _KEEP[low]
        return _WORDS.get(low, word)

    out = _TOKEN_RE.sub(_word, out)
    # English word order "খোলো chrome" / "চালাও lalon গান" already
    # matches the Bangla parsers (verb anywhere + keyword), so no
    # reordering is needed.  Collapse the double spaces phrases left.
    out = re.sub(r"\s+", " ", out).strip()
    # "দয়া করে" at the end is politeness noise for parsers; keep it
    # only mid-sentence where it reads naturally.
    if out.endswith(" দয়া করে"):
        out = out[: -len(" দয়া করে")].strip()
    return out or original
