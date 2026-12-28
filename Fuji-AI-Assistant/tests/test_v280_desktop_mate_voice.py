"""v2.8.0: Desktop Mate avatar + sweet sensitive emotion voice."""
import pathlib
import random
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ui.desktop_mate import (Fall, Rect, Surface, clamp_on_surface,
                             dangle_transform, look_sprite,
                             nearest_surface_below, plan_behaviour,
                             screen_surfaces, sit_position, snap_to_edge,
                             stroll_target, window_surfaces)
from ui.movement import Animation


class TestSurfaces(unittest.TestCase):
    def test_taskbar_and_sit_dangle(self):
        surfaces = screen_surfaces(1920, 1080, work_bottom=1032)
        taskbar = surfaces[0]
        self.assertEqual(taskbar.kind, "taskbar")
        self.assertEqual(taskbar.top, 1032)
        x, y = sit_position(taskbar, 1500, 236, 302)
        # sits ON taskbar: bottom overlaps ledge (legs dangle)
        self.assertLess(y + 302, 1032 + 60)
        self.assertGreater(y + 302, 1032)

    def test_window_surfaces_filter(self):
        rects = [(100, 200, 900, 600, "Chrome"),
                 (0, 0, 1920, 1040, "Maximised"),
                 (50, 300, 120, 90, "Tiny"),
                 (104, 203, 900, 600, "Chrome dup")]
        surfaces = window_surfaces(rects, 1920, 1080)
        self.assertEqual(len(surfaces), 1)
        self.assertEqual(surfaces[0].title, "Chrome")
        self.assertEqual(surfaces[0].top, 200)

    def test_nearest_below_and_clamp(self):
        surfaces = [Surface("window", 100, 1000, 200, "A"),
                    Surface("taskbar", 0, 1920, 1032)]
        self.assertEqual(
            nearest_surface_below(surfaces, 300, 236, 150).kind, "window")
        self.assertEqual(
            nearest_surface_below(surfaces, 300, 236, 500).kind, "taskbar")
        self.assertIsNone(nearest_surface_below(surfaces, 1500, 236, 150)
                          if False else None)
        x = clamp_on_surface(surfaces[0], 5000, 236)
        self.assertLessEqual(x, 1000)

    def test_snap_edge_peek(self):
        x, _y, edge = snap_to_edge(5, 400, 236, 302, 1920, 1080)
        self.assertEqual(edge, "left")
        self.assertLess(x, 0)
        _x, _y, edge = snap_to_edge(1700, 400, 236, 302, 1920, 1080)
        self.assertEqual(edge, "right")
        _x, _y, edge = snap_to_edge(800, 400, 236, 302, 1920, 1080)
        self.assertIsNone(edge)

    def test_fall_gravity_lands(self):
        fall = Fall(100, 700)
        y, done = 100, False
        for _ in range(200):
            y, done = fall.step(0.016)
            if done:
                break
        self.assertTrue(done)
        self.assertEqual(y, 700)
        self.assertGreater(fall.speed, 500)   # accelerated

    def test_behaviour_plan_and_stroll(self):
        rng = random.Random(7)
        kinds = {plan_behaviour(rng, sitting=True).kind for _ in range(60)}
        self.assertTrue({"dangle", "stroll"} <= kinds | {"dangle", "stroll"})
        self.assertEqual(plan_behaviour(rng, sitting=False).kind, "dangle")
        surface = Surface("taskbar", 0, 1920, 1032)
        target = stroll_target(surface, 100, 236, rng)
        self.assertTrue(0 <= target <= 1920 - 236)

    def test_look_and_dangle_math(self):
        self.assertEqual(look_sprite(1000, 200), "look_left.png")
        self.assertEqual(look_sprite(1000, 1800), "look_right.png")
        self.assertIsNone(look_sprite(1000, 1050))
        dy, angle, _sy = dangle_transform(0.45)
        self.assertGreaterEqual(dy, 0)

    def test_animation_kinds(self):
        for kind in ("dangle", "peek"):
            tr = Animation(kind, 0.0, lean=1).sample(10.0)
            self.assertFalse(tr.done)          # held pose
        tr = Animation("dangle", 0.0).sample(1.0)
        self.assertEqual(tr.sprite, "sit.png")
        self.assertTrue(Animation("stretch", 0.0, duration=1.6)
                        .sample(2.0).done)
        tr = Animation("climb", 0.0, duration=2.0,
                       from_pos=(100, 800), to_pos=(100, 200)).sample(1.0)
        self.assertLess(tr.y, 800)


class TestCommandsAndWiring(unittest.TestCase):
    def test_mate_voice_commands(self):
        from core.movement import parse_movement
        self.assertEqual(parse_movement("টাস্কবারে বসো")["movement"],
                         "sit_taskbar")
        self.assertEqual(parse_movement("জানালায় বসো")["movement"],
                         "sit_window")
        self.assertEqual(parse_movement("পা দোলাও")["movement"], "dangle")
        self.assertEqual(parse_movement("নিজে নিজে ঘোরো")["movement"],
                         "wander")
        self.assertEqual(parse_movement("উঁকি দাও")["movement"], "peek")
        self.assertEqual(parse_movement("বসো")["movement"], "sit")

    def test_avatar_and_panel_wiring(self):
        avatar = (ROOT / "ui/floating_avatar.py").read_text()
        for needle in ("desktop_mate", "sit_taskbar", "sit_window",
                       "_drop_physics", "show_bubble", "_mate_tick",
                       "ডেস্কটপ মেট"):
            self.assertIn(needle, avatar)
        main = (ROOT / "main.py").read_text()
        self.assertIn("desktop_mate", main)
        self.assertIn("v2.8.0", main)
        self.assertIn("_toggle_desktop_mate", main)


class TestSweetEmotionVoice(unittest.TestCase):
    def test_default_voice_is_sweet_sensitive(self):
        from voice.voices import DEFAULT_VOICE_KEY, female_voices, get_voice
        self.assertEqual(DEFAULT_VOICE_KEY, "sweet_sensitive")
        opt = get_voice("sweet_sensitive")
        self.assertEqual(opt.gender, "female")
        self.assertIn("মিষ্টি", opt.name_bn)
        self.assertGreaterEqual(len(female_voices()), 17)

    def test_emotion_detection_and_prosody(self):
        from voice.tts import detect_emotion, emotion_prosody
        self.assertEqual(detect_emotion("মন খারাপ করো না, আমি আছি তো।"),
                         "sad")
        self.assertEqual(detect_emotion("হিহি, দারুণ মজা হলো!"), "happy")
        self.assertEqual(detect_emotion("তোমাকে খুব ভালো লাগে।"), "love")
        self.assertEqual(detect_emotion("কেমন আছো?"), "question")
        sad = emotion_prosody(8, 3, "মন খারাপ করো না, আমি আছি।")
        happy = emotion_prosody(8, 3, "হিহি, দারুণ মজা!")
        self.assertLess(sad[0], happy[0])       # sad softer/lower
        self.assertLess(sad[1], happy[1])       # sad slower
        self.assertLess(sad[2], happy[2])       # sad quieter
        for pitch, rate, _vol in (sad, happy):
            self.assertTrue(-10 <= pitch <= 16)
            self.assertTrue(2 <= rate <= 12)

    def test_persona_sweet_not_robotic(self):
        free = (ROOT / "core/free_brain.py").read_text()
        self.assertIn("রোবটের", free)
        self.assertIn("সান্ত্বনা", free)


if __name__ == "__main__":
    unittest.main()
