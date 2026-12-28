"""Translator plugin: Bengali <-> English.

Real translation via ``argostranslate`` when installed (offline,
needs its language packages).  Without it, a small built-in word map
covers common words/phrases; anything beyond that gets a clear
Bengali explanation instead of a made-up translation.

    অনুবাদ করো ধন্যবাদ     -> thank you
    translate hello       -> হ্যালো
"""

from __future__ import annotations

import logging
import re
from typing import Dict, Optional

logger = logging.getLogger(__name__)

# Common words/phrases, Bengali -> English.
BN_TO_EN: Dict[str, str] = {
    "হ্যালো": "hello", "ধন্যবাদ": "thank you", "কেমন আছো": "how are you",
    "ভালো আছি": "I am fine", "ভালো": "good", "খারাপ": "bad",
    "হ্যাঁ": "yes", "না": "no", "ঠিক আছে": "okay",
    "শুভ সকাল": "good morning", "শুভ রাত্রি": "good night",
    "শুভ বিকেল": "good afternoon", "শুভ সন্ধ্যা": "good evening",
    "বিদায়": "goodbye", "আসসালামু আলাইকুম": "peace be upon you",
    "আমি": "I", "তুমি": "you", "আমার": "my", "তোমার": "your",
    "নাম": "name", "বাংলাদেশ": "Bangladesh", "ঢাকা": "Dhaka",
    "ভালোবাসা": "love", "বন্ধু": "friend", "পরিবার": "family",
    "মা": "mother", "বাবা": "father", "ভাই": "brother", "বোন": "sister",
    "পানি": "water", "খাবার": "food", "বই": "book", "স্কুল": "school",
    "বাড়ি": "home", "কাজ": "work", "সময়": "time", "আজ": "today",
    "আগামীকাল": "tomorrow", "গতকাল": "yesterday", "সকাল": "morning",
    "রাত": "night", "দিন": "day", "সুন্দর": "beautiful",
    "খুশি": "happy", "দুঃখিত": "sorry", "অনুগ্রহ করে": "please",
    "সাহায্য": "help", "বুঝেছি": "I understand",
    "বুঝতে পারিনি": "I did not understand",
}
EN_TO_BN: Dict[str, str] = {v.lower(): k for k, v in BN_TO_EN.items()}

NO_ENGINE_MESSAGE_BN = (
    "দুঃখিত, এই বাক্যটা অনুবাদ করতে পারলাম না। পূর্ণ অনুবাদের জন্য "
    "argos-translate ইনস্টল করে বাংলা↔ইংরেজি ভাষা প্যাকেজ নামাতে হবে "
    "(pip install argostranslate)। সাধারণ কিছু শব্দ আমি এমনিতেই পারি।"
)


def _argos_translate(text: str, from_code: str, to_code: str) -> Optional[str]:
    try:
        import argostranslate.translate as argos
    except Exception:
        return None
    try:
        result = argos.translate(text, from_code, to_code)
        return result if result and result != text else None
    except Exception as exc:
        logger.info("argos-translate failed: %s", exc)
        return None


def _is_bengali(text: str) -> bool:
    return any("\u0980" <= ch <= "\u09ff" for ch in text)


def translate(text: str, target: Optional[str] = None) -> Dict:
    """Translate *text* (auto-detect direction unless *target* is
    ``"en"``/``"bn"``).  Returns ``{ok, text, source}`` where source is
    ``argos`` / ``wordmap``; on failure ``{ok: False, message_bn}``."""
    cleaned = str(text or "").strip().strip("।.?!")
    if not cleaned:
        return {"ok": False, "message_bn": "কী অনুবাদ করব বলো।"}
    source_code = "bn" if _is_bengali(cleaned) else "en"
    target_code = target or ("en" if source_code == "bn" else "bn")

    via_argos = _argos_translate(cleaned, source_code, target_code)
    if via_argos:
        return {"ok": True, "text": via_argos, "source": "argos"}

    word_map = BN_TO_EN if target_code == "en" else EN_TO_BN
    key = cleaned if target_code == "en" else cleaned.lower()
    if key in word_map:
        return {"ok": True, "text": word_map[key], "source": "wordmap"}
    # Word-by-word fallback only if every word is known.
    words = key.split()
    if len(words) > 1 and all(w in word_map for w in words):
        return {"ok": True, "source": "wordmap",
                "text": " ".join(word_map[w] for w in words)}
    return {"ok": False, "message_bn": NO_ENGINE_MESSAGE_BN}


class TranslatorPlugin:
    name = "translator"
    description_bn = "বাংলা↔ইংরেজি অনুবাদ"

    def can_handle(self, text: str) -> bool:
        lowered = str(text or "").lower()
        return "অনুবাদ" in lowered or lowered.startswith("translate")

    def handle(self, text: str) -> str:
        cleaned = re.sub(r"^(অনুবাদ করো|অনুবাদ কর|অনুবাদ|translate)\s*[:\-]?\s*",
                         "", str(text).strip(), flags=re.I)
        result = translate(cleaned)
        return result["text"] if result["ok"] else result["message_bn"]


translator_plugin = TranslatorPlugin()

__all__ = ["TranslatorPlugin", "translator_plugin", "translate",
           "BN_TO_EN", "EN_TO_BN"]
