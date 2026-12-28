"""Headless tests: movement tween math + VRM movement state."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.movement import (Animation, ease_in_out, flip_for_direction,  # noqa: E402
                         named_position, tween_position)


class TweenMathTests(unittest.TestCase):
    def test_ease_in_out_endpoints_and_midpoint(self):
        self.assertEqual(ease_in_out(0), 0)
        self.assertEqual(ease_in_out(1), 1)
        self.assertAlmostEqual(ease_in_out(0.5), 0.5)
        self.assertLess(ease_in_out(0.25), 0.25)      # slow start
        self.assertGreater(ease_in_out(0.75), 0.75)   # slow end

    def test_tween_position(self):
        self.assertEqual(tween_position((0, 0), (100, 50), 0), (0, 0))
        self.assertEqual(tween_position((0, 0), (100, 50), 1), (100, 50))
        mid = tween_position((0, 0), (100, 50), 0.5)
        self.assertAlmostEqual(mid[0], 50)
        self.assertAlmostEqual(mid[1], 25)

    def test_named_positions(self):
        args = (1920, 1080, 236, 302)
        self.assertEqual(named_position("top-left", *args), (24, 24))
        x, y = named_position("bottom-right", *args)
        self.assertEqual(x, 1920 - 236 - 24)
        self.assertEqual(y, 1080 - 302 - 72)          # taskbar margin
        cx, cy = named_position("center", *args)
        self.assertEqual((cx, cy), ((1920 - 236) // 2, (1080 - 302) // 2))
        self.assertEqual(named_position("bottom_right", *args), (x, y))
        with self.assertRaises(ValueError):
            named_position("middle-of-nowhere", *args)

    def test_flip_for_direction(self):
        self.assertTrue(flip_for_direction(-50))
        self.assertFalse(flip_for_direction(50))
        self.assertFalse(flip_for_direction(0))


class AnimationSampleTests(unittest.TestCase):
    def test_move_tween_flip_and_done(self):
        anim = Animation("move", start_time=10.0, duration=2.0,
                         from_pos=(800, 100), to_pos=(100, 100),
                         bob_amplitude=8, bob_hz=3.0, lean=7)
        start = anim.sample(10.0)
        self.assertEqual((start.x, start.y), (800, 100))
        mid = anim.sample(11.0)
        self.assertAlmostEqual(mid.x, 450)
        self.assertTrue(mid.flip)                     # moving left
        self.assertLessEqual(mid.dy, 0)               # bob is upward
        end = anim.sample(12.0)
        self.assertEqual((end.x, end.y), (100, 100))
        self.assertTrue(end.done)
        self.assertFalse(end.flip)                    # faces front at rest

    def test_dance_bounces_tilts_and_spins(self):
        anim = Animation("dance", start_time=0.0, duration=6.0)
        angles = [anim.sample(t / 10).angle for t in range(60)]
        self.assertTrue(any(abs(a) > 180 for a in angles))   # spin pulse
        dys = [anim.sample(t / 10).dy for t in range(20)]
        self.assertLess(min(dys), -10)                       # bounce up
        self.assertFalse(anim.sample(3.0).done)
        self.assertTrue(anim.sample(6.0).done)

    def test_jump_arc_and_squash(self):
        anim = Animation("jump", start_time=0.0, duration=0.65, height=90)
        self.assertAlmostEqual(anim.sample(0.325).dy, -90, places=5)
        self.assertGreater(anim.sample(0.325).scale_y, 1.05)  # stretch
        self.assertLess(anim.sample(0.01).scale_y, 1.0)       # squash
        self.assertTrue(anim.sample(0.65).done)

    def test_spin_full_turn(self):
        anim = Animation("spin", start_time=0.0, duration=0.8)
        self.assertAlmostEqual(anim.sample(0.4).angle, 180)
        self.assertAlmostEqual(anim.sample(0.8).angle, 360)

    def test_sit_and_sleep_are_held_poses(self):
        sit = Animation("sit", start_time=0.0)
        settled = sit.sample(5.0)
        self.assertFalse(settled.done)
        self.assertGreater(settled.dy, 30)            # lowered
        self.assertLess(settled.scale_y, 1.0)
        sleep = Animation("sleep", start_time=0.0)
        frame = sleep.sample(5.0)
        self.assertEqual(frame.sprite, "sleep.png")   # eyes closed + Zzz
        self.assertFalse(frame.done)
        # Breathing: scale varies over time.
        scales = {round(sleep.sample(t).scale_y, 4)
                  for t in (5.0, 5.6, 6.2, 6.8)}
        self.assertGreater(len(scales), 1)


class VrmMovementStateTests(unittest.TestCase):
    def test_movement_in_snapshot_and_stop(self):
        from ui.vrm_avatar.launcher import AvatarState, VRMAvatar
        state = AvatarState()
        self.assertIsNone(state.snapshot()["movement"])
        state.set_movement("dance", duration=6)
        movement = state.snapshot()["movement"]
        self.assertEqual(movement["kind"], "dance")
        self.assertEqual(movement["duration"], 6)
        state.set_movement(None)
        self.assertIsNone(state.snapshot()["movement"])
        with self.assertRaises(ValueError):
            state.set_movement("teleport")

        avatar = VRMAvatar()          # no model needed for state methods
        avatar.dance()
        self.assertEqual(avatar.state.movement["kind"], "dance")
        self.assertEqual(avatar.state.emotion, "happy")
        avatar.move_to("bottom-left")
        self.assertEqual(avatar.state.movement["target"],
                         {"x": -0.8, "y": -0.6})
        with self.assertRaises(ValueError):
            avatar.move_to("nowhere")
        avatar.sleep()
        self.assertEqual(avatar.state.movement["kind"], "sleep")
        avatar.stop_moving()
        self.assertIsNone(avatar.state.movement)


if __name__ == "__main__":
    unittest.main()
