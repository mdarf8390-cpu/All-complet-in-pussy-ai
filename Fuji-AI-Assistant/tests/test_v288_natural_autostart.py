import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent

class V288(unittest.TestCase):
    def test_autostart_default_and_hook(self):
        main = (ROOT/"main.py").read_text(encoding="utf-8")
        self.assertIn('"auto_start": True', main)
        self.assertIn("ensure_autostart", main)
        self.assertIn('"settings_version": 289', main)  # v2.8.9
        pw = (ROOT/"system/power_wake.py").read_text(encoding="utf-8")
        self.assertIn("def ensure_autostart", pw)
        self.assertIn("ayesha_always_on.bat", pw)
    def test_distance_hearing(self):
        from voice.audio_processing import VADConfig
        cfg = VADConfig()
        self.assertLessEqual(cfg.threshold_factor, 1.12)
        self.assertLessEqual(cfg.min_rms, 0.00055)
    def test_no_misunderstanding_everyday(self):
        from core.understanding import understand
        self.assertIn("কেমন আছো", understand("কেমুন আছো").corrected)
        self.assertIn("কি করো", understand("কি করতেছো").corrected)
        # question/chat words not mangled into commands
        self.assertEqual(understand("আমার নাম আরাফাত").corrected, "আমার নাম আরাফাত")
if __name__ == "__main__":
    unittest.main()
