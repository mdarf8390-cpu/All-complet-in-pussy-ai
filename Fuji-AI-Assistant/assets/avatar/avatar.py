"""Headless avatar brain: ties emotion + lip-sync + blink + idle motion.

No GUI here -- ``ui.floating_avatar.FloatingAvatar`` renders whatever
:meth:`AvatarState.update` returns.  Keeping this logic GUI-free means
it can be unit-tested and reused by a future 3D (VRM) renderer: the
same ``emotion`` / ``mouth_open`` values would drive blendshapes.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from .animation import BlinkTimer, FrameCycler
from .emotion import Emotion, EmotionManager, normalize_emotion
from .lipsync import LipSync
from .physics import IdleMotion

ASSETS_DIR = Path(__file__).resolve().parent.parent

# emotion -> sprite path relative to assets/
EMOTION_SPRITES = {
    Emotion.NEUTRAL: "ayesha.png",
    Emotion.HAPPY: "images/happy.png",
    Emotion.THINKING: "images/thinking.png",
    Emotion.ANGRY: "images/angry.png",
    Emotion.SAD: "images/sad.png",
    Emotion.CONFUSED: "images/confused.png",
    Emotion.EXCITED: "images/excited.png",
    Emotion.LOVE: "images/love.png",
}
BLINK_SPRITE = "blink.png"
BLINK_HALF_SPRITE = "blink_half.png"
TALK_SPRITES = {1: "talk1.png", 2: "talk2.png", 3: "talk3.png"}
IDLE_SPRITES = [f"idle/{i}.png" for i in range(1, 7)]  # breath/cloth/hair sway

# Emotions whose eyes are already closed/shaped -- blinking over them
# would look wrong.
_NO_BLINK = {Emotion.HAPPY, Emotion.LOVE}


@dataclass
class AvatarFrame:
    """Everything a renderer needs for one frame."""

    emotion: Emotion
    sprite: str            # path relative to assets/, e.g. "talk2.png"
    mouth_open: float      # 0..1 (lip-sync value)
    dx: float = 0.0        # idle sway offset, px
    dy: float = 0.0        # idle bob offset, px
    blinking: bool = False
    talking: bool = False

    @property
    def sprite_path(self) -> Path:
        return ASSETS_DIR / self.sprite


class AvatarState:
    """Stateful avatar logic.  Call :meth:`update` every GUI tick."""

    def __init__(self, emotion_decay: float = 12.0):
        self.emotions = EmotionManager(decay_seconds=emotion_decay)
        self.lipsync = LipSync()
        self.blink = BlinkTimer()
        self.motion = IdleMotion()
        self.idle_cycle = FrameCycler(IDLE_SPRITES, fps=2.2, ping_pong=True)
        self._manual_mouth_until = 0.0

    # -- controls ---------------------------------------------------------
    @property
    def emotion(self) -> Emotion:
        return self.emotions.current

    def set_emotion(self, emotion) -> Emotion:
        return self.emotions.set(normalize_emotion(emotion))

    def start_talking(self) -> None:
        self.lipsync.start_talking()

    def stop_talking(self) -> None:
        self.lipsync.stop_talking()

    @property
    def talking(self) -> bool:
        return self.lipsync.talking

    def set_mouth_open(self, value: float) -> None:
        """Drive the mouth directly (e.g. from TTS amplitude)."""
        self.lipsync.set_target(value)
        self._manual_mouth_until = time.monotonic() + 0.35

    def feed_amplitude(self, amplitude: float) -> None:
        self.lipsync.feed_amplitude(amplitude)
        self._manual_mouth_until = time.monotonic() + 0.35

    # -- per-frame ----------------------------------------------------------
    def update(self, now: float | None = None) -> AvatarFrame:
        now = time.monotonic() if now is None else now
        emotion = self.emotions.current
        mouth = self.lipsync.update(now)
        talking = self.lipsync.talking or now < self._manual_mouth_until
        blink_phase = (self.blink.phase(now)
                       if not talking and emotion not in _NO_BLINK else 0)
        blinking = blink_phase == 2
        dx, dy = self.motion.offsets(now)

        talk_frame = self.lipsync.frame_index
        if talking and talk_frame:
            sprite = TALK_SPRITES[talk_frame]
        elif blink_phase == 2:
            sprite = BLINK_SPRITE
        elif blink_phase == 1:
            sprite = BLINK_HALF_SPRITE
        elif emotion is Emotion.NEUTRAL and not talking:
            sprite = self.idle_cycle.frame_at(now)
        else:
            sprite = EMOTION_SPRITES[emotion]

        return AvatarFrame(emotion=emotion, sprite=sprite, mouth_open=mouth,
                           dx=dx, dy=dy, blinking=blinking, talking=talking)


__all__ = ["AvatarState", "AvatarFrame", "EMOTION_SPRITES",
           "BLINK_SPRITE", "BLINK_HALF_SPRITE", "TALK_SPRITES",
           "IDLE_SPRITES", "ASSETS_DIR"]
