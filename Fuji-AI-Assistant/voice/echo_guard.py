# -*- coding: utf-8 -*-
"""voice/echo_guard.py — v2.8.6 self-echo loop killer.

Arafat's report: Ayesha hears her own voice from the speakers,
takes it as a new command and answers herself, again and again.

Why the old check failed: it only compared against the ONE
sentence currently/last spoken, only for 4 seconds, and only on
exact word overlap. A multi-sentence answer spoken sentence by
sentence, a transcript that arrives late (STT takes seconds), or
Bangla mis-hearings (শ/স, ণ/ন, ড়/র …) all slipped through.

This module is a process-wide registry shared by EVERY TTS
instance (main window, listener prompt, proactive, avatar …):
every sentence she speaks is remembered for a short window, and
anything heard that matches what she just said — even mis-heard —
is her own echo, never a command. Arafat barging in with
different words is unaffected.
"""
from __future__ import annotations

import re
import threading
import time

_LOCK = threading.Lock()
_SPOKEN = []          # [(finished_or_queued_at, token_set, skeleton)]
_SPEAKING = [0]       # count of utterances currently playing
_LAST_FINISHED = [0.0]
_MAX_KEEP = 16
_STRONG_WINDOW_S = 9.0    # while/just after speaking: loose match
_WEAK_WINDOW_S = 25.0     # later: only near-identical is echo

_FOLD = str.maketrans({
    "শ": "স", "ষ": "স", "ণ": "ন", "য": "জ",
    "ং": "ঙ", "ঃ": "", "ঁ": "", "়": "",
    "ী": "ি", "ূ": "ু", "ৈ": "ে", "ৌ": "ো",
})
_PUNCT = re.compile(r"[^\w\u0980-\u09FF]+", re.UNICODE)


def _tokens(text: str) -> set:
    t = _PUNCT.sub(" ", str(text or "").lower()).translate(_FOLD)
    return {w for w in t.split() if len(w) > 1 or w.isdigit()}


def _skeleton(text: str) -> str:
    """Consonant-ish skeleton: survives vowel mis-hearings."""
    t = "".join(sorted(_tokens(text)))
    return re.sub(r"[ািীুূৃেৈোৌ্য্]", "", t)


def _sentences(text: str):
    parts = re.split(r"[।.!?\n]+", str(text or ""))
    return [p.strip() for p in parts if p.strip()]


def register_spoken(text: str, when: float = None) -> None:
    """Remember everything she is about to say / just said."""
    now = time.time() if when is None else when
    with _LOCK:
        for sent in _sentences(text):
            toks = _tokens(sent)
            if toks:
                _SPOKEN.append((now, toks, _skeleton(sent)))
        del _SPOKEN[:-_MAX_KEEP]


def speaking_started(text: str = "") -> None:
    with _LOCK:
        _SPEAKING[0] += 1
    if text:
        register_spoken(text)


def speaking_finished(text: str = "") -> None:
    now = time.time()
    with _LOCK:
        _SPEAKING[0] = max(0, _SPEAKING[0] - 1)
        _LAST_FINISHED[0] = now
        # Refresh timestamps: echo arrives AFTER she finishes, so
        # the window must run from the end of speech, not queueing.
        for i, (_t, toks, skel) in enumerate(_SPOKEN):
            _SPOKEN[i] = (now, toks, skel)
    if text:
        register_spoken(text, when=now)


def is_speaking_or_just_finished(within_s: float = 2.5) -> bool:
    with _LOCK:
        return _SPEAKING[0] > 0 or \
            (time.time() - _LAST_FINISHED[0]) < within_s


def is_echo(text: str, now: float = None) -> bool:
    """True if *text* is (a mis-hearing of) what she just said."""
    heard = _tokens(text)
    if not heard:
        return False
    heard_skel = _skeleton(text)
    now = time.time() if now is None else now
    with _LOCK:
        speaking = _SPEAKING[0] > 0
        recent = list(_SPOKEN)
    for spoken_at, said, skel in recent:
        age = now - spoken_at
        if age > _WEAK_WINDOW_S and not speaking:
            continue
        overlap = len(heard & said) / len(heard)
        jaccard = len(heard & said) / max(1, len(heard | said))
        skel_hit = bool(heard_skel and skel and (
            heard_skel in skel or skel in heard_skel))
        if speaking or age <= _STRONG_WINDOW_S:
            if overlap >= 0.5 or jaccard >= 0.35 or \
                    (skel_hit and overlap >= 0.34):
                return True
        elif overlap >= 0.8 or (skel_hit and overlap >= 0.67):
            return True
    return False


def reset_for_tests() -> None:
    with _LOCK:
        _SPOKEN.clear()
        _SPEAKING[0] = 0
        _LAST_FINISHED[0] = 0.0


def strip_echo_words(text: str) -> str:
    """v2.8.7: he barged in over her voice — the capture holds her
    echo PLUS his words. Return only his non-echo words so his
    command is heard instead of the whole thing being dropped."""
    with _LOCK:
        said = set()
        for _t, toks, _sk in _SPOKEN:
            said |= toks
    kept = [w for w in _PUNCT.sub(" ", str(text or "")).split()
            if _tokens(w) and not (_tokens(w) & said)]
    return " ".join(kept).strip()
