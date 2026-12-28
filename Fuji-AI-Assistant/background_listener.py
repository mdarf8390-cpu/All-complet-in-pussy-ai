# -*- coding: utf-8 -*-
"""
background_listener.py — Ayesha wake-word listener (importable + CLI).

PRIVACY / গোপনীয়তা — read before enabling
------------------------------------------
* This listener is OFF by default in the main app.  Nothing listens
  until core code explicitly constructs WakeWordListener and calls
  start() (main.py gates that on AYESHA_LISTENER_ENABLED).
* Engine choice decides where your voice goes:
    - AYESHA_STT_ENGINE=offline  -> audio NEVER leaves this PC.
      Local path: microphone frames -> energy VAD gate ->
      openWakeWord model if installed (voice/offline_wake.py),
      otherwise offline STT (faster-whisper/Vosk, voice/stt.py)
      with the wake word matched on the transcribed text as fallback.
    - AYESHA_STT_ENGINE=google   -> every heard phrase is sent to
      Google's servers for transcription.  Only use this if you
      explicitly choose it; it is never selected silently.
* While running, state changes are reported through on_state_change
  ('listening' | 'awake' | 'idle' | 'error') so the UI can always show
  a visible listening indicator.  stop() releases the microphone.

Mic pipeline / tuned defaults (noisy room, PC mic; voice/audio_processing.py)
----------------------------------------------------------------------------
Always listening should mean "understands even slightly unclear
speech", so heard phrases run: high-pass 80 Hz -> spectral-subtraction
noise suppression -> silence trim -> AGC to 0.12 RMS (peak limiter
0.95) -> noise gate.  Voice activity is an adaptive energy VAD:
30 ms frames, threshold = noise_floor*2.2 + 0.010 RMS (EMA noise
floor), 250 ms minimum speech (clicks rejected), 300 ms hangover,
900 ms end-of-speech silence, 15 s max utterance.  Tune with
AYESHA_VAD_* env vars (see voice/audio_processing.py).

Wake matching is fuzzy (voice/wake_word.py): আয়েশা plus mis-hearings
আইশা/আয়সা/আয়েশে/aisha/ayesa/... and small edit-distance near-misses.
Confidence 1.0 exact, ~0.92 known variant, 0.62-0.85 medium/fuzzy.
A medium-confidence wake still wakes her — it is marked in the
on_state_change detail ("[fuzzy wake 0.67] ...") and in
listener.last_wake_confidence / .last_wake_medium — and the command
text is passed onward untouched for core's fuzzy intent handling.
AYESHA_WAKE_MIN_CONFIDENCE raises/lowers the 0.62 floor.
Empty/low-confidence transcripts are retried inside STT on the same
audio (max 2, only with speech energy), so he need not repeat himself.

Usage from the main app:
    listener = WakeWordListener(on_command=handle_command,
                                on_state_change=update_indicator)
    listener.start()   # background thread
    listener.stop()

The listener knows nothing about the brain/automation: on_command(text)
is supplied by the caller.  (The old version imported the broken
ai.reasoning_engine and character_launcher; both are gone.)

CLI (prints heard commands, echoes them via TTS if available):
    python background_listener.py [--engine offline|google] [--no-tts]

Imports are fully lazy: importing this module needs no microphone,
speech_recognition, PyAudio or any optional package.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Callable, Iterable, Optional

logger = logging.getLogger("AYESHA_VOICE")

__all__ = [
    "WakeWordListener", "BackgroundVoiceListener",
    "listener_enabled_from_env", "start_background_listener", "main",
]

StateCallback = Callable[[str, str], None]


def listener_enabled_from_env() -> bool:
    """AYESHA_LISTENER_ENABLED: 1/true/yes/on enables; default OFF."""
    return os.environ.get("AYESHA_LISTENER_ENABLED", "").strip().lower() \
        in ("1", "true", "yes", "on")


class WakeWordListener:
    """Listen for "আয়েশা / ayesha", then deliver the command.

    on_command(text)       called with the command after the wake word
                           (listening again first if the wake word came
                           alone).  Runs on the listener thread — keep it
                           quick or hand off to your own queue.
    stt / tts              injectable; defaults are built lazily from
                           voice.stt / voice.tts (engine from env).
    wake_words             optional override list (else AYESHA_WAKE_WORDS
                           env or built-ins).
    on_state_change(state, detail)
                           'listening' | 'awake' | 'idle' | 'error'.
    prompt                 optional spoken prompt (via tts) after a bare
                           wake word, e.g. "বলুন".  None = silent.
    """

    def __init__(self, on_command: Callable[[str], None], stt=None, tts=None,
                 wake_words: Optional[Iterable[str]] = None,
                 on_state_change: Optional[StateCallback] = None,
                 on_barge_in=None,
                 prompt: Optional[str] = None,
                 command_timeout: float = 8.0,
                 phrase_time_limit: float = 15.0,
                 min_wake_confidence: Optional[float] = None):
        if not callable(on_command):
            raise TypeError("on_command must be callable")
        self.on_command = on_command
        self.on_barge_in = on_barge_in  # v2.7.9: stop her mid-speech
        self._stt = stt
        self._tts = tts
        self.wake_words = list(wake_words) if wake_words is not None else None
        self.on_state_change = on_state_change
        self.prompt = prompt if prompt is not None else "শুনতেছি"
        self.conversation_active = False
        self.command_timeout = command_timeout
        self.phrase_time_limit = phrase_time_limit
        if min_wake_confidence is None:
            try:
                min_wake_confidence = float(os.environ.get(
                    "AYESHA_WAKE_MIN_CONFIDENCE", "0.62"))
            except ValueError:
                min_wake_confidence = 0.62
        self.min_wake_confidence = min_wake_confidence
        #: Last wake match quality; medium = fuzzy wake (still wakes).
        self.last_wake_confidence = 0.0
        self.last_wake_medium = False
        self.last_wake_text = ""
        self._frame_processor = None
        self.state = "idle"
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._wake_detector = None
        self._wake_detector_checked = False

    # ------------------------------------------------------------- control
    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        """Start listening on a background thread.  False if already on."""
        if self.is_running:
            return False
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="ayesha-listener", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        """Stop listening and release the microphone (idempotent)."""
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._set_state("idle", "stopped")

    # ------------------------------------------------------------ plumbing
    @property
    def stt(self):
        if self._stt is None:
            from voice.stt import SpeechToText
            self._stt = SpeechToText()  # engine from AYESHA_STT_ENGINE
        return self._stt

    @property
    def tts(self):
        if self._tts is None:
            from voice.tts import TextToSpeech
            self._tts = TextToSpeech()
        return self._tts

    def _set_state(self, state: str, detail: str = "") -> None:
        # De-duplicate: 'listening' is re-asserted every loop iteration,
        # but the UI callback should only fire on an actual change
        # (awake/error always fire, they carry new detail).
        changed = state != self.state or state in ("awake", "error")
        self.state = state
        if changed and self.on_state_change is not None:
            try:
                self.on_state_change(state, detail)
            except Exception:
                logger.exception("on_state_change callback raised")

    def _offline_wake_detector(self):
        """openWakeWord detector if usable, else None (checked once).

        Only for the offline engine: with Google STT the text wake-word
        check is the path, and no local model is needed."""
        if self._wake_detector_checked:
            return self._wake_detector
        self._wake_detector_checked = True
        try:
            if getattr(self.stt, "engine", None) != "offline":
                return None
            from voice.offline_wake import OfflineWakeWord
            detector = OfflineWakeWord()
            if detector.is_available:
                self._wake_detector = detector
                logger.info("Offline wake word active: %s",
                            detector.model_path)
            else:
                logger.info("No local wake-word model (%s); using offline "
                            "STT + text wake-word fallback",
                            detector.availability()["hint"])
        except Exception:
            logger.exception("Offline wake detector check failed; "
                             "using STT text fallback")
        return self._wake_detector

    # ------------------------------------------------------- frame pipe
    def process_audio_frame(self, frame):
        """Run one mic frame through high-pass -> adaptive VAD -> noise
        gate -> streaming AGC.  Returns (processed_frame, vad_state)
        where vad_state is silence|candidate|speech|hangover|
        utterance_end.  Used by the offline wake path and available
        to any caller capturing its own frames."""
        if self._frame_processor is None:
            from voice.audio_processing import FrameProcessor
            self._frame_processor = FrameProcessor()
        return self._frame_processor.process(frame)

    # ------------------------------------------------------------ main loop
    def handle_text(self, text: str) -> Optional[str]:
        """Wake-word logic on already-transcribed text (testable).

        Fuzzy: mis-hearings (আইশা/আয়সা/aisha/ayesa) and edit-distance
        near-misses wake her too; quality is recorded in
        last_wake_confidence / last_wake_medium.  Returns the command
        string, "" for a bare wake word (caller should listen again),
        or None when Ayesha was not addressed."""
        return self.handle_text_detailed(text)[0]

    def handle_text_detailed(self, text: str):
        """(command_or_None, confidence, medium) for transcribed text."""
        from voice.wake_word import match_wake_word
        if not text:
            return None, 0.0, False
        result = match_wake_word(text, self.wake_words,
                                 min_confidence=self.min_wake_confidence)
        self.last_wake_confidence = result["confidence"]
        self.last_wake_medium = bool(result["medium"])
        self.last_wake_text = result["matched_text"]
        if not result["matched"]:
            return None, result["confidence"], False
        return result["command"], result["confidence"], result["medium"]

    def _wake_detail(self, detail: str) -> str:
        if self.last_wake_medium:
            return (f"[fuzzy wake {self.last_wake_confidence:.2f}] "
                    f"{detail}").strip()
        return detail

    def _deliver(self, command: str) -> None:
        command = (command or "").strip()
        if not command:
            return
        # v2.8.6: her own voice bouncing back is not a command —
        # drop it here so she never answers herself in a loop.
        try:
            from voice.echo_guard import is_echo, strip_echo_words
            if is_echo(command):
                rest = strip_echo_words(command)
                if len(rest.split()) >= 2:
                    command = rest  # v2.8.7 his barge-in words survive
                else:
                    self._set_state("ignored", "নিজের কণ্ঠের প্রতিধ্বনি বাদ")
                    return
        except Exception:
            pass
        # Command goes to on_command untouched; only the state detail
        # carries the fuzzy-wake mark for the UI/log.
        self._set_state("awake", self._wake_detail(command))
        try:
            self.on_command(command)
        except Exception:
            logger.exception("on_command callback raised for %r", command)

    def _listen_for_command(self) -> str:
        """After a bare wake word: optional prompt, then one phrase."""
        if self.prompt:
            try:
                self.tts.speak(self.prompt, blocking=True)
            except Exception:
                logger.exception("Wake prompt TTS failed")
        text = self.stt.listen_once(
            timeout=self.command_timeout,
            phrase_time_limit=self.phrase_time_limit)
        if getattr(self.stt, "last_speaker_rejected", False):
            self._set_state("ignored", "অন্য কণ্ঠ/শব্দ বাদ")
            return ""
        return text

    def _run(self) -> None:
        from voice.stt import SpeechUnavailableError
        backoff = 1.0
        self._set_state("listening", "started")
        while not self._stop.is_set():
            iteration_start = time.monotonic()
            try:
                detector = self._offline_wake_detector()
                if detector is not None:
                    # Local audio wake word: frames -> VAD -> model.
                    # Blocks until wake or stop; audio stays on this PC.
                    if not detector.listen(stop_event=self._stop):
                        break
                    self.last_wake_confidence = 1.0
                    self.last_wake_medium = False
                    self._set_state("awake", "wake word")
                    self.conversation_active = True
                    self._deliver(self._listen_for_command())
                else:
                    # Phrase path: STT (offline local, or Google only if
                    # explicitly configured) -> text wake-word check.
                    try:
                        self.stt.on_speech_activity = self.on_barge_in
                    except Exception:
                        pass
                    text = self.stt.listen_once(
                        timeout=5, phrase_time_limit=self.phrase_time_limit)
                    if getattr(self.stt, "last_speaker_rejected", False):
                        # v2.7.6: অন্য মানুষ/গান/আশপাশের শব্দ —
                        # জাগবেও না, উত্তরও দেবে না, শুধু বাদ।
                        self._set_state("ignored", "অন্য কণ্ঠ/শব্দ বাদ")
                        continue
                    if text:
                        logger.debug("Heard: %s", text)
                        from voice.wake_word import contains_off_word
                        if contains_off_word(text) and (
                                self.conversation_active or
                                self.handle_text(text) is not None):
                            # “আয়েশা বন্ধ হয়ে যাও” — তখনই ঘুমাবে
                            self.conversation_active = False
                            self._set_state("idle", "sleeping")
                            try:
                                self.tts.speak(
                                    "ঠিক আছে, ঘুমিয়ে গেলাম। আবার ডাকলেই জাগবো।",
                                    blocking=True)
                            except Exception:
                                pass
                            continue
                        if self.conversation_active:
                            # জেগে থাকলে প্রতিটা কথাই নির্দেশ, নাম লাগবে না;
                            # বন্ধ না বলা পর্যন্ত সক্রিয় থাকবে (continuous,
                            # কোনো beep/on-off cycling নেই)
                            cmd = self.handle_text(text)
                            if cmd == "":
                                # শুধু নাম ডেকেছে: একবার সাড়া, কমান্ড নয়
                                self._set_state(
                                    "awake", self._wake_detail("wake word"))
                                continue
                            self._deliver(cmd if cmd else text)
                            continue
                        command = self.handle_text(text)
                        if command is None:
                            pass  # not addressed to Ayesha; keep listening
                        elif command:
                            self.conversation_active = True
                            self._deliver(command)
                        else:
                            self.conversation_active = True
                            self._set_state(
                                "awake", self._wake_detail("wake word"))
                            self._deliver(self._listen_for_command())
                backoff = 1.0
                if not self._stop.is_set():
                    self._set_state("listening", "")
                # Pace the loop: a real listen blocks for seconds, but a
                # stubbed/instant STT must not busy-spin the CPU.
                elapsed = time.monotonic() - iteration_start
                if elapsed < 0.2:
                    self._stop.wait(0.2 - elapsed)
            except SpeechUnavailableError as exc:
                # Missing mic/library/model/internet: report, back off,
                # retry — never a tight crash loop, never silent death.
                self._set_state("error", str(exc))
                logger.warning("Listener unavailable, retry in %.0fs: %s",
                               backoff, exc)
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 30.0)
            except Exception as exc:  # keep the thread alive, visibly
                self._set_state("error", str(exc))
                logger.exception("Listener error, retry in %.0fs", backoff)
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 30.0)
        self._set_state("idle", "stopped")


#: Backwards-compatible name from the original module.
BackgroundVoiceListener = WakeWordListener


def start_background_listener(on_command: Optional[Callable[[str], None]] = None,
                              **kwargs) -> WakeWordListener:
    """Create + start a listener (defaults to printing commands)."""
    listener = WakeWordListener(
        on_command or (lambda text: print(f"কমান্ড / command: {text}")),
        **kwargs)
    listener.start()
    return listener


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(
        description="Ayesha wake-word listener (Ctrl+C to stop)")
    parser.add_argument("--engine", choices=("offline", "google"),
                        help="STT engine (default: AYESHA_STT_ENGINE or google)")
    parser.add_argument("--no-tts", action="store_true",
                        help="do not echo commands back via TTS")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    if args.engine:
        os.environ["AYESHA_STT_ENGINE"] = args.engine

    from voice.stt import SpeechToText
    stt = SpeechToText()
    if stt.engine == "google":
        print("⚠ Google STT: শোনা কথা Google-এর সার্ভারে যাবে। "
              "অফলাইনের জন্য --engine offline ব্যবহার করুন।")
        print("⚠ Google STT sends heard speech to Google's servers. "
              "Use --engine offline to keep audio on this PC.")
    else:
        print("🔒 Offline STT: অডিও এই কম্পিউটারেই থাকবে। "
              "/ Audio stays on this PC.")

    tts = None
    if not args.no_tts:
        from voice.tts import TextToSpeech
        tts = TextToSpeech()

    def on_command(text: str) -> None:
        print(f"🎤 কমান্ড / command: {text}")
        if tts is not None:
            tts.speak(f"শুনেছি: {text}")

    def on_state(state: str, detail: str) -> None:
        print(f"[{state}] {detail}".rstrip())

    listener = WakeWordListener(on_command=on_command, stt=stt, tts=tts,
                                on_state_change=on_state, prompt="বলুন")
    listener.start()
    print("আয়েশা শুনছে… 'আয়েশা' বলে কমান্ড দিন (Ctrl+C বন্ধ)।")
    try:
        while listener.is_running:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nবন্ধ করা হচ্ছে… / stopping")
    finally:
        listener.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
