# আয়েশা রিমোট — Android APK skeleton

**Status: skeleton only. There is no APK yet, and nothing here pretends
otherwise.** This folder is the starting point for building a true
Android app later with Android Studio. Today, use the PWA served by
`remote/server.py` (open the PC's LAN URL on the phone, pair with the
PIN, "Add to Home screen").

## Honest limits — what works where

| | PWA (browser) | True APK (this skeleton, finished) |
|---|---|---|
| Push-to-talk / text commands | ✅ while page open | ✅ |
| "আয়েশা" wake word | ✅ only while app open & foreground ("সবসময় শুনো" toggle, visible indicator) | ✅ 24h, screen off |
| Background listening | ❌ browsers stop the mic when the page is hidden/closed — by design, for privacy | ✅ foreground service with permanent "আয়েশা শুনছে" notification |
| Install | ⚠️ proper install + service worker + mic need HTTPS or localhost; plain LAN `http://` may only allow a Home-screen shortcut. Tailscale HTTPS fixes this. | ✅ real install |
| Battery | Low (only while open) | Real cost: mic + wake-word engine all day, roughly a few %/hour depending on phone/engine. Offer "only while charging" option. |
| Wake a powered-off PC | ❌ neither can — WoL packet must come from a device on the home LAN (phone WoL app on same Wi-Fi, router, always-on device). The APK *could* send the magic packet itself from the phone — a genuine advantage worth adding. | ⚠️ same, but can send WoL packet natively |

Android/Play policy note: always-on microphone apps are heavily
restricted. A foreground service of type `microphone` needs a clear
user-facing purpose, explicit runtime permission grants, a visible
notification, and (for Play Store) a declaration + review for the
foreground-service type and microphone access. For personal sideloaded
use on Arafat's own phone this is fine; publishing would need that
review and a privacy policy. Never hide listening: the notification
and an in-app off switch are mandatory, ethically and by policy.

## Architecture — one Ayesha, two bodies

There is **one brain and one memory, on the PC** (`core/assistant.py`).
The phone remote is her face and hands on the phone, not a second
assistant: voice/text from the phone is routed either to the PC
(`POST /api/command`, where memory, confirmation flow and PC control
live) or to a phone-local action (WhatsApp/call/SMS/camera — things
only the phone can do). Routing in the PWA (and, later, the APK):
prefix "কম্পিউটারে/PC-তে" → PC; prefix "ফোনে" → phone; no prefix →
WhatsApp/call/SMS/camera/share go to the phone, apps/files/shutdown
and everything else go to the PC. Status syncs both ways on the
status card: PC online/task/MAC from `GET /api/status`, phone battery
from the phone itself. Consequential actions confirm on whichever
device will perform them: PC actions via Ayesha's হ্যাঁ/না pending
flow, phone sends/calls via a confirmation dialog plus the final
send/call tap in WhatsApp/the dialer. If the PC is off, the brain is
off — the phone can still do phone actions and send a Wake-on-LAN
packet (APK) / use a WoL app (PWA), but it cannot answer as Ayesha
until the PC is back.

## Phone actions & permissions

`PhoneActions.kt` (and the PWA equivalents) only ever *open* apps
prefilled — nothing sends or calls automatically, and a confirmation
dialog comes first.

| Action | Mechanism | Permission needed |
|---|---|---|
| WhatsApp chat prefilled | `ACTION_VIEW` `https://wa.me/<number>?text=` (PWA: same link) | none |
| Call | `ACTION_DIAL` `tel:` — dialer opens, he confirms | **none** (direct `ACTION_CALL` would need `CALL_PHONE` — deliberately not used) |
| SMS compose | `ACTION_SENDTO` `smsto:` + `sms_body` (PWA: `sms:` link) | none (sending directly would need `SEND_SMS` — deliberately not used) |
| Camera | `ACTION_IMAGE_CAPTURE` (PWA: file input `capture`) | none for the intent (own capture UI would need `CAMERA`) |
| Gallery | `ACTION_PICK` `image/*` | none (picker grants per-photo access; no broad storage permission) |
| Settings screens | `Settings.ACTION_*` intents (PWA: `intent://` often blocked — honest fallback message) | none |
| Share text | `ACTION_SEND` chooser (PWA: `navigator.share`) | none |
| Open app by package | `getLaunchIntentForPackage` | none (Android 11+ may need `<queries>` entries) |
| 24h wake-word listening | foreground service, type `microphone` | `RECORD_AUDIO`, `FOREGROUND_SERVICE`(+`_MICROPHONE`), `POST_NOTIFICATIONS` — all explicit grants |

## What's here

- `capacitor.config.json` — Capacitor config pointing at the PC remote
  URL (**placeholder IP — replace it**; see comments in the file).
- `android/app/src/main/AndroidManifest.xml` — permissions + service +
  boot receiver to merge into the Capacitor-generated manifest.
- `android/.../AyeshaForegroundService.kt` — foreground-service stub
  with the "আয়েশা শুনছে" notification.
- `android/.../WakeWordEngine.kt` — engine interface with Porcupine
  (needs free Picovoice AccessKey + trained "Ayesha" `.ppn`) and
  openWakeWord (needs a trained `.onnx` model) placeholders.
- `android/.../BootReceiver.kt` — restart listening after reboot,
  only if the user enabled it.
- `android/.../PhoneActions.kt` — phone-local actions (WhatsApp,
  dial, SMS, camera, gallery, settings, share, open app), all
  confirmation-first, none auto-sending/calling.

Permissions (all explicit, user-granted, explained in Bengali in-app):
`RECORD_AUDIO`, `FOREGROUND_SERVICE` (+ `..._MICROPHONE` on Android
14+), `POST_NOTIFICATIONS` (Android 13+), `RECEIVE_BOOT_COMPLETED`,
`INTERNET`. Optional: battery-optimization exemption via
`Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS` — ask only
after explaining that some phones (Xiaomi/Samsung/etc.) otherwise kill
the listening service; the user may decline and listening may stop.

## Building the real APK later

Prerequisites: Node.js, Android Studio (SDK + JDK 17), a phone with
USB debugging or an emulator.

```bash
cd android-wrapper
npm init -y
npm install @capacitor/core @capacitor/cli @capacitor/android
# edit capacitor.config.json: real PC IP / Tailscale name
npx cap add android          # generates the android/ project
# merge the skeleton files from this folder into the generated project:
#   AndroidManifest.xml entries, the three .kt files
#   (package com.arafat.ayesha.remote)
npx cap sync android
npx cap open android         # Android Studio: Run ▶, or
                             # Build > Build APK(s) for a sideloadable APK
```

Then finish the TODOs: wake-word engine + model/key, command capture
→ `POST /api/command` with the pairing token (store it in
EncryptedSharedPreferences), reply TTS, permission-request flow,
battery-exemption prompt, and a native Wake-on-LAN sender button
(UDP broadcast from the phone — the one thing the APK can do that the
PWA cannot).

Keep secrets out of git: the Picovoice AccessKey and the pairing token
never belong in source code.
