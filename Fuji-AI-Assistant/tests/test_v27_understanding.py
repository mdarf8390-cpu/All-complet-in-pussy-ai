import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.free_brain import concise
from core.brain import Brain

class V27Tests(unittest.TestCase):
    def test_day_direct_concise(self):
        r = Brain.__new__(Brain)._local_answer("আজকে কি বার")
        self.assertTrue(r.startswith("আজ ")); self.assertTrue(r.endswith("বার।"))
        self.assertLess(len(r), 30)
    def test_concise_caps_rambling(self):
        long = "প্রথম উত্তর। দ্বিতীয় কথা। তৃতীয় অপ্রয়োজনীয়। চতুর্থও আছে। " * 8
        r = concise("কেমন আছো", long)
        self.assertLessEqual(r.count("।"), 2)
    def test_story_stays_long(self):
        long = "গল্পের বাক্য। " * 40
        self.assertEqual(concise("একটা গল্প বলো", long), long.strip())
if __name__ == "__main__":
    unittest.main()
