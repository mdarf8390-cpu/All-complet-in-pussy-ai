"""Automated tests for the connected core path (no GUI/mic/network)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class ReasoningTests(unittest.TestCase):
    def setUp(self):
        from core.reasoning_engine import ReasoningEngine
        self.engine = ReasoningEngine()

    def test_bengali_youtube_open(self):
        d = self.engine.analyze("ইউটিউব খোলো")
        self.assertEqual(d.intent, "youtube")
        self.assertEqual(d.goal, "Open YouTube")

    def test_youtube_search_query(self):
        d = self.engine.analyze("ইউটিউবে লোফি গান খোঁজো")
        self.assertEqual(d.actions[0]["action"], "search")
        self.assertEqual(d.actions[0]["query"], "লোফি গান")

    def test_chat_fallback(self):
        d = self.engine.analyze("কেমন আছো")
        self.assertEqual(d.intent, "chat")

    def test_dangerous_flagged(self):
        d = self.engine.analyze("ফাইলটা ডিলিট করো")
        self.assertTrue(d.requires_confirmation)


class BrainFallbackTests(unittest.TestCase):
    def test_local_greeting(self):
        from core.brain import Brain
        self.assertIn("ভালো আছি", Brain().ask_text("কেমন আছো"))

    def test_ollama_absent_graceful(self):
        from core.brain import Brain
        brain = Brain()
        with mock.patch.object(brain, "ping", return_value=False):
            reply = brain.ask_text("কোয়ান্টাম পদার্থবিদ্যা বোঝাও")
        self.assertIn("Ollama", reply)


class AutomationSafetyTests(unittest.TestCase):
    def test_dangerous_blocked_without_confirmation(self):
        from automation.engine import AutomationEngine
        result = AutomationEngine().execute({"action": "delete", "params": "x"})
        self.assertFalse(result["ok"])
        self.assertTrue(result["blocked"])

    def test_shell_never_runs(self):
        from automation.engine import AutomationEngine
        engine = AutomationEngine(confirm_callback=lambda _d: True)
        result = engine.execute({"action": "shell", "params": "echo hi"})
        self.assertFalse(result["ok"])

    def test_search_opens_url(self):
        from automation.engine import AutomationEngine
        with mock.patch("automation.engine.webbrowser.open") as open_mock:
            result = AutomationEngine().execute(
                {"action": "search", "app": "youtube", "query": "lofi"})
        self.assertTrue(result["ok"])
        open_mock.assert_called_once()
        self.assertIn("lofi", open_mock.call_args[0][0])

    def test_execute_tasks_exists(self):
        from automation.action_executor import action_executor
        results = action_executor.execute_tasks([{"action": "chat", "params": "hi"}])
        self.assertEqual(len(results), 1)


class MemoryTests(unittest.TestCase):
    def test_memory_roundtrip_temp(self):
        from core.memory import MemoryManager
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "memory.json")
            mem = MemoryManager(db_path=path)
            mem.add_conversation("user", "হ্যালো")
            mem.remember("favorite", "চা")
            mem.save()
            mem2 = MemoryManager(db_path=path)
            self.assertEqual(mem2.recall("favorite"), "চা")


class AssistantTests(unittest.TestCase):
    def test_process_chat(self):
        from core.assistant import AyeshaAssistant
        result = AyeshaAssistant().process("তোমার নাম কী")
        self.assertIn("আয়েশা", result["reply"])
        self.assertEqual(result["intent"], "chat")

    def test_process_dangerous_blocked(self):
        from core.assistant import AyeshaAssistant
        result = AyeshaAssistant().process("সব ফাইল ডিলিট করো")
        self.assertTrue(result["requires_confirmation"])


if __name__ == "__main__":
    unittest.main()
