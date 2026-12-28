"""Optional true-3D (VRM) avatar for Ayesha.

The 2D sprite in ``ui.floating_avatar`` remains the default; this package
is opt-in (``AYESHA_AVATAR_3D=1``) and needs a user-supplied ``.vrm``
model — see ``assets/models/README.md``.

    from ui.vrm_avatar import VRMAvatar
    avatar = VRMAvatar(size=360)
    ok, reason = avatar.is_available()
    if ok:
        avatar.show()
"""

from .launcher import (
    EMOTIONS,
    MODEL_ENV_VAR,
    AvatarState,
    VRMAvatar,
    is_available,
    normalize_emotion,
    resolve_model_path,
)

__all__ = [
    "VRMAvatar",
    "AvatarState",
    "is_available",
    "resolve_model_path",
    "normalize_emotion",
    "EMOTIONS",
    "MODEL_ENV_VAR",
]
