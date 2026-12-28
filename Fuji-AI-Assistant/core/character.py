"""Character switching commands (Bangla voice/text).

Characters are SEPARATE people, like changing avatar in apps:
কিমোনো আয়েশা and কালো ড্রেসের নীলা (plus any custom character
Arafat adds from his own picture).  Switching changes look + name +
greeting; brain and memory stay shared.

Commands:
* 'ক্যারেক্টার বদলাও' / 'সাজ বদলাও'      -> next character
* 'নীলাকে আনো' / 'কালো ড্রেসের মেয়েকে আনো' -> Neela
* 'আয়েশাকে আনো' / 'কিমোনো আয়েশাকে আনো'   -> Kimono Ayesha
* 'আমার ছবি যোগ করো'                     -> add own picture
"""
from __future__ import annotations

from typing import Optional

# (keywords, action, variant, reply)
_COMMANDS = [
    (("আমার ছবি যোগ করো", "নিজের ছবি যোগ করো", "ছবি যোগ করো",
      "নতুন ক্যারেক্টার যোগ করো", "add my picture"),
     "add_picture", None,
     "ঠিক আছে! তোমার ছবিটা বেছে নাও, আমি তাকে লাইভ ক্যারেক্টার "
     "বানিয়ে দিচ্ছি।"),
    (("নীলাকে আনো", "নীলা কে আনো", "কালো ড্রেসের মেয়েকে আনো",
      "কালো ড্রেসের মেয়ে", "নীলাকে ডাকো", "neela"),
     "switch", "neela",
     "আমি নীলা! কালো ড্রেসে কেমন লাগছে আমাকে?"),
    (("আয়েশাকে আনো", "কিমোনো আয়েশাকে আনো", "কিমোনো আয়েশা",
      "আয়েশাকে ডাকো", "kimono"),
     "switch", "kimono",
     "আমি আয়েশা, ফিরে এলাম! কিমোনোতে আমাকে কিউট লাগছে তো?"),
    (("ক্যারেক্টার বদলাও", "ক্যারেক্টার বদল", "সাজ বদলাও", "সাজ বদল",
      "অন্য ক্যারেক্টার", "change character", "avatar বদলাও"),
     "next", None,
     "ঠিক আছে, ক্যারেক্টার বদলে দিচ্ছি!"),
]


def parse_character_command(text: str) -> Optional[dict]:
    """Return {action, variant, reply} or None.

    Short commands only, like movement commands, so ordinary chat
    mentioning a name does not switch characters.
    """
    cleaned = (text or "").strip().lower()
    if not cleaned or len(cleaned) > 48:
        return None
    for keywords, action, variant, reply in _COMMANDS:
        for keyword in keywords:
            if keyword in cleaned:
                return {"action": action, "variant": variant,
                        "reply": reply}
    return None
