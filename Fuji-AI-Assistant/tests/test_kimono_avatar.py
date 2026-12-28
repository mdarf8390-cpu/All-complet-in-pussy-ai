"""Kimono Ayesha: default variant, live frames, Bangla commands."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
ASSETS = Path(__file__).resolve().parent.parent / "assets"
FRAMES = (["blink_half.png", "look_left.png", "look_right.png",
           "jump.png", "sit.png", "sleep.png"]
          + [f"idle/{i}.png" for i in range(1, 7)]
          + [f"wave{i}.png" for i in range(1, 4)]
          + [f"{g}{i}.png" for g in ("walk", "run", "dance")
             for i in range(1, 5)])


class KimonoVariantTests(unittest.TestCase):
    def test_kimono_is_default_and_first(self):
        from ui.floating_avatar import (DEFAULT_VARIANT,
                                        VARIANT_LABELS_BN,
                                        available_variants)
        self.assertEqual(DEFAULT_VARIANT, "kimono")
        self.assertEqual(available_variants()[0], "kimono")
        self.assertIn("কিমোনো", VARIANT_LABELS_BN["kimono"])

    def test_live_animation_frames_exist_all_variants(self):
        from PIL import Image
        for variant in ("kimono", "neela", "classic", "rose", "sky", "festive"):
            for rel in FRAMES:
                path = ASSETS / "variants" / variant / rel
                self.assertTrue(path.is_file(), str(path))
                self.assertGreater(path.stat().st_size, 0, str(path))
                with Image.open(path) as img:
                    self.assertEqual(img.size, (400, 520), str(path))

    def test_kimono_preview_exists(self):
        self.assertTrue((ASSETS / "previews" / "kimono_ayesha.png").is_file())


class BanglaMovementCommandTests(unittest.TestCase):
    def test_all_bangla_commands_route(self):
        from core.movement import parse_movement
        cases = {"হাত নাড়ো": "wave", "হাত নাড়াও": "wave",
                 "নাচো": "dance", "একটু নাচো": "dance",
                 "দৌড়াও": "run", "হাঁটো": "walk", "লাফ দাও": "jump",
                 "ঘুরো": "spin", "বসো": "sit", "ঘুমাও": "sleep",
                 "থামো": "stop", "এদিকে যাও": "move_to",
                 "ওদিকে যাও": "move_to"}
        for text, expected in cases.items():
            got = parse_movement(text)
            self.assertIsNotNone(got, text)
            self.assertEqual(got["movement"], expected, text)
            self.assertTrue(got["reply"])          # Bangla acknowledgement


class LiveAnimationEngineTests(unittest.TestCase):
    def test_wave_dance_walk_frames_cycle(self):
        from ui.movement import Animation
        wave = Animation("wave", 0.0, duration=2.4)
        sprites = {wave.sample(t / 10).sprite for t in range(20)}
        self.assertTrue(sprites <= {"wave1.png", "wave2.png", "wave3.png"})
        self.assertGreater(len(sprites), 1)
        dance = Animation("dance", 0.0, duration=6.0)
        self.assertTrue({dance.sample(t / 10).sprite for t in range(30)}
                        <= {f"dance{i}.png" for i in range(1, 5)})
        walk = Animation("move", 0.0, duration=4.0, from_pos=(0, 0),
                         to_pos=(800, 0), bob_hz=1.8)
        self.assertIn(walk.sample(1.0).sprite,
                      {f"walk{i}.png" for i in range(1, 5)})
        run = Animation("move", 0.0, duration=2.0, from_pos=(0, 0),
                        to_pos=(800, 0), bob_hz=3.2)
        self.assertIn(run.sample(0.5).sprite,
                      {f"run{i}.png" for i in range(1, 5)})
        self.assertEqual(Animation("sit", 0.0).sample(2.0).sprite, "sit.png")
        self.assertEqual(Animation("jump", 0.0, duration=0.65)
                         .sample(0.3).sprite, "jump.png")

    def test_blink_has_half_phase_and_idle_sways(self):
        from assets.avatar.animation import BlinkTimer
        from assets.avatar.avatar import IDLE_SPRITES
        self.assertEqual(len(IDLE_SPRITES), 6)     # breath/cloth/hair sway
        timer = BlinkTimer(interval=1.0, duration=0.14, jitter=0.0)
        self.assertEqual(timer.phase(0.0), 0)
        self.assertEqual(timer.phase(0.97), 1)     # closing (half)
        self.assertEqual(timer.phase(1.0), 2)      # closed
        self.assertEqual(timer.phase(1.17), 1)     # opening (half)


class SeparateCharacterTests(unittest.TestCase):
    def test_neela_is_separate_character(self):
        from ui.floating_avatar import available_variants, variant_label
        self.assertEqual(available_variants()[:2], ["kimono", "neela"])
        self.assertIn("নীলা", variant_label("neela"))
        self.assertIn("আয়েশা", variant_label("kimono"))

    def test_character_voice_commands(self):
        from core.character import parse_character_command as parse
        self.assertEqual(parse("নীলাকে আনো")["variant"], "neela")
        self.assertEqual(parse("আয়েশাকে আনো")["variant"], "kimono")
        self.assertEqual(parse("ক্যারেক্টার বদলাও")["action"], "next")
        self.assertEqual(parse("সাজ বদলাও")["action"], "next")
        self.assertEqual(parse("আমার ছবি যোগ করো")["action"], "add_picture")
        self.assertIsNone(parse("আজ আবহাওয়া কেমন"))

    def test_add_own_picture_makes_character(self):
        import tempfile
        from pathlib import Path
        from core.avatar_builder import add_custom_character
        src = ASSETS / "variants" / "neela" / "ayesha.png"
        with tempfile.TemporaryDirectory() as td:
            key, out = add_custom_character(src, "রিয়া", variants_dir=td)
            self.assertTrue(key.startswith("custom_"))
            self.assertEqual((Path(out) / "label.txt").read_text(
                encoding="utf-8"), "রিয়া")
            for rel in ("ayesha.png", "blink.png", "wave1.png",
                        "dance1.png", "idle/1.png"):
                self.assertGreater((Path(out) / rel).stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
