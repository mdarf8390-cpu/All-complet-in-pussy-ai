# -*- coding: utf-8 -*-
"""
voice/speaker.py — v2.6: শুধু আরাফাতের কণ্ঠ চেনা (PC).

Phone-এর VoicePrint-এর মতোই: pitch + spectral band ছাপ (শুধু
সংখ্যা, রেকর্ডিং নয়), ভারী নয়েজে শুধু harmonic/voiced ফ্রেম
ওজন দিয়ে। ছাপ সেভ হয় Documents/Ayesha-Data/voiceprint.json-এ
(নিজের কম্পিউটারেই, কোথাও পাঠানো হয় না)।

ব্যবহার:
    enroll(pcm_bytes)          # ৮ সেকেন্ডের কথা থেকে ছাপ শেখা
    is_owner(pcm_bytes)        # True = আরাফাত / সন্দেহ / শেখানো নেই
সন্দেহ হলে সবসময় True (fail-open) — আরাফাত আটকাবে না।
"""

from __future__ import annotations

import json
import math
import os
from typing import List, Optional, Sequence, Tuple

SAMPLE_RATE = 16000
FRAME = 512
_WEIGHTS = [5.0, 0.35, 0.4, 0.9, 0.9, 0.5, 0.25, 0.15, 0.1, 0.25]  # pitch প্রধান; নয়েজে উঁচু band বদলায় বলে ওজন কম
_BANDS = [100, 300, 600, 1200, 2400, 4000, 7000]


def _data_path() -> str:
    base = os.path.join(os.path.expanduser("~"), "Documents", "Ayesha-Data")
    return os.path.join(base, "voiceprint.json")


def _to_floats(pcm) -> List[float]:
    if isinstance(pcm, (bytes, bytearray)):
        import struct
        n = len(pcm) // 2
        return [v / 32768.0 for v in struct.unpack("<%dh" % n, bytes(pcm[:n * 2]))]
    vals = [float(v) for v in (pcm or [])]
    if vals and max(abs(v) for v in vals) > 1.5:
        vals = [v / 32768.0 for v in vals]
    return vals


def _pitch(frame: Sequence[float]) -> Tuple[float, float]:
    energy = sum(v * v for v in frame)
    if energy <= 0:
        return 0.0, 0.0
    # v2.7.6: numpy autocorrelation — pure-Python pitch cost ~seconds
    # per phrase (CPU + reply delay).  Same maths, ~100x faster.
    try:
        import numpy as _np
        x = _np.asarray(frame, dtype=float)
        x = x - x.mean()
        lo, hi = SAMPLE_RATE // 400, SAMPLE_RATE // 70
        corr = _np.correlate(x, x, mode="full")[FRAME - 1:]
        sq = _np.concatenate(([0.0], _np.cumsum(x * x)))
        e1 = sq[FRAME - lo:FRAME - hi - 1:-1] if False else None
        lags = _np.arange(lo, hi + 1)
        a = sq[FRAME - lags]              # energy of x[:FRAME-lag]
        b = sq[FRAME] - sq[lags]          # energy of x[lag:]
        denom = _np.sqrt(a * b)
        norm = _np.where(denom > 0, corr[lags] / _np.maximum(denom, 1e-12), 0.0)
        best_i = int(_np.argmax(norm)); best = float(norm[best_i])
        best_lag = int(lags[best_i])
        if best_lag <= 0 or best <= 0:
            return 0.0, 0.0
        for i in range(best_i):           # octave guard, as before
            if norm[i] >= best * 0.92:
                best_lag = int(lags[i]); break
        return SAMPLE_RATE / best_lag, best
    except Exception:
        pass
    best_lag, best = -1, 0.0
    for lag in range(SAMPLE_RATE // 400, SAMPLE_RATE // 70 + 1):
        corr = sum(frame[j] * frame[j + lag] for j in range(FRAME - lag))
        e1 = sum(frame[j] ** 2 for j in range(FRAME - lag))
        e2 = sum(frame[j + lag] ** 2 for j in range(FRAME - lag))
        norm = corr / math.sqrt(e1 * e2) if e1 > 0 and e2 > 0 else 0.0
        if norm > best:
            best, best_lag = norm, lag
    if best_lag <= 0:
        return 0.0, 0.0
    # octave ভুল রোধ: প্রায় সমান মিলের সবচেয়ে ছোট lag-টাই আসল pitch
    for lag in range(SAMPLE_RATE // 400, best_lag):
        corr = sum(frame[j] * frame[j + lag] for j in range(FRAME - lag))
        e1 = sum(frame[j] ** 2 for j in range(FRAME - lag))
        e2 = sum(frame[j + lag] ** 2 for j in range(FRAME - lag))
        if e1 > 0 and e2 > 0 and corr / math.sqrt(e1 * e2) >= best * 0.92:
            best_lag = lag
            break
    return SAMPLE_RATE / best_lag, best


def _spectrum(frame: Sequence[float]) -> List[float]:
    try:
        import numpy as _np
        win = _np.hanning(FRAME)
        return [float(v) for v in _np.abs(_np.fft.rfft(
            _np.asarray(frame, dtype=float) * win))[:FRAME // 2]]
    except Exception:
        pass
    # সরল DFT অর্ধেক বর্ণালী (numpy না থাকলে)
    mags = []
    for k in range(FRAME // 2):
        re = im = 0.0
        w = 2.0 * math.pi * k / FRAME
        for j, v in enumerate(frame):
            win = 0.5 - 0.5 * math.cos(2.0 * math.pi * j / (FRAME - 1))
            re += v * win * math.cos(w * j)
            im -= v * win * math.sin(w * j)
        mags.append(math.hypot(re, im))
    return mags


def features(pcm) -> Optional[Tuple[List[float], int]]:
    """PCM থেকে কণ্ঠের ছাপ; voiced ফ্রেম কম হলে None।"""
    samples = _to_floats(pcm)
    frames = [samples[i:i + FRAME]
              for i in range(0, len(samples) - FRAME + 1, FRAME)]
    if not frames:
        return None
    rms_list = [math.sqrt(sum(v * v for v in f) / FRAME) for f in frames]
    floor = max(sorted(rms_list)[len(rms_list) // 5], 0.0007)
    thresh = max(floor * 1.2, 0.0022)  # v2.8.2 soft/far voice still measured
    pitches, centroids, zcrs, rolloffs = [], [], [], []
    bands: List[List[float]] = [[] for _ in range(6)]
    for frame, rms in zip(frames, rms_list):
        if rms < thresh:
            continue
        pitch, conf = _pitch(frame)
        zcr = sum(1 for j in range(1, FRAME)
                  if (frame[j] >= 0) != (frame[j - 1] >= 0)) / FRAME
        # ভারী নয়েজে শুধু harmonic কণ্ঠের ফ্রেমই বিশ্বাস করি
        if pitch <= 0 or conf <= 0.35 or zcr >= 0.42:
            continue
        mag = _spectrum(frame)
        total = sum(mag)
        if total <= 0:
            continue
        pitches.append(math.log(pitch))
        centroids.append(
            sum(k * SAMPLE_RATE / FRAME * m for k, m in enumerate(mag))
            / total / 4000.0)
        zcrs.append(zcr)
        cum, roll = 0.0, 6000.0
        for k, m in enumerate(mag):
            cum += m
            if cum >= total * 0.85:
                roll = k * SAMPLE_RATE / FRAME
                break
        rolloffs.append(roll / 6000.0)
        for b in range(6):
            k0 = _BANDS[b] * FRAME // SAMPLE_RATE
            k1 = min(_BANDS[b + 1] * FRAME // SAMPLE_RATE, len(mag))
            bands[b].append(math.log(max(sum(mag[k0:k1]) / total, 0.05)))
    if len(pitches) < 8:  # v2.8.2
        return None
    med = lambda l: sorted(l)[len(l) // 2]  # noqa: E731
    out = [med(pitches), med(centroids), med(zcrs)]
    out += [med(b) for b in bands]
    out.append(med(rolloffs))
    return out, len(pitches)


def similarity(a: Sequence[float], b: Sequence[float]) -> float:
    d = sum(w * (x - y) ** 2 for w, x, y in zip(_WEIGHTS, a, b))
    return math.exp(-math.sqrt(d) * 0.7)


def load_template() -> Optional[List[float]]:
    try:
        with open(_data_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        tpl = data.get("template")
        if data.get("only_mine", True) and tpl and len(tpl) == 10:
            return [float(v) for v in tpl]
    except Exception:
        pass
    return None


def enroll(pcm) -> bool:
    feat = features(pcm)
    if feat is None:
        return False
    _write_state({"template": feat[0], "only_mine": True})
    return True


def _read_state() -> dict:
    try:
        with open(_data_path(), encoding="utf-8") as fh:
            return json.load(fh) or {}
    except Exception:
        return {}


def _write_state(data: dict) -> None:
    path = _data_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)


def is_enrolled() -> bool:
    tpl = _read_state().get("template")
    return bool(tpl and len(tpl) == 10)


def only_mine() -> bool:
    """শুধু আমার কণ্ঠ গেট চালু কিনা (শেখানো থাকলে ডিফল্ট চালু)।"""
    return bool(_read_state().get("only_mine", True)) and is_enrolled()


def set_only_mine(enabled: bool) -> bool:
    data = _read_state()
    if not data.get("template"):
        return False
    data["only_mine"] = bool(enabled)
    _write_state(data)
    return True


def forget() -> None:
    try:
        os.unlink(_data_path())
    except OSError:
        pass


def threshold() -> float:
    try:
        return float(os.environ.get("AYESHA_VOICE_THRESHOLD", "0.30"))
    except ValueError:
        return 0.30


def score(pcm) -> Optional[float]:
    """মিলের মাপ 0..1, মাপা না গেলে None।"""
    tpl = load_template()
    if tpl is None:
        return None
    feat = features(pcm)
    if feat is None:
        return None
    return similarity(feat[0], tpl)


def verdict(pcm) -> Tuple[str, Optional[float]]:
    """('owner'|'other'|'unknown', score) — ফোনের VoicePrint-এর মতো।

    'other' শুধু তখনই, যখন ছাপ শেখানো আছে, গেট চালু, যথেষ্ট
    voiced ফ্রেম মাপা গেছে এবং মিল স্পষ্টভাবে কম — অর্থাৎ অন্য
    মানুষ/গানের কথা/আশপাশের শব্দ।  সন্দেহ হলে 'unknown' =
    শুনবে (fail-open), আরাফাত কখনো আটকাবে না।"""
    if not only_mine():
        return "unknown", None
    sim = score(pcm)
    if sim is None:
        return "unknown", None
    return ("owner" if sim >= threshold() else "other"), sim


def is_owner(pcm, threshold: float = 0.30) -> bool:
    """True = শুনবে। শেখানো না থাকলে/মাপা না গেলে True (fail-open)।"""
    tpl = load_template()
    if tpl is None:
        return True
    feat = features(pcm)
    if feat is None:
        return True
    return similarity(feat[0], tpl) >= threshold
