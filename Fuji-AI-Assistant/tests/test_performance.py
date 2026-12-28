"""Tests for reply speed/smoothness: streaming, fast-path, watchdog.

No GUI/mic/network: Ollama is mocked or forced absent.
"""
import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.performance import (
    BackgroundWorker,
    SentenceStreamer,
    avatar_fps,
    detect_low_ram,
    instant_acknowledgement,
    is_fast_path,
    measure_idle,
    recommended_settings,
    run_with_timeout,
    split_sentences,
)


class SentenceTests(unittest.TestCase):
    def test_split_bangla_and_english(self):
        self.assertEqual(
            split_sentences("আমি ভালো আছি। তুমি কেমন আছো? Great!"),
            ["আমি ভালো আছি।", "তুমি কেমন আছো?", "Great!"])

    def test_split_newlines_and_decimal(self):
        self.assertEqual(split_sentences("দাম 3.5 টাকা।\nঠিক আছে"),
                         ["দাম 3.5 টাকা।", "ঠিক আছে"])

    def test_streamer_emits_as_sentences_land(self):
        s = SentenceStreamer()
        self.assertEqual(s.feed("আমি ভালো"), [])
        self.assertEqual(s.feed(" আছি। তুমি কে"), ["আমি ভালো আছি।"])
        self.assertEqual(s.feed("মন আছো?"), ["তুমি কেমন আছো?"])
        self.assertEqual(s.flush(), [])

    def test_streamer_decimal_across_chunks_and_flush(self):
        s = SentenceStreamer()
        self.assertEqual(s.feed("দাম 3."), [])  # may become 3.5
        self.assertEqual(s.feed("5 টাকা। শেষ কথা"),
                         ["দাম 3.5 টাকা।"])
        self.assertEqual(s.flush(), ["শেষ কথা"])


class AckTests(unittest.TestCase):
    def test_no_ack_for_fast_path(self):
        for text in ("কেমন আছো", "কয়টা বাজে", "আজ কত তারিখ",
                     "তোমার নাম কী", "সাহায্য করো", "হ্যালো", ""):
            self.assertIsNone(instant_acknowledgement(text), text)
            self.assertTrue(is_fast_path(text), text)

    def test_ack_for_slow_question_and_varies(self):
        acks = {instant_acknowledgement("কোয়ান্টাম পদার্থবিদ্যা বোঝাও")
                for _ in range(5)}
        self.assertTrue(all(acks))
        self.assertGreater(len(acks), 1)  # rotates, not one phrase


class BrainStreamTests(unittest.TestCase):
    def setUp(self):
        from core.brain import Brain
        self.brain = Brain()

    def test_fast_path_never_touches_llm(self):
        with mock.patch.object(self.brain, "ping",
                               side_effect=AssertionError("LLM touched")):
            for text in ("কেমন আছো", "কয়টা বাজে", "আজ কত তারিখ",
                         "তোমার নাম কী", "কী করতে পারো", "হ্যালো"):
                sentences = list(self.brain.ask_stream(text))
                self.assertTrue(sentences, text)

    def test_ask_stream_fallback_without_ollama(self):
        with mock.patch("core.free_brain.free_chat", return_value=None), \
             mock.patch.object(self.brain, "ping", return_value=False):
            sentences = list(
                self.brain.ask_stream("কোয়ান্টাম পদার্থবিদ্যা বোঝাও"))
        self.assertTrue(sentences)  # local fallback converses, never silent
        # ask_text still works on top of the stream
        with mock.patch("core.free_brain.free_chat", return_value=None), \
             mock.patch.object(self.brain, "ping", return_value=False):
            self.assertTrue(self.brain.ask_text("মহাবিশ্ব বোঝাও"))

    def test_ask_stream_streams_ollama_sentences(self):
        import core.brain as brain_mod

        lines = [json.dumps({"response": piece}).encode()
                 for piece in ("আমি ভালো ", "আছি। তুমি ", "কেমন আছো?")]
        lines.append(json.dumps({"response": "", "done": True}).encode())

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def raise_for_status(self):
                pass

            def close(self):
                pass

            def iter_lines(self):
                return iter(lines)

        captured = {}

        def fake_post(url, json=None, stream=False, timeout=None):
            captured.update(url=url, payload=json, stream=stream)
            return FakeResponse()

        with mock.patch("core.free_brain.free_chat", return_value=None), \
                mock.patch.object(self.brain, "ping", return_value=True), \
                mock.patch.object(brain_mod.requests, "post", fake_post):
            sentences = list(self.brain.ask_stream("কিছু একটা বলো"))
        self.assertEqual(sentences, ["আমি ভালো আছি।", "তুমি কেমন আছো?"])
        self.assertTrue(captured["stream"])
        self.assertTrue(captured["payload"]["stream"])
        self.assertEqual(captured["payload"]["keep_alive"], "10m")
        self.assertEqual(
            captured["payload"]["options"]["num_predict"], 140)

    def test_context_trimming(self):
        from core.brain import trim_context
        turns = ["x" * 1000] * 10
        kept = trim_context(turns, char_budget=2500, max_turns=10)
        self.assertLessEqual(sum(len(t) for t in kept), 2500)
        # newest turns win, order preserved
        turns = [f"turn{i} " + "y" * 100 for i in range(10)]
        kept = trim_context(turns, char_budget=350, max_turns=6)
        self.assertTrue(kept[-1].startswith("turn9"))
        self.assertNotIn("turn0", " ".join(kept))
        with mock.patch.dict(os.environ, {"AYESHA_CONTEXT_CHARS": "1234",
                                          "AYESHA_MAX_TOKENS": "99",
                                          "AYESHA_KEEP_ALIVE": "5m"}):
            from core.brain import context_char_budget, keep_alive, max_tokens
            self.assertEqual(context_char_budget(), 1234)
            self.assertEqual(max_tokens(), 99)
            self.assertEqual(keep_alive(), "5m")


class WatchdogAndWorkerTests(unittest.TestCase):
    def test_watchdog_timeout_returns_fallback_fast(self):
        start = time.monotonic()
        result = run_with_timeout(
            lambda: time.sleep(5), seconds=0.2,
            fallback="fallback", component="test")
        self.assertEqual(result, "fallback")
        self.assertLess(time.monotonic() - start, 2)

    def test_watchdog_success_and_error(self):
        self.assertEqual(run_with_timeout(lambda: 42, 1, fallback=0), 42)
        self.assertEqual(
            run_with_timeout(lambda: 1 / 0, 1, fallback="fb"), "fb")

    def test_background_worker_callback(self):
        worker = BackgroundWorker(max_workers=2)
        done = threading.Event()
        results = []
        worker.submit(lambda: 7,
                      callback=lambda r: (results.append(r), done.set()))
        self.assertTrue(done.wait(5))
        self.assertEqual(results, [7])
        worker.shutdown()


class MachineSizingTests(unittest.TestCase):
    def test_low_ram_detection_mocked(self):
        self.assertTrue(detect_low_ram(total_gb=4))
        self.assertFalse(detect_low_ram(total_gb=16))
        with mock.patch("core.performance.total_ram_gb", return_value=6.0):
            self.assertTrue(detect_low_ram())
        with mock.patch("core.performance.total_ram_gb", return_value=None):
            self.assertFalse(detect_low_ram())

    def test_recommended_settings(self):
        low = recommended_settings(total_gb=4, cpu_count=2)
        self.assertTrue(low["low_ram"])
        self.assertEqual(low["model"], "qwen3:0.6b")
        self.assertLess(low["avatar_fps"], 30)
        high = recommended_settings(total_gb=16, cpu_count=8)
        self.assertEqual(high["model"], "qwen3:1.7b")
        self.assertEqual(high["avatar_fps"], 20)
        self.assertEqual(high["avatar_idle_fps"], 8)

    def test_avatar_fps_env(self):
        with mock.patch.dict(os.environ, {"AYESHA_AVATAR_FPS": "24",
                                          "AYESHA_AVATAR_IDLE_FPS": "6"}):
            self.assertEqual(avatar_fps(), 24)
            self.assertEqual(avatar_fps(idle=True), 6)

    def test_measure_idle_returns_numbers(self):
        stats = measure_idle()
        self.assertIsInstance(stats["cpu_percent"], float)
        self.assertIsInstance(stats["ram_mb"], float)
        self.assertGreater(stats["ram_mb"], 0)


class TtsStreamTests(unittest.TestCase):
    def test_speak_stream_queues_sentence_by_sentence(self):
        from voice.tts import TextToSpeech
        voice = TextToSpeech()
        spoken = []
        events = []
        with mock.patch.object(
                voice, "_speak_now",
                side_effect=lambda t, *a, **k: (k.get('on_start') and k['on_start'](), spoken.append(t), True)[2]):
            voice.speak_stream(
                iter(["প্রথম বাক্য।", "দ্বিতীয় বাক্য।"]),
                on_start=lambda: events.append("start"),
                on_done=lambda: events.append("done"),
                blocking=True)
        self.assertEqual(spoken, ["প্রথম বাক্য।", "দ্বিতীয় বাক্য।"])
        self.assertEqual(events, ["start", "done"])


if __name__ == "__main__":
    unittest.main()
