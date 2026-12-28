"""Ayesha UI: floating avatar window and in-window avatar widget.

Importing this package does not create any window.
"""

from .avatar import AvatarManager, AvatarService, AvatarWidget
from .floating_avatar import (EMOTIONS, ClickClassifier, Emotion,
                              FloatingAvatar, FloatingCharacterWindow,
                              available_variants)

__all__ = ["FloatingAvatar", "FloatingCharacterWindow", "AvatarWidget",
           "AvatarManager", "AvatarService", "Emotion", "EMOTIONS",
           "ClickClassifier", "available_variants"]
