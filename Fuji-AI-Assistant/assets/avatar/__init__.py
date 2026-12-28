"""Ayesha avatar logic (headless): emotion, lip-sync, animation, physics.

The GUI lives in ``ui.floating_avatar``; this package only decides
*what* to show.  See ``assets/README.md`` for the sprite set and the
future 3D/VRM path.
"""

from .animation import BlinkTimer, FrameCycler
from .avatar import AvatarFrame, AvatarState
from .emotion import (AyeshaEmotion, Emotion, EmotionManager, emotion_reply,
                      normalize_emotion)
from .lipsync import LipSync, amplitude_to_mouth, mouth_to_frame
from .physics import IdleMotion, Spring, bob_offset, sway_offset

__all__ = [
    "AvatarFrame", "AvatarState", "AyeshaEmotion", "BlinkTimer", "Emotion",
    "EmotionManager", "FrameCycler", "IdleMotion", "LipSync", "Spring",
    "amplitude_to_mouth", "bob_offset", "emotion_reply", "mouth_to_frame",
    "normalize_emotion", "sway_offset",
]
