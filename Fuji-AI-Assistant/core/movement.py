"""Avatar movement commands (Bangla, fuzzy) -> movement action.

'হাত নাড়ো' wave, 'নাচো' dance, 'দৌড়াও' run, 'হাঁটো' walk,
'এদিকে যাও' move left, 'লাফ দাও' jump, 'ঘুরো' spin, 'বসো' sit,
'ঘুমাও' sleep, 'থামো' stop.  She understands Bangla (and speaks it
back via Bangla TTS) for every command.
Ayesha acknowledges cutely while doing it.
"""

from __future__ import annotations

from typing import Optional

# (keywords, movement, position, cute acknowledgement)
_COMMANDS = [
    # v2.8.0 Desktop Mate (আগে রাখা, যাতে 'বসো' ধরে না ফেলে)
    (("টাস্কবারে বসো", "টাস্কবারে বস", "taskbar"), "sit_taskbar", None,
     "টাস্কবারে বসে পা দোলাচ্ছি! 📌"),
    (("জানালায় বসো", "জানালার ওপরে বসো", "উইন্ডোতে বসো",
      "window-এ বসো", "জানালায় বস"), "sit_window", None,
     "জানালার ওপরে বসছি! 🪟"),
    (("পা দোলাও", "পা দোলা"), "dangle", None,
     "পা দোলাচ্ছি, কী মজা! 🎵"),
    (("নিজে নিজে ঘোরো", "ডেস্কটপে ঘোরো", "ঘুরে বেড়াও",
      "desktop mate", "ডেস্কটপ মেট"), "wander", None,
     "ডেস্কটপে ঘুরতে বেরোলাম! 🚶"),
    (("মাউসের কাছে এসো", "কার্সরের কাছে", "মাউসের কাছে আয়"),
     "follow_mouse", None, "মাউসের কাছে এলাম! 🖱️"),
    (("উঁকি দাও", "লুকোচুরি", "ধার থেকে দেখো"), "peek", None,
     "উঁকি দিচ্ছি! 👀"),
    (("আড়মোড়া", "stretch"), "stretch", None,
     "আহ্, একটু আড়মোড়া ভাঙি! 🌸"),
    (("হাত নাড়ো", "হাত নাড়", "হাত নাড়াও", "হাতটা নাড়ো", "wave",
      "হাই বলো", "হ্যালো বলো"), "wave", None,
     "হাই হাই! হাত নাড়ছি! 👋"),
    (("নাচো", "নাচ", "dance", "নেচে"), "dance", None,
     "হিহি, নাচছি! দেখো দেখো! 🎵"),
    (("দৌড়াও", "দৌড়া", "run", "দৌড়ে যাও"), "run", None,
     "দৌড়াচ্ছি! ধরতে পারবে না!"),
    (("হাঁটো", "হাঁটা", "walk", "হেঁটে যাও"), "walk", None,
     "আচ্ছা, আস্তে আস্তে হাঁটছি।"),
    (("লাফ দাও", "লাফাও", "jump", "লাফ"), "jump", None,
     "হুপ! লাফ দিলাম!"),
    (("ঘুরো", "ঘুরপাক", "spin", "ঘুরে যাও"), "spin", None,
     "ঘুরছি ঘুরছি, মাথা ঘুরছে!"),
    (("ঘুমাও", "ঘুমিয়ে", "sleep", "ঘুম"), "sleep", None,
     "হুমম, একটু ঘুমাই তাহলে… ডাকলেই উঠব।"),
    (("বসো", "বসে", "sit"), "sit", None,
     "আচ্ছা, বসে পড়লাম।"),
    (("থামো", "থাম", "stop", "থেমে যাও"), "stop", None,
     "ঠিক আছে, থামলাম।"),
    (("উপরে যাও", "উপরে", "top"), "move_to", "top",
     "উপরে যাচ্ছি!"),
    (("নিচে যাও", "নিচে", "bottom"), "move_to", "bottom",
     "নিচে নামছি।"),
    (("বামে যাও", "এদিকে যাও", "এদিকে এসো", "বাম দিকে"), "move_to", "left",
     "এদিকে আসছি!"),
    (("ডানে যাও", "ওদিকে যাও", "ডান দিকে"), "move_to", "right",
     "ওদিকে যাচ্ছি!"),
    (("মাঝখানে যাও", "মাঝে এসো", "center"), "move_to", "center",
     "মাঝখানে এলাম!"),
    (("কাছে এসো", "কাছে আয়"), "move_to", "bottom-right",
     "এই তো, কাছে এলাম!"),
]


def parse_movement(text: str) -> Optional[dict]:
    """Return {movement, position, reply} or None if not a movement command.

    Short commands only: a long chat sentence mentioning 'নাচ' in passing
    should not make her dance. We require the command keyword to be a
    large part of the utterance.
    """
    cleaned = (text or "").strip().lower()
    if not cleaned or len(cleaned) > 40:
        return None
    for keywords, movement, position, reply in _COMMANDS:
        for keyword in keywords:
            if keyword in cleaned:
                # 'থামো' etc inside longer sentences still counts if short.
                return {"movement": movement, "position": position,
                        "reply": reply}
    return None
