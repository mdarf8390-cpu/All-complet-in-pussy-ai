"""Voice catalog: many female options (visible in the voice place)
+ male options.

v2.7.9 natural human speech: every model sits in a human pitch/rate
range (pitch 0..+16 Hz, rate +3..+10%) so Ayesha talks at a normal
pace with natural intonation — never slow, drawn-out, chipmunk-thin
or broken.  The default is "স্বাভাবিক আয়েশা" (natural, Muse-like).
Edge-TTS Bangla voices are few (bn-BD Nabanita/Pradeep, bn-IN
Tanishaa/Bashkar), so variants are pitch/rate shades of those.
Choice persists in ayesha_settings.json (tts_voice/tts_pitch/tts_rate).
Switch from the visible voice list in the side panel, the preview
button, or by voice: 'ভয়েস বদলাও' / 'রূপসী ভয়েস দাও'.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional


@dataclass(frozen=True)
class VoiceOption:
    key: str
    name_bn: str
    edge_voice: str
    pitch_hz: int = 0      # Edge-TTS pitch offset in Hz (human range)
    rate_percent: int = 5  # Edge-TTS rate offset in % (normal pace)
    gender: str = "female"
    description_bn: str = ""


# Female models first — the side panel shows every one of them as a
# visible tappable row (● selected / ○ others), no dropdown hunting.
VOICE_OPTIONS: List[VoiceOption] = [
    VoiceOption("sweet_sensitive", "মিষ্টি নরম আয়েশা",
                "bn-BD-NabanitaNeural",
                pitch_hz=8, rate_percent=3, gender="female",
                description_bn="মিষ্টি, নরম, অনুভূতি-ভরা কণ্ঠ — রোবটের মতো নয়, "
                               "মন খারাপে নরম, খুশিতে উজ্জ্বল"),
    VoiceOption("natural_ayesha", "স্বাভাবিক আয়েশা",
                "bn-BD-NabanitaNeural",
                pitch_hz=6, rate_percent=6, gender="female",
                description_bn="একদম স্বাভাবিক মানুষের মতো, Muse-এর মতো সাবলীল"),
    VoiceOption("cute_ayesha", "কিউট আয়েশা", "bn-BD-NabanitaNeural",
                pitch_hz=14, rate_percent=8, gender="female",
                description_bn="কিউট, মিষ্টি কণ্ঠ"),
    VoiceOption("misty", "মিষ্টি", "bn-BD-NabanitaNeural",
                pitch_hz=10, rate_percent=7, gender="female",
                description_bn="মিষ্টি আর প্রাণবন্ত"),
    VoiceOption("norom", "নরম", "bn-BD-NabanitaNeural",
                pitch_hz=2, rate_percent=4, gender="female",
                description_bn="নরম, শান্ত, স্বাভাবিক গতিতে বলে"),
    VoiceOption("nabanita", "নবনীতা (আসল)", "bn-BD-NabanitaNeural",
                pitch_hz=0, rate_percent=5, gender="female",
                description_bn="বাংলাদেশি আসল কণ্ঠ"),
    VoiceOption("tanishaa_cute", "তানিশা কিউট", "bn-IN-TanishaaNeural",
                pitch_hz=12, rate_percent=8, gender="female",
                description_bn="কলকাতার কিউট কণ্ঠ"),
    VoiceOption("tanishaa", "তানিশা", "bn-IN-TanishaaNeural",
                pitch_hz=0, rate_percent=5, gender="female",
                description_bn="কলকাতার মেয়েলি কণ্ঠ"),
    VoiceOption("chotto", "ছোট্ট আয়েশা", "bn-IN-TanishaaNeural",
                pitch_hz=16, rate_percent=9, gender="female",
                description_bn="ছোট্ট, আদুরে কণ্ঠ"),
    VoiceOption("ruposhi", "রূপসী আয়েশা", "bn-BD-NabanitaNeural",
                pitch_hz=10, rate_percent=6, gender="female",
                description_bn="রূপসী, মিষ্টি-উজ্জ্বল কণ্ঠ"),
    VoiceOption("surela", "সুরেলা", "bn-BD-NabanitaNeural",
                pitch_hz=6, rate_percent=4, gender="female",
                description_bn="সুরেলা, মসৃণ কণ্ঠ"),
    VoiceOption("adure", "আদুরে আয়েশা", "bn-IN-TanishaaNeural",
                pitch_hz=14, rate_percent=7, gender="female",
                description_bn="আদুরে, খুব কিউট কণ্ঠ"),
    VoiceOption("hasikhushi", "হাসিখুশি", "bn-BD-NabanitaNeural",
                pitch_hz=12, rate_percent=9, gender="female",
                description_bn="হাসিখুশি, প্রাণবন্ত কণ্ঠ"),
    VoiceOption("snigdho", "স্নিগ্ধ", "bn-IN-TanishaaNeural",
                pitch_hz=2, rate_percent=4, gender="female",
                description_bn="স্নিগ্ধ, শান্ত-নরম কণ্ঠ"),
    VoiceOption("madhuri", "মাধুরী", "bn-IN-TanishaaNeural",
                pitch_hz=7, rate_percent=5, gender="female",
                description_bn="মাধুরী, মিষ্টি-গভীর কণ্ঠ"),
    VoiceOption("pranobonto", "প্রাণবন্ত আয়েশা",
                "bn-BD-NabanitaNeural",
                pitch_hz=12, rate_percent=9, gender="female",
                description_bn="প্রাণবন্ত, ঝরঝরে স্বাভাবিক কথা"),
    VoiceOption("shanto_misty", "শান্ত মিষ্টি", "bn-IN-TanishaaNeural",
                pitch_hz=6, rate_percent=5, gender="female",
                description_bn="শান্ত অথচ সাবলীল মিষ্টি কণ্ঠ"),
    VoiceOption("jhorjhore", "ঝরঝরে আয়েশা", "bn-BD-NabanitaNeural",
                pitch_hz=8, rate_percent=10, gender="female",
                description_bn="পরিষ্কার, মানুষের মতো সাবলীল"),
    VoiceOption("pradeep", "প্রদীপ (ছেলেলি)", "bn-BD-PradeepNeural",
                pitch_hz=0, rate_percent=5, gender="male",
                description_bn="বাংলাদেশি ছেলেলি কণ্ঠ"),
    VoiceOption("bashkar", "ভাস্কর (ছেলেলি)", "bn-IN-BashkarNeural",
                pitch_hz=0, rate_percent=5, gender="male",
                description_bn="কলকাতার ছেলেলি কণ্ঠ"),
]

DEFAULT_VOICE_KEY = "sweet_sensitive"

PREVIEW_LINE = ("হ্যালো আরাফাত, আমি আয়েশা। "
                "তোমার পাশে থাকতে আমার খুব ভালো লাগে, জানো? "
                "এই মিষ্টি কণ্ঠটা কেমন লাগছে, বলো তো?")


def list_voices() -> List[VoiceOption]:
    return list(VOICE_OPTIONS)


def female_voices() -> List[VoiceOption]:
    """All female models — shown visibly in the voice place."""
    return [o for o in VOICE_OPTIONS if o.gender == "female"]


def male_voices() -> List[VoiceOption]:
    return [o for o in VOICE_OPTIONS if o.gender == "male"]


def get_voice(key: str) -> Optional[VoiceOption]:
    for option in VOICE_OPTIONS:
        if option.key == key or option.name_bn == key:
            return option
    return None


def next_voice(current_key: str) -> VoiceOption:
    keys = [o.key for o in VOICE_OPTIONS]
    if current_key in keys:
        return VOICE_OPTIONS[(keys.index(current_key) + 1) % len(VOICE_OPTIONS)]
    return VOICE_OPTIONS[0]


def is_voice_change_command(text: str) -> bool:
    cleaned = (text or "").lower()
    return any(phrase in cleaned for phrase in (
        "ভয়েস বদলাও", "কণ্ঠ বদলাও", "voice বদলাও", "change voice",
        "অন্য কণ্ঠ", "কিউট ভয়েস", "cute voice",
        "স্বাভাবিক ভয়েস", "মেয়েলি ভয়েস", "মিষ্টি ভয়েস",
        "নরম ভয়েস", "sweet voice",
    ))
