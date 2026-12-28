"""Tests for the optional true-3D (VRM) avatar — no GUI, no sockets.

The HTTP routing is exercised through the pure ``route_request`` helper,
and ``show()`` is tested with the server/browser mocked out, so nothing
here needs a display, a network, pywebview, or a real .vrm model.
"""
import enum
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.vrm_avatar import VRMAvatar, is_available, resolve_model_path
from ui.vrm_avatar.launcher import AvatarState, route_request

REPO = Path(__file__).resolve().parent.parent
VIEWER = REPO / "ui" / "vrm_avatar" / "viewer.html"


class FakeEmotion(enum.Enum):
    HAPPY = "happy"


class AvailabilityTests(unittest.TestCase):
    def test_missing_model_is_unavailable_with_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope.vrm"
            ok, reason = is_available(missing)
        self.assertFalse(ok)
        self.assertIn("nope.vrm", reason)
        self.assertIn("AYESHA_VRM_MODEL", reason)
        self.assertIn("assets/models/README.md", reason)

    def test_missing_model_via_env_is_unavailable(self):
        ok, reason = is_available(env={"AYESHA_VRM_MODEL": "/no/such.vrm"})
        self.assertFalse(ok)
        self.assertIn("/no/such.vrm", reason)

    def test_existing_model_is_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = Path(tmp) / "ayesha.vrm"
            model.write_bytes(b"fake-vrm")
            ok, reason = is_available(model)
            self.assertTrue(ok)
            self.assertEqual(reason, str(model))

    def test_resolve_priority_explicit_over_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            explicit = Path(tmp) / "explicit.vrm"
            from_env = Path(tmp) / "env.vrm"
            explicit.write_bytes(b"x")
            from_env.write_bytes(b"x")
            env = {"AYESHA_VRM_MODEL": str(from_env)}
            self.assertEqual(resolve_model_path(explicit, env=env), explicit)
            self.assertEqual(resolve_model_path(None, env=env), from_env)

    def test_explicit_missing_does_not_fall_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real.vrm"
            real.write_bytes(b"x")
            env = {"AYESHA_VRM_MODEL": str(real)}
            self.assertIsNone(
                resolve_model_path(Path(tmp) / "missing.vrm", env=env))


class AvatarStateTests(unittest.TestCase):
    def test_emotion_talking_mouth_roundtrip(self):
        state = AvatarState()
        state.set_emotion("happy")
        state.start_talking()
        state.set_mouth_open(0.6)
        snap = state.snapshot()
        self.assertEqual(snap["emotion"], "happy")
        self.assertTrue(snap["talking"])
        self.assertAlmostEqual(snap["mouth_open"], 0.6)
        state.stop_talking()
        snap = state.snapshot()
        self.assertFalse(snap["talking"])
        self.assertEqual(snap["mouth_open"], 0.0)

    def test_mouth_open_is_clamped_and_robust(self):
        state = AvatarState()
        self.assertEqual(state.set_mouth_open(7), 1.0)
        self.assertEqual(state.set_mouth_open(-2), 0.0)
        self.assertEqual(state.set_mouth_open("loud"), 0.0)
        self.assertEqual(state.set_mouth_open(None), 0.0)

    def test_unknown_emotion_becomes_neutral_enum_accepted(self):
        state = AvatarState()
        self.assertEqual(state.set_emotion("ecstatic"), "neutral")
        self.assertEqual(state.set_emotion(FakeEmotion.HAPPY), "happy")
        self.assertEqual(state.set_emotion(None), "neutral")
        self.assertEqual(state.set_emotion(" SAD "), "sad")

    def test_seq_increments_and_json_serializable(self):
        state = AvatarState()
        first = state.snapshot()["seq"]
        state.set_emotion("sad")
        state.set_visible(True)
        snap = json.loads(state.to_json())
        self.assertGreater(snap["seq"], first)
        self.assertTrue(snap["visible"])


class RouteTests(unittest.TestCase):
    def test_state_endpoint_reflects_avatar_state(self):
        state = AvatarState()
        state.set_emotion("excited")
        state.start_talking()
        status, content_type, body = route_request("/state", state, None)
        self.assertEqual(status, 200)
        self.assertIn("application/json", content_type)
        payload = json.loads(body)
        self.assertEqual(payload["emotion"], "excited")
        self.assertTrue(payload["talking"])

    def test_viewer_served_at_root(self):
        status, content_type, body = route_request("/", AvatarState(), None)
        self.assertEqual(status, 200)
        self.assertIn("text/html", content_type)
        self.assertIn(b"three-vrm", body)

    def test_model_route_404_without_model_and_serves_bytes(self):
        state = AvatarState()
        status, _, _ = route_request("/model.vrm", state, None)
        self.assertEqual(status, 404)
        with tempfile.TemporaryDirectory() as tmp:
            model = Path(tmp) / "ayesha.vrm"
            model.write_bytes(b"VRM-BYTES")
            status, content_type, body = route_request(
                "/model.vrm", state, model)
        self.assertEqual(status, 200)
        self.assertEqual(body, b"VRM-BYTES")
        self.assertIn("gltf", content_type)

    def test_unknown_and_traversal_paths_404(self):
        state = AvatarState()
        for path in ("/etc/passwd", "/../main.py", "/state/../secret"):
            status, _, _ = route_request(path, state, None)
            self.assertEqual(status, 404, path)


class VRMAvatarApiTests(unittest.TestCase):
    def test_show_without_model_raises_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            avatar = VRMAvatar(model_path=Path(tmp) / "missing.vrm")
            ok, reason = avatar.is_available()
            self.assertFalse(ok)
            self.assertIn("VRoid", reason)
            with self.assertRaises(FileNotFoundError):
                avatar.show()
            avatar.destroy()  # safe even though never shown

    def test_sprite_parity_api_updates_state_headlessly(self):
        avatar = VRMAvatar(model_path="/no/such.vrm", size=300, parent=object())
        avatar.set_emotion(FakeEmotion.HAPPY)
        avatar.start_talking()
        avatar.set_mouth_open(0.5)
        snap = avatar.state.snapshot()
        self.assertEqual(
            (snap["emotion"], snap["talking"], snap["mouth_open"]),
            ("happy", True, 0.5))
        avatar.stop_talking()
        avatar.hide()
        self.assertFalse(avatar.state.visible)
        avatar.destroy()
        avatar.destroy()  # idempotent

    def test_show_opens_browser_once_then_unhides_via_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = Path(tmp) / "ayesha.vrm"
            model.write_bytes(b"fake")
            avatar = VRMAvatar(model_path=model, prefer_webview=False)
            fake_url = "http://127.0.0.1:9/viewer.html?model=%2Fmodel.vrm"
            with mock.patch.object(avatar, "_ensure_server",
                                   return_value=fake_url), \
                    mock.patch("ui.vrm_avatar.launcher.webbrowser.open") as open_mock:
                self.assertEqual(avatar.show(), fake_url)
                self.assertTrue(avatar.state.visible)
                open_mock.assert_called_once_with(fake_url)
                avatar.hide()
                self.assertFalse(avatar.state.visible)
                avatar.show()          # un-hide, no second tab
                open_mock.assert_called_once()
                avatar.toggle()        # -> hide
                self.assertFalse(avatar.state.visible)
                avatar.toggle()        # -> show again
                self.assertTrue(avatar.state.visible)
                avatar.show(force_open=True)   # explicit fresh tab
                self.assertEqual(open_mock.call_count, 2)
            avatar.destroy()


class ViewerPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = VIEWER.read_text(encoding="utf-8")

    def test_viewer_exists_with_pinned_cdn_importmap(self):
        self.assertTrue(VIEWER.is_file())
        self.assertIn("importmap", self.html)
        self.assertIn("@pixiv/three-vrm@", self.html)
        self.assertIn("three@", self.html)
        self.assertIn("VRMLoaderPlugin", self.html)

    def test_viewer_control_hooks(self):
        for hook in ("window.ayesha", "setEmotion", "setMouthOpen",
                     "startTalking", "stopTalking", "postMessage",
                     "'message'", "applyState"):
            self.assertIn(hook, self.html, hook)

    def test_viewer_polls_state_and_drives_aa_blendshape(self):
        self.assertIn("new URL('state'", self.html)
        self.assertIn("fetch(stateUrl", self.html)
        self.assertIn("setExpression('aa'", self.html)
        self.assertIn("blink", self.html)

    def test_viewer_drag_drop_and_bengali_errors(self):
        self.assertIn("'drop'", self.html)
        self.assertIn("?model", self.html.replace("params.get('model')",
                                                 "?model"))
        self.assertIn("মডেল", self.html)          # Bengali on-screen message
        self.assertIn("transparent", self.html)


if __name__ == "__main__":
    unittest.main()
