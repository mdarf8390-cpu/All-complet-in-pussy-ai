"""Robust Bangla understanding: unclear speech -> correct intent.

Arafat speaks, STT sometimes mishears. This layer normalizes Bangla
text, corrects common mishearings of command words, fuzzy-matches
intent keywords with a confidence score, and uses recent conversation
context — so Ayesha acts on the best interpretation instead of
constantly asking "আবার বলো". She only asks to repeat when confidence
is truly low, and risky actions still need confirmation (engine gate).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import List, Optional, Tuple

# Common STT mishearings -> canonical command word.
MISHEARINGS = {
    "ইউটিউব": ["ইউটুব", "ইউটিউভ", "ইউটিউপ", "utube", "u tube", "youtub", "ইউ টিউব"],
    "গুগল": ["গুগুল", "গুগোল", "gugol", "gogle"],
    "খোলো": ["খুলো", "খলো", "খোল", "খুলে দাও", "kholo", "khulo"],
    "খোঁজো": ["খুজো", "খোঁজ", "খুজে দাও", "khojo", "khujo"],
    "রিমাইন্ডার": ["রিমাইন্ডর", "রিমাইন্ডা", "remindar", "রিমাইন্ড"],
    "মনে করিয়ে": ["মনে করিয়ে দিও", "মনে করাইয়া", "মনে করাইও", "mone koriye"],
    "স্ক্রিন": ["স্কিন", "ইস্ক্রিন", "sreen", "scren"],
    "আয়েশা": ["আইশা", "আয়সা", "আয়েশে", "ayesa", "aisha", "আয়েশ"],
    "নোটপ্যাড": ["নোটপেড", "নোট প্যাড", "notepad"],
    "হোয়াটসঅ্যাপ": ["হোয়াটসাপ", "ওয়াটসঅ্যাপ", "whatsap", "হোয়াটস অ্যাপ"],
    "টেলিগ্রাম": ["টেলিগ্রম", "telegrm"],
    "স্পটিফাই": ["স্পটিফায়", "spotifai"],
    "ডিলিট": ["ডিলেট", "dilit", "মুছে ফেলো", "মুছে দাও"],
    "বন্ধ": ["বন্দ", "bondho", "বন্ধ করো"],
    "চালু": ["চাল", "chalu", "চালু করো"],
    "গান": ["গন", "gan"],
    "সময়": ["সমই", "shomoy", "somoy"],
    "ফেসবুক": ["ফেসবুখ", "ফেজবুক", "ফেস বুক", "fesbuk", "facebook"],
    "মেসেঞ্জার": ["মেসেনজার", "ম্যাসেঞ্জার", "messenger"],
    "ইনস্টাগ্রাম": ["ইন্সটাগ্রাম", "ইনস্টা", "instagram"],
    "টর্চ": ["টর্স", "তর্চ", "torch"],
    "ফ্ল্যাশলাইট": ["ফ্লাশলাইট", "ফ্ল্যাসলাইট", "flashlight"],
    "জ্বালাও": ["জালাও", "জালা"],
    "নিভাও": ["নিবাও", "নিবা"],
    "চালাও": ["চালা", "বাজাও", "বাজা"],
    "পাঠাও": ["পাঠা", "পাঠিয়ে দাও"],
    "ব্যাটারি": ["ব্যাটারী", "battery"],
    "ভলিউম": ["ভলিয়ম", "ভলুম", "volume"],
    "ক্যামেরা": ["কেমেরা", "camera"],
    "আবহাওয়া": ["আবহাওয়া", "weather"],
    "খারাপ": ["কারাপ", "খারাব"],
    "ভালো": ["ভাল", "বালো"],
    "কেমন": ["কেমুন", "ক্যামন"],
    "গল্প": ["গলপো", "golpo"],
    "কৌতুক": ["কৌতুখ", "জোকস"],
    # v2.8.8 everyday phrases: wrong hearing must not become a
    # different command (কি করো / কেমন আছো are chat, not actions)
    "কেমন আছো": ["কেমুন আছো", "কেমন আছ", "কেমনে আছো", "kemon acho"],
    "কি করো": ["কি কর", "কী করো", "কি করতেছো", "ki koro"],
    "আমার নাম": ["আমার নামটা", "amar nam"],
    "শুনতেছো": ["শুনতেছ", "শুনছো", "shuntecho"],
    "বুঝছো": ["বুঝছ", "বুঝেছো", "bujcho"],
}

# Intent keywords the reasoning engine understands.
INTENT_KEYWORDS = [
    "ইউটিউব", "youtube", "গুগল", "google", "ক্রোম", "chrome",
    "নোটপ্যাড", "notepad", "ভিএস কোড", "vscode", "টেলিগ্রাম", "telegram",
    "ডিসকর্ড", "discord", "স্পটিফাই", "spotify", "হোয়াটসঅ্যাপ", "whatsapp",
    "রিমাইন্ডার", "স্ক্রিন", "ডিলিট",
    # v2.4: আরও কমান্ড/অ্যাপ/অনুভূতির শব্দ — ভুল শুনলেও মিলবে
    "ফেসবুক", "facebook", "মেসেঞ্জার", "messenger", "ইনস্টাগ্রাম",
    "instagram", "টর্চ", "ফ্ল্যাশলাইট", "জ্বালাও", "নিভাও", "খোলো",
    "বন্ধ", "চালু", "চালাও", "বাজাও", "পাঠাও", "লিখো", "কল", "মেসেজ",
    "ব্যাটারি", "ভলিউম", "শব্দ", "আলো", "লক", "ক্যামেরা", "ছবি",
    "ভিডিও", "গান", "মিউজিক", "খবর", "আবহাওয়া", "গল্প", "কৌতুক",
    "খুঁজো", "সার্চ", "নোট", "কাজ", "সময়", "কম্পিউটার", "মোবাইল",
    "বিকাশ", "নগদ", "দারাজ", "খারাপ", "ভালো", "কেমন", "ক্লান্ত",
    "খুশি", "রাগ", "একা", "ধন্যবাদ", "হ্যালো",
    # v2.8.5 protected command words: never fuzzy-mangle these
    # (স্ক্রিনশট নাও was becoming স্ক্রিন নিভাও = screenshot lost).
    "স্ক্রিনশট", "screenshot", "নাও", "বাড়াও", "কমাও", "স্ক্রল",
    "ক্লিক", "টাইপ", "ওয়াইফাই", "ব্লুটুথ", "শাটডাউন", "রিস্টার্ট",
    "আনলক", "মিউট", "ব্রাইটনেস", "ফাইল", "ফোল্ডার", "ডাউনলোড",
    "আপলোড", "কপি", "পেস্ট", "সেভ", "আরাফাত", "নাম", "আজকে",
    "বার", "তারিখ", "শোনো", "দেখো", "বলো", "করো", "দাও",
    "কি", "কেমন", "আছো", "আছি", "তুমি", "আমি", "হ্যাঁ", "না",
    "ধন্যবাদ", "ভালোবাসি", "মন", "খারাপ", "ভালো", "আজ", "কাল",
]

_FILLERS = ("হুম", "আচ্ছা", "আচ্ছা শোনো", "শোনো", "এই", "ওই", "মানে", "ইয়ে")


@dataclass
class Understanding:
    original: str
    normalized: str
    corrected: str
    confidence: float
    corrections: List[Tuple[str, str]]


def normalize_bangla(text: str) -> str:
    """Unicode-normalize, unify punctuation/digits, drop fillers."""
    text = unicodedata.normalize("NFC", text or "")
    # Bengali digits -> ASCII (reminder parser also handles both)
    digits = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
    text = text.translate(digits)
    text = re.sub(r"[।,!?;:'\"()\[\]{}]", " ", text)
    text = " ".join(text.split()).strip()
    lowered = text.lower()
    for filler in _FILLERS:
        if lowered.startswith(filler + " "):
            text = text[len(filler):].strip()
            lowered = text.lower()
    return text


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1,
                           prev[j - 1] + (0 if ca == cb else 1)))
        prev = cur
    return prev[-1]


_MATRA = set("ািীুূৃেৈোৌংঃঁ্")
_SAME = {"শ": "স", "ষ": "স", "ণ": "ন", "য": "জ", "ড়": "র",
         "ঢ়": "র", "য়": "ই"}


def skeleton(text: str) -> str:
    """ধ্বনি-কাঠামো: মাত্রা বাদ, কাছাকাছি ধ্বনি এক — ভুল শোনা
    শব্দের কাঠামো প্রায় একই থাকে (ফেসবুখ ~ ফেসবুক)।"""
    out = []
    for ch in (text or "").lower():
        if ch in _MATRA:
            continue
        ch = _SAME.get(ch, ch)
        if ch.isalnum():
            out.append(ch)
    return "".join(out)


def similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    sa, sb = skeleton(a), skeleton(b)
    if sa and sa == sb:
        return 0.97
    ratio = SequenceMatcher(None, a, b).ratio()
    dist = _levenshtein(a, b)
    lev_score = 1.0 - dist / max(len(a), len(b))
    skel = 0.0
    if sa and sb:
        skel = 1.0 - _levenshtein(sa, sb) / max(len(sa), len(sb))
    return max(ratio, lev_score, skel)


def correct_mishearings(text: str) -> Tuple[str, List[Tuple[str, str]]]:
    corrections: List[Tuple[str, str]] = []
    corrected = text
    for canonical, variants in MISHEARINGS.items():
        for variant in sorted(variants, key=len, reverse=True):
            if variant == canonical:
                continue
            # Whole-token/phrase match only, so খোল inside খোলো is safe.
            pattern = r"(?<!\S)" + re.escape(variant) + r"(?!\S)"
            if re.search(pattern, corrected):
                corrected = re.sub(pattern, canonical, corrected)
                corrections.append((variant, canonical))
    # Fuzzy per-token correction for intent keywords (only close matches,
    # so normal conversation words are not mangled).
    tokens = corrected.split()
    new_tokens = []
    for token in tokens:
        if token in INTENT_KEYWORDS or len(token) < 3:
            new_tokens.append(token)
            continue
        best, best_score = None, 0.0
        for keyword in INTENT_KEYWORDS:
            if abs(len(keyword) - len(token)) > 2:
                continue
            score = similarity(token.lower(), keyword.lower())
            if score > best_score:
                best, best_score = keyword, score
        if best and best_score >= 0.82 and skeleton(token)[:1] == skeleton(best)[:1]:
            new_tokens.append(best)
            corrections.append((token, best))
        else:
            new_tokens.append(token)
    return " ".join(new_tokens), corrections


def understand(text: str, context: Optional[List[str]] = None) -> Understanding:
    """Normalize + correct + score confidence.

    Confidence: 1.0 clean command/chat, lower when many corrections
    were needed or text is very short/garbled. Context (recent user
    turns) boosts confidence when the utterance continues a topic.
    """
    normalized = normalize_bangla(text)
    corrected, corrections = correct_mishearings(normalized)
    if not corrected:
        return Understanding(text, normalized, corrected, 0.0, corrections)
    confidence = 1.0 - 0.08 * len(corrections)
    if len(corrected) <= 2:
        confidence -= 0.35
    # Garbled: many single-char tokens / no vowels-ish structure
    tokens = corrected.split()
    if tokens and sum(1 for t in tokens if len(t) == 1) / len(tokens) > 0.6:
        confidence -= 0.3
    if context:
        recent = " ".join(context[-3:]).lower()
        if any(word in recent for word in ("ইউটিউব", "youtube")) and \
                any(w in corrected for w in ("গান", "ভিডিও", "চালাও", "খোঁজো")):
            # Continuing a YouTube topic: "গানটা চালাও" means YouTube.
            if "ইউটিউব" not in corrected and "youtube" not in corrected.lower():
                corrected = "ইউটিউবে " + corrected
                corrections.append(("(context)", "ইউটিউবে"))
            confidence += 0.1
    confidence = max(0.0, min(1.0, confidence))
    return Understanding(text, normalized, corrected, confidence, corrections)


# v2.4: আয়েশা কখনো "আবার বলো" বলে না — ভুল শুনলেও সবচেয়ে
# সম্ভাব্য অর্থ ধরে কাজ/উত্তর করে। তাই সীমা প্রায় শূন্য; এই
# বার্তাটা শুধু পুরনো কোডের সামঞ্জস্যের জন্য রাখা।
LOW_CONFIDENCE = 0.05
REPEAT_REQUEST = "বুঝে নিয়েছি আরাফাত, আমি দেখছি।"
