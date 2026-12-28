import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
ROOT = Path(__file__).resolve().parent.parent
class V285(unittest.TestCase):
    def test_native_avatar_default_no_web(self):
        src = (ROOT/'main.py').read_text(encoding='utf-8')
        self.assertIn('"avatar_3d": False', src)
        self.assertIn('want_3d = env3d in {"1", "true", "yes"}', src)
        self.assertIn('settings["avatar_3d"] = False', src)
        fa = (ROOT/'ui/floating_avatar.py').read_text(encoding='utf-8')
        self.assertIn('overrideredirect(True)', fa)
        self.assertIn('"-topmost"', fa)
    def test_screenshot_not_mangled(self):
        from core.understanding import understand
        self.assertEqual(understand('স্ক্রিনশট নাও').corrected, 'স্ক্রিনশট নাও')
        from automation.pc_commands import parse_pc_command
        self.assertEqual(parse_pc_command('স্ক্রিনশট নাও')['action'], 'screenshot')
    def test_bare_app_name_no_open(self):
        from core.reasoning_engine import reasoning_engine
        self.assertEqual(reasoning_engine.analyze('ক্রোম').intent, 'chat')
        self.assertEqual(reasoning_engine.analyze('আমি ক্রোমে দেখছিলাম').intent, 'chat')
    def test_wake_prefix_not_song(self):
        from unittest import mock
        from core.assistant import AyeshaAssistant
        with mock.patch('automation.messaging.open_service', return_value={'ok':True,'message':'YouTube খুলছি।'}) as m:
            r = AyeshaAssistant().process('আয়েশা শোনো ইউটিউব খোলো')
        self.assertEqual(r['intent'], 'youtube')
    def test_fast_correct_local(self):
        from core.brain import brain
        self.assertEqual(brain._local_answer('আমার নাম আরাফাত'), 'তোমার নাম আরাফাত।')
        self.assertEqual(brain._local_answer('আয়েশা শোনো'), 'শুনতেছি, বলো।')
    def test_fast_endpoint(self):
        from voice.audio_processing import VADConfig
        self.assertLessEqual(VADConfig().end_silence_ms, 900)
if __name__ == '__main__':
    unittest.main()
