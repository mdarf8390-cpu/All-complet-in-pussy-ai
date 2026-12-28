# -*- coding: utf-8 -*-
"""
voice/tts.py — Ayesha text-to-speech (canonical module; real speaking).

Primary voice: Microsoft Edge neural TTS via the `edge_tts` package
(pip install edge-tts), default voice bn-BD-NabanitaNeural (override with
the constructor arg or AYESHA_TTS_VOICE env var set by core config).
Edge-TTS synthesises online, so it needs internet; the generated MP3 is
played locally cross-platform:
  Windows : MCI / PowerShell MediaPlayer (never os.startfile:
            that opened the MP3 in Chrome, step by step)
  macOS   : afplay
  Linux   : mpg123 / ffplay / mpv / cvlc, whichever is installed
  any     : `playsound` package if installed (tried first)

Fallback chain when Edge-TTS or playback fails: pyttsx3 (offline, uses
the OS voice — Bengali quality depends on installed OS voices), then a
clear log message containing the text.  It never silently pretends to
have spoken: speak() reports through on_done / its return in blocking
mode, and status() shows which backends are available.

Calls are serialised through a thread-safe queue so utterances never
overlap; on_start/on_done callbacks (no arguments) let the avatar start
and stop lip-sync.  All imports are lazy — this module imports fine
with nothing installed.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
import logging
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
from typing import Callable, Optional

logger = logging.getLogger("AYESHA_VOICE")

__all__ = ["TextToSpeech", "tts", "_clean_for_speech",
           "_naturalize_for_speech", "natural_pitch_rate",
           "emotion_prosody", "detect_emotion"]

# v2.7.9 natural human speech (Muse-like): normal pace, natural
# pauses and intonation, short natural sentences — never slow,
# drawn-out or broken.  Whatever the sliders/settings say, the
# effective voice stays inside the human range below.
NATURAL_PITCH_MIN, NATURAL_PITCH_MAX = -10, 16    # Hz offset
NATURAL_RATE_MIN, NATURAL_RATE_MAX = 2, 12        # % faster than base
NATURAL_PITCH, NATURAL_RATE = 8, 3                # v2.8.0 মিষ্টি নরম

# v2.8.0 অনুভূতি-ভরা কণ্ঠ: কথার ভাব বুঝে সুর বদলায়, যাতে
# রোবটের মতো একঘেয়ে না শোনায়। (pitch Hz, rate %, volume %)
_EMOTION_WORDS = {
    "sad": ("মন খারাপ", "দুঃখ", "কষ্ট", "কান্না", "একা", "খারাপ লাগ",
            "চিন্তা করো না", "আমি আছি", "পাশে আছি", "সান্ত্বনা"),
    "love": ("ভালোবাস", "আদর", "মিষ্টি", "প্রিয়", "তোমাকে ছাড়া",
             "খুব ভালো লাগে", "মিস কর"),
    "happy": ("হিহি", "হাহা", "মজা", "দারুণ", "বাহ", "খুশি", "অভিনন্দন",
              "হয়ে গেছে", "পারবে", "চলো"),
    "excited": ("ওয়াও", "অসাধারণ", "সেরা", "জিত", "সারপ্রাইজ"),
    "worried": ("সাবধান", "বিপদ", "ভয়", "সমস্যা", "হচ্ছে না", "ব্যর্থ"),
    "sleepy": ("ঘুম", "ক্লান্ত", "রাত", "বিশ্রাম"),
}
_EMOTION_PROSODY = {
    #            pitch  rate  volume   (relative, human range)
    # v2.8.2 medium, clearly audible volume (proactive speech too):
    # soft feelings stay soft in tone, never too quiet to hear.
    "sad":     (-3,    -2,   -1),
    "love":    (+2,    -1,   +3),
    "happy":   (+3,    +2,   +8),
    "excited": (+5,    +4,   +12),
    "worried": (-1,    +1,   +5),
    "sleepy":  (-2,    -3,   -3),
    "question": (+2,    0,    +5),
    "neutral": (0,     0,    +6),    # medium audible default
}


def detect_emotion(text: str) -> str:
    """কথার ভাব: sad/love/happy/excited/worried/sleepy/question/neutral."""
    t = str(text or "")
    for emotion, words in _EMOTION_WORDS.items():
        if any(w in t for w in words):
            return emotion
    if t.rstrip().endswith(("?", "？")):
        return "question"
    if "!" in t:
        return "happy"
    return "neutral"


def emotion_prosody(pitch, rate_percent, text: str):
    """(pitch, rate, volume%) — অনুভূতি অনুযায়ী মিষ্টি সুর।"""
    pitch, rate_percent = natural_pitch_rate(pitch, rate_percent)
    dp, dr, vol = _EMOTION_PROSODY[detect_emotion(text)]
    pitch, rate_percent = natural_pitch_rate(pitch + dp, rate_percent + dr)
    return pitch, rate_percent, vol


def natural_pitch_rate(pitch, rate_percent):
    """Clamp pitch/rate into the natural human range."""
    try:
        pitch = int(pitch)
    except (TypeError, ValueError):
        pitch = NATURAL_PITCH
    try:
        rate_percent = int(rate_percent)
    except (TypeError, ValueError):
        rate_percent = NATURAL_RATE
    return (max(NATURAL_PITCH_MIN, min(NATURAL_PITCH_MAX, pitch)),
            max(NATURAL_RATE_MIN, min(NATURAL_RATE_MAX, rate_percent)))

DEFAULT_VOICE = "bn-BD-NabanitaNeural"


class TextToSpeech:
    """Queued, thread-safe speech output.

    >>> voice = TextToSpeech()
    >>> voice.speak("হ্যালো আরাফাত")                 # queued, non-blocking
    >>> voice.speak("শেষ", blocking=True)           # waits until spoken
    >>> voice.stop()                                # cut current + queue
    """

    def __init__(self, voice: Optional[str] = None,
                 rate: Optional[int] = None, volume: Optional[float] = None):
        self.voice = voice or os.environ.get("AYESHA_TTS_VOICE") or DEFAULT_VOICE
        self.rate = rate        # words/min for pyttsx3; % offset for Edge
        self.pitch = 0          # Hz offset for Edge-TTS (cute variants)
        self.volume = volume    # 0.0-1.0 for pyttsx3
        self._queue: "queue.Queue[Optional[tuple]]" = queue.Queue()
        self._worker: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._player: Optional[subprocess.Popen] = None
        self._speaking = threading.Event()
        self._generation = 0    # bumped by stop() to drop queued items
        self._mci_alias = None  # Windows MCI alias while playing
        self._synth_locks = {}  # per-cache-path: prefetch+worker share
        self._synth_locks_guard = threading.Lock()
        # v2.7.9 barge-in/echo: what she is saying right now.
        self.current_text = ""
        self.speaking_since = 0.0
        self.last_spoken_text = ""
        self.last_spoken_at = 0.0

    # ------------------------------------------------------------------ API
    def speak(self, text: str, on_start: Optional[Callable[[], None]] = None,
              on_done: Optional[Callable[[], None]] = None,
              blocking: bool = False) -> bool:
        """Queue *text* to be spoken.  Returns False for empty text.

        With blocking=True, waits until this utterance finishes (or is
        stopped) and returns whether audio actually played.
        """
        # v2.7.3: emoji/symbol কণ্ঠে বলা হবে না (নামও নয়) —
        # লেখা হুবহু, শুধু emoji বাদ। শুধু emoji হলে চুপ।
        text = _clean_for_speech(text)
        if not text:
            return False
        # v2.8.6: remember BEFORE playing — her own voice coming
        # back through the mic is echo, never a command.
        try:
            from voice.echo_guard import register_spoken
            register_spoken(text)
        except Exception:
            pass
        done = threading.Event()
        result = {}
        with self._lock:
            generation = self._generation
            self._ensure_worker()
        self._queue.put((text, on_start, on_done, done, result, generation))
        # v2.7.6 prefetch: বর্তমান বাক্য বাজার সময়ই পরেরটা তৈরি —
        # বাক্যের মাঝে ভাঙা ফাঁক আর পড়বে না।
        def _prefetch(t=text):
            try:
                for chunk in _split_chunks(t):
                    self._synthesize_cached(chunk)
            except Exception:
                pass
        threading.Thread(target=_prefetch, daemon=True,
                         name="ayesha-tts-prefetch").start()
        if blocking:
            done.wait()
            return bool(result.get("ok"))
        return True

    def speak_stream(self, sentences, on_start: Optional[Callable[[], None]] = None,
                     on_done: Optional[Callable[[], None]] = None,
                     blocking: bool = False):
        """Speak an iterable of sentences as they arrive (non-blocking).

        Pair with Brain.ask_stream(): sentence 1 starts playing while
        the model is still generating sentence 3 — the biggest
        perceived-speed win.  A producer thread consumes *sentences*
        (a plain string is split into sentences first) and queues each
        one; the GUI/caller thread never blocks.  on_start fires for
        the first sentence only, on_done once after the last queued
        sentence finishes (or stop() drops the stream).  Returns the
        producer thread; with blocking=True, waits until done.
        """
        if isinstance(sentences, str):
            try:
                from core.performance import split_sentences
                sentences = split_sentences(sentences)
            except Exception:
                sentences = [sentences]
        with self._lock:
            generation = self._generation
            self._ensure_worker()
        done = threading.Event()
        result: dict = {}

        def producer():
            # v2.8.7: join EVERYTHING, speak once in one part.
            try:
                parts = []
                for sentence in sentences:
                    if generation != self._generation:
                        close = getattr(sentences, "close", None)
                        if close is not None:
                            close()
                        break
                    sentence = (sentence or "").strip()
                    if sentence:
                        parts.append(sentence)
                if parts:
                    self.speak(" ".join(parts), on_start=on_start)
            except Exception:
                logger.exception("speak_stream producer failed")
            finally:
                # Marker (text=None): worker calls on_done after every
                # queued sentence ahead of it has finished.
                self._queue.put((None, None, on_done, done, result,
                                 generation))

        thread = threading.Thread(
            target=producer, name="ayesha-tts-stream", daemon=True)
        thread.start()
        if blocking:
            done.wait()
        return thread

    async def speak_async(self, text: str,
                          on_start: Optional[Callable[[], None]] = None,
                          on_done: Optional[Callable[[], None]] = None) -> bool:
        """Awaitable speak(): resolves True if audio actually played."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, lambda: self.speak(text, on_start, on_done, blocking=True))

    def stop(self) -> None:
        """Stop the current utterance and drop everything queued."""
        with self._lock:
            self._generation += 1
            player = self._player
        self._mci_stop()
        if player is not None and player.poll() is None:
            try:
                player.terminate()
            except OSError:
                pass
        # Drain pending items, releasing any blocking callers.
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
            if item is not None:
                _text, _s, on_done, done, result, _g = item
                result["ok"] = False
                _safe_call(on_done)
                done.set()
            self._queue.task_done()

    @property
    def is_speaking(self) -> bool:
        return self._speaking.is_set()

    def synthesize_to_file(self, text: str, path: str) -> str:
        """Render *text* to an MP3 file with Edge-TTS (no playback).

        Raises RuntimeError with install/connection guidance if the
        edge_tts package or internet is unavailable."""
        asyncio.run(self._edge_synthesize(text, path))
        return path

    # ------------------------------------------------------------ internals
    def _ensure_worker(self) -> None:
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(
                target=self._worker_loop, name="ayesha-tts", daemon=True)
            self._worker.start()

    def _worker_loop(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                self._queue.task_done()
                return
            text, on_start, on_done, done, result, generation = item
            try:
                if text is None:
                    result["ok"] = generation == self._generation
                elif generation != self._generation:
                    result["ok"] = False  # dropped by stop()
                else:
                    self._speaking.set()
                    try:
                        from voice.echo_guard import speaking_started
                        speaking_started(text)
                    except Exception:
                        pass
                    self.current_text = text
                    self.speaking_since = time.time()
                    # মুখ শুধু আসল শব্দ বাজার মুহূর্তে নড়বে:
                    # on_start এখানে নয় (তৈরির সময় চুপ থাকে),
                    # _speak_now বাজানোর ঠিক আগে ডাকবে।
                    result["ok"] = self._speak_now(
                        text, generation, on_start=on_start)
            except Exception:  # worker must never die on one utterance
                logger.exception("TTS failed for %r", text[:60])
                result["ok"] = False
            finally:
                if text:
                    self.last_spoken_text = text
                    self.last_spoken_at = time.time()
                    try:
                        from voice.echo_guard import speaking_finished
                        speaking_finished(text)
                    except Exception:
                        pass
                self.current_text = ""
                self._speaking.clear()
                _safe_call(on_done)
                done.set()
                self._queue.task_done()

    def _speak_now(self, text: str, generation: int = -1,
                   on_start=None) -> bool:
        """v2.7.2: chunk ধরে বলি — প্রথম ছোট অংশটা synthesize
        হলেই বাজা শুরু, পরের অংশ তখন পেছনে তৈরি হয়। আগে পুরো
        উত্তরের MP3 নামা শেষ না হলে কণ্ঠ শুরুই হতো না, তাই
        লেখা আগে এসে কণ্ঠ দেরিতে আসত।"""
        chunks = _split_chunks(text)
        if not chunks:
            return False
        from concurrent.futures import ThreadPoolExecutor
        played_any = False
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(self._synthesize_cached, c)
                       for c in chunks]
            for i, chunk in enumerate(chunks):
                if generation != -1 and generation != self._generation:
                    return played_any  # stop() / barge-in
                path = futures[i].result()
                if path and not played_any:
                    _safe_call(on_start)  # শব্দ শুরুর ঠিক আগে মুখ নড়বে
                if path and self._play_file(path):
                    played_any = True
                elif path is None:
                    break  # synthesize ব্যর্থ -> fallback নিচে
                # path আছে কিন্তু বাজল না: পরের chunk চেষ্টা চলুক,
                # শেষে একটাও না বাজলে নিচের fallback-এ যাবে
                # (আগে এখানে return হয়ে চুপ করে থাকত)।
        if played_any:
            return True
        _safe_call(on_start)
        if self._speak_pyttsx3(text):
            return True
        logger.warning(
            "TTS unavailable (install edge-tts + internet, or pyttsx3); "
            "আয়েশা বলতে চেয়েছিল / Ayesha wanted to say: %s", text)
        return False

    def prewarm(self, texts) -> None:
        """সাধারণ লাইন আগেই cache — chunk ধরে (বলার সময় যে
        ছোট অংশগুলো বাজবে ঠিক সেগুলোই), সমান্তরালে। আগে পুরো
        লাইন cache হতো কিন্তু বলার সময় chunk হতো বলে cache
        মিলত না, আবার তৈরি করতে হতো — সেটাই দেরি ছিল।"""
        chunks = []
        for text in texts or []:
            chunks.extend(_split_chunks(_clean_for_speech(str(text))))
        def job():
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(self._synthesize_cached, chunks))
        threading.Thread(target=job, name="ayesha-tts-prewarm",
                         daemon=True).start()

    def _cache_path(self, text: str) -> str:
        # natural279: old cached clips were slow/broken shades —
        # never reuse them for the natural voice.
        key = hashlib.sha256(
            f"medium282|{self.voice}|{self.pitch}|{self.rate}|{text}"  # v2.8.2 louder cache
            .encode()
        ).hexdigest()[:32]
        # স্থায়ী cache (Documents/Ayesha-Data) — PC বন্ধ/চালু
        # হলেও তৈরি কণ্ঠ থাকে, প্রতিবার নতুন করে নামে না।
        candidates = []
        env_dir = os.environ.get("AYESHA_TTS_CACHE")
        if env_dir:
            candidates.append(env_dir)
        candidates.append(os.path.join(
            os.path.expanduser("~"), "Documents", "Ayesha-Data",
            "tts_cache"))
        candidates.append(os.path.join(
            tempfile.gettempdir(), "ayesha_tts_cache"))
        for cache_dir in candidates:
            try:
                os.makedirs(cache_dir, exist_ok=True)
                return os.path.join(cache_dir, key + ".mp3")
            except OSError:
                continue
        return os.path.join(tempfile.gettempdir(), key + ".mp3")

    # মেয়েলি কণ্ঠই সবসময়: প্রধান ব্যর্থ হলে অন্য মেয়েলি Edge
    # কণ্ঠ, তারপর Google বাংলা (মেয়েলি), শেষে offline।
    _FEMALE_FALLBACKS = ("bn-BD-NabanitaNeural", "bn-IN-TanishaaNeural")

    async def _edge_synthesize(self, text: str, path: str) -> None:
        """Edge-TTS দিয়ে MP3 বানাই (v2.7.3-এ ফেরত আনা হলো —
        এই মেথডটাই হারিয়ে গিয়েছিল বলে কণ্ঠ একদম বন্ধ ছিল)।"""
        import edge_tts  # lazy: না থাকলে caller fallback নেবে
        text = _clean_for_speech(text)
        if not text:
            raise ValueError("nothing to speak after emoji strip")
        # v2.7.9: normal human pace + pitch, whatever old saved
        # settings/sliders say (35 Hz chipmunk / -20% slow are gone).
        rate_pct = NATURAL_RATE
        if self.rate is not None:
            rate_pct = round((self.rate - 150) / 1.5)
        # v2.8.0: অনুভূতি বুঝে সুর — দুঃখে নরম ধীর, খুশিতে
        # উজ্জ্বল, ভালোবাসায় কোমল। রোবটের মতো একঘেয়ে নয়।
        pitch, rate_pct, vol_pct = emotion_prosody(
            self.pitch, rate_pct, text)
        # v2.8.4: at most 2 attempts, short timeout — the old
        # 4-attempt x 7s chain was the late, stepwise voice.
        attempts = [(self.voice, pitch, rate_pct, vol_pct)]
        for alt in self._FEMALE_FALLBACKS:
            if alt != self.voice:
                attempts.append((alt, NATURAL_PITCH, NATURAL_RATE, +6))
                break
        last_exc = None
        for voice, pitch, rate, vol in attempts:
            try:
                communicate = edge_tts.Communicate(
                    text, voice, rate=f"{rate:+d}%",
                    pitch=f"{pitch:+d}Hz", volume=f"{vol:+d}%")
                await asyncio.wait_for(communicate.save(path),
                                       timeout=2.5)  # v2.8.9 voice must start fast
                if os.path.getsize(path) > 200:
                    return
                last_exc = RuntimeError("Edge-TTS empty audio")
            except Exception as exc:  # পরের মেয়েলি কণ্ঠ চেষ্টা
                last_exc = exc
                logger.warning("Edge-TTS %s failed (%s)", voice, exc)
        raise RuntimeError(f"Edge-TTS failed: {last_exc}")

    def _synthesize_gtts(self, text: str, path: str) -> None:
        """Google Translate বাংলা TTS (মেয়েলি) — edge-tts প্যাকেজ
        না থাকলেও শুধু stdlib দিয়েই চলে।"""
        text = _clean_for_speech(text)[:190]
        if not text:
            raise ValueError("nothing to speak after emoji strip")
        query = urllib.parse.urlencode(
            {"ie": "UTF-8", "tl": "bn", "client": "tw-ob", "q": text})
        request = urllib.request.Request(
            "https://translate.google.com/translate_tts?" + query,
            headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=4) as response:  # v2.8.9
            data = response.read()
        if len(data) <= 200:
            raise RuntimeError("Google TTS empty audio")
        with open(path, "wb") as fh:
            fh.write(data)

    def _synthesize_cached(self, text: str):
        """MP3 path (cache-সহ); সব online ব্যর্থ হলে None।
        v2.7.9: একই মেয়েলি neural কণ্ঠেই পুরো উত্তর — আগে
        Edge/Google race-এ মাঝপথে কণ্ঠ বদলে যেত, সেটাই ভাঙা
        শোনাত। Google শুধু Edge পুরোপুরি ব্যর্থ হলেই। গতি
        থাকে prefetch + স্থায়ী cache থেকে।"""
        text = _clean_for_speech(text)
        if not text:
            return None
        path = self._cache_path(text)
        # v2.8.4: prefetch thread and worker used to synthesise the
        # SAME clip twice in parallel, doubling network wait and
        # making speech late/broken. One synthesis per clip now;
        # the other caller waits and reuses the cached file.
        with self._synth_locks_guard:
            lock = self._synth_locks.setdefault(path, threading.Lock())
        with lock:
            return self._synthesize_cached_locked(text, path)

    def _synthesize_cached_locked(self, text: str, path: str):
        try:
            if os.path.getsize(path) > 200:
                return path
        except OSError:
            pass
        try:
            from core.connectivity import is_offline
            if is_offline():
                return None  # v2.7.9: pyttsx3 offline voice, no wait
        except Exception:
            pass
        # v2.8.9 hedge: Edge (best female neural) starts first;
        # if it has not produced audio in 0.9 s, Google Bangla
        # female starts in parallel and whichever finishes first
        # plays. Before, Edge failure chain + then Google was
        # serial — seconds of silence before any voice. One clip
        # = one voice, so no mid-answer voice switching.
        stamp = f"{threading.get_ident()}.{int(time.time()*1000)}"
        import queue as _queue
        done_q: "_queue.Queue" = _queue.Queue()
        def _run(name, make):
            tmp = path + f".{stamp}.{name}.tmp"
            try:
                make(tmp)
                if os.path.getsize(tmp) > 200:
                    done_q.put((name, tmp))
                    return
            except Exception as exc:
                logger.warning("TTS %s failed (%s)", name, exc)
            try:
                os.unlink(tmp)
            except OSError:
                pass
            done_q.put((name, None))
        edge_thread = threading.Thread(
            target=_run, args=("edge", lambda tmp: asyncio.run(
                self._edge_synthesize(text, tmp))),
            daemon=True, name="ayesha-tts-edge")
        edge_thread.start()
        gtts_started = False
        finished = set()
        deadline = time.monotonic() + 6
        while len(finished) < (2 if gtts_started else 1) or \
                (not gtts_started and time.monotonic() < deadline):
            wait_s = 0.9 if not gtts_started else max(
                0.05, deadline - time.monotonic())
            try:
                name, tmp = done_q.get(timeout=wait_s)
            except Exception:
                if not gtts_started:
                    gtts_started = True
                    threading.Thread(
                        target=_run,
                        args=("gtts", lambda t: self._synthesize_gtts(
                            text, t)),
                        daemon=True, name="ayesha-tts-gtts").start()
                    continue
                break
            finished.add(name)
            if tmp:
                try:
                    os.replace(tmp, path)
                    return path
                except OSError:
                    return tmp
            if name == "edge" and not gtts_started:
                gtts_started = True
                threading.Thread(
                    target=_run,
                    args=("gtts", lambda t: self._synthesize_gtts(
                        text, t)),
                    daemon=True, name="ayesha-tts-gtts").start()
        return None

    def _play_file(self, path: str) -> bool:
        """Play an MP3 and wait for it; stop() can terminate the player."""
        # v2.7.2: Windows-এ সরাসরি MCI — প্রতি বাক্যে PowerShell
        # চালুর দেরি (~আধা সেকেন্ড+) আর নেই।
        if sys.platform.startswith("win") and self._play_mci(path):
            return True
        # playsound (if installed) is the simplest cross-platform route.
        try:
            from playsound import playsound
            playsound(path)
            return True
        except ImportError:
            pass
        except Exception as exc:
            logger.warning("playsound failed (%s)", exc)

        cmd = self._player_command(path)
        if cmd is None:
            # v2.8.4: NEVER os.startfile an MP3 — Windows handed it
            # to Chrome, which opened while he was just talking
            # and played the voice step by step in the browser.
            logger.warning(
                "No audio player found (install mpg123/ffplay on Linux, "
                "or: pip install playsound)")
            return False
        try:
            with self._lock:
                self._player = subprocess.Popen(
                    cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                player = self._player
            player.wait()
            return player.returncode == 0
        except OSError as exc:
            logger.warning("Audio player failed (%s)", exc)
            return False
        finally:
            with self._lock:
                self._player = None

    def _mci(self, command: str) -> bool:
        try:
            import ctypes
            return ctypes.windll.winmm.mciSendStringW(
                command, None, 0, None) == 0
        except Exception:
            return False

    def _mci_stop(self) -> None:
        alias = self._mci_alias
        if alias:
            self._mci(f"stop {alias}")
            self._mci(f"close {alias}")
            self._mci_alias = None

    def _play_mci(self, path: str) -> bool:
        alias = f"ayesha{threading.get_ident() % 100000}"
        # Short (8.3) path: MCI chokes on some long/Unicode paths,
        # which silently pushed playback to the Chrome fallback.
        play_path = path
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(1024)
            if ctypes.windll.kernel32.GetShortPathNameW(
                    path, buf, 1024):
                play_path = buf.value or path
        except Exception:
            pass
        opened = self._mci(
            f'open "{play_path}" type mpegvideo alias {alias}') or \
            self._mci(f'open "{play_path}" alias {alias}')
        if not opened:
            return False
        self._mci_alias = alias
        try:
            if not self._mci(f"play {alias}"):
                return False
            import ctypes
            buf = ctypes.create_unicode_buffer(64)

            def mode() -> str:
                ctypes.windll.winmm.mciSendStringW(
                    f"status {alias} mode", buf, 64, None)
                return buf.value.strip().lower()

            # সত্যিই বাজা শুরু হয়েছে কিনা যাচাই: আগে প্রথম
            # check-এ "playing" না পেলেই সফল ধরে চুপ করে
            # থাকত (কোনো শব্দ নেই, fallback-ও নেই)।
            deadline = time.time() + 1.5
            while self._mci_alias == alias and mode() != "playing":
                if time.time() > deadline:
                    logger.warning("MCI never started playing %s", path)
                    return False
                time.sleep(0.05)
            if self._mci_alias != alias:
                return True  # stop() / barge-in
            while self._mci_alias == alias and mode() == "playing":
                time.sleep(0.02)
            return True
        except Exception:
            return False
        finally:
            if self._mci_alias == alias:
                self._mci(f"close {alias}")
                self._mci_alias = None

    @staticmethod
    def _player_command(path: str) -> Optional[list]:
        if sys.platform == "darwin":
            return ["afplay", path] if shutil.which("afplay") else None
        if sys.platform.startswith("win"):
            ps = shutil.which("powershell") or os.path.join(
                os.environ.get("SystemRoot", r"C:\Windows"),
                "System32", "WindowsPowerShell", "v1.0",
                "powershell.exe")
            if os.path.exists(ps):
                # MediaPlayer is waitable (unlike os.startfile) so
                # on_done/stop() behave; sleep for the clip duration.
                safe_path = path.replace("'", "''")
                script = (
                    "Add-Type -AssemblyName PresentationCore;"
                    "$p = New-Object System.Windows.Media.MediaPlayer;"
                    f"$p.Open([Uri]'{safe_path}'); $p.Play();"
                    "$n = 0;"
                    "while (-not $p.NaturalDuration.HasTimeSpan -and "
                    "$n -lt 50) { Start-Sleep -Milliseconds 100; $n++ };"
                    "if ($p.NaturalDuration.HasTimeSpan) {"
                    "Start-Sleep -Seconds "
                    "($p.NaturalDuration.TimeSpan.TotalSeconds + 0.3) };"
                    "$p.Close()")
                return [ps, "-NoProfile", "-NonInteractive", "-Command", script]
            return None
        for name, args in (("mpg123", ["-q"]), ("ffplay", ["-nodisp",
                           "-autoexit", "-loglevel", "quiet"]),
                           ("mpv", ["--no-video", "--really-quiet"]),
                           ("cvlc", ["--play-and-exit", "-q"])):
            exe = shutil.which(name)
            if exe:
                return [exe] + args + [path]
        return None

    # pyttsx3 fallback ----------------------------------------------
    def _speak_pyttsx3(self, text: str) -> bool:
        text = _clean_for_speech(text)
        if not text:
            return False
        try:
            import pyttsx3
        except ImportError:
            return False
        try:
            engine = pyttsx3.init()
            # মেয়েলি/বাংলা কণ্ঠ বেছে নিই — default পুরুষ কণ্ঠ নয়।
            try:
                voices = engine.getProperty("voices") or []
                def score(v) -> int:
                    blob = f"{getattr(v, 'id', '')} " \
                           f"{getattr(v, 'name', '')}".lower()
                    s = 0
                    for word in ("female", "zira", "hazel", "susan",
                                 "heera", "kalpana", "bengali",
                                 "bangla", "bn-", "bn_"):
                        if word in blob:
                            s += 2
                    for word in ("male", "david", "mark", "george",
                                 "ravi", "hemant"):
                        if word in blob:
                            s -= 3
                    return s
                best = max(voices, key=score, default=None)
                if best is not None and score(best) > 0:
                    engine.setProperty("voice", best.id)
            except Exception:
                pass
            # v2.7.9: offline voice also at normal human pace.
            engine.setProperty(
                "rate", max(155, min(180, self.rate or 168)))
            engine.setProperty("volume", max(0.0, min(1.0,
                self.volume if self.volume is not None else 0.85)))  # v2.8.2 medium audible
            engine.say(text)
            engine.runAndWait()
            engine.stop()
            return True
        except Exception as exc:
            logger.warning("pyttsx3 failed (%s)", exc)
            return False

    # ------------------------------------------- legacy compat (core/tests)
    def set_rate(self, rate: int) -> None:
        self.rate = rate

    def set_volume(self, volume: float) -> None:
        self.volume = volume

    def test(self) -> bool:
        return self.speak("হ্যালো, আমি আয়েশা।", blocking=True)

    def status(self) -> dict:
        import importlib.util
        def has(name):
            try:
                return importlib.util.find_spec(name) is not None
            except (ImportError, ValueError):
                return False
        return {"module": "TextToSpeech", "voice": self.voice,
                "speaking": self.is_speaking,
                "queued": self._queue.qsize(),
                "edge_tts": has("edge_tts"), "pyttsx3": has("pyttsx3"),
                "playsound": has("playsound")}


_EMOJI_RE = re.compile(
    "["
    "\U0001F000-\U0001FAFF"   # emoji, pictographs, faces, flags parts
    "\u2600-\u27BF"           # misc symbols + dingbats (☀ ♥ ✂ …)
    "\u2300-\u23FF"           # ⌚ ⏰ ⏳ …
    "\u2B00-\u2BFF"           # ⭐ ⬛ …
    "\uFE00-\uFE0F"           # variation selectors
    "\u200D"                  # zero-width joiner (emoji sequences)
    "\u20E3"                  # keycap
    "\U0001F3FB-\U0001F3FF"   # skin tones (already in range above)
    "\u203C\u2049\u2122\u2139\u2194-\u21AA\u2934\u2935"
    "\u3030\u303D\u3297\u3299"
    "]+")
_SHORTCODE_RE = re.compile(r":[a-z0-9_+\-]{2,32}:", re.IGNORECASE)


def _naturalize_for_speech(text: str) -> str:
    """v2.7.9 spoken shaping: natural pauses + intonation.

    Line breaks/bullets become sentence pauses, ellipses become a
    short comma pause, run-on punctuation collapses, and a missing
    final stop is added so the voice lands the sentence like a
    person instead of trailing off or stopping dead mid-thought.
    Questions keep "?" so intonation rises naturally."""
    text = str(text or "")
    text = re.sub(r"(?m)^\s*(?:[-*•·]|\d+[.)])\s+", "", text)
    text = re.sub(r"\s*\n+\s*", "। ", text)
    text = text.replace("...", ", ").replace("…", ", ")
    text = re.sub(r"([।.!?])\1+", r"\1", text)
    text = re.sub(r"\s*,\s*", ", ", text)
    # আদুরে ডাকে ছোট্ট বিরতি: "আরাফাত শোনো" -> "আরাফাত, শোনো"
    text = re.sub(r"^(আরাফাত|আচ্ছা|শোনো|হুমম?|উফ|আহ্)(?=[^,।.!?])",
                  r"\1,", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([।.!?,;:])", r"\1", text)
    text = text.strip(" \t\r\n-–—,;:")
    if text and text[-1] not in "।.!?":
        text += "।"
    return text


def _clean_for_speech(text) -> str:
    """কণ্ঠের জন্য লেখা হুবহু রাখি, শুধু emoji/symbol বাদ দিই —
    যাতে "grinning face with smiling eyes"-এর মতো emoji-র নাম
    কখনো উচ্চারণ না হয়। Markdown চিহ্নও বাদ।"""
    text = _SHORTCODE_RE.sub(" ", str(text or ""))
    text = _EMOJI_RE.sub(" ", text)
    text = re.sub(r"[*_`#>~|]+", " ", text)
    return _naturalize_for_speech(text)


def _split_chunks(text: str, first_max: int = 900,
                  max_len: int = 900) -> list:  # v2.8.7 one clip, one part
    """v2.7.6 স্বাভাবিক মানুষের মতো একটানা কথা: পুরো বাক্য এক
    chunk-এ, ছোট ছোট বাক্য জুড়ে একসাথে — আগে প্রথম অংশ ২৬
    অক্ষরে কেটে ফেলায় কথা ভাঙা ভাঙা শোনাত, প্রতি টুকরোয়
    সুর নতুন করে শুরু হতো আর মাঝে ফাঁক পড়ত।  শুধু খুব লম্বা
    বাক্য (>170) কমায় ভাগ হয়।  পরের chunk আগেই তৈরি থাকে
    (speak()-এর prefetch), তাই দেরিও বাড়ে না।"""
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if not text:
        return []
    parts = [p.strip() for p in re.split(r"(?<=[।.!?])\s+", text)
             if p.strip()]
    chunks: list = []
    for part in parts:
        while len(part) > max_len:
            cut = max(part.rfind(",", 0, max_len),
                      part.rfind("،", 0, max_len),
                      part.rfind(" ", 0, max_len))
            if cut < 40:
                cut = max_len
            chunks.append(part[:cut + 1].strip())
            part = part[cut + 1:].strip()
        if not part:
            continue
        if chunks and len(chunks[-1]) + 1 + len(part) <= max_len:
            chunks[-1] = chunks[-1] + " " + part   # ছোট বাক্য জুড়ে একটানা
        else:
            chunks.append(part)
    return [c for c in chunks if c]


def _safe_call(callback: Optional[Callable[[], None]]) -> None:
    if callback is not None:
        try:
            callback()
        except Exception:
            logger.exception("TTS callback raised")


#: Shared instance for legacy `from voice.tts import tts` imports.
#: Construction starts no thread and touches no audio device.
tts = TextToSpeech()
