"""Voice catalog: many cute female options + male options.

Edge-TTS Bangla voices are few (bn-BD Nabanita/Pradeep, bn-IN
Tanishaa/Bashkar), so cute variants are created with pitch/rate
adjustments on top — higher pitch + slightly faster = cuter.
Choice persists in ayesha_settings.json (tts_voice/tts_pitch/tts_rate).
Switch by UI picker, preview button, or voice command 'ভয়েস বদলাও'.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional


@dataclass(frozen=True)
class VoiceOption:
    key: str
    name_bn: str
    edge_voice: str
    pitch_hz: int = 0      # Edge-TTS pitch offset in Hz
    rate_percent: int = 0  # Edge-TTS rate offset in %
    gender: str = "female"
    description_bn: str = ""


VOICE_OPTIONS: List[VoiceOption] = [
    VoiceOption("cute_ayesha", "কিউট আয়েশা", "bn-BD-NabanitaNeural",
                pitch_hz=18, rate_percent=12, gender="female",
                description_bn="সবচেয়ে কিউট, চিকন মিষ্টি কণ্ঠ"),
    VoiceOption("misty", "মিষ্টি", "bn-BD-NabanitaNeural",
                pitch_hz=12, rate_percent=10, gender="female",
                description_bn="মিষ্টি আর প্রাণবন্ত"),
    VoiceOption("norom", "নরম", "bn-BD-NabanitaNeural",
                pitch_hz=4, rate_percent=2, gender="female",
                description_bn="নরম, শান্ত, ধীরে বলে"),
    VoiceOption("nabanita", "নবনীতা (আসল)", "bn-BD-NabanitaNeural",
                gender="female", description_bn="বাংলাদেশি আসল কণ্ঠ"),
    VoiceOption("tanishaa_cute", "তানিশা কিউট", "bn-IN-TanishaaNeural",
                pitch_hz=16, rate_percent=10, gender="female",
                description_bn="কলকাতার কিউট কণ্ঠ"),
    VoiceOption("tanishaa", "তানিশা", "bn-IN-TanishaaNeural",
                gender="female", description_bn="কলকাতার মেয়েলি কণ্ঠ"),
    VoiceOption("chotto", "ছোট্ট আয়েশা", "bn-IN-TanishaaNeural",
                pitch_hz=38, rate_percent=14, gender="female",
                description_bn="ছোট্ট বাচ্চার মতো কিউট"),
    # v2.6: আরও সুন্দর মেয়েলি কণ্ঠ (Nabanita/Tanishaa-র নতুন রূপ)
    VoiceOption("ruposhi", "রূপসী আয়েশা", "bn-BD-NabanitaNeural",
                pitch_hz=14, rate_percent=8, gender="female",
                description_bn="রূপসী, মিষ্টি-উজ্জ্বল কণ্ঠ"),
    VoiceOption("surela", "সুরেলা", "bn-BD-NabanitaNeural",
                pitch_hz=8, rate_percent=4, gender="female",
                description_bn="সুরেলা, ধীর-মসৃণ কণ্ঠ"),
    VoiceOption("adure", "আদুরে আয়েশা", "bn-IN-TanishaaNeural",
                pitch_hz=24, rate_percent=8, gender="female",
                description_bn="আদুরে, খুব কিউট কণ্ঠ"),
    VoiceOption("hasikhushi", "হাসিখুশি", "bn-BD-NabanitaNeural",
                pitch_hz=18, rate_percent=14, gender="female",
                description_bn="হাসিখুশি, প্রাণবন্ত কণ্ঠ"),
    VoiceOption("snigdho", "স্নিগ্ধ", "bn-IN-TanishaaNeural",
                pitch_hz=4, rate_percent=2, gender="female",
                description_bn="স্নিগ্ধ, শান্ত-নরম কণ্ঠ"),
    VoiceOption("madhuri", "মাধুরী", "bn-IN-TanishaaNeural",
                pitch_hz=10, rate_percent=6, gender="female",
                description_bn="মাধুরী, মিষ্টি-গভীর কণ্ঠ"),
    # v2.7.6: আরও স্বাভাবিক মানুষের মতো কণ্ঠ (ধীর/ভাঙা নয়)
    VoiceOption("pranobonto", "প্রাণবন্ত আয়েশা", "bn-BD-NabanitaNeural",
                pitch_hz=20, rate_percent=16, gender="female",
                description_bn="প্রাণবন্ত, ঝরঝরে স্বাভাবিক কথা"),
    VoiceOption("shanto_misty", "শান্ত মিষ্টি", "bn-IN-TanishaaNeural",
                pitch_hz=8, rate_percent=6, gender="female",
                description_bn="শান্ত অথচ সাবলীল মিষ্টি কণ্ঠ"),
    VoiceOption("jhorjhore", "ঝরঝরে আয়েশা", "bn-BD-NabanitaNeural",
                pitch_hz=10, rate_percent=18, gender="female",
                description_bn="দ্রুত, পরিষ্কার, মানুষের মতো সাবলীল"),
    VoiceOption("pradeep", "প্রদীপ (ছেলেলি)", "bn-BD-PradeepNeural",
                gender="male", description_bn="বাংলাদেশি ছেলেলি কণ্ঠ"),
    VoiceOption("bashkar", "ভাস্কর (ছেলেলি)", "bn-IN-BashkarNeural",
                gender="male", description_bn="কলকাতার ছেলেলি কণ্ঠ"),
]

PREVIEW_LINE = "হ্যালো আরাফাত, আমি আয়েশা। এই কণ্ঠে আমার কথা কেমন শোনাচ্ছে, বলো তো?"


def list_voices() -> List[VoiceOption]:
    return list(VOICE_OPTIONS)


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
    ))
