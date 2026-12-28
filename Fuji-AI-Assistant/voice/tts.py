# -*- coding: utf-8 -*-
"""
voice/tts.py — Ayesha text-to-speech (canonical module; real speaking).

Primary voice: Microsoft Edge neural TTS via the `edge_tts` package
(pip install edge-tts), default voice bn-BD-NabanitaNeural (override with
the constructor arg or AYESHA_TTS_VOICE env var set by core config).
Edge-TTS synthesises online, so it needs internet; the generated MP3 is
played locally cross-platform:
  Windows : PowerShell MediaPlayer (waitable/stoppable), else os.startfile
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
import logging
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Callable, Optional

logger = logging.getLogger("AYESHA_VOICE")

__all__ = ["TextToSpeech", "tts"]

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

    # ------------------------------------------------------------------ API
    def speak(self, text: str, on_start: Optional[Callable[[], None]] = None,
              on_done: Optional[Callable[[], None]] = None,
              blocking: bool = False) -> bool:
        """Queue *text* to be spoken.  Returns False for empty text.

        With blocking=True, waits until this utterance finishes (or is
        stopped) and returns whether audio actually played.
        """
        text = (text or "").strip()
        if not text:
            return False
        done = threading.Event()
        result = {}
        with self._lock:
            generation = self._generation
            self._ensure_worker()
        self._queue.put((text, on_start, on_done, done, result, generation))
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
            first = True
            try:
                for sentence in sentences:
                    if generation != self._generation:
                        close = getattr(sentences, "close", None)
                        if close is not None:
                            close()
                        break
                    sentence = (sentence or "").strip()
                    if not sentence:
                        continue
                    self.speak(sentence,
                               on_start=on_start if first else None)
                    first = False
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
                    _safe_call(on_start)
                    result["ok"] = self._speak_now(text)
            except Exception:  # worker must never die on one utterance
                logger.exception("TTS failed for %r", text[:60])
                result["ok"] = False
            finally:
                self._speaking.clear()
                _safe_call(on_done)
                done.set()
                self._queue.task_done()

    def _speak_now(self, text: str) -> bool:
        if self._speak_edge(text):
            return True
        if self._speak_pyttsx3(text):
            return True
        logger.warning(
            "TTS unavailable (install edge-tts + internet, or pyttsx3); "
            "আয়েশা বলতে চেয়েছিল / Ayesha wanted to say: %s", text)
        return False

    # Edge-TTS -------------------------------------------------------
    async def _edge_synthesize(self, text: str, path: str) -> None:
        try:
            import edge_tts
        except ImportError:
            raise RuntimeError(
                "edge-tts ইনস্টল নেই / edge-tts is not installed: "
                "pip install edge-tts")
        kwargs = {}
        if self.rate is not None:
            # rate is words/min in the legacy API; Edge wants a % offset
            # from its ~150 wpm baseline.
            offset = round((self.rate - 150) / 150 * 100)
            kwargs["rate"] = f"{offset:+d}%"
        if getattr(self, "pitch", 0):
            kwargs["pitch"] = f"{int(self.pitch):+d}Hz"
        communicate = edge_tts.Communicate(text, self.voice, **kwargs)
        await communicate.save(path)

    def _speak_edge(self, text: str) -> bool:
        fd, tmp = tempfile.mkstemp(suffix=".mp3", prefix="ayesha_tts_")
        os.close(fd)
        try:
            asyncio.run(self._edge_synthesize(text, tmp))
            if os.path.getsize(tmp) == 0:
                logger.warning("Edge-TTS produced an empty file")
                return False
            return self._play_file(tmp)
        except Exception as exc:
            logger.warning("Edge-TTS failed (%s); trying offline voice", exc)
            return False
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def _play_file(self, path: str) -> bool:
        """Play an MP3 and wait for it; stop() can terminate the player."""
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
            if sys.platform.startswith("win"):
                try:
                    os.startfile(path)  # noqa: S606 - user's own temp file
                    return True  # fire-and-forget; cannot wait/stop
                except OSError as exc:
                    logger.warning("os.startfile failed (%s)", exc)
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

    @staticmethod
    def _player_command(path: str) -> Optional[list]:
        if sys.platform == "darwin":
            return ["afplay", path] if shutil.which("afplay") else None
        if sys.platform.startswith("win"):
            if shutil.which("powershell"):
                # MediaPlayer is waitable (unlike os.startfile) so
                # on_done/stop() behave; sleep for the clip duration.
                script = (
                    "Add-Type -AssemblyName PresentationCore;"
                    "$p = New-Object System.Windows.Media.MediaPlayer;"
                    f"$p.Open([Uri]'{path}'); $p.Play();"
                    "while (-not $p.NaturalDuration.HasTimeSpan) "
                    "{ Start-Sleep -Milliseconds 100 };"
                    "Start-Sleep -Seconds "
                    "($p.NaturalDuration.TimeSpan.TotalSeconds + 0.3);"
                    "$p.Close()")
                return ["powershell", "-NoProfile", "-Command", script]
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
        try:
            import pyttsx3
        except ImportError:
            return False
        try:
            engine = pyttsx3.init()
            if self.rate is not None:
                engine.setProperty("rate", self.rate)
            if self.volume is not None:
                engine.setProperty("volume", max(0.0, min(1.0, self.volume)))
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


def _safe_call(callback: Optional[Callable[[], None]]) -> None:
    if callback is not None:
        try:
            callback()
        except Exception:
            logger.exception("TTS callback raised")


#: Shared instance for legacy `from voice.tts import tts` imports.
#: Construction starts no thread and touches no audio device.
tts = TextToSpeech()
