# -*- coding: utf-8 -*-
"""
voice/audio_processing.py — mic-pipeline DSP + adaptive VAD for Ayesha.

Goal: Arafat speaks, Ayesha hears — even quietly, slightly unclearly, or
from across a noisy room with an ordinary PC microphone.  Everything here
is pure Python with NumPy used only opportunistically (spectral
subtraction); every function is unit-testable headless with synthetic
int16 PCM, no microphone and no network.

Pipeline (``enhance_pcm`` / ``FrameProcessor``):
    high-pass (80 Hz, kills rumble/fan thump)
      -> spectral-subtraction noise suppression (NumPy; gate fallback)
      -> silence trim (keeps 150 ms padding so word onsets survive)
      -> AGC to ~0.12 RMS with a 0.95 peak limiter (quiet speech boosted,
         loud speech never clipped)
      -> gentle noise gate

Tuned defaults for a noisy room / PC mic (all overridable):
    VAD frame            30 ms
    VAD threshold        noise_floor * 2.2 + 0.010 RMS  (adaptive EMA floor)
    VAD hangover         300 ms   (word endings / short pauses kept)
    VAD min speech       250 ms   (clicks and coughs rejected)
    VAD end-of-speech    900 ms of silence ends the utterance
    VAD max utterance    15 s
    AGC target RMS       0.12  (-18 dBFS), max gain x16, peak limiter 0.95
    High-pass cutoff     80 Hz

VAD knobs are configurable via environment: AYESHA_VAD_FRAME_MS,
AYESHA_VAD_THRESHOLD_FACTOR, AYESHA_VAD_MIN_RMS, AYESHA_VAD_HANGOVER_MS,
AYESHA_VAD_MIN_SPEECH_MS, AYESHA_VAD_END_SILENCE_MS,
AYESHA_VAD_MAX_UTTERANCE_S, AYESHA_VAD_NOISE_EMA_ALPHA,
AYESHA_VAD_SAMPLE_RATE.  Constructor arguments override the environment.

Sample conventions: functions accept int16 PCM ``bytes`` or a sequence of
samples (ints in int16 range or floats in [-1, 1], auto-detected) and
return the same kind they were given (bytes in -> bytes out).
Levels (rms/peak) are normalised floats in [0, 1].
"""

from __future__ import annotations

import math
import os
import struct
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple, Union

try:  # NumPy is optional; absence must never break the pipeline.
    import numpy as _np
except Exception:  # pragma: no cover - exercised only without numpy
    _np = None

__all__ = [
    "SAMPLE_RATE", "pcm16_to_samples", "samples_to_pcm16", "to_floats",
    "rms", "peak", "rms_dbfs", "peak_dbfs", "frame_rms",
    "apply_agc", "agc_pcm16", "StreamingAGC",
    "noise_gate", "high_pass_filter", "StreamingHighPass",
    "spectral_subtraction", "suppress_noise",
    "trim_silence", "enhance_pcm", "enhance_audio", "normalize_utterance",
    "VADConfig", "VoiceActivityDetector", "FrameProcessor",
    "has_speech_energy",
]

SAMPLE_RATE = 16000
_INT16_MAX = 32767.0

AudioLike = Union[bytes, bytearray, Sequence[float]]


# --------------------------------------------------------------------------
# Conversions / metering
# --------------------------------------------------------------------------

def pcm16_to_samples(data: bytes) -> List[int]:
    """Little-endian int16 PCM bytes -> list of ints (odd byte dropped)."""
    data = bytes(data or b"")
    count = len(data) // 2
    if count == 0:
        return []
    return list(struct.unpack("<%dh" % count, data[:count * 2]))


def samples_to_pcm16(samples: Iterable[float]) -> bytes:
    """Samples (int16-range ints or [-1,1] floats) -> int16 PCM bytes."""
    values = _as_int16(samples)
    if not values:
        return b""
    return struct.pack("<%dh" % len(values), *values)


def _looks_like_floats(values: Sequence[float]) -> bool:
    return bool(values) and max(abs(float(v)) for v in values) <= 1.5


def to_floats(data: AudioLike) -> List[float]:
    """Any supported input -> normalised floats in [-1, 1]."""
    if isinstance(data, (bytes, bytearray)):
        return [s / 32768.0 for s in pcm16_to_samples(bytes(data))]
    values = [float(v) for v in (data or [])]
    if values and not _looks_like_floats(values):
        values = [v / 32768.0 for v in values]
    return values


def _as_int16(samples: Iterable[float]) -> List[int]:
    values = [float(v) for v in samples]
    if values and _looks_like_floats(values):
        values = [v * _INT16_MAX for v in values]
    return [max(-32768, min(32767, int(round(v)))) for v in values]


def _restore(original: AudioLike, floats: List[float]):
    """Return *floats* in the same kind as *original* input."""
    if isinstance(original, (bytes, bytearray)):
        return samples_to_pcm16(floats)
    if original and not _looks_like_floats(list(original)):  # type: ignore[arg-type]
        return _as_int16(floats)
    return floats


def rms(data: AudioLike) -> float:
    """Normalised RMS level in [0, 1] (0.0 for empty/silent input)."""
    values = to_floats(data)
    if not values:
        return 0.0
    return math.sqrt(sum(v * v for v in values) / len(values))


def peak(data: AudioLike) -> float:
    """Normalised peak level in [0, 1]."""
    values = to_floats(data)
    return max((abs(v) for v in values), default=0.0)


def _dbfs(level: float) -> float:
    return float("-inf") if level <= 0.0 else 20.0 * math.log10(level)


def rms_dbfs(data: AudioLike) -> float:
    return _dbfs(rms(data))


def peak_dbfs(data: AudioLike) -> float:
    return _dbfs(peak(data))


def frame_rms(frame: AudioLike) -> float:
    """RMS of one frame — the VAD's basic measurement."""
    return rms(frame)


def has_speech_energy(data: AudioLike, min_rms: float = 0.0008) -> bool:  # v2.8.2 soft/far
    """True if *data* contains more than room silence.

    Used to decide whether an empty/low-confidence transcript is worth
    retrying: retrying pure silence only wastes time and API calls.
    Checks the loudest 30 ms frame, not the whole-clip average, so a
    short word inside a long recording still counts.
    """
    values = to_floats(data)
    if not values:
        return False
    frame = max(1, int(SAMPLE_RATE * 0.03))
    for start in range(0, len(values), frame):
        chunk = values[start:start + frame]
        if chunk and math.sqrt(sum(v * v for v in chunk) / len(chunk)) >= min_rms:
            return True
    return False


# --------------------------------------------------------------------------
# AGC (automatic gain control) with limiter
# --------------------------------------------------------------------------

def apply_agc(data: AudioLike, target_rms: float = 0.16,
              max_gain: float = 48.0, min_gain: float = 0.25,  # v2.8.2 x48
              limiter_peak: float = 0.95):
    """Normalise level toward *target_rms*, never clipping.

    Quiet speech is boosted (up to *max_gain*); loud speech is pulled
    down.  The limiter caps gain so the peak cannot exceed
    *limiter_peak*, and a soft knee (tanh) catches any residual
    overshoot instead of hard-clipping it.  Near-silence is left alone
    (boosting silence just makes louder noise).
    """
    values = to_floats(data)
    if not values:
        return _restore(data, values)
    level = math.sqrt(sum(v * v for v in values) / len(values))
    if level < 3e-5:  # v2.8.2: even very soft speech gets gained
        return _restore(data, values)
    gain = target_rms / level
    gain = max(min_gain, min(max_gain, gain))
    pk = max(abs(v) for v in values)
    if pk * gain > limiter_peak:
        gain = limiter_peak / pk
    out = []
    for v in values:
        x = v * gain
        if abs(x) > limiter_peak:  # soft-knee limiter, should be rare
            x = math.copysign(
                limiter_peak + (1.0 - limiter_peak)
                * math.tanh((abs(x) - limiter_peak) / (1.0 - limiter_peak)),
                x)
        out.append(max(-1.0, min(1.0, x)))
    return _restore(data, out)


def agc_pcm16(pcm: bytes, **kwargs) -> bytes:
    """Bytes-in/bytes-out convenience wrapper around :func:`apply_agc`."""
    return apply_agc(bytes(pcm or b""), **kwargs)  # type: ignore[return-value]


class StreamingAGC:
    """Frame-by-frame AGC with smoothed gain (no pumping/breathing).

    Gain adapts slowly toward the target while speech is present and is
    held during silence, so pauses don't swell with room noise.  A peak
    limiter still applies instantly to every frame.
    """

    def __init__(self, target_rms: float = 0.16, max_gain: float = 48.0,
                 limiter_peak: float = 0.95, adapt: float = 0.45):  # v2.8.7 fast attack
        self.target_rms = target_rms
        self.max_gain = max_gain
        self.limiter_peak = limiter_peak
        self.adapt = adapt
        self.gain = 1.0

    def reset(self) -> None:
        self.gain = 1.0

    def process(self, frame: AudioLike, is_speech: bool = True):
        values = to_floats(frame)
        if not values:
            return _restore(frame, values)
        level = math.sqrt(sum(v * v for v in values) / len(values))
        if is_speech and level > 1e-4:
            desired = max(0.25, min(self.max_gain, self.target_rms / level))
            # Smooth in log space: equal-ratio steps sound natural.
            rate = self.adapt if desired > self.gain else 0.15
            self.gain = math.exp(
                math.log(self.gain)
                + rate * (math.log(desired) - math.log(self.gain)))
        gain = self.gain
        pk = max(abs(v) for v in values)
        if pk * gain > self.limiter_peak and pk > 0:
            gain = self.limiter_peak / pk
        return _restore(frame, [max(-1.0, min(1.0, v * gain)) for v in values])


# --------------------------------------------------------------------------
# Noise gate / high-pass
# --------------------------------------------------------------------------

def noise_gate(data: AudioLike, threshold_rms: float = 0.008,
               sample_rate: int = SAMPLE_RATE, frame_ms: float = 30.0,
               floor_gain: float = 0.08, attack: float = 0.7,
               release: float = 0.25):
    """Attenuate frames below *threshold_rms* (smoothed, not chopped).

    Gain moves toward 1.0 quickly (attack) when speech starts and falls
    back slowly (release) so syllable tails are not cut off.  Quiet
    frames keep *floor_gain* rather than digital zero, which sounds far
    less unnatural to both ears and STT engines.
    """
    values = to_floats(data)
    if not values:
        return _restore(data, values)
    frame = max(1, int(sample_rate * frame_ms / 1000.0))
    out: List[float] = []
    gain = floor_gain
    for start in range(0, len(values), frame):
        chunk = values[start:start + frame]
        level = math.sqrt(sum(v * v for v in chunk) / len(chunk)) if chunk else 0.0
        target = 1.0 if level >= threshold_rms else floor_gain
        rate = attack if target > gain else release
        gain += rate * (target - gain)
        out.extend(v * gain for v in chunk)
    return _restore(data, out)


class StreamingHighPass:
    """One-pole high-pass with state carried across frames."""

    def __init__(self, cutoff_hz: float = 80.0, sample_rate: int = SAMPLE_RATE):
        rc = 1.0 / (2.0 * math.pi * max(1.0, cutoff_hz))
        dt = 1.0 / float(sample_rate)
        self.alpha = rc / (rc + dt)
        self._prev_x = 0.0
        self._prev_y = 0.0

    def reset(self) -> None:
        self._prev_x = self._prev_y = 0.0

    def process(self, frame: AudioLike):
        values = to_floats(frame)
        out = []
        alpha, px, py = self.alpha, self._prev_x, self._prev_y
        for x in values:
            y = alpha * (py + x - px)
            out.append(y)
            px, py = x, y
        self._prev_x, self._prev_y = px, py
        return _restore(frame, out)


def high_pass_filter(data: AudioLike, cutoff_hz: float = 80.0,
                     sample_rate: int = SAMPLE_RATE):
    """Remove DC offset / low rumble below *cutoff_hz* (one-pole)."""
    return StreamingHighPass(cutoff_hz, sample_rate).process(data)


# --------------------------------------------------------------------------
# Spectral-subtraction noise suppression (NumPy) with graceful fallback
# --------------------------------------------------------------------------

def spectral_subtraction(data: AudioLike, sample_rate: int = SAMPLE_RATE,
                         noise: Optional[AudioLike] = None,
                         strength: float = 1.0, spectral_floor: float = 0.08):
    """Subtract an estimated noise spectrum from the signal.

    The noise estimate comes from *noise* if given, else from the
    quietest 10% of frames (usually the pauses).  A spectral floor keeps
    a fraction of every bin so speech does not turn robotic ("musical
    noise").  Without NumPy — or for clips too short to analyse — this
    falls back to high-pass + noise gate: a simpler but real filter.
    """
    values = to_floats(data)
    if not values:
        return _restore(data, values)
    if _np is None or len(values) < 2048:
        gated = noise_gate(high_pass_filter(values, sample_rate=sample_rate),
                           sample_rate=sample_rate)
        return _restore(data, list(gated))  # type: ignore[arg-type]

    np = _np
    signal = np.asarray(values, dtype=np.float64)
    frame, hop = 1024, 512
    window = np.hanning(frame)

    def stft(x):
        if len(x) < frame:
            x = np.pad(x, (0, frame - len(x)))
        cols = [np.fft.rfft(x[s:s + frame] * window)
                for s in range(0, len(x) - frame + 1, hop)]
        return np.array(cols).T

    spectrum = stft(signal)
    if noise is not None and len(to_floats(noise)) >= 256:
        noise_mag = np.mean(np.abs(stft(np.asarray(to_floats(noise),
                                                   dtype=np.float64))), axis=1)
    else:
        mags = np.abs(spectrum)
        quiet = np.argsort(np.mean(mags, axis=0))[
            :max(1, spectrum.shape[1] // 10)]
        noise_mag = np.mean(mags[:, quiet], axis=1)

    mag = np.abs(spectrum)
    phase = np.exp(1j * np.angle(spectrum))
    cleaned_mag = np.maximum(mag - strength * noise_mag[:, None],
                             spectral_floor * mag)
    cleaned = cleaned_mag * phase

    out = np.zeros(len(signal) + frame)
    norm = np.zeros(len(signal) + frame)
    for idx in range(cleaned.shape[1]):
        start = idx * hop
        out[start:start + frame] += np.fft.irfft(cleaned[:, idx], n=frame) * window
        norm[start:start + frame] += window ** 2
    norm[norm < 1e-8] = 1.0
    result = (out[:len(signal)] / norm[:len(signal)]).tolist()
    return _restore(data, [max(-1.0, min(1.0, v)) for v in result])


def suppress_noise(data: AudioLike, **kwargs):
    """Alias emphasising intent at call sites."""
    return spectral_subtraction(data, **kwargs)


# --------------------------------------------------------------------------
# Silence trimming
# --------------------------------------------------------------------------

def trim_silence(data: AudioLike, sample_rate: int = SAMPLE_RATE,
                 threshold_rms: Optional[float] = None,
                 frame_ms: float = 30.0, pad_ms: float = 150.0):
    """Drop leading/trailing silence, keeping *pad_ms* around speech.

    The threshold adapts to the clip (8% of the loudest frame's RMS,
    floored at 0.004) so quiet recordings are not trimmed to nothing.
    All-silence input returns empty (same kind as input).
    """
    values = to_floats(data)
    if not values:
        return _restore(data, values)
    frame = max(1, int(sample_rate * frame_ms / 1000.0))
    levels = []
    for start in range(0, len(values), frame):
        chunk = values[start:start + frame]
        levels.append(math.sqrt(sum(v * v for v in chunk) / len(chunk))
                      if chunk else 0.0)
    if threshold_rms is None:
        threshold_rms = max(0.0012, 0.04 * max(levels, default=0.0))  # v2.8.2
    loud = [i for i, lv in enumerate(levels) if lv >= threshold_rms]
    if not loud:
        return _restore(data, [])
    pad = int(round(pad_ms / frame_ms))
    start = max(0, loud[0] - pad) * frame
    end = min(len(values), (loud[-1] + pad + 1) * frame)
    return _restore(data, values[start:end])


def normalize_utterance(pcm: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    """v2.8.7: lift a whole faint utterance to clear STT level in one
    pass (trim + strong AGC, no spectral artefacts). This is what
    makes far/soft speech transcribe like close speech."""
    if not pcm:
        return b""
    audio = trim_silence(high_pass_filter(bytes(pcm), sample_rate=sample_rate),
                         sample_rate=sample_rate, pad_ms=250.0)
    if not audio:
        return bytes(pcm)
    return bytes(apply_agc(audio, target_rms=0.18, max_gain=64.0))  # type: ignore[arg-type]


def enhance_pcm(pcm: bytes, sample_rate: int = SAMPLE_RATE,
                strength: float = 1.0) -> bytes:
    """Full enhancement chain for a recorded phrase (bytes -> bytes)."""
    if not pcm:
        return b""
    audio: AudioLike = high_pass_filter(bytes(pcm), sample_rate=sample_rate)
    audio = spectral_subtraction(audio, sample_rate=sample_rate,
                                 strength=strength)
    audio = trim_silence(audio, sample_rate=sample_rate)
    if not audio:
        return b""
    audio = apply_agc(audio)
    # Gate after AGC with a threshold relative to the normalised level:
    # pauses (boosted room noise) sink, speech frames pass untouched.
    audio = noise_gate(audio, threshold_rms=0.007, sample_rate=sample_rate)  # v2.8.2
    return bytes(audio)  # type: ignore[arg-type]


def enhance_audio(data: AudioLike, sample_rate: int = SAMPLE_RATE,
                  strength: float = 1.0):
    """enhance_pcm for sample sequences too (same kind in/out)."""
    if isinstance(data, (bytes, bytearray)):
        return enhance_pcm(bytes(data), sample_rate, strength)
    values = to_floats(data)
    pcm = samples_to_pcm16(values)
    return _restore(data, to_floats(enhance_pcm(pcm, sample_rate, strength)))


# --------------------------------------------------------------------------
# Adaptive energy VAD
# --------------------------------------------------------------------------

def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


@dataclass
class VADConfig:
    """VAD tuning; defaults for a noisy room + PC mic (see module doc)."""
    sample_rate: int = SAMPLE_RATE
    frame_ms: float = 30.0
    threshold_factor: float = 1.12  # v2.8.8 far voice, adaptive floor still rejects room noise; was 1.18 v2.8.7: faint/far voice counts, smooth like Muse
    min_rms: float = 0.00055  # v2.8.8 distance voice; was 0.0007 v2.8.7: very faint voice still counts
    hangover_ms: float = 400.0   # v2.8.7: smooth, word tails kept
    min_speech_ms: float = 90.0  # v2.8.7: soft short words kept
    end_silence_ms: float = 600.0  # v2.8.7 instant reply, mid-pause kept
    max_utterance_s: float = 20.0
    noise_ema_alpha: float = 0.05
    candidate_gap_ms: float = 600.0   # v2.8.2: soft speech dips tolerated
    initial_noise_floor: float = 0.0006  # v2.8.7 auto-calibrates from room

    @classmethod
    def from_env(cls) -> "VADConfig":
        cfg = cls()
        cfg.sample_rate = int(_env_float("AYESHA_VAD_SAMPLE_RATE", cfg.sample_rate))
        cfg.frame_ms = _env_float("AYESHA_VAD_FRAME_MS", cfg.frame_ms)
        cfg.threshold_factor = _env_float(
            "AYESHA_VAD_THRESHOLD_FACTOR", cfg.threshold_factor)
        cfg.min_rms = _env_float("AYESHA_VAD_MIN_RMS", cfg.min_rms)
        cfg.hangover_ms = _env_float("AYESHA_VAD_HANGOVER_MS", cfg.hangover_ms)
        cfg.min_speech_ms = _env_float(
            "AYESHA_VAD_MIN_SPEECH_MS", cfg.min_speech_ms)
        cfg.end_silence_ms = _env_float(
            "AYESHA_VAD_END_SILENCE_MS", cfg.end_silence_ms)
        cfg.max_utterance_s = _env_float(
            "AYESHA_VAD_MAX_UTTERANCE_S", cfg.max_utterance_s)
        cfg.noise_ema_alpha = _env_float(
            "AYESHA_VAD_NOISE_EMA_ALPHA", cfg.noise_ema_alpha)
        return cfg


# VAD states returned by process_frame()
SILENCE = "silence"
CANDIDATE = "candidate"      # loud, but not yet min_speech long
SPEECH = "speech"
HANGOVER = "hangover"        # speech just stopped; still in utterance
UTTERANCE_END = "utterance_end"


class VoiceActivityDetector:
    """Energy VAD with an adaptive (EMA) noise floor.

    Feed successive frames (int16 PCM bytes or samples; 30 ms at 16 kHz
    by default — actual frame duration is measured from its length):

        vad = VoiceActivityDetector()
        state = vad.process_frame(frame)   # silence|candidate|speech|
                                           # hangover|utterance_end
        if vad.last_event == "speech_start": ...
        if state == "utterance_end": phrase finished, send to STT

    The noise floor only adapts during silence, so speech itself never
    raises the threshold; a fan turning on raises it within ~1 s.
    Short loud bursts (< min_speech_ms, e.g. clicks) are rejected as
    candidates and never start an utterance.
    """

    def __init__(self, config: Optional[VADConfig] = None, **overrides):
        cfg = config or VADConfig.from_env()
        for key, value in overrides.items():
            if value is not None and hasattr(cfg, key):
                setattr(cfg, key, value)
        self.config = cfg
        self.noise_floor = cfg.initial_noise_floor
        self.state = SILENCE
        self.last_event: Optional[str] = None
        self.last_rms = 0.0
        self._candidate_ms = 0.0
        self._candidate_gap_ms = 0.0
        self._utterance_ms = 0.0
        self._silence_ms = 0.0
        self._in_utterance = False
        self._quiet_levels = []      # v2.8.2 auto-calibration window
        self._utt_levels = []
        self.calibrated = False

    # -- introspection -------------------------------------------------
    @property
    def threshold(self) -> float:
        return self.noise_floor * self.config.threshold_factor \
            + self.config.min_rms

    @property
    def noise_floor_db(self) -> float:
        return _dbfs(self.noise_floor)

    @property
    def in_utterance(self) -> bool:
        return self._in_utterance

    @property
    def is_speech(self) -> bool:
        return self.state in (SPEECH, HANGOVER)

    @property
    def utterance_ms(self) -> float:
        return self._utterance_ms

    def reset(self, keep_noise_floor: bool = True) -> None:
        if not keep_noise_floor:
            self.noise_floor = self.config.initial_noise_floor
        self.state = SILENCE
        self.last_event = None
        self._candidate_ms = self._candidate_gap_ms = 0.0
        self._utterance_ms = self._silence_ms = 0.0
        self._in_utterance = False

    # -- core ----------------------------------------------------------
    def process_frame(self, frame: AudioLike) -> str:
        cfg = self.config
        values = to_floats(frame)
        if values:
            duration_ms = len(values) * 1000.0 / cfg.sample_rate
            level = math.sqrt(sum(v * v for v in values) / len(values))
        else:
            duration_ms, level = cfg.frame_ms, 0.0
        self.last_rms = level
        self.last_event = None
        loud = level >= self.threshold

        if not self._in_utterance:
            if loud:
                self._candidate_ms += duration_ms
                self._candidate_gap_ms = 0.0
                if self._candidate_ms >= cfg.min_speech_ms:
                    self._in_utterance = True
                    self._utterance_ms = self._candidate_ms
                    self._silence_ms = 0.0
                    self._candidate_ms = 0.0
                    self.state = SPEECH
                    self.last_event = "speech_start"
                else:
                    self.state = CANDIDATE
            else:
                # v2.8.2 auto-calibrate: floor follows the QUIET
                # percentile of recent room sound, falls fast, rises
                # very slowly — a loud burst/fan can no longer raise
                # the bar so only shouting gets heard.
                self._quiet_levels.append(level)
                del self._quiet_levels[:-120]
                if len(self._quiet_levels) >= 20:
                    ordered = sorted(self._quiet_levels)
                    quiet = ordered[len(ordered) // 4]
                    self.calibrated = True
                    alpha = 0.25 if quiet < self.noise_floor else 0.015
                    self.noise_floor += alpha * (quiet - self.noise_floor)
                else:
                    alpha = 0.25 if level < self.noise_floor else 0.015
                    self.noise_floor += alpha * (level - self.noise_floor)
                self.noise_floor = max(0.0003, min(0.03, self.noise_floor))
                if self._candidate_ms > 0:
                    self._candidate_gap_ms += duration_ms
                    if self._candidate_gap_ms > cfg.candidate_gap_ms:
                        self._candidate_ms = 0.0
                        self._candidate_gap_ms = 0.0
                        self.last_event = "candidate_rejected"
                        self.state = SILENCE
                    else:
                        self.state = CANDIDATE
                else:
                    self.state = SILENCE
            return self.state

        # Inside a confirmed utterance.
        self._utterance_ms += duration_ms
        self._utt_levels.append(level)
        # v2.8.2 steady-noise (fan) rejection: >2.5 s at a near-
        # constant level is a fan, not speech (speech level varies).
        # Learn it as the floor and stop, so the low threshold does
        # not false-trigger forever in a noisy room.
        if len(self._utt_levels) >= 84:
            recent = self._utt_levels[-84:]
            mean = sum(recent) / len(recent)
            if mean > 0:
                var = sum((v - mean) ** 2 for v in recent) / len(recent)
                if var ** 0.5 / mean < 0.10:
                    self.noise_floor = max(self.noise_floor, mean * 0.9)
                    self._utt_levels = []
                    return self._end_utterance("noise_rejected")
        if loud:
            self._silence_ms = 0.0
            self.state = SPEECH
        else:
            self._silence_ms += duration_ms
            if self._silence_ms >= cfg.end_silence_ms:
                return self._end_utterance("utterance_end")
            self.state = HANGOVER if self._silence_ms <= cfg.hangover_ms \
                else SILENCE
        if self._utterance_ms >= cfg.max_utterance_s * 1000.0:
            return self._end_utterance("max_duration")
        return self.state

    def _end_utterance(self, event: str) -> str:
        self._utt_levels = []
        self._in_utterance = False
        self._utterance_ms = 0.0
        self._silence_ms = 0.0
        self._candidate_ms = 0.0
        self.state = UTTERANCE_END
        self.last_event = event
        return self.state

    def process(self, frame: AudioLike) -> bool:
        """Boolean convenience: speech present (incl. candidate/hangover)."""
        return self.process_frame(frame) in (CANDIDATE, SPEECH, HANGOVER)


# --------------------------------------------------------------------------
# Streaming frame pipeline (background listener / offline wake)
# --------------------------------------------------------------------------

class FrameProcessor:
    """Stateful per-frame chain: high-pass -> VAD -> gate -> streaming AGC.

    Spectral subtraction needs a whole phrase, so the streaming chain
    uses the gate; ``enhance_pcm`` applies spectral suppression once the
    utterance is complete.  Returns (processed_frame, vad_state) with
    the frame in the same kind as the input.
    """

    def __init__(self, vad: Optional[VoiceActivityDetector] = None,
                 sample_rate: int = SAMPLE_RATE, cutoff_hz: float = 80.0,
                 target_rms: float = 0.16):
        self.vad = vad or VoiceActivityDetector(
            config=VADConfig.from_env(), sample_rate=sample_rate)
        self.sample_rate = sample_rate
        self._high_pass = StreamingHighPass(cutoff_hz, sample_rate)
        self._agc = StreamingAGC(target_rms=target_rms)
        self._input_gain = 8.0  # v2.8.7 strong pre-gain BEFORE VAD, faint voice lifted at once

    def reset(self) -> None:
        self.vad.reset()
        self._high_pass.reset()
        self._agc.reset()

    @property
    def gain(self) -> float:
        return self._agc.gain

    def process(self, frame: AudioLike) -> Tuple[object, str]:
        filtered = self._high_pass.process(frame)
        # v2.8.2 auto-calibrated input gain: quiet mic/room -> up to
        # x14 before detection; noisy room -> back toward x1.  VAD
        # floor is measured on the gained signal, so its threshold
        # scales with the room while soft speech is lifted to STT.
        floor = max(self.vad.noise_floor, 0.0006)
        desired = max(1.0, min(24.0, 0.010 / floor))
        self._input_gain += 0.12 * (desired - self._input_gain)
        gained = [max(-0.98, min(0.98, v * self._input_gain))
                  for v in to_floats(filtered)]  # type: ignore[arg-type]
        state = self.vad.process_frame(gained)
        speech = state in (CANDIDATE, SPEECH, HANGOVER)
        if not speech:
            # v2.8.7: do NOT attenuate pre-roll — that made the first
            # words faint/clipped. Keep full gained onset for STT.
            return _restore(frame, gained), state
        return self._agc.process(gained, is_speech=True), state
