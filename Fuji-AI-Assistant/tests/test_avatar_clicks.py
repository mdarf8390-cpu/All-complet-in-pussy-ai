"""Headless tests: click classifier + avatar variant sprite sets.

No GUI/display/network.  Click sequences are simulated with a fake
clock fed straight into ``ui.click_classifier.ClickClassifier``.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.click_classifier import ClickClassifier  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"


def run_clicks(times, classifier=None):
    """Feed clicks at ``times``, polling after each deadline passes."""
    c = classifier or ClickClassifier()
    actions = []
    for t in times:
        actions += c.feed_click(t)
    deadline = c.next_deadline()
    if deadline is not None:
        actions += c.poll(deadline)
    return actions, c


class ClickClassifierTests(unittest.TestCase):
    def test_single_click_waits_then_fires_once(self):
        c = ClickClassifier()
        self.assertEqual(c.feed_click(0.0), [])       # not immediate
        self.assertEqual(c.poll(0.2), [])             # still waiting
        self.assertEqual(c.poll(0.36), ["single"])
        self.assertEqual(c.poll(1.0), [])             # only once
        self.assertEqual(c.pending_count, 0)

    def test_double_click_minimizes_without_pain(self):
        actions, _ = run_clicks([0.0, 0.2])
        self.assertEqual(actions, ["double"])         # no "single"

    def test_triple_click_resolves_to_double(self):
        actions, _ = run_clicks([0.0, 0.2, 0.4])
        self.assertEqual(actions, ["double"])

    def test_quadruple_rapid_clicks_close_immediately(self):
        c = ClickClassifier()
        seen = []
        for t in (0.0, 0.2, 0.4):
            seen += c.feed_click(t)
        self.assertEqual(seen, [])                    # nothing yet
        self.assertEqual(c.feed_click(0.6), ["close"])  # 4th: immediate
        self.assertEqual(c.pending_count, 0)

    def test_five_rapid_clicks_close_on_fourth(self):
        actions, _ = run_clicks([0.0, 0.15, 0.3, 0.45, 0.6])
        self.assertEqual(actions, ["close", "single"])

    def test_drag_cancel_drops_pending_single(self):
        c = ClickClassifier()
        c.feed_click(0.0)
        self.assertEqual(c.cancel(0.1), [])           # drag started
        self.assertEqual(c.poll(1.0), [])
        self.assertEqual(c.pending_count, 0)

    def test_slow_clicks_are_repeated_singles(self):
        actions, _ = run_clicks([0.0, 1.0, 2.0, 3.0])
        self.assertEqual(actions, ["single"] * 4)

    def test_slow_second_click_after_deadline_is_new_single(self):
        c = ClickClassifier()
        c.feed_click(0.0)
        # No poll in between: feeding after the deadline flushes it.
        self.assertEqual(c.feed_click(0.9), ["single"])
        self.assertEqual(c.poll(1.3), ["single"])

    def test_callback_receives_actions(self):
        got = []
        c = ClickClassifier(on_action=got.append)
        run_clicks([0.0, 0.2], classifier=c)
        self.assertEqual(got, ["double"])

    def test_next_deadline(self):
        c = ClickClassifier()
        self.assertIsNone(c.next_deadline())
        c.feed_click(10.0)
        self.assertAlmostEqual(c.next_deadline(), 10.35)
        c.feed_click(10.2)
        self.assertAlmostEqual(c.next_deadline(), 10.65)


class VariantSpriteTests(unittest.TestCase):
    """Every variant ships the full state set; root mirrors classic."""

    STATES = ["ayesha.png", "blink.png", "talk1.png", "talk2.png",
              "talk3.png", "pain.png", "idle/1.png", "idle/2.png",
              "idle/3.png", "images/neutral.png", "images/happy.png",
              "images/thinking.png", "images/angry.png",
              "images/sad.png", "images/confused.png",
              "images/excited.png", "images/love.png",
              "images/pain.png"]

    def test_variant_completeness_and_png_validity(self):
        from PIL import Image
        from ui.floating_avatar import available_variants
        variants = available_variants()
        for name in ("kimono", "neela", "classic", "rose", "sky", "festive"):
            self.assertIn(name, variants)
            for rel in self.STATES:
                path = ASSETS / "variants" / name / rel
                self.assertTrue(path.is_file(), f"missing {path}")
                with Image.open(path) as img:
                    img.verify()
                with Image.open(path) as img:
                    self.assertEqual(img.size, (400, 520), str(path))
                    self.assertIn(img.mode, ("RGBA", "P"), str(path))  # palette ok

    def test_root_classic_and_previews_exist(self):
        from PIL import Image
        for rel in self.STATES:
            self.assertTrue((ASSETS / rel).is_file(), rel)
        for name in ("kimono", "neela", "classic", "rose", "sky", "festive"):
            path = ASSETS / "previews" / f"variant_{name}.png"
            self.assertTrue(path.is_file(), str(path))
            with Image.open(path) as img:
                self.assertEqual(img.size, (440, 600))
        sheet = ASSETS / "previews" / "all_variants.png"
        with Image.open(sheet) as img:
            self.assertEqual(img.size, (2640, 600))  # 6 characters


if __name__ == "__main__":
    unittest.main()
