# -*- coding: utf-8 -*-
"""
voice/offline_wake.py — fully local wake-word detection (no audio leaves
the PC), plus an energy/VAD gate.

How it works
------------
* If the `openwakeword` package is installed (pip install openwakeword)
  and a wake-word model file is available, 16 kHz mono int16 microphone
  frames are scored locally by that model; crossing the threshold fires
  the callback.  Model lookup order:
      1. AYESHA_WAKE_MODEL env var (path to a .onnx/.tflite model)
      2. a models/ directory next to the project root
         (first *.onnx / *.tflite file found there)
  Honest note: there is NO pretrained "ayesha" wake-word model.
  openWakeWord ships generic phrases (e.g. "hey jarvis", "alexa"); to
  wake on "আয়েশা/ayesha" you must train a custom model — see
  models/README.md.  Until then, either use a generic phrase model, or
  use the fallback below.
* Frames first run through the mic pipeline (voice/audio_processing.py:
  high-pass -> adaptive VAD -> noise gate -> streaming AGC), so quiet or
  unclear speech reaches the wake model levelled and cleaned.
* Fallback (always available, still fully local): an energy VAD gate
  decides whether speech is present, the phrase is transcribed by the
  offline STT (voice/stt.py, engine="offline"), and the wake word is
  matched on the resulting text (voice/wake_word.py).  The background
  listener wires this up automatically when no wake model is present.
  Audio still never leaves the PC; it just costs more CPU than a tiny
  wake model because every spoken phrase is transcribed.

This module imports fine with nothing installed; check
OfflineWakeWord().availability() / .is_available for a clear state
instead of guessing.
"""

from __future__ import annotations

import logging
import os
import struct
import threading
from pathlib import Path
from typing import Callable, List, Optional, Sequence

logger = logging.getLogger("AYESHA_VOICE")

__all__ = ["OfflineWakeWord", "EnergyVadGate", "find_wake_model"]

SAMPLE_RATE = 16000
FRAME_SAMPLES = 1280  # 80 ms at 16 kHz — openWakeWord's expected chunk


def find_wake_model(explicit: Optional[str] = None) -> Optional[str]:
    """Locate a wake-word model file (env var, then bundled models/)."""
    candidate = explicit or os.environ.get("AYESHA_WAKE_MODEL", "").strip()
    if candidate:
        return candidate if os.path.isfile(candidate) else None
    # voice/ -> project root -> models/
    models_dir = Path(__file__).resolve().parent.parent / "models"
    if models_dir.is_dir():
        for pattern in ("*.onnx", "*.tflite"):
            found = sorted(models_dir.glob(pattern))
            if found:
                return str(found[0])
    return None


class EnergyVadGate:
    """Energy voice-activity gate with hangover (adaptive noise floor).

    Feed 16 kHz int16 PCM frames (bytes) or sample sequences; returns
    True while speech is present (candidate/speech/hangover, so word
    endings are not clipped).  Backed by the adaptive VAD in
    voice/audio_processing.py — threshold = noise_floor*2.2 + min_rms
    unless *threshold_db* pins the minimum RMS, 250 ms minimum speech
    rejects clicks, hangover defaults to 300 ms.  Use it so silent
    audio never reaches STT/wake scoring.
    """

    def __init__(self, threshold_db: float = -42.0, hangover_frames: int = 8):
        self.threshold_db = threshold_db
        self.hangover_frames = hangover_frames
        from .audio_processing import FrameProcessor, VADConfig
        config = VADConfig.from_env()
        # threshold_db was the old fixed gate; keep it as the RMS floor
        # so existing tuning still means something, while the adaptive
        # floor handles a noisy room on top of it.
        config.min_rms = min(config.min_rms, 10.0 ** (threshold_db / 20.0))
        config.hangover_ms = max(config.hangover_ms,
                                 hangover_frames * FRAME_SAMPLES
                                 * 1000.0 / SAMPLE_RATE)
        self._processor = FrameProcessor(sample_rate=SAMPLE_RATE)
        self._processor.vad.config = config
        self.last_state = "silence"
        self.last_processed = None

    @property
    def vad(self):
        return self._processor.vad

    def process(self, frame) -> bool:
        processed, state = self._processor.process(frame)
        self.last_processed = processed
        self.last_state = state
        return state in ("candidate", "speech", "hangover")

    def process_frame(self, frame):
        """(processed_frame, vad_state) — enhanced audio + VAD state."""
        processed, state = self._processor.process(frame)
        self.last_processed = processed
        self.last_state = state
        return processed, state

    def reset(self) -> None:
        self._processor.reset()
        self.last_state = "silence"
        self.last_processed = None


class OfflineWakeWord:
    """openWakeWord-backed local wake-word detector.

    >>> detector = OfflineWakeWord(on_wake=lambda score: print("wake!", score))
    >>> detector.is_available          # False -> use the STT-text fallback
    >>> detector.listen(stop_event)    # blocks, scoring mic frames locally
    """

    def __init__(self, on_wake: Optional[Callable[[float], None]] = None,
                 model_path: Optional[str] = None, threshold: float = 0.5):
        self.on_wake = on_wake
        self.threshold = threshold
        self.model_path = find_wake_model(model_path)
        self._model = None
        self._load_error: Optional[str] = None
        self._vad = EnergyVadGate()

    # ------------------------------------------------------------- state
    def availability(self) -> dict:
        import importlib.util
        try:
            installed = importlib.util.find_spec("openwakeword") is not None
        except (ImportError, ValueError):
            installed = False
        return {
            "openwakeword_installed": installed,
            "model_path": self.model_path,
            "model_found": bool(self.model_path),
            "ready": installed and bool(self.model_path),
            "error": self._load_error,
            "hint": None if (installed and self.model_path) else (
                "pip install openwakeword and set AYESHA_WAKE_MODEL to a "
                "wake-word .onnx model (no pretrained 'ayesha' model "
                "exists — see models/README.md); meanwhile the offline "
                "STT + text wake-word fallback is used."),
        }

    @property
    def is_available(self) -> bool:
        return self.availability()["ready"]

    # ------------------------------------------------------------- model
    def _load(self):
        if self._model is not None:
            return self._model
        info = self.availability()
        if not info["ready"]:
            self._load_error = info["hint"]
            raise RuntimeError(
                "Offline wake word unavailable: " + str(info["hint"]))
        try:
            from openwakeword.model import Model
            self._model = Model(wakeword_models=[self.model_path])
        except Exception as exc:
            self._load_error = str(exc)
            raise RuntimeError(
                f"Could not load wake-word model {self.model_path}: {exc}")
        return self._model

    def process_frame(self, frame: bytes) -> Optional[float]:
        """Score one 16 kHz int16 PCM frame.

        Returns the wake score when it crosses the threshold (and fires
        on_wake), else None.  Silent frames are skipped by the VAD gate
        and never scored.  Raises RuntimeError if unavailable — check
        is_available first.
        """
        model = self._load()
        # Mic pipeline first: high-pass + adaptive VAD + gate + AGC.
        # Silent frames are skipped and never scored; speech frames
        # reach the model levelled even if Arafat spoke quietly.
        processed, state = self._vad.process_frame(frame)
        if state not in ("candidate", "speech", "hangover"):
            return None
        frame = processed if isinstance(processed, (bytes, bytearray)) else frame
        try:
            import numpy as np
            audio = np.frombuffer(bytes(frame), dtype=np.int16)
        except ImportError:
            audio = list(struct.unpack("<%dh" % (len(frame) // 2), frame))
        scores = model.predict(audio)
        score = max(scores.values()) if isinstance(scores, dict) else float(scores)
        if score >= self.threshold:
            if self.on_wake is not None:
                try:
                    self.on_wake(score)
                except Exception:
                    logger.exception("on_wake callback raised")
            return score
        return None

    def listen(self, stop_event: Optional[threading.Event] = None) -> bool:
        """Block, scoring microphone frames, until the wake word fires
        (returns True) or *stop_event* is set (returns False).

        Raises RuntimeError with install/model guidance when the
        openwakeword package, model or microphone is unavailable.
        """
        self._load()  # fail fast with a clear message
        try:
            import pyaudio
        except ImportError:
            raise RuntimeError(
                "PyAudio is not installed (needed for the microphone): "
                "pip install PyAudio")
        stop_event = stop_event or threading.Event()
        pa = pyaudio.PyAudio()
        try:
            stream = pa.open(format=pyaudio.paInt16, channels=1,
                             rate=SAMPLE_RATE, input=True,
                             frames_per_buffer=FRAME_SAMPLES)
        except OSError as exc:
            pa.terminate()
            raise RuntimeError(f"Could not open the microphone: {exc}")
        try:
            while not stop_event.is_set():
                frame = stream.read(FRAME_SAMPLES, exception_on_overflow=False)
                if self.process_frame(frame) is not None:
                    return True
            return False
        finally:
            stream.stop_stream()
            stream.close()
            pa.terminate()
