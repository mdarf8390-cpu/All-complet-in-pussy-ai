# -*- coding: utf-8 -*-
"""
voice/stt.py — Ayesha speech-to-text (canonical module; real implementation).

Engines (constructor arg or AYESHA_STT_ENGINE env var, set by core config):
  * "google"  — SpeechRecognition's recognize_google, language bn-BD
                (retries bn-IN once if nothing is understood, since the
                original code used bn-IN and it sometimes hears better).
                PRIVACY: audio is sent to Google's servers.  Only used
                when explicitly selected.
  * "offline" — fully local, audio never leaves the PC.  Tries, in order:
                1. faster-whisper (pip install faster-whisper); model
                   from AYESHA_WHISPER_MODEL (default "small"), language
                   bn.  The model auto-downloads from HuggingFace on
                   first use, then runs offline.
                2. Vosk (pip install vosk) with a Bengali model directory
                   from AYESHA_VOSK_MODEL.  See models/README.md.
                If neither is installed, SpeechUnavailableError explains
                exactly what to install — results are never faked.
  * "none"    — voice input disabled; listen_once() raises clearly.

Robustness for unclear / quiet speech (mic pipeline in
voice/audio_processing.py): recordings are high-passed, noise-suppressed,
silence-trimmed and AGC-normalised; an empty or low-confidence transcript
is retried up to 2 times on the *same* captured audio (enhanced / raw /
alternate-language variants) — but only when the audio actually contains
speech energy, so silence never triggers pointless retries.  Google
falls back bn-BD -> bn-IN; Whisper runs at temperature 0 with a Bengali
command-vocabulary initial_prompt biasing it toward words Arafat
actually says.  Transcripts get a light, meaning-safe cleanup
(cleanup_transcript).  AYESHA_STT_RETRIES (0-2, default 2) tunes retries.

All third-party imports are lazy: this module imports fine with nothing
installed.  Silence / unintelligible speech returns "" (normal); a
missing microphone, library, model or internet connection raises
SpeechUnavailableError with a Bengali + English message.
"""

from __future__ import annotations

import io
import logging
import math
import os
import re
import struct
import tempfile
import time
import wave
from typing import Callable, Optional

logger = logging.getLogger("AYESHA_VOICE")

__all__ = [
    "SpeechToText", "SpeechUnavailableError", "stt",
    "cleanup_transcript", "WHISPER_INITIAL_PROMPT",
]

SAMPLE_RATE = 16000

#: Bengali command vocabulary fed to Whisper as initial_prompt so
#: unclear speech is biased toward the words Arafat actually uses
#: (wake word, apps, reminders...).  Override: AYESHA_WHISPER_PROMPT.
WHISPER_INITIAL_PROMPT = (
    "আয়েশা, ইউটিউব খোলো, গুগল খোলো, গান বাজাও, রিমাইন্ডার দাও, "
    "আলার্ম দাও, সময় কত, আবহাওয়া কেমন, স্ক্রিনশট নাও, ফাইল খোলো, "
    "ব্রাউজার খোলো, ভলিউম বাড়াও, ভলিউম কমাও, বন্ধ করো, চালু করো, "
    "খুঁজো, দেখাও, বলো, শোনো, ধন্যবাদ। "
    # v2.8.3: Bangla+English mixed (Banglish) — he mixes languages
    "Ayesha, gan bajao please, YouTube-এ song play করো, "
    "open Chrome, volume বাড়াও, kemon acho, screen দেখো।"
)

#: Leading fillers that carry no command meaning when more speech
#: follows.  A lone "আচ্ছা" (okay) is a real answer and is kept.
_FILLER_PREFIXES = ("হুমম", "হুম", "উমম", "উম", "আচ্ছা", "hmm", "um", "uh")
_LOW_CONFIDENCE = 0.35


def cleanup_transcript(text: str) -> str:
    """Light, meaning-safe transcript cleanup.

    Collapses whitespace, drops a leading filler (হুম/আচ্ছা/...) only
    when a real command follows it, and tidies space before Bengali /
    Latin punctuation.  Never removes content words.
    """
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if not cleaned:
        return ""
    lowered = cleaned.lower()
    for filler in _FILLER_PREFIXES:
        if lowered.startswith(filler):
            rest = cleaned[len(filler):].lstrip(" ,;:।.!?-—")
            if rest:  # filler + command: keep only the command
                cleaned = rest
            break
    cleaned = re.sub(r"\s+([,;:।.!?])", r"\1", cleaned)
    return cleaned.strip(" \t\r\n,;:-—")


def _is_filler_only(text: str) -> bool:
    return bool(text) and text.strip(" ,;:।.!?").lower() in _FILLER_PREFIXES


class SpeechUnavailableError(RuntimeError):
    """Microphone / library / model / internet unavailable for STT.

    Message is Bengali first, then English, with the fix included.
    """


def _err(bn: str, en: str) -> SpeechUnavailableError:
    return SpeechUnavailableError(f"{bn} / {en}")


_OFFLINE_HELP = (
    "অফলাইন STT পাওয়া যাচ্ছে না। ইনস্টল করুন: pip install faster-whisper "
    "(প্রথমবার মডেল HuggingFace থেকে ডাউনলোড হবে, তারপর অফলাইন চলবে) "
    "অথবা pip install vosk এবং বাংলা মডেল ডাউনলোড করে AYESHA_VOSK_MODEL "
    "সেট করুন (models/README.md দেখুন)।",
    "Offline STT unavailable. Install: pip install faster-whisper "
    "(model auto-downloads from HuggingFace on first use, then runs "
    "offline), or pip install vosk plus a Bengali model directory in "
    "AYESHA_VOSK_MODEL (see models/README.md).",
)


class SpeechToText:
    """Listen once and return text, via Google or a local engine.

    >>> stt_engine = SpeechToText()            # engine from env, default google
    >>> text = stt_engine.listen_once()        # "" if nothing understood
    """

    def __init__(self, engine: Optional[str] = None, language: str = "bn-BD",
                 max_retries: Optional[int] = None):
        self.engine = (engine or os.environ.get("AYESHA_STT_ENGINE")
                       or "google").strip().lower()
        if self.engine not in ("google", "offline", "none"):
            raise ValueError(
                f"Unknown STT engine {self.engine!r}; use google|offline|none")
        self.language = language
        if max_retries is None:
            try:
                max_retries = int(os.environ.get("AYESHA_STT_RETRIES", "1"))
            except ValueError:
                max_retries = 2
        #: Quick retries on empty/low-confidence (same audio); max 2.
        self.max_retries = max(0, min(2, int(max_retries)))
        #: Confidence of the last transcript (None = engine gives none,
        #: e.g. Google) and RMS of the last captured audio.
        self.last_confidence: Optional[float] = None
        self.last_audio_rms: float = 0.0
        #: v2.7.6 শুধু-আমার-কণ্ঠ গেট: শেষ শোনা কাঁচা PCM + রায়।
        self.last_pcm: bytes = b""
        self.last_speaker_verdict: str = "unknown"
        self.last_speaker_score: Optional[float] = None
        self.last_speaker_rejected: bool = False
        self._running = False
        self._processor = None  # v2.8.7 persistent mic calibration/gain across turns
        self._whisper_model = None      # loaded lazily, cached
        self._vosk_model = None

    # ------------------------------------------------------------------ API
    # v2.7.9 barge-in hook (set by listener): fn(recent_pcm_bytes)
    on_speech_activity = None

    def listen_once(self, timeout: float = 5, phrase_time_limit: float = 10,
                    max_retries: Optional[int] = None) -> str:
        """Record one phrase from the microphone and transcribe it.

        Returns "" when nothing intelligible was heard within *timeout*
        seconds of silence.  Raises SpeechUnavailableError when the
        microphone, a required library/model, or (Google engine) the
        internet is unavailable.

        If speech energy was captured but the transcript comes back
        empty/low-confidence (unclear speech), transcription of the
        same audio is retried up to *max_retries* times (default 2,
        AYESHA_STT_RETRIES) with enhanced/raw/alternate variants —
        Arafat does not have to repeat himself.  Pure silence is
        never retried.
        """
        retries = self.max_retries if max_retries is None \
            else max(0, min(2, int(max_retries)))
        if self.engine == "none":
            raise _err("ভয়েস ইনপুট বন্ধ আছে (AYESHA_STT_ENGINE=none)।",
                       "Voice input is disabled (AYESHA_STT_ENGINE=none).")
        if self.engine == "google":
            # v2.7.9 offline work: no internet -> local STT on this
            # PC (faster-whisper/Vosk) automatically, if available.
            try:
                from core.connectivity import is_offline
                if is_offline() and (_importable("faster_whisper")
                                     or _importable("vosk")):
                    pcm = self._record_pcm(timeout, phrase_time_limit)
                    if not pcm:
                        self.last_audio_rms = 0.0
                        return ""
                    return self._transcribe_pcm_with_retries(
                        pcm, SAMPLE_RATE, retries)
            except Exception:
                pass
            # v2.7.9: same VAD capture as offline (900 ms pre-roll,
            # AGC, speaker gate, barge-in onset) then Google STT.
            # Falls back to the classic recognizer capture if the
            # frame pipeline is unavailable on this PC.
            try:
                pcm = self._record_pcm(timeout, phrase_time_limit)
            except Exception:
                return self._listen_google(timeout, phrase_time_limit,
                                           retries)
            if not pcm:
                self.last_audio_rms = 0.0
                return ""
            return self._transcribe_pcm_with_retries(
                pcm, SAMPLE_RATE, retries)
        self._offline_backend()  # fail fast with install guidance, pre-mic
        pcm = self._record_pcm(timeout, phrase_time_limit)
        if not pcm:
            self.last_audio_rms = 0.0
            return ""
        return self._transcribe_pcm_with_retries(pcm, SAMPLE_RATE, retries)

    def _with_retries(self, attempt: Callable[[int], str],
                      had_energy: bool, retries: int) -> str:
        """Run attempt(0), retrying empty/low-confidence/filler-only
        results while speech energy was present.  Keeps the best
        (highest-confidence, else longest) transcript seen."""
        best, best_conf = "", None
        for index in range(retries + 1):
            self.last_confidence = None
            text = cleanup_transcript(attempt(index) or "")
            conf = self.last_confidence
            if text and (not best
                         or (conf is not None and (best_conf is None
                                                   or conf > best_conf))
                         or (conf is None and best_conf is None
                             and len(text) > len(best))):
                best, best_conf = text, conf
            acceptable = bool(text) and not _is_filler_only(text) and (
                conf is None or conf >= _LOW_CONFIDENCE)
            if acceptable or not had_energy or index >= retries:
                break
            logger.debug("STT retry %d (text=%r conf=%s)",
                         index + 1, text, conf)
        self.last_confidence = best_conf
        return best

    def transcribe_audio_file(self, path: str) -> str:
        """Transcribe an audio file (WAV/AIFF/FLAC for Google; WAV for
        Vosk; most formats for faster-whisper)."""
        if not os.path.isfile(path):
            raise _err(f"অডিও ফাইল পাওয়া যায়নি: {path}",
                       f"Audio file not found: {path}")
        if self.engine == "none":
            raise _err("ভয়েস ইনপুট বন্ধ আছে (AYESHA_STT_ENGINE=none)।",
                       "Voice input is disabled (AYESHA_STT_ENGINE=none).")
        if self.engine == "google":
            return self._transcribe_file_google(path)
        backend = self._offline_backend()
        if backend == "whisper":
            # Retry once without the VAD filter if the first pass
            # hears nothing / is unsure (quiet or unclear speech).
            return self._with_retries(
                lambda i: self._whisper_transcribe(path, vad_filter=(i == 0)),
                had_energy=True, retries=self.max_retries)
        with wave.open(path, "rb") as wav:
            if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
                raise _err("Vosk-এর জন্য mono 16-bit WAV লাগবে।",
                           "Vosk needs a mono 16-bit WAV file.")
            pcm = wav.readframes(wav.getnframes())
            rate = wav.getframerate()
        return self._transcribe_pcm_with_retries(pcm, rate, self.max_retries)

    def transcribe_audio_bytes(self, pcm: bytes, sample_rate: int = SAMPLE_RATE) -> str:
        """Transcribe raw mono 16-bit PCM bytes (offline engines; for the
        Google engine the bytes are wrapped in WAV and sent to Google)."""
        if not pcm:
            return ""
        if self.engine == "none":
            raise _err("ভয়েস ইনপুট বন্ধ আছে (AYESHA_STT_ENGINE=none)।",
                       "Voice input is disabled (AYESHA_STT_ENGINE=none).")
        return self._transcribe_pcm_with_retries(
            pcm, sample_rate, self.max_retries)

    def _speaker_gate(self, pcm: bytes) -> bool:
        """True = অন্য কণ্ঠ/শব্দ, বাদ দাও (ফোনের মতোই)।  ছাপ
        শেখানো না থাকলে বা সন্দেহ হলে কখনো বাদ নয় (fail-open)।
        STT-তে পাঠানোর আগেই বাদ, তাই অন্যের কথা মস্তিষ্কে যায় না।"""
        self.last_pcm = pcm or b""
        self.last_speaker_rejected = False
        try:
            from .speaker import verdict
            kind, sim = verdict(pcm)
        except Exception:
            kind, sim = "unknown", None
        self.last_speaker_verdict, self.last_speaker_score = kind, sim
        if kind == "other":
            self.last_speaker_rejected = True
            logger.info("অন্য কণ্ঠ/শব্দ বাদ (মিল %.2f)", sim or 0.0)
            return True
        return False

    def record_seconds(self, seconds: float = 8.0) -> bytes:
        """কণ্ঠ শেখানোর জন্য সরাসরি 16kHz mono PCM রেকর্ড।"""
        try:
            import pyaudio
        except ImportError:
            raise _err("PyAudio ইনস্টল নেই — pip install PyAudio",
                       "PyAudio is not installed: pip install PyAudio")
        chunk = int(SAMPLE_RATE * 0.03)
        pa = pyaudio.PyAudio()
        try:
            stream = pa.open(format=pyaudio.paInt16, channels=1,
                             rate=SAMPLE_RATE, input=True,
                             frames_per_buffer=chunk)
        except OSError as exc:
            pa.terminate()
            raise _err(f"মাইক্রোফোন খোলা যাচ্ছে না: {exc}",
                       f"Could not open the microphone: {exc}")
        frames = []
        try:
            for _ in range(max(1, int(seconds / 0.03))):
                frames.append(stream.read(chunk,
                                          exception_on_overflow=False))
        finally:
            stream.stop_stream(); stream.close(); pa.terminate()
        return b"".join(frames)

    def _transcribe_pcm_with_retries(self, pcm: bytes, sample_rate: int,
                                     retries: int) -> str:
        """Transcribe PCM, retrying variants of the same audio.

        Variant order — offline: enhanced -> raw -> stronger-enhanced
        (Whisper also drops its VAD filter on the last try); Google:
        raw -> enhanced -> stronger-enhanced, bn-BD/bn-IN each time.
        Retries happen only if the audio has speech energy.
        """
        from .audio_processing import (enhance_pcm, has_speech_energy,
                                       normalize_utterance, rms)
        self.last_audio_rms = rms(pcm)
        if sample_rate == SAMPLE_RATE and self._speaker_gate(pcm):
            return ""   # অন্য কণ্ঠ/শব্দ — STT-তেই যাবে না
        had_energy = has_speech_energy(pcm)
        enhanced = {}

        def variant(index: int) -> bytes:
            if self.engine == "google":
                if index == 0:
                    # v2.8.7: first attempt already level-normalised,
                    # never faint raw — clear transcript, no retry delay
                    return normalize_utterance(pcm, sample_rate)
            elif index == 1:
                return pcm  # raw, in case enhancement hurt
            if index not in enhanced:
                strength = 0.8 if index == 0 else 1.3
                enhanced[index] = enhance_pcm(
                    pcm, sample_rate=sample_rate, strength=strength) or pcm
            return enhanced[index]

        def attempt(index: int) -> str:
            audio_pcm = variant(index)
            if self.engine == "google":
                return self._google_transcribe_pcm(audio_pcm, sample_rate)
            if self._offline_backend() == "whisper":
                return self._whisper_transcribe_pcm(
                    audio_pcm, sample_rate, vad_filter=(index < 2))
            return self._vosk_transcribe(audio_pcm, sample_rate)

        return self._with_retries(attempt, had_energy, retries)

    def _google_transcribe_pcm(self, pcm: bytes, sample_rate: int) -> str:
        """Google-transcribe raw PCM via a temp WAV (bn-BD -> bn-IN)."""
        fd, tmp = tempfile.mkstemp(suffix=".wav", prefix="ayesha_stt_")
        try:
            with os.fdopen(fd, "wb") as fh:
                with wave.open(fh, "wb") as wav:
                    wav.setnchannels(1)
                    wav.setsampwidth(2)
                    wav.setframerate(sample_rate)
                    wav.writeframes(pcm)
            return self._transcribe_file_google(tmp, _retries=0)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def availability(self) -> dict:
        """What is actually usable right now (no mic/network touched)."""
        info = {"engine": self.engine, "language": self.language,
                "google_library": _importable("speech_recognition"),
                "pyaudio": _importable("pyaudio"),
                "faster_whisper": _importable("faster_whisper"),
                "vosk": _importable("vosk"),
                "vosk_model_set": bool(os.environ.get("AYESHA_VOSK_MODEL"))}
        if self.engine == "google":
            info["ready"] = info["google_library"] and info["pyaudio"]
        elif self.engine == "offline":
            info["ready"] = info["pyaudio"] and (
                info["faster_whisper"]
                or (info["vosk"] and info["vosk_model_set"]))
        else:
            info["ready"] = False
        return info

    # ------------------------------------------------------- Google engine
    def _sr(self):
        try:
            import speech_recognition as sr
        except ImportError:
            raise _err(
                "SpeechRecognition ইনস্টল নেই। চালান: pip install SpeechRecognition PyAudio",
                "SpeechRecognition is not installed. Run: "
                "pip install SpeechRecognition PyAudio")
        return sr

    @staticmethod
    def _google_alternatives(raw):
        """[(transcript, google_confidence_or_None)] from show_all."""
        out = []
        if isinstance(raw, dict):
            for alt in raw.get("alternative") or []:
                text = (alt.get("transcript") or "").strip()
                if text:
                    conf = alt.get("confidence")
                    out.append((text, float(conf) if conf is not None
                                else None))
        elif isinstance(raw, str) and raw.strip():
            out.append((raw.strip(), None))
        return out

    @classmethod
    def _best_alternative(cls, alternatives):
        """v2.8.9: pick what he most likely SAID, not Google's
        first guess — score every alternative by known Bangla/
        command vocabulary (core.understanding.score_transcript)
        plus Google's own confidence. Returns (text, score)."""
        if not alternatives:
            return "", 0.0
        try:
            from core.understanding import score_transcript
        except Exception:
            score_transcript = lambda t: 1.0  # noqa: E731
        scored = []
        for text, conf in alternatives:
            score = score_transcript(text)
            if conf is not None:
                score += 0.3 * conf
            scored.append((score, text, conf))
        scored.sort(reverse=True)
        return scored[0][1], scored[0][0]

    def _recognize_google(self, recognizer, audio) -> str:
        """bn-BD and bn-IN race in PARALLEL (v2.8.4); v2.8.9:
        every alternative from both models is scored and the
        most believable transcript wins. A clearly-good first
        result returns at once (no wait); a doubtful one gets
        only a 0.35 s grace for the other model — understanding
        up, reply still immediate. en-US only if Bangla hears
        nothing (mixed Bangla+English)."""
        sr = self._sr()
        langs = [self.language]
        if self.language.lower().startswith("bn") \
                and self.language.lower() != "bn-in":
            langs.append("bn-IN")

        def one(lang):
            try:
                raw = recognizer.recognize_google(
                    audio, language=lang, show_all=True)
            except TypeError:  # very old SpeechRecognition
                raw = recognizer.recognize_google(audio, language=lang)
            except sr.UnknownValueError:
                return []
            return self._google_alternatives(raw)
        if len(langs) == 1:
            try:
                text, _score = self._best_alternative(one(langs[0]))
                return text
            except sr.RequestError as exc:
                raise self._google_request_error(exc)
        from concurrent.futures import (ThreadPoolExecutor, TimeoutError
                                        as FuturesTimeout, wait)
        errors = []
        pool = ThreadPoolExecutor(max_workers=2)
        try:
            futures = [pool.submit(one, lang) for lang in langs]
            pending = set(futures)
            best_text, best_score = "", 0.0
            deadline = None
            while pending:
                timeout = None
                if deadline is not None:
                    timeout = max(0.0, deadline - time.monotonic())
                    if timeout <= 0:
                        break
                done, pending = wait(pending, timeout=timeout)
                if not done:
                    break
                for fut in done:
                    try:
                        alternatives = fut.result() or []
                    except sr.RequestError as exc:
                        errors.append(exc)
                        continue
                    text, score = self._best_alternative(alternatives)
                    if text and score > best_score:
                        best_text, best_score = text, score
                if best_text and best_score >= 1.15:
                    return best_text  # clear hearing: no waiting
                if best_text and deadline is None and pending:
                    # doubtful: brief grace for the other model only
                    deadline = time.monotonic() + 0.35
            if best_text:
                return best_text
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        if errors and len(errors) == len(langs):
            raise self._google_request_error(errors[0])
        try:
            text, _score = self._best_alternative(one("en-US"))
            return text
        except sr.RequestError as exc:
            raise self._google_request_error(exc)

    @staticmethod
    def _google_request_error(exc: Exception) -> SpeechUnavailableError:
        return _err(
            "Google STT-তে পৌঁছানো যাচ্ছে না — ইন্টারনেট সংযোগ দেখুন, "
            "অথবা অফলাইন ইঞ্জিন ব্যবহার করুন (AYESHA_STT_ENGINE=offline)।",
            f"Could not reach Google STT ({exc}) — check the internet "
            "connection, or use the offline engine "
            "(AYESHA_STT_ENGINE=offline).")

    @staticmethod
    def _tune_recognizer(recognizer) -> None:
        """SpeechRecognition settings matching the VAD defaults:
        900 ms pause ends a phrase, 250 ms minimum phrase, dynamic
        energy threshold so quiet speech in a noisy room still counts."""
        recognizer.dynamic_energy_threshold = True
        recognizer.pause_threshold = 0.7  # v2.8.6: instant turn end
        recognizer.phrase_threshold = 0.15  # v2.7.9: short words count
        recognizer.energy_threshold = 28  # v2.8.8 far/faint voice: faint voice, no shouting
        recognizer.dynamic_energy_ratio = 1.12
        recognizer.non_speaking_duration = 0.4  # v2.8.6

    def _google_attempts(self, recognizer, audio, retries: int) -> str:
        """Recognize captured Google audio with enhanced-audio retries."""
        from .audio_processing import enhance_pcm, has_speech_energy, rms
        sr = self._sr()
        try:
            pcm = audio.get_raw_data(convert_rate=SAMPLE_RATE,
                                     convert_width=2)
        except Exception:
            pcm = b""
        self.last_audio_rms = rms(pcm) if pcm else 0.0
        if pcm and self._speaker_gate(pcm):
            return ""   # অন্য কণ্ঠ/শব্দ — Google-এও যাবে না
        had_energy = bool(pcm) and has_speech_energy(pcm)

        def attempt(index: int) -> str:
            if index == 0 or not pcm:
                return self._recognize_google(recognizer, audio)
            enhanced = enhance_pcm(pcm, strength=0.8 if index == 1 else 1.3)
            if not enhanced:
                return ""
            return self._recognize_google(
                recognizer, sr.AudioData(enhanced, SAMPLE_RATE, 2))

        return self._with_retries(attempt, had_energy, retries)

    def _listen_google(self, timeout: float, phrase_time_limit: float,
                       retries: int = 2) -> str:
        sr = self._sr()
        recognizer = sr.Recognizer()
        self._tune_recognizer(recognizer)
        try:
            microphone = sr.Microphone()
        except (OSError, AttributeError) as exc:
            raise _err(
                "মাইক্রোফোন পাওয়া যাচ্ছে না (PyAudio ইনস্টল আছে তো? "
                "pip install PyAudio)।",
                f"No microphone available ({exc}); is PyAudio installed? "
                "pip install PyAudio")
        try:
            with microphone as source:
                recognizer.adjust_for_ambient_noise(source, duration=0.15)
                # v2.8.2: ambient adjust must not raise the bar back
                # to shouting level — cap it low (auto-calibrate).
                recognizer.energy_threshold = min(
                    float(recognizer.energy_threshold), 55.0)
                audio = recognizer.listen(
                    source, timeout=timeout,
                    phrase_time_limit=phrase_time_limit)
        except sr.WaitTimeoutError:
            return ""
        except OSError as exc:
            raise _err(f"মাইক্রোফোন খোলা যাচ্ছে না: {exc}",
                       f"Could not open the microphone: {exc}")
        return self._google_attempts(recognizer, audio, retries)

    def _transcribe_file_google(self, path: str,
                                _retries: Optional[int] = None) -> str:
        sr = self._sr()
        recognizer = sr.Recognizer()
        self._tune_recognizer(recognizer)
        try:
            with sr.AudioFile(path) as source:
                audio = recognizer.record(source)
        except (ValueError, OSError) as exc:
            raise _err(f"অডিও ফাইল পড়া যাচ্ছে না (WAV/AIFF/FLAC লাগবে): {exc}",
                       f"Cannot read audio file (needs WAV/AIFF/FLAC): {exc}")
        retries = self.max_retries if _retries is None else _retries
        return self._google_attempts(recognizer, audio, retries)

    # ------------------------------------------------------ offline engine
    def _offline_backend(self) -> str:
        if _importable("faster_whisper"):
            return "whisper"
        if _importable("vosk"):
            return "vosk"
        raise _err(*_OFFLINE_HELP)

    def _record_pcm(self, timeout: float, phrase_time_limit: float) -> bytes:
        """Record one phrase as 16 kHz mono int16 PCM.

        Frames (30 ms) run through the adaptive VAD
        (voice/audio_processing.py: EMA noise floor, threshold =
        floor*2.2 + 0.010 RMS, 250 ms min speech, 300 ms hangover,
        900 ms end-of-speech silence, 15 s max utterance — AYESHA_VAD_*
        env vars tune it).  A 300 ms pre-roll ring buffer keeps the
        word onset that triggered detection, so quiet starts are not
        clipped.  Returns b"" on silence, so quiet rooms never reach
        the STT engine.  *phrase_time_limit* caps the phrase length.
        """
        try:
            import pyaudio
        except ImportError:
            raise _err(
                "PyAudio ইনস্টল নেই — মাইক্রোফোনের জন্য লাগবে: pip install PyAudio",
                "PyAudio is not installed (needed for the microphone): "
                "pip install PyAudio")
        from collections import deque

        from .audio_processing import FrameProcessor

        chunk = int(SAMPLE_RATE * 0.03)  # 480 samples = 30 ms
        pa = pyaudio.PyAudio()
        try:
            stream = pa.open(format=pyaudio.paInt16, channels=1,
                             rate=SAMPLE_RATE, input=True,
                             frames_per_buffer=chunk)
        except OSError as exc:
            pa.terminate()
            raise _err(f"মাইক্রোফোন খোলা যাচ্ছে না: {exc}",
                       f"Could not open the microphone: {exc}")
        # v2.8.7: reuse processor so noise-floor calibration and
        # AGC/input gain persist turn to turn (was reset every
        # listen -> every utterance started faint/deaf again).
        if self._processor is None:
            self._processor = FrameProcessor(sample_rate=SAMPLE_RATE)
        processor = self._processor
        processor.vad.reset(keep_noise_floor=True)
        vad = processor.vad
        pre_roll = deque(maxlen=30)       # v2.7.9: 900 ms pre-roll, first word never clipped
        frames = []
        raw_frames = []  # v2.8.7 raw (pre-AGC) for barge-in level
        capturing = False
        deadline = time.monotonic() + timeout
        phrase_deadline = None
        try:
            while True:
                data = stream.read(chunk, exception_on_overflow=False)
                now = time.monotonic()
                # Frame pipeline: high-pass + VAD + gate + streaming
                # AGC, so quiet speech is already levelled here.
                processed, state = processor.process(data)
                if not capturing:
                    pre_roll.append(processed)
                    raw_frames.append(data)
                    raw_frames = raw_frames[-40:]
                    if state in ("candidate", "speech"):
                        capturing = True
                        frames = list(pre_roll)
                        phrase_deadline = now + min(
                            phrase_time_limit,
                            vad.config.max_utterance_s)
                    elif now > deadline:
                        return b""
                    continue
                frames.append(processed)
                raw_frames.append(data)
                # v2.8.7 barge-in: report RAW mic (AGC-processed
                # frames are level-saturated, so her echo and his
                # voice looked identical and she never stopped).
                # Every ~120 ms with the last ~1 s, from candidate
                # onset — she goes quiet and listens at once.
                if (self.on_speech_activity is not None
                        and len(frames) % 4 == 0
                        and state in ("candidate", "speech", "hangover")):
                    try:
                        self.on_speech_activity(b"".join(raw_frames[-34:]))
                    except Exception:
                        pass
                if vad.last_event == "candidate_rejected":
                    # Click/cough, not speech: discard, keep waiting.
                    capturing = False
                    frames = []
                    pre_roll.clear()
                    if now > deadline:
                        return b""
                    continue
                if state == "utterance_end" or (
                        phrase_deadline is not None
                        and now > phrase_deadline):
                    break
        finally:
            stream.stop_stream()
            stream.close()
            pa.terminate()
        return b"".join(frames)

    def preload_offline(self) -> bool:
        """Download/load the offline model while online, so it is
        ready when the internet goes.  Safe no-op if unavailable."""
        try:
            if _importable("faster_whisper"):
                self._load_whisper()
                return True
        except Exception:
            pass
        return False

    # faster-whisper -------------------------------------------------
    def _load_whisper(self):
        if self._whisper_model is None:
            from faster_whisper import WhisperModel
            name = os.environ.get("AYESHA_WHISPER_MODEL", "small")
            logger.info("Loading faster-whisper model %r (first use "
                        "downloads it from HuggingFace, then offline)", name)
            try:
                self._whisper_model = WhisperModel(
                    name, device="cpu", compute_type="int8")
            except Exception as exc:
                raise _err(
                    f"Whisper মডেল '{name}' লোড করা যাচ্ছে না: {exc}",
                    f"Could not load Whisper model '{name}': {exc}. "
                    "First use needs internet to download it; check "
                    "AYESHA_WHISPER_MODEL.")
        return self._whisper_model

    def _whisper_language(self) -> str:
        return self.language.split("-")[0].lower()  # bn-BD -> bn

    def _whisper_kwargs(self, vad_filter: bool) -> dict:
        kwargs = {
            "language": self._whisper_language(),
            "vad_filter": vad_filter,
            "temperature": 0.0,          # deterministic, no guessing
            "beam_size": 5,
            "initial_prompt": os.environ.get(
                "AYESHA_WHISPER_PROMPT", WHISPER_INITIAL_PROMPT),
            "condition_on_previous_text": False,
        }
        if vad_filter:
            kwargs["vad_parameters"] = {"min_silence_duration_ms": 650, "threshold": 0.10, "speech_pad_ms": 500}  # v2.8.2 soft/far
        return kwargs

    def _collect_whisper(self, segments) -> str:
        """Join segments; record mean confidence from avg_logprob /
        no_speech_prob so low-confidence results can be retried."""
        parts, confidences = [], []
        for seg in segments:
            parts.append(seg.text)
            logprob = getattr(seg, "avg_logprob", None)
            if logprob is not None:
                conf = math.exp(max(-10.0, min(0.0, float(logprob))))
                no_speech = getattr(seg, "no_speech_prob", None)
                if no_speech is not None:
                    conf *= 1.0 - float(no_speech)
                confidences.append(conf)
        self.last_confidence = (sum(confidences) / len(confidences)
                                if confidences else None)
        return "".join(parts).strip()

    def _whisper_transcribe(self, path: str, vad_filter: bool = True) -> str:
        model = self._load_whisper()
        segments, _info = model.transcribe(
            path, **self._whisper_kwargs(vad_filter))
        return self._collect_whisper(segments)

    def _whisper_transcribe_pcm(self, pcm: bytes, sample_rate: int,
                                vad_filter: bool = True) -> str:
        # faster-whisper accepts a float32 NumPy array at 16 kHz; fall
        # back to a temp WAV when NumPy/sample-rate don't line up.
        try:
            import numpy as np
            if sample_rate == SAMPLE_RATE:
                audio = (np.frombuffer(pcm, dtype=np.int16)
                         .astype(np.float32) / 32768.0)
                model = self._load_whisper()
                segments, _info = model.transcribe(
                    audio, **self._whisper_kwargs(vad_filter))
                return self._collect_whisper(segments)
        except ImportError:
            pass
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            wav.writeframes(pcm)
        fd, tmp = tempfile.mkstemp(suffix=".wav", prefix="ayesha_stt_")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(buffer.getvalue())
            return self._whisper_transcribe(tmp, vad_filter=vad_filter)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    # Vosk -----------------------------------------------------------
    def _load_vosk(self):
        if self._vosk_model is None:
            model_dir = os.environ.get("AYESHA_VOSK_MODEL", "").strip()
            if not model_dir or not os.path.isdir(model_dir):
                raise _err(
                    "Vosk বাংলা মডেল পাওয়া যাচ্ছে না। মডেল ডাউনলোড করে "
                    "AYESHA_VOSK_MODEL-এ তার ফোল্ডারের পথ দিন "
                    "(models/README.md দেখুন)।",
                    "Vosk Bengali model not found. Download it and set "
                    "AYESHA_VOSK_MODEL to its folder (see models/README.md).")
            from vosk import Model
            self._vosk_model = Model(model_dir)
        return self._vosk_model

    def _vosk_transcribe(self, pcm: bytes, sample_rate: int) -> str:
        import json
        from vosk import KaldiRecognizer
        recognizer = KaldiRecognizer(self._load_vosk(), sample_rate)
        try:
            recognizer.SetWords(True)  # per-word confidences
        except Exception:
            pass
        recognizer.AcceptWaveform(pcm)
        result = json.loads(recognizer.FinalResult())
        words = result.get("result") or []
        confs = [float(w["conf"]) for w in words if "conf" in w]
        self.last_confidence = (sum(confs) / len(confs)) if confs else None
        return (result.get("text") or "").strip()

    # ------------------------------------------- legacy compat (core/tests)
    def start(self) -> bool:
        self._running = True
        return True

    def stop(self) -> bool:
        self._running = False
        return True

    def set_language(self, language: str) -> None:
        self.language = language

    def recognize(self, timeout: float = 5, phrase_time_limit: float = 10) -> str:
        """Legacy wrapper: like listen_once() but returns "" (and logs)
        instead of raising, matching the old stub's contract for
        core.voice_manager.  New code should use listen_once()."""
        try:
            return self.listen_once(timeout, phrase_time_limit)
        except SpeechUnavailableError as exc:
            logger.warning("STT unavailable: %s", exc)
            return ""

    def status(self) -> dict:
        info = self.availability()
        info.update({"module": "SpeechToText", "running": self._running,
                     "max_retries": self.max_retries,
                     "last_confidence": self.last_confidence,
                     "last_audio_rms": self.last_audio_rms})
        return info


def _importable(module: str) -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


#: Shared instance for legacy `from voice.stt import stt` imports.
#: Construction touches no microphone, library or network.
stt = SpeechToText()
