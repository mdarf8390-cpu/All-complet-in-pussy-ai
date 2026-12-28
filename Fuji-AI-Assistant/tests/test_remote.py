"""Tests for remote/ (phone remote server, WoL, PWA) + android skeleton.

Headless: the server runs on an ephemeral localhost port with a fake
assistant and fake quick/STT handlers, so no real PC action (shutdown,
lock, app launch) and no network beyond loopback is ever touched.
"""
import json
import re
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from remote import wol
from remote.server import RemoteServer
from remote.wol import build_magic_packet, get_own_mac, send_magic_packet


class FakeAssistant:
    """Mimics AyeshaAssistant.process incl. the pending হ্যাঁ/না flow."""

    def __init__(self):
        # A GUI confirm callback that would auto-approve: the remote
        # server must disable it so confirmation happens on the phone.
        self.confirm_callback = lambda _msg: True
        self._pending = None
        self.seen = []

    def process(self, text, confirm_callback=None):
        self.seen.append(text)
        if self._pending is not None and text.strip() == "হ্যাঁ":
            description, execute_fn, intent = self._pending
            self._pending = None
            out = execute_fn(True)
            return {"reply": out["message"], "intent": intent,
                    "goal": description, "emotion": "happy",
                    "actions": [out], "requires_confirmation": False}
        if "বন্ধ করো" in text:
            if confirm_callback is not None or self.confirm_callback:
                return {"reply": "GUI দিয়ে হয়ে গেছে", "intent": "shutdown",
                        "goal": "shutdown", "emotion": "happy",
                        "actions": [], "requires_confirmation": False}
            self._pending = ("কম্পিউটার বন্ধ করবো",
                             lambda _c: {"ok": True,
                                         "message": "বন্ধ করছি।"},
                             "shutdown")
            return {"reply": "কম্পিউটার বন্ধ করবো — করবো? হ্যাঁ বললেই করব।",
                    "intent": "shutdown", "goal": "কম্পিউটার বন্ধ করবো",
                    "emotion": "thinking", "actions": [],
                    "requires_confirmation": True}
        return {"reply": f"শুনলাম: {text}", "intent": "chat", "goal": "",
                "emotion": "happy", "actions": [],
                "requires_confirmation": False}


class WolTests(unittest.TestCase):
    def test_magic_packet_bytes(self):
        packet = build_magic_packet("AA:BB:CC:DD:EE:FF")
        self.assertEqual(len(packet), 102)
        self.assertEqual(packet[:6], b"\xff" * 6)
        mac = bytes.fromhex("AABBCCDDEEFF")
        self.assertEqual(packet[6:], mac * 16)

    def test_magic_packet_mac_formats(self):
        expected = build_magic_packet("AA:BB:CC:DD:EE:FF")
        for mac in ("aa-bb-cc-dd-ee-ff", "AABB.CCDD.EEFF", "aabbccddeeff"):
            self.assertEqual(build_magic_packet(mac), expected, mac)

    def test_magic_packet_invalid_mac(self):
        for mac in ("", "ZZ:BB:CC:DD:EE:FF", "AA:BB:CC", None):
            with self.assertRaises(ValueError):
                build_magic_packet(mac)

    def test_send_magic_packet_invalid_returns_not_ok(self):
        result = send_magic_packet("not-a-mac")
        self.assertFalse(result["ok"])

    def test_send_magic_packet_broadcasts(self):
        fake_sock = mock.MagicMock()
        fake_sock.__enter__.return_value = fake_sock
        with mock.patch.object(wol.socket, "socket",
                               return_value=fake_sock):
            result = send_magic_packet("AA:BB:CC:DD:EE:FF")
        self.assertTrue(result["ok"])
        sent = [c.args for c in fake_sock.sendto.call_args_list]
        self.assertTrue(sent)
        packet, addr = sent[0]
        self.assertEqual(packet, build_magic_packet("AA:BB:CC:DD:EE:FF"))
        self.assertEqual(addr, ("255.255.255.255", 9))

    def test_get_own_mac_format(self):
        self.assertRegex(get_own_mac(),
                         r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")


class RemoteServerTests(unittest.TestCase):
    def setUp(self):
        self.assistant = FakeAssistant()
        self.quick_calls = []

        def fake_quick(action, payload):
            self.quick_calls.append((action, payload))
            return {"ok": True, "message": f"{action} হয়ে গেছে।"}

        self.server = RemoteServer(
            assistant=self.assistant, host="127.0.0.1", port=0,
            lockout_seconds=60, quick_handler=fake_quick,
            stt_factory=lambda path: "হ্যালো আয়েশা")
        self.server.start()
        self.base = f"http://127.0.0.1:{self.server.port}"

    def tearDown(self):
        self.server.stop()

    def request(self, path, method="GET", body=None, token=None,
                raw=None, content_type="application/json"):
        headers = {"Content-Type": content_type}
        if token:
            headers["X-Ayesha-Token"] = token
        data = raw if raw is not None else (
            json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data,
                                     headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                payload = resp.read()
                return resp.status, resp.headers, payload
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers, exc.read()

    def request_json(self, *args, **kwargs):
        status, _headers, payload = self.request(*args, **kwargs)
        return status, json.loads(payload.decode("utf-8"))

    def pair(self):
        status, data = self.request_json(
            "/api/pair", "POST", {"pin": self.server.pairing_pin})
        self.assertEqual(status, 200, data)
        return data["token"]

    # ---------------------------------------------------------- pairing
    def test_pairing_flow_and_pin_rotation(self):
        pin = self.server.pairing_pin
        self.assertRegex(pin, r"^\d{6}$")
        status, data = self.request_json("/api/pair", "POST", {"pin": pin})
        self.assertEqual(status, 200)
        self.assertTrue(data["token"])
        # PIN rotated: the same PIN cannot pair a second phone.
        self.assertNotEqual(self.server.pairing_pin, pin)
        status, _ = self.request_json("/api/pair", "POST", {"pin": pin})
        self.assertEqual(status, 401)

    def test_wrong_pin_lockout_after_five(self):
        wrong = "000000" if self.server.pairing_pin != "000000" else "111111"
        for _ in range(4):
            status, _ = self.request_json("/api/pair", "POST",
                                          {"pin": wrong})
            self.assertEqual(status, 401)
        status, _ = self.request_json("/api/pair", "POST", {"pin": wrong})
        self.assertEqual(status, 429)
        # Even the correct PIN is refused during lockout.
        status, _ = self.request_json(
            "/api/pair", "POST", {"pin": self.server.pairing_pin})
        self.assertEqual(status, 429)

    def test_token_required(self):
        for path, method, body in (
                ("/api/status", "GET", None),
                ("/api/command", "POST", {"text": "হ্যালো"}),
                ("/api/quick", "POST", {"action": "lock"}),
                ("/api/voice", "POST", {"transcript": "হ্যালো"})):
            status, _ = self.request_json(path, method, body)
            self.assertEqual(status, 401, path)
            status, _ = self.request_json(path, method, body,
                                          token="wrong-token")
            self.assertEqual(status, 401, path)

    # ----------------------------------------------------------- status
    def test_status(self):
        token = self.pair()
        status, data = self.request_json("/api/status", token=token)
        self.assertEqual(status, 200)
        self.assertTrue(data["online"])
        self.assertTrue(data["ayesha"])
        self.assertIn("current_task", data)
        self.assertRegex(data["mac"], r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")

    # ---------------------------------------------------------- command
    def test_command_roundtrip(self):
        token = self.pair()
        status, data = self.request_json(
            "/api/command", "POST", {"text": "কেমন আছো"}, token=token)
        self.assertEqual(status, 200)
        self.assertEqual(data["reply"], "শুনলাম: কেমন আছো")
        self.assertFalse(data["requires_confirmation"])

    def test_consequential_command_pending_then_yes(self):
        token = self.pair()
        status, data = self.request_json(
            "/api/command", "POST", {"text": "কম্পিউটার বন্ধ করো"},
            token=token)
        self.assertEqual(status, 200)
        # GUI confirm callback must not bypass phone confirmation.
        self.assertTrue(data["requires_confirmation"])
        self.assertEqual(data["pending"], "কম্পিউটার বন্ধ করবো")
        status, data = self.request_json(
            "/api/command", "POST", {"text": "হ্যাঁ"}, token=token)
        self.assertEqual(status, 200)
        self.assertEqual(data["reply"], "বন্ধ করছি।")
        self.assertFalse(data["requires_confirmation"])

    # ------------------------------------------------------------ quick
    def test_quick_shutdown_blocked_without_confirm(self):
        token = self.pair()
        for action in ("shutdown", "sleep"):
            status, data = self.request_json(
                "/api/quick", "POST", {"action": action}, token=token)
            self.assertEqual(status, 409, action)
            self.assertTrue(data["blocked"])
            self.assertTrue(data["requires_confirmation"])
        self.assertEqual(self.quick_calls, [])  # nothing executed

    def test_quick_actions_with_confirm_and_lock(self):
        token = self.pair()
        status, data = self.request_json(
            "/api/quick", "POST",
            {"action": "shutdown", "confirm": True}, token=token)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        status, data = self.request_json(
            "/api/quick", "POST", {"action": "lock"}, token=token)
        self.assertEqual(status, 200)
        status, data = self.request_json(
            "/api/quick", "POST",
            {"action": "open_app", "app": "chrome"}, token=token)
        self.assertEqual(status, 200)
        self.assertEqual([a for a, _ in self.quick_calls],
                         ["shutdown", "lock", "open_app"])

    def test_quick_unknown_action(self):
        token = self.pair()
        status, _ = self.request_json(
            "/api/quick", "POST", {"action": "explode"}, token=token)
        self.assertEqual(status, 400)

    def test_wake_without_handler_reports_already_on(self):
        server = RemoteServer(assistant=self.assistant,
                              host="127.0.0.1", port=0)
        try:
            result = server.run_quick({"action": "wake"})
            self.assertTrue(result["ok"])
            self.assertTrue(result["already_on"])
            self.assertIn("MAC", result["message"])
        finally:
            server.stop()

    # ------------------------------------------------------------ voice
    def test_voice_transcript(self):
        token = self.pair()
        status, data = self.request_json(
            "/api/voice", "POST", {"transcript": "হ্যালো"}, token=token)
        self.assertEqual(status, 200)
        self.assertEqual(data["transcript"], "হ্যালো")
        self.assertEqual(data["reply"], "শুনলাম: হ্যালো")

    def test_voice_audio_upload_uses_stt(self):
        token = self.pair()
        status, data = self.request_json(
            "/api/voice", "POST", token=token,
            raw=b"fake-audio-bytes", content_type="audio/webm")
        self.assertEqual(status, 200)
        self.assertEqual(data["transcript"], "হ্যালো আয়েশা")
        self.assertEqual(data["reply"], "শুনলাম: হ্যালো আয়েশা")

    # -------------------------------------------------------------- PWA
    def test_index_and_pwa_assets_served(self):
        status, headers, payload = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        html = payload.decode("utf-8")
        for needle in ("আয়েশা রিমোট", "/manifest.json", "/sw.js",
                       "serviceWorker", "beforeinstallprompt",
                       "অ্যাপ ইনস্টল করো", "সবসময় শুনো", "alwaysListen",
                       "getBattery", "wakeLock", "wa.me", "tel:", "sms:",
                       "navigator.share", "কম্পিউটারে", "ফোনে",
                       "PC অন করো", "Wake-on-LAN", "ayesha_queue",
                       "flushQueue", "queueCount", "/api/memory",
                       "addEventListener('online'"):
            self.assertIn(needle, html, needle)

        status, headers, payload = self.request("/manifest.json")
        self.assertEqual(status, 200)
        self.assertIn("manifest", headers["Content-Type"])
        manifest = json.loads(payload.decode("utf-8"))
        self.assertEqual(manifest["name"], "আয়েশা রিমোট")
        self.assertTrue(manifest["short_name"])
        self.assertEqual(manifest["display"], "standalone")
        self.assertTrue(manifest["theme_color"])
        self.assertTrue(manifest["background_color"])
        sizes = {icon["sizes"] for icon in manifest["icons"]}
        self.assertIn("192x192", sizes)
        self.assertIn("512x512", sizes)

        status, headers, payload = self.request("/sw.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", headers["Content-Type"])
        self.assertIn(b"ayesha-remote", payload)

        for icon in ("/icon-192.png", "/icon-512.png"):
            status, headers, payload = self.request(icon)
            self.assertEqual(status, 200, icon)
            self.assertEqual(headers["Content-Type"], "image/png")
            self.assertTrue(payload.startswith(b"\x89PNG"), icon)
            self.assertGreater(len(payload), 1000, icon)

    def test_url_and_qr_text(self):
        self.assertTrue(self.server.url().startswith("http://"))
        self.assertIn(str(self.server.port), self.server.url())
        self.assertEqual(self.server.qr_text(), self.server.url())


class SharedMemoryTests(unittest.TestCase):
    """Phone writes memory via API; PC-side LongMemory recalls it."""

    def test_memory_add_recall_list_shared_with_pc(self):
        from core.long_memory import LongMemory
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "memory.db")
            pc_memory = LongMemory(db_path=db)
            server = RemoteServer(assistant=FakeAssistant(),
                                  host="127.0.0.1", port=0,
                                  memory=pc_memory)
            server.start()
            base = f"http://127.0.0.1:{server.port}"

            def call(path, method="GET", body=None, token=None):
                headers = {"Content-Type": "application/json"}
                if token:
                    headers["X-Ayesha-Token"] = token
                req = urllib.request.Request(
                    base + path,
                    data=json.dumps(body).encode() if body else None,
                    headers=headers, method=method)
                try:
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return resp.status, json.loads(resp.read())
                except urllib.error.HTTPError as exc:
                    return exc.code, json.loads(exc.read())

            try:
                # Token required on every memory endpoint.
                for path, method, body in (
                        ("/api/memory", "POST", {"text": "x"}),
                        ("/api/memory?q=x", "GET", None),
                        ("/api/memory/list", "GET", None)):
                    status, _ = call(path, method, body)
                    self.assertEqual(status, 401, path)

                status, data = call("/api/pair", "POST",
                                    {"pin": server.pairing_pin})
                token = data["token"]

                status, data = call(
                    "/api/memory", "POST",
                    {"text": "আরাফাতের প্রিয় রং নীল"}, token=token)
                self.assertEqual(status, 200, data)
                self.assertTrue(data["ok"])

                # PC side: same LongMemory recalls what phone dictated.
                hits = pc_memory.recall("প্রিয় রং")
                self.assertTrue(hits)
                self.assertIn("নীল", hits[0]["text"])

                # And a fresh LongMemory on the same SQLite file (as
                # after a PC restart) finds it too -- truly shared.
                reopened = LongMemory(db_path=db)
                try:
                    self.assertTrue(reopened.recall("আরাফাতের রং"))
                finally:
                    reopened.close()

                # Phone reads it back via recall + list endpoints.
                from urllib.parse import quote
                status, data = call(
                    "/api/memory?q=" + quote("প্রিয় রং"), token=token)
                self.assertEqual(status, 200)
                self.assertTrue(data["results"])
                status, data = call("/api/memory/list", token=token)
                self.assertEqual(status, 200)
                self.assertEqual(data["count"], 1)
                self.assertIn("নীল", data["results"][0]["text"])

                # Empty memory rejected.
                status, _ = call("/api/memory", "POST", {"text": "  "},
                                 token=token)
                self.assertEqual(status, 400)
            finally:
                server.stop()
                pc_memory.close()


class SkeletonFilesTests(unittest.TestCase):
    def test_manifest_and_icons_on_disk(self):
        static = ROOT / "remote" / "static"
        manifest = json.loads((static / "manifest.json")
                              .read_text(encoding="utf-8"))
        for field in ("name", "short_name", "start_url", "display",
                      "theme_color", "background_color", "icons"):
            self.assertIn(field, manifest)
        for name in ("icon-192.png", "icon-512.png", "sw.js",
                     "index.html"):
            path = static / name
            self.assertTrue(path.is_file(), name)
            self.assertGreater(path.stat().st_size, 0, name)

    def test_android_skeleton_files_exist(self):
        wrapper = ROOT / "android-wrapper"
        config = json.loads((wrapper / "capacitor.config.json")
                            .read_text(encoding="utf-8"))
        self.assertEqual(config["appName"], "আয়েশা রিমোট")
        self.assertIn("url", config["server"])
        java = (wrapper / "android/app/src/main/java"
                "/com/arafat/ayesha/remote")
        for name in ("AyeshaForegroundService.kt", "WakeWordEngine.kt",
                     "BootReceiver.kt", "PhoneActions.kt"):
            path = java / name
            self.assertTrue(path.is_file(), name)
            self.assertGreater(path.stat().st_size, 0, name)
        phone_actions = (java / "PhoneActions.kt").read_text("utf-8")
        for needle in ("wa.me", "ACTION_DIAL", "ACTION_SENDTO",
                       "ACTION_IMAGE_CAPTURE", "ACTION_PICK",
                       "ACTION_SEND"):
            self.assertIn(needle, phone_actions, needle)
        manifest = (wrapper / "android/app/src/main/AndroidManifest.xml") \
            .read_text(encoding="utf-8")
        for permission in ("RECORD_AUDIO", "FOREGROUND_SERVICE",
                           "POST_NOTIFICATIONS"):
            self.assertIn(permission, manifest, permission)
        readme = (wrapper / "README.md").read_text(encoding="utf-8")
        self.assertIn("skeleton", readme.lower())
        self.assertIn("CALL_PHONE", readme)


if __name__ == "__main__":
    unittest.main()
