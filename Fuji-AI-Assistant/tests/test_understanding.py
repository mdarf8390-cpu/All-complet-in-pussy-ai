import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class UnderstandingTests(unittest.TestCase):
    def test_mishearing_corrected(self):
        from core.understanding import understand
        u = understand("ইউটুব খলো")
        self.assertIn("ইউটিউব", u.corrected)
        self.assertIn("খোলো", u.corrected)
        self.assertGreater(u.confidence, 0.45)

    def test_clean_text_unchanged_high_confidence(self):
        from core.understanding import understand
        u = understand("কেমন আছো")
        self.assertEqual(u.corrected, "কেমন আছো")
        self.assertEqual(u.confidence, 1.0)

    def test_context_continuation(self):
        from core.understanding import understand
        u = understand("গানটা চালাও", context=["ইউটিউব খোলো"])
        self.assertIn("ইউটিউব", u.corrected)

    def test_assistant_acts_on_misheard_command(self):
        from unittest import mock
        from core.assistant import AyeshaAssistant
        with mock.patch("automation.engine.webbrowser.open"):
            result = AyeshaAssistant().process("ইউটুব খলো")
        self.assertEqual(result["intent"], "youtube")


if __name__ == "__main__":
    unittest.main()
