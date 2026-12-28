# Ayesha avatar assets

Ayesha is currently a **polished 2D sprite character** — not 3D. She is
drawn programmatically with Pillow on a transparent background by
`tools/generate_assets.py` (run it any time to regenerate everything;
no internet or external image URLs are involved, and the character is
ours, so there is no copyrighted wallpaper art).

## Sprites (400×520 RGBA PNG, transparent)

| File | State |
|---|---|
| `ayesha.png`, `images/ayesha.png`, `images/neutral.png` | neutral / idle |
| `idle/1.png` … `idle/3.png` | idle variants (subtle bob/sway/gaze) |
| `blink.png`, `images/blink.png` | eyes closed (blink frame) |
| `talk1.png`, `talk2.png`, `talk3.png` | talking, mouth opening increases |
| `images/happy.png` | happy |
| `images/thinking.png` | thinking |
| `images/angry.png` | angry |
| `images/sad.png` | sad |
| `images/confused.png` | confused |
| `images/excited.png` | excited |
| `images/love.png` | love |

## Sounds (`sounds/`, small synthesised WAV chimes)

`click.wav` (soft blip), `notification.wav` (two-tone ding),
`wake.wav` (rising arpeggio).

## Logic (`assets/avatar/`, headless — no GUI)

- `emotion.py` — emotion enum/manager (+ old mood aliases, keyword guess)
- `lipsync.py` — audio amplitude / timed talking → smoothed `mouth_open`
  and talk-sprite selection; feed it TTS amplitude for real lip-sync
- `animation.py` — frame cycler + blink timer
- `physics.py` — idle bob/sway offsets, spring smoothing
- `avatar.py` — `AvatarState.update()` ties it together and returns the
  sprite + offsets a renderer should show

The floating window itself is `ui/floating_avatar.py`
(`FloatingAvatar`), with `ui/avatar.py` as the in-window variant.

## Future: real floating 3D

The honest next step (documented in the project audit, §4/§10): make a
`.vrm` anime model in VRoid Studio, render it in a transparent
three.js + `@pixiv/three-vrm` web-view window, and drive it from
Python over a local WebSocket — emotion names and the `mouth_open`
value from `lipsync.py` map directly onto VRM expressions / the `aa`
blendshape, so this logic carries over unchanged.
