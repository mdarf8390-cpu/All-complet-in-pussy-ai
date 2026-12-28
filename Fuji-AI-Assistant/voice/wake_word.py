# -*- coding: utf-8 -*-
"""
voice/wake_word.py — Ayesha wake-word matching on transcribed text.

This is a *text* matcher: some STT engine first turns audio into text
(see voice/stt.py), then this module decides whether the text addresses
Ayesha and extracts the command after the wake word.  For fully local
audio wake-word detection see voice/offline_wake.py; this text check is
also the fallback when no wake-word model is installed.

Matching is tolerant of case ("Hey AYESHA"), punctuation
("আয়েশা, গান বাজাও।" -> "গান বাজাও") and Bengali nukta variants
(আয়েশা with য় U+09DF or য+় U+09AF U+09BC both match; ZWJ/ZWNJ ignored).

It is also *fuzzy*, because Arafat may speak slightly unclearly and STT
mis-hears: known mis-hearings (আইশা, আয়সা, আয়েশে, aisha, ayesa, ...)
match directly, and anything within a small Levenshtein edit distance
of আয়েশা/ayesha matches with a confidence score — see
fuzzy_match_wake_word() -> (matched, confidence, stripped_command).
Confidence 1.0 = exact, ~0.9 = known variant, 0.62-0.85 = fuzzy
("medium": still wake, but the caller can mark it).  Fuzzy matches
need higher confidence mid-sentence than at the start/end or after
"hey/হে", so ordinary conversation does not wake her by accident.
contains_wake_word()/strip_wake_word() keep their original signatures
and now benefit from the fuzzy matching automatically.

Extra wake words: per call, or globally via the AYESHA_WAKE_WORDS
environment variable (comma-separated) which core config may set.
No third-party dependencies.
"""

from __future__ import annotations

import os
import re
import unicodedata
from typing import Iterable, List, Optional, Sequence, Tuple

__all__ = [
    "WAKE_WORDS", "WAKE_VARIANTS", "OFF_WORDS", "normalize_text",
    "contains_wake_word", "strip_wake_word", "find_wake_word",
    "fuzzy_match_wake_word", "match_wake_word", "levenshtein",
    "edit_distance", "contains_off_word", "default_wake_words",
    "WakeWordDetector", "MEDIUM_CONFIDENCE",
]

#: Canonical wake phrases; longer phrases are tried first so
#: "hey ayesha" wins over the bare "ayesha" inside it.
WAKE_WORDS: List[str] = [
    "আয়েশা শোনো",
    "আয়েশা ওয়েক আপ",
    "ayesha wake up",
    "hey ayesha",
    "হে আয়েশা",
    "আয়েশা",
    "ayesha",
]

#: Known STT mis-hearings / unclear-speech variants of আয়েশা.  These
#: match with high (not perfect) confidence.  "এশা" was in the original
#: code and is kept.
WAKE_VARIANTS: List[str] = [
    "হে আইশা", "ও আয়েশা", "এই আয়েশা", "hey aisha", "hi ayesha",
    "আইশা", "আয়সা", "আয়েশে", "আয়শা", "আইসা", "আয়েষা", "আয়েশ",
    "আয়িসা", "এশা",
    "aisha", "ayesa", "ayisha", "aysha", "aiesha", "ayeshaa", "aayesha",
]

#: Below this a fuzzy match is rejected; [MEDIUM, 0.85) = "medium"
#: confidence (wake, but mark it); >= 0.85 is treated as confident.
MEDIUM_CONFIDENCE = 0.62
_CONFIDENT = 0.85

#: Words that, right before a fuzzy token, signal direct address.
_ADDRESS_PREFIXES = {"hey", "hi", "হে", "ও", "এই", "ওই"}

#: Phrases that put Ayesha back to sleep (used by WakeWordDetector).
OFF_WORDS: List[str] = ["আয়েশা বন্ধ হয়ে যাও", "বন্ধ হয়ে যাও", "শোনা বন্ধ", "ঘুমিয়ে যাও", "ঘুমাও", "বন্ধ হও", "stop listening", "sleep"]

# Precomposed Bengali nukta letters -> decomposed form, so both spellings
# of আয়েশা normalise identically however the STT spelled it.
_NUKTA_MAP = {
    "\u09df": "\u09af\u09bc",  # য় -> য + ়
    "\u09dc": "\u09a1\u09bc",  # ড় -> ড + ়
    "\u09dd": "\u09a2\u09bc",  # ঢ় -> ঢ + ়
}
_INVISIBLE = {"\u200c", "\u200d", "\ufeff"}  # ZWNJ, ZWJ, BOM


def _normalize_char(ch: str) -> str:
    if ch in _INVISIBLE:
        return ""
    ch = _NUKTA_MAP.get(ch, ch).lower()
    # Punctuation/symbols become spaces; letters, Bengali vowel signs
    # (categories Mn/Mc) and digits are kept.
    if unicodedata.category(ch)[0] in ("P", "S"):
        return " "
    return ch


def _normalize_with_map(text: str) -> Tuple[str, List[int]]:
    """Normalise *text*; index_map[i] = offset of normalised char i in the
    original, so matches can be cut out of the original string."""
    text = unicodedata.normalize("NFC", text or "")
    out: List[str] = []
    index_map: List[int] = []
    for pos, ch in enumerate(text):
        for nch in _normalize_char(ch):
            out.append(nch)
            index_map.append(pos)
    collapsed: List[str] = []
    collapsed_map: List[int] = []
    prev_space = True  # also strips leading space
    for ch, pos in zip(out, index_map):
        if ch.isspace():
            if prev_space:
                continue
            collapsed.append(" ")
            collapsed_map.append(pos)
            prev_space = True
        else:
            collapsed.append(ch)
            collapsed_map.append(pos)
            prev_space = False
    if collapsed and collapsed[-1] == " ":
        collapsed.pop()
        collapsed_map.pop()
    return "".join(collapsed), collapsed_map


def normalize_text(text: str) -> str:
    """Return the normalised form used for matching."""
    return _normalize_with_map(text)[0]


def default_wake_words() -> List[str]:
    """Wake words from AYESHA_WAKE_WORDS (comma list) or the built-ins."""
    raw = os.environ.get("AYESHA_WAKE_WORDS", "").strip()
    if raw:
        words = [w.strip() for w in raw.split(",") if w.strip()]
        if words:
            return words
    return list(WAKE_WORDS)


def _resolve(wake_words: Optional[Iterable[str]]) -> List[str]:
    words = list(wake_words) if wake_words is not None else default_wake_words()
    seen, resolved = set(), []
    for word in sorted(words, key=len, reverse=True):
        norm = normalize_text(word)
        if norm and norm not in seen:
            seen.add(norm)
            resolved.append(norm)
    return resolved


def levenshtein(a: str, b: str) -> int:
    """Classic Levenshtein edit distance (insert/delete/substitute)."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(
                previous[j] + 1,          # deletion
                current[j - 1] + 1,       # insertion
                previous[j - 1] + (ca != cb),  # substitution
            ))
        previous = current
    return previous[-1]


edit_distance = levenshtein

# Bengali letters STT commonly confuses; folding them before measuring
# distance makes আয়সা/আয়েষা count as near-misses, not different words.
_FOLD_MAP = {
    "\u09b6": "\u09b8", "\u09b7": "\u09b8",  # শ, ষ -> স
    "\u09a3": "\u09a8",                        # ণ -> ন
    "\u09dc": "\u09b0", "\u09dd": "\u09b0",  # ড়, ঢ় -> র
    "\u09af": "\u099c",                        # য -> জ (য় already decomposed)
}


def _fold(word: str) -> str:
    return "".join(_FOLD_MAP.get(ch, ch) for ch in word)


def _max_distance(length: int) -> int:
    """Edit-distance budget by word length (short words: stricter)."""
    if length <= 4:
        return 1
    if length <= 7:
        return 2
    return 3


def _tokens(normalized: str, index_map: List[int]):
    """(token, orig_start, orig_end) for each normalised token."""
    tokens = []
    for match in re.finditer(r"\S+", normalized):
        start = index_map[match.start()]
        end = index_map[match.end() - 1] + 1
        tokens.append((match.group(), start, end))
    return tokens


def _command_around(text: str, start: int, end: int) -> str:
    after = text[end:].strip(" \t\r\n,;:।.!?—-")
    if after:
        return after
    return text[:start].strip(" \t\r\n,;:।.!?—-")


def _match_detail(text: str, wake_words: Optional[Iterable[str]] = None,
                  min_confidence: float = MEDIUM_CONFIDENCE):
    """Best wake match as dict(start, end, word, confidence) or None.

    Exact canonical phrases score 1.0, known variants 0.92, fuzzy
    edit-distance matches score 1 - dist/max_len (folded comparison).
    A custom *wake_words* list replaces the built-ins entirely (exact +
    fuzzy against those words only).
    """
    if not text:
        return None
    normalized, index_map = _normalize_with_map(text)
    if not normalized:
        return None
    custom = wake_words is not None or bool(
        os.environ.get("AYESHA_WAKE_WORDS", "").strip())
    exact = [(w, 1.0) for w in _resolve(wake_words)]
    if not custom:
        exact += [(normalize_text(w), 0.92) for w in WAKE_VARIANTS]

    best = None
    for word, confidence in exact:
        match = re.search(r"(?<![\w\u0980-\u09ff])" + re.escape(word)
                          + r"(?![\w\u0980-\u09ff])", normalized)
        if match is None:
            continue
        candidate = {
            "start": index_map[match.start()],
            "end": index_map[match.end() - 1] + 1,
            "word": word, "confidence": confidence,
        }
        # Earliest wins; at the same spot the longer/more confident wins
        # ("hey ayesha" over the "ayesha" inside it).
        if best is None or candidate["start"] < best["start"] or (
                candidate["start"] == best["start"]
                and candidate["end"] > best["end"]):
            best = candidate
    if best is not None:
        return best

    # Fuzzy: compare each token with the single-word targets.
    targets = [w for w, _ in exact if " " not in w]
    tokens = _tokens(normalized, index_map)
    for pos, (token, start, end) in enumerate(tokens):
        if len(token) < 3:
            continue
        # আয়েশাকে/আয়েশার (case suffix) = talking *about* her.
        if any(token.startswith(base)
               and token[len(base):] in ("কে", "র", "এর", "দের", "কেই",
                                         "তে", "থেকে")
               for base in targets):
            continue
        addressed = (
            pos <= 1 or pos == len(tokens) - 1
            or (pos > 0 and tokens[pos - 1][0] in _ADDRESS_PREFIXES))
        for target in targets:
            # Same script only: a Bengali token never fuzzy-matches a
            # Latin target or vice versa (distances would be noise).
            if bool(re.search(r"[\u0980-\u09ff]", token)) != bool(
                    re.search(r"[\u0980-\u09ff]", target)):
                continue
            if token.startswith(target) and token[len(target):] in (
                    "কে", "র", "এর", "দের", "কেই", "তে", "থেকে"):
                continue
            dist = levenshtein(_fold(token), _fold(target))
            if dist == 0 or dist > _max_distance(max(len(token), len(target))):
                continue
            confidence = 1.0 - dist / max(len(token), len(target))
            # Mid-sentence fuzzy hits need to be clearly the wake word;
            # at the edges / after "hey" a medium match still wakes.
            needed = min_confidence if addressed else max(min_confidence, 0.75)
            if confidence < needed:
                continue
            # Include a preceding address word ("হে আয়সা") in the span
            # so it is stripped from the command too.
            span_start = start
            if pos > 0 and tokens[pos - 1][0] in _ADDRESS_PREFIXES:
                span_start = tokens[pos - 1][1]
            candidate = {"start": span_start, "end": end, "word": token,
                         "confidence": round(confidence, 3)}
            if best is None or confidence > best["confidence"]:
                best = candidate
    return best


def fuzzy_match_wake_word(text: str,
                          wake_words: Optional[Iterable[str]] = None,
                          min_confidence: float = MEDIUM_CONFIDENCE
                          ) -> Tuple[bool, float, str]:
    """Fuzzy wake-word match -> (matched, confidence, stripped_command).

    >>> fuzzy_match_wake_word("আয়সা গান বাজাও")[0:2]
    (True, 0.92)
    >>> fuzzy_match_wake_word("আজ আবহাওয়া কেমন")
    (False, 0.0, '')
    """
    found = _match_detail(text, wake_words, min_confidence)
    if found is None:
        return (False, 0.0, "")
    return (True, found["confidence"],
            _command_around(text, found["start"], found["end"]))


def match_wake_word(text: str, wake_words: Optional[Iterable[str]] = None,
                    min_confidence: float = MEDIUM_CONFIDENCE) -> dict:
    """Detailed match: {matched, confidence, command, matched_text,
    medium} — *medium* marks a fuzzy wake the caller may want to flag."""
    found = _match_detail(text, wake_words, min_confidence)
    if found is None:
        return {"matched": False, "confidence": 0.0, "command": "",
                "matched_text": "", "medium": False}
    return {
        "matched": True,
        "confidence": found["confidence"],
        "command": _command_around(text, found["start"], found["end"]),
        "matched_text": text[found["start"]:found["end"]],
        "medium": found["confidence"] < _CONFIDENT,
    }


def find_wake_word(text: str, wake_words: Optional[Iterable[str]] = None
                   ) -> Optional[Tuple[int, int, str]]:
    """Earliest wake-word occurrence as (start, end, word) with offsets
    into the *original* string, or None.  Word boundaries are required
    so a longer Bengali word merely containing এশা does not fire;
    known variants and fuzzy near-misses are included."""
    found = _match_detail(text, wake_words)
    if found is None:
        return None
    return (found["start"], found["end"], found["word"])


def contains_wake_word(text: str, wake_words: Optional[Iterable[str]] = None) -> bool:
    """True if *text* addresses Ayesha (exact, variant, or fuzzy)."""
    return _match_detail(text, wake_words) is not None


def strip_wake_word(text: str, wake_words: Optional[Iterable[str]] = None) -> str:
    """The command part of *text* with the wake word removed.

    "আয়েশা, গান বাজাও" -> "গান বাজাও"; "hey ayesha open youtube" ->
    "open youtube"; fuzzy "আয়সা গান বাজাও" -> "গান বাজাও".  If nothing
    follows but something precedes the wake word ("গান বাজাও আয়েশা"),
    the preceding part is the command.  Returns "" for a bare wake word
    (listen again for the command) and for text with no wake word —
    contains_wake_word() tells them apart.
    """
    return fuzzy_match_wake_word(text, wake_words)[2]


def contains_off_word(text: str, off_words: Optional[Sequence[str]] = None) -> bool:
    """True if *text* contains a sleep/off phrase (word-boundary matched)."""
    if not text:
        return False
    normalized = normalize_text(text)
    for word in off_words if off_words is not None else OFF_WORDS:
        norm = normalize_text(word)
        if norm and re.search(r"(?<![\w\u0980-\u09ff])" + re.escape(norm)
                              + r"(?![\w\u0980-\u09ff])", normalized):
            return True
    return False


class WakeWordDetector:
    """Stateful active/sleep wrapper (backwards-compatible API: the
    original check() returned "activated"/"deactivated"/None)."""

    def __init__(self, wake_words: Optional[Iterable[str]] = None):
        self.wake_words = list(wake_words) if wake_words is not None else None
        self.active = False
        self.last_confidence = 0.0
        self.last_medium = False

    def check(self, text: str) -> Optional[str]:
        if not text:
            return None
        if not self.active:
            matched, confidence, _ = fuzzy_match_wake_word(
                text, self.wake_words)
            self.last_confidence = confidence
            self.last_medium = matched and confidence < _CONFIDENT
            if matched:
                self.active = True
                return "activated"
        elif contains_off_word(text):
            self.active = False
            return "deactivated"
        return None

    def is_active(self) -> bool:
        return self.active

    def match(self, text: str) -> Tuple[bool, float, str]:
        """(matched, confidence, stripped_command) for *text*."""
        return fuzzy_match_wake_word(text, self.wake_words)

    def contains(self, text: str) -> bool:
        return contains_wake_word(text, self.wake_words)

    def strip(self, text: str) -> str:
        return strip_wake_word(text, self.wake_words)
