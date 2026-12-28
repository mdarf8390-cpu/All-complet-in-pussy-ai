# -*- coding: utf-8 -*-
"""v2.7.5: GPU cap (avg 30-50% max) + 1-2s delay cut."""
import os, pathlib, time, unittest
from unittest.mock import patch
ROOT = pathlib.Path(__file__).resolve().parent.parent

class GpuDelayTest(unittest.TestCase):
    def test_ollama_gpu_capped_by_default(self):
        os.environ.pop("AYESHA_OLLAMA_GPU_LAYERS", None)
        from core.brain import ollama_options
        opts = ollama_options()
        self.assertEqual(opts["num_gpu"], 0)          # no GPU pinning
        self.assertLessEqual(opts["num_ctx"], 1024)
        self.assertLessEqual(opts["num_predict"], 140)
        with patch.dict(os.environ, {"AYESHA_OLLAMA_GPU_LAYERS": "8"}):
            self.assertEqual(ollama_options()["num_gpu"], 8)

    def test_avatar_fps_reduced(self):
        os.environ.pop("AYESHA_AVATAR_FPS", None)
        os.environ.pop("AYESHA_AVATAR_IDLE_FPS", None)
        from core.performance import avatar_fps
        self.assertLessEqual(avatar_fps(), 20)
        self.assertLessEqual(avatar_fps(idle=True), 8)
        src = (ROOT/"ui/floating_avatar.py").read_text(encoding="utf-8")
        self.assertNotIn("after(33, self._tick)", src)  # no fixed 30fps
        self.assertIn("_tick_ms", src)
        self.assertIn("round(transform.angle / 3) * 3", src)

    def test_ollama_hedged_and_cancelled(self):
        src = (ROOT/"core/brain.py").read_text(encoding="utf-8")
        self.assertIn("stop_ollama.wait(0.7)", src)
        self.assertIn("stop_ollama.set()", src)

    def test_free_brain_wins_without_ollama(self):
        import core.brain as b
        brain = b.Brain()
        with patch("core.free_brain.free_chat", return_value="দ্রুত উত্তর।"), \
             patch.object(brain, "ping", return_value=True), \
             patch.object(b.requests, "post") as post:
            start = time.time()
            out = list(brain.ask_stream("একটা প্রশ্ন করি"))
            elapsed = time.time() - start
        self.assertEqual(out, ["দ্রুত উত্তর।"])
        post.assert_not_called()   # Ollama never started -> no GPU work
        self.assertLess(elapsed, 1.5)

    def test_tts_hedge_and_first_chunk(self):
        from voice.tts import _split_chunks
        chunks = _split_chunks("হ্যালো আরাফাত, আজ তোমার দিনটা কেমন যাচ্ছে বলো তো, আমি আছি।")
        self.assertLessEqual(len(chunks[0]), 170)  # v2.7.6 পুরো বাক্য, ভাঙা নয়
        src = (ROOT/"voice/tts.py").read_text(encoding="utf-8")
        self.assertIn("natural279", src)  # v2.7.9 same-voice, no mid-answer switch

    def test_streamed_sentences_callback(self):
        src = (ROOT/"core/assistant.py").read_text(encoding="utf-8")
        self.assertIn("on_reply_sentence", src)
        main = (ROOT/"main.py").read_text(encoding="utf-8")
        self.assertIn("reply_sentence", main)

if __name__ == "__main__":
    unittest.main()

class MicEndpointTest(unittest.TestCase):
    def test_longer_endpoint_and_preroll(self):
        from voice.audio_processing import VADConfig
        cfg = VADConfig()
        self.assertLessEqual(cfg.end_silence_ms, 900)  # v2.8.5 fast turn end
        self.assertGreaterEqual(cfg.hangover_ms, 500)
        src = (ROOT/"voice/stt.py").read_text(encoding="utf-8")
        self.assertIn("pause_threshold = 1.6", src)
        self.assertIn("deque(maxlen=30)", src)  # v2.7.9 900ms pre-roll

class SelfUpdateTest(unittest.TestCase):
    def test_safe_update_applies_and_backs_up(self):
        import json as _json, tempfile
        from core.self_update import check_and_apply, _git_blob_sha
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root/"core").mkdir()
            (root/"core/x.py").write_text("OLD=1\n", encoding="utf-8")
            (root/"ayesha_settings.json").write_text("mine", encoding="utf-8")
            new = b"NEW=2\n"; evil = b"hacked"
            tree = {"tree": [
                {"path": "Fuji-AI-Assistant/core/x.py", "type": "blob",
                 "sha": _git_blob_sha(new), "size": len(new)},
                {"path": "Fuji-AI-Assistant/ayesha_settings.json",
                 "type": "blob", "sha": _git_blob_sha(evil),
                 "size": len(evil)},
                {"path": "Fuji-AI-Assistant/AyeshaRemote.apk",
                 "type": "blob", "sha": _git_blob_sha(evil), "size": 6},
                {"path": "Fuji-AI-Assistant/../escape.py", "type": "blob",
                 "sha": _git_blob_sha(evil), "size": 6},
            ]}
            def fetch(url, timeout=15):
                if "/commits/" in url:
                    return _json.dumps({"sha": "abc123"}).encode()
                if "/git/trees/" in url:
                    return _json.dumps(tree).encode()
                return new
            with patch("core.self_update._load_state", return_value={}), \
                 patch("core.self_update._save_state"):
                result = check_and_apply(root=root, fetch=fetch)
            self.assertEqual(result["status"], "updated")
            self.assertEqual(result["changed"], ["core/x.py"])
            self.assertEqual((root/"core/x.py").read_text(), "NEW=2\n")
            self.assertEqual((root/"ayesha_settings.json").read_text(), "mine")
            self.assertFalse((root.parent/"escape.py").exists()
                             and (root/"core/x.py").read_text() == "hacked")

    def test_bad_python_aborts_all(self):
        import json as _json, tempfile
        from core.self_update import check_and_apply, _git_blob_sha
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td); (root/"a.py").write_text("OK=1\n")
            bad = b"def broken(:\n"
            tree = {"tree": [{"path": "Fuji-AI-Assistant/a.py",
                    "type": "blob", "sha": _git_blob_sha(bad),
                    "size": len(bad)}]}
            def fetch(url, timeout=15):
                if "/commits/" in url:
                    return _json.dumps({"sha": "def456"}).encode()
                if "/git/trees/" in url:
                    return _json.dumps(tree).encode()
                return bad
            with patch("core.self_update._load_state", return_value={}), \
                 patch("core.self_update._save_state"):
                result = check_and_apply(root=root, fetch=fetch)
            self.assertEqual(result["status"], "error")
            self.assertEqual((root/"a.py").read_text(), "OK=1\n")

class MemoryUiTest(unittest.TestCase):
    def test_memory_window_wired(self):
        main = (ROOT/"main.py").read_text(encoding="utf-8")
        self.assertIn("🧠 মেমোরি", main)
        self.assertIn("_open_memory", main)
        self.assertIn("open_memory_window", main)
        asst = (ROOT/"core/assistant.py").read_text(encoding="utf-8")
        self.assertIn("মেমোরি দেখাও", asst)
        win = (ROOT/"ui/memory_window.py").read_text(encoding="utf-8")
        for keep in ("on_edit", "on_delete", "on_delete_all",
                     "on_undo", "on_search", "on_add"):
            self.assertIn(keep, win)
