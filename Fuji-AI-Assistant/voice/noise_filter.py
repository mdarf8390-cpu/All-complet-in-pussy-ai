# -*- coding: utf-8 -*-
"""
voice/noise_filter.py — small, real audio helpers (was an empty file).

Pure-Python energy/RMS voice-activity detection and noise gating, with an
optional NumPy spectral-gating path when NumPy is installed.  Nothing here
needs a microphone or any third-party package to import or run.

The adaptive VAD, AGC, high-pass, spectral subtraction and silence
trimming now live in voice/audio_processing.py (the mic pipeline);
VoiceActivityDetector below is a backwards-compatible wrapper over it,
and the pipeline helpers are re-exported here for old imports.

Samples may be floats in [-1.0, 1.0] or int16-style integers; helpers
detect the scale from the peak value and report levels in dBFS.
"""

from __future__ import annotations

import math
from typing import Iterable, List, Optional, Sequence

__all__ = [
    "rms",
    "peak",
    "dbfs",
    "is_speech",
    "trim_silence",
    "noise_gate",
    "spectral_gate",
    "VoiceActivityDetector",
    # re-exported mic-pipeline helpers (voice/audio_processing.py)
    "apply_agc",
    "high_pass_filter",
    "suppress_noise",
    "enhance_pcm",
    "FrameProcessor",
]

from .audio_processing import (  # noqa: E402
    FrameProcessor,
    apply_agc,
    enhance_pcm,
    high_pass_filter,
    suppress_noise,
)
from .audio_processing import VoiceActivityDetector as _AdaptiveVAD  # noqa: E402


def _as_floats(samples: Iterable[float]) -> List[float]:
    values = [float(s) for s in samples]
    if values and max(abs(v) for v in values) > 1.5:
        # Looks like int16 PCM rather than normalised floats.
        values = [v / 32768.0 for v in values]
    return values


def rms(samples: Iterable[float]) -> float:
    """Root-mean-square level of *samples* (0.0 for empty input)."""
    values = _as_floats(samples)
    if not values:
        return 0.0
    return math.sqrt(sum(v * v for v in values) / len(values))


def peak(samples: Iterable[float]) -> float:
    """Peak absolute level of *samples* (0.0 for empty input)."""
    values = _as_floats(samples)
    return max((abs(v) for v in values), default=0.0)


def dbfs(samples: Iterable[float]) -> float:
    """RMS level in dBFS; silence returns -inf."""
    level = rms(samples)
    if level <= 0.0:
        return float("-inf")
    return 20.0 * math.log10(level)


def is_speech(samples: Iterable[float], threshold_db: float = -45.0) -> bool:
    """Energy VAD: True when the frame's RMS is above *threshold_db* dBFS."""
    return dbfs(samples) > threshold_db


def trim_silence(
    samples: Sequence[float],
    frame_size: int = 512,
    threshold_db: float = -45.0,
    pad_frames: int = 1,
) -> List[float]:
    """Drop leading/trailing silent frames, keeping a little padding."""
    values = _as_floats(samples)
    if not values or frame_size <= 0:
        return values
    frames = [values[i:i + frame_size] for i in range(0, len(values), frame_size)]
    loud = [i for i, f in enumerate(frames) if is_speech(f, threshold_db)]
    if not loud:
        return []
    start = max(0, loud[0] - pad_frames)
    end = min(len(frames), loud[-1] + pad_frames + 1)
    return [v for frame in frames[start:end] for v in frame]


def noise_gate(
    samples: Sequence[float],
    threshold_db: float = -45.0,
    frame_size: int = 512,
    floor_gain: float = 0.05,
) -> List[float]:
    """Attenuate frames below *threshold_db* instead of hard-zeroing them.

    A simple time-domain gate: quiet frames are scaled by *floor_gain*,
    loud frames pass through untouched.  Works with no dependencies.
    """
    values = _as_floats(samples)
    out: List[float] = []
    for i in range(0, len(values), frame_size):
        frame = values[i:i + frame_size]
        gain = 1.0 if is_speech(frame, threshold_db) else floor_gain
        out.extend(v * gain for v in frame)
    return out


def spectral_gate(
    samples: Sequence[float],
    sample_rate: int = 16000,
    noise_samples: Optional[Sequence[float]] = None,
    strength: float = 1.0,
) -> List[float]:
    """Spectral gating: subtract an estimated noise spectrum (NumPy path).

    If NumPy is unavailable this falls back to noise_gate() — a real,
    if simpler, filter rather than a fake result.  *noise_samples* may
    hold a recording of the background noise; otherwise the quietest
    frames of *samples* itself are used as the noise estimate.
    """
    values = _as_floats(samples)
    if not values:
        return []
    try:
        import numpy as np
    except ImportError:
        return noise_gate(values)

    signal = np.asarray(values, dtype=np.float64)
    frame = 1024
    hop = frame // 2
    window = np.hanning(frame)

    def stft(x):
        cols = []
        for start in range(0, max(1, len(x) - frame + 1), hop):
            cols.append(np.fft.rfft(x[start:start + frame] * window))
        return np.array(cols).T if cols else np.zeros((frame // 2 + 1, 0))

    spectrum = stft(signal)
    if spectrum.shape[1] == 0:
        return values
    if noise_samples:
        noise_spec = stft(np.asarray(_as_floats(noise_samples), dtype=np.float64))
        noise_mag = (
            np.mean(np.abs(noise_spec), axis=1)
            if noise_spec.shape[1]
            else np.zeros(spectrum.shape[0])
        )
    else:
        magnitudes = np.abs(spectrum)
        quiet = np.argsort(np.mean(magnitudes, axis=0))[: max(1, spectrum.shape[1] // 10)]
        noise_mag = np.mean(magnitudes[:, quiet], axis=1)

    mag = np.abs(spectrum)
    phase = np.exp(1j * np.angle(spectrum))
    cleaned_mag = np.maximum(mag - strength * noise_mag[:, None], 0.0)
    cleaned = cleaned_mag * phase

    # Overlap-add reconstruction.
    out = np.zeros(len(signal) + frame)
    norm = np.zeros(len(signal) + frame)
    for idx in range(cleaned.shape[1]):
        start = idx * hop
        chunk = np.fft.irfft(cleaned[:, idx], n=frame) * window
        out[start:start + frame] += chunk
        norm[start:start + frame] += window ** 2
    norm[norm < 1e-8] = 1.0
    return (out[:len(signal)] / norm[:len(signal)]).tolist()


class VoiceActivityDetector:
    """Adaptive energy VAD with a learned noise floor.

    Backwards-compatible wrapper over
    voice.audio_processing.VoiceActivityDetector: the original
    ``process(frame) -> bool`` / ``reset()`` / ``noise_floor_db`` API is
    kept, while ``process_frame(frame) -> state`` exposes the full
    silence|candidate|speech|hangover|utterance_end machine (30 ms
    frames, threshold = noise_floor*factor + min_rms, 300 ms hangover,
    250 ms min speech, 900 ms end-of-speech silence, 15 s max
    utterance; AYESHA_VAD_* env vars tune it).  *margin_db* maps to the
    threshold factor and *adapt_rate* to the noise-floor EMA rate.
    """

    def __init__(self, margin_db: float = 10.0, adapt_rate: float = 0.05,
                 **vad_overrides):
        self.margin_db = margin_db
        self.adapt_rate = adapt_rate
        overrides = dict(vad_overrides)
        overrides.setdefault("threshold_factor", 10.0 ** (margin_db / 20.0))
        overrides.setdefault("noise_ema_alpha", adapt_rate)
        self._vad = _AdaptiveVAD(**overrides)

    @property
    def noise_floor_db(self) -> float:
        return self._vad.noise_floor_db

    @property
    def noise_floor(self) -> float:
        return self._vad.noise_floor

    @property
    def threshold(self) -> float:
        return self._vad.threshold

    @property
    def state(self) -> str:
        return self._vad.state

    @property
    def last_event(self):
        return self._vad.last_event

    def process_frame(self, frame) -> str:
        """Full VAD state for one frame (see audio_processing)."""
        return self._vad.process_frame(frame)

    def process(self, frame) -> bool:
        """True while speech is present (candidate/speech/hangover)."""
        return self._vad.process(frame)

    def reset(self) -> None:
        self._vad.reset(keep_noise_floor=False)
