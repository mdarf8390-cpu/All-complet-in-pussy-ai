"""Tests for the secure credential vault + auto-login.

No GUI, no network, no real keyring: backends are fakes / mocks, the
browser opener and pyautogui are fakes.  A sentinel password is used
throughout and asserted absent from metadata, logs, listings,
readbacks and result messages.
"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import credential_vault as cv
from core.credential_vault import (
    CredentialVault, InMemoryBackend, UnavailableBackend,
    parse_vault_command,
)
from automation import auto_login
from automation.auto_login import login, detect_challenge, SITE_LOGIN_URLS

SECRET = "S3ntinel-P@ssw0rd!"


def make_vault(tmp, backend=None):
    return CredentialVault(
        backend=backend if backend is not None else InMemoryBackend(),
        metadata_path=Path(tmp) / "vault_metadata.json",
        log_path=Path(tmp) / "vault_audit.log")


class FakePag:
    """pyautogui stand-in recording calls (never prints typed text)."""

    def __init__(self):
        self.typed = []
        self.pressed = []
        self.hotkeys = []
        self.clicks = []

    def typewrite(self, text, interval=0):
        self.typed.append(text)

    def press(self, key):
        self.pressed.append(key)

    def hotkey(self, *keys):
        self.hotkeys.append(keys)

    def click(self, x, y):
        self.clicks.append((x, y))

    def screenshot(self):
        raise RuntimeError("no screen in tests")


class FakeClipboard:
    def __init__(self, initial="previous-clip"):
        self.value = initial
        self.copies = []

    def copy(self, text):
        self.copies.append(text)
        self.value = text

    def paste(self):
        return self.value


class VaultStorageTests(unittest.TestCase):
    def test_save_list_get_delete_with_memory_backend(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = make_vault(tmp)
            self.assertEqual(vault.backend_name(), "memory")
            result = vault.save("Facebook", "arafat@example.com", SECRET)
            self.assertTrue(result["ok"], result)
            self.assertNotIn(SECRET, result["message"])
            self.assertTrue(vault.has("facebook"))
            self.assertTrue(vault.has("ফেসবুক"))
            entries = vault.list_sites()
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["site"], "facebook")
            self.assertEqual(entries[0]["username"], "arafat@example.com")
            self.assertNotIn("password", entries[0])
            self.assertEqual(
                vault.get_password("facebook"), SECRET)
            self.assertEqual(
                vault.get_password("facebook", "arafat@example.com"),
                SECRET)
            deleted = vault.delete("facebook")
            self.assertTrue(deleted["ok"], deleted)
            self.assertFalse(vault.has("facebook"))
            self.assertIsNone(vault.get_password("facebook"))
            self.assertFalse(vault.delete("facebook")["ok"])

    def test_metadata_file_never_contains_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = make_vault(tmp)
            vault.save("gmail", "a@gmail.com", SECRET,
                       url="https://accounts.google.com", label="main")
            raw = (Path(tmp) / "vault_metadata.json").read_text(
                encoding="utf-8")
            self.assertNotIn(SECRET, raw)
            self.assertNotIn("password", raw.lower())
            data = json.loads(raw)
            self.assertEqual(
                set(data["entries"][0]),
                {"site", "username", "url", "label"})

    def test_password_never_in_log_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = make_vault(tmp)
            vault.save("facebook", "arafat", SECRET)
            vault.get_password("facebook")
            vault.delete("facebook")
            log = (Path(tmp) / "vault_audit.log").read_text(
                encoding="utf-8")
            self.assertNotIn(SECRET, log)
            self.assertIn("site=facebook", log)
            self.assertIn("username=arafat", log)

    def test_unavailable_backend_refuses_no_plaintext(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = make_vault(tmp, backend=UnavailableBackend())
            self.assertEqual(vault.backend_name(), "unavailable")
            result = vault.save("facebook", "arafat", SECRET)
            self.assertFalse(result["ok"])
            self.assertIn("নিরাপদ", result["message"])
            self.assertNotIn(SECRET, result["message"])
            # Nothing stored anywhere: no metadata entry, no password.
            self.assertEqual(vault.list_sites(), [])
            self.assertIsNone(vault.get_password("facebook"))
            for path in Path(tmp).rglob("*"):
                if path.is_file():
                    self.assertNotIn(
                        SECRET, path.read_text(encoding="utf-8",
                                               errors="ignore"))

    def test_default_backend_linux_without_keyring_is_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(sys.modules, {"keyring": None}), \
                    mock.patch.object(cv.platform, "system",
                                      return_value="Linux"):
                vault = CredentialVault(
                    metadata_path=Path(tmp) / "m.json", log_path="")
            self.assertEqual(vault.backend_name(), "unavailable")
            self.assertFalse(vault.save("gmail", "a", SECRET)["ok"])

    def test_default_backend_windows_without_keyring_is_dpapi(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(sys.modules, {"keyring": None}), \
                    mock.patch.object(cv.platform, "system",
                                      return_value="Windows"):
                vault = CredentialVault(
                    metadata_path=Path(tmp) / "m.json", log_path="")
            self.assertEqual(vault.backend_name(), "dpapi")

    def test_keyring_backend_roundtrip_via_fake_module(self):
        store = {}
        fake = types.ModuleType("keyring")
        fake.get_keyring = lambda: types.SimpleNamespace()
        fake.set_password = lambda s, u, p: store.__setitem__((s, u), p)
        fake.get_password = lambda s, u: store.get((s, u))
        fake.delete_password = lambda s, u: store.pop((s, u))
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(sys.modules, {"keyring": fake}):
                vault = CredentialVault(
                    metadata_path=Path(tmp) / "m.json",
                    log_path=Path(tmp) / "a.log")
                self.assertEqual(vault.backend_name(), "keyring")
                self.assertTrue(
                    vault.save("github", "arafat", SECRET)["ok"])
                self.assertEqual(vault.get_password("github"), SECRET)
                self.assertTrue(vault.delete("github")["ok"])
                self.assertIsNone(vault.get_password("github"))

    def test_save_validation_and_multiple_ids_per_site(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = make_vault(tmp)
            self.assertFalse(vault.save("", "u", SECRET)["ok"])
            self.assertFalse(vault.save("gmail", "", SECRET)["ok"])
            self.assertFalse(vault.save("gmail", "u", "")["ok"])
            vault.save("gmail", "one@gmail.com", SECRET)
            vault.save("gmail", "two@gmail.com", SECRET + "2")
            self.assertEqual(len(vault.list_sites()), 2)
            self.assertTrue(vault.delete("gmail", "one@gmail.com")["ok"])
            self.assertEqual(len(vault.list_sites()), 1)
            self.assertTrue(vault.delete("gmail")["ok"])  # rest
            self.assertEqual(vault.list_sites(), [])


class ParseCommandTests(unittest.TestCase):
    def test_login_examples(self):
        cmd = parse_vault_command("আমার Facebook আইডিটা লগইন করো")
        self.assertEqual(cmd["action"], "login")
        self.assertEqual(cmd["site"], "facebook")
        self.assertTrue(cmd["consequential"])

        cmd = parse_vault_command(
            "তোমার কাছে যে আইডি আছে এটা দিয়ে Gmail লগইন করো")
        self.assertEqual((cmd["action"], cmd["site"]), ("login", "gmail"))

        cmd = parse_vault_command("আমার এই আইডিটা লগইন করো")
        self.assertEqual((cmd["action"], cmd["site"]), ("login", None))

        cmd = parse_vault_command("তোমার কাছে যে আইডি আছে এটা দিয়ে লগইন করো")
        self.assertEqual((cmd["action"], cmd["site"]), ("login", None))

        cmd = parse_vault_command("amar facebook id ta login koro")
        self.assertEqual((cmd["action"], cmd["site"]), ("login", "facebook"))

    def test_save_list_delete_examples(self):
        cmd = parse_vault_command("আমার আইডি সেভ করো")
        self.assertEqual(cmd["action"], "save_id")
        self.assertFalse(cmd["consequential"])

        cmd = parse_vault_command("কী কী আইডি সেভ আছে")
        self.assertEqual(cmd["action"], "list_ids")
        self.assertFalse(cmd["consequential"])

        cmd = parse_vault_command("Facebook আইডি মুছে দাও")
        self.assertEqual((cmd["action"], cmd["site"]),
                         ("delete_id", "facebook"))
        self.assertTrue(cmd["consequential"])

    def test_non_vault_commands_return_none(self):
        for text in ("কেমন আছো", "ইউটিউব খোলো", "আমার পাসওয়ার্ড কী",
                     "সেভ করো", "", "গান চালাও"):
            self.assertIsNone(parse_vault_command(text), text)

    def test_description_never_contains_password(self):
        for text in ("আমার Facebook আইডিটা লগইন করো",
                     "আমার আইডি সেভ করো", "Facebook আইডি মুছে দাও"):
            self.assertNotIn(SECRET,
                             parse_vault_command(text)["description_bn"])


class AutoLoginTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = make_vault(self._tmp.name)
        self.vault.save("facebook", "arafat@example.com", SECRET)
        self.opened = []

    def tearDown(self):
        self._tmp.cleanup()

    def opener(self, url):
        self.opened.append(url)
        return True

    def test_login_blocked_until_confirmed_password_not_fetched(self):
        with mock.patch.object(
                self.vault, "get_password",
                wraps=self.vault.get_password) as spy:
            result = login("facebook", confirmed=False, vault=self.vault,
                           opener=self.opener, automation=FakePag())
        self.assertFalse(result["ok"])
        self.assertTrue(result["blocked"])
        self.assertEqual(self.opened, [])       # nothing opened
        spy.assert_not_called()                  # password not fetched
        self.assertIn("arafat@example.com", result["message"])
        self.assertNotIn(SECRET, result["message"])

    def test_confirmed_login_types_and_submits_once(self):
        pag = FakePag()
        result = login("facebook", confirmed=True, vault=self.vault,
                       opener=self.opener, automation=pag,
                       clipboard=FakeClipboard(),
                       ocr_text_provider=lambda: "Welcome back",
                       wait_seconds=0, sleep=lambda s: None)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.opened, [SITE_LOGIN_URLS["facebook"]])
        self.assertEqual(pag.typed, ["arafat@example.com", SECRET])
        self.assertEqual(pag.pressed.count("enter"), 1)  # one attempt
        self.assertIn("tab", pag.pressed)
        self.assertNotIn(SECRET, result["message"])

    def test_otp_screen_pauses_with_bengali_message(self):
        pag = FakePag()
        result = login("facebook", confirmed=True, vault=self.vault,
                       opener=self.opener, automation=pag,
                       clipboard=FakeClipboard(),
                       ocr_text_provider=lambda: "Enter verification code",
                       wait_seconds=0, sleep=lambda s: None)
        self.assertFalse(result["ok"])
        self.assertTrue(result["needs_otp"])
        self.assertIn("নিজে", result["message"])
        self.assertIn("বলো না", result["message"])
        self.assertEqual(pag.pressed.count("enter"), 1)  # no retry

    def test_manual_path_no_clipboard_password(self):
        clip = FakeClipboard()
        result = login("facebook", confirmed=True, vault=self.vault,
                       opener=self.opener, automation=False,
                       clipboard=clip, sleep=lambda s: None)
        self.assertFalse(result["ok"])
        self.assertTrue(result["manual"])
        self.assertEqual(self.opened, [SITE_LOGIN_URLS["facebook"]])
        self.assertEqual(clip.copies, [])  # password NOT on clipboard
        self.assertIn("ক্লিপবোর্ডে রাখিনি", result["message"])
        self.assertNotIn(SECRET, result["message"])

    def test_special_char_password_pastes_and_clears_clipboard(self):
        self.vault.save("github", "arafat", "pässwörd-✓")
        pag, clip = FakePag(), FakeClipboard()
        result = login("github", confirmed=True, vault=self.vault,
                       opener=self.opener, automation=pag, clipboard=clip,
                       ocr_text_provider=lambda: "Dashboard",
                       wait_seconds=0, sleep=lambda s: None)
        self.assertTrue(result["ok"], result)
        self.assertNotIn("pässwörd-✓", pag.typed)      # pasted, not typed
        self.assertIn(("ctrl", "v"), pag.hotkeys)
        self.assertEqual(clip.value, "previous-clip")   # restored/cleared

    def test_site_none_uses_single_saved_id(self):
        pag = FakePag()
        result = login(None, confirmed=True, vault=self.vault,
                       opener=self.opener, automation=pag,
                       clipboard=FakeClipboard(),
                       ocr_text_provider=lambda: "ok",
                       wait_seconds=0, sleep=lambda s: None)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["site"], "facebook")

    def test_site_none_with_many_saved_asks_which(self):
        self.vault.save("gmail", "a@gmail.com", SECRET)
        result = login(None, confirmed=True, vault=self.vault,
                       opener=self.opener, automation=FakePag())
        self.assertFalse(result["ok"])
        self.assertTrue(result["blocked"])
        self.assertEqual(set(result["sites"]), {"facebook", "gmail"})
        self.assertEqual(self.opened, [])

    def test_unknown_site_and_whatsapp_qr(self):
        result = login("netflix", confirmed=True, vault=self.vault,
                       opener=self.opener, automation=FakePag())
        self.assertFalse(result["ok"])
        self.assertIn("সেভ নেই", result["message"])

        result = login("whatsapp", confirmed=True, vault=self.vault,
                       opener=self.opener, automation=FakePag())
        self.assertTrue(result["needs_otp"])
        self.assertIn("QR", result["message"])
        self.assertEqual(self.opened, [SITE_LOGIN_URLS["whatsapp"]])

    def test_detect_challenge(self):
        self.assertEqual(detect_challenge("Please complete the captcha"),
                         "captcha")
        self.assertEqual(detect_challenge("Enter the OTP"), "otp")
        self.assertIsNone(detect_challenge("Welcome to Facebook"))
        self.assertIsNone(detect_challenge(None))
        self.assertIsNone(detect_challenge(""))


class VaultWindowTests(unittest.TestCase):
    def test_validate_fields(self):
        from ui.vault_window import validate_fields
        self.assertIsNone(validate_fields("facebook", "u", SECRET))
        self.assertIsNotNone(validate_fields("", "u", SECRET))
        self.assertIsNotNone(validate_fields("facebook", "", SECRET))
        self.assertIsNotNone(validate_fields("facebook", "u", ""))
        self.assertNotIn(SECRET, validate_fields("", "", SECRET))

    def test_graceful_without_tkinter(self):
        from ui.vault_window import open_vault_window
        with mock.patch.dict(sys.modules, {"tkinter": None}):
            result = open_vault_window()
        self.assertFalse(result["ok"])
        self.assertIn("বলো না", result["message"])


if __name__ == "__main__":
    unittest.main()
