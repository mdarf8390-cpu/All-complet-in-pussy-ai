"""Secure local credential vault for Ayesha.

Arafat saves an ID once (through the masked-entry window in
``ui/vault_window.py``); later he can say "আমার Facebook আইডিটা লগইন করো"
and Ayesha logs in herself with the saved ID.

Security invariants (absolute, enforced here):

* A password is entered ONLY through the local masked-entry window
  (``tkinter`` ``show='*'``).  It is never spoken aloud, never typed in
  chat, and never written to a plain-text file or log.
* Passwords are stored only in an OS-protected store:
    1. ``keyring`` (Windows Credential Manager on Windows; Secret
       Service / KWallet on Linux when present), else
    2. Windows DPAPI (``CryptProtectData`` via ctypes) -- the encrypted
       blob lives in a separate file next to the metadata, decryptable
       only by the same Windows user, else
    3. REFUSE to store (clear Bengali message).  There is deliberately
       NO plain-text fallback.
* The metadata JSON holds only ``site / username / url / label`` --
  never a password (nor an encrypted blob).
* Nothing here reads a password aloud, displays it, or logs it.  Logs
  and audit lines may contain site + username only.
* ``get_password()`` is for internal use by the auto-login code only;
  its result must never be spoken, shown, or logged.

Coordinator contract::

    vault = CredentialVault()
    vault.save(site, username, password, url="", label="") -> {ok, message}
    vault.list_sites()   -> [{site, username, url, label}, ...]  # no password
    vault.get_password(site, username=None) -> str | None        # internal
    vault.delete(site, username=None)       -> {ok, message}
    vault.has(site)      -> bool
    vault.backend_name() -> 'keyring' | 'dpapi' | 'unavailable'
                            ('memory' only for an explicitly injected
                            test backend; never auto-selected)

    cmd = parse_vault_command(text)   # dict or None
    # cmd: {action: 'login'|'save_id'|'list_ids'|'delete_id',
    #       site: str|None, description_bn: str, consequential: bool}
    # login/delete are consequential: speak description_bn (add the
    # username readback for login), wait for হ্যাঁ/yes, then execute.

Dependency note for the coordinator: add ``keyring`` to requirements
(not edited here).  Without it, Windows still works via DPAPI; Linux
without a keyring backend refuses to store, by design.

Stdlib only at import time; ``keyring`` is imported lazily.  Importable
headless on Linux.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import platform
import re
import threading
from datetime import datetime
from pathlib import Path

__all__ = [
    "CredentialVault",
    "InMemoryBackend",
    "UnavailableBackend",
    "normalize_site",
    "parse_vault_command",
    "SITE_ALIASES",
    "SERVICE_PREFIX",
]

logger = logging.getLogger("ayesha.credential_vault")

SERVICE_PREFIX = "AyeshaVault"

# Bengali / roman / variant spellings -> canonical site key.
SITE_ALIASES: dict[str, str] = {
    "facebook": "facebook", "fb": "facebook", "ফেসবুক": "facebook",
    "messenger": "messenger", "মেসেঞ্জার": "messenger",
    "gmail": "gmail", "জিমেইল": "gmail", "google": "gmail",
    "গুগল": "gmail",
    "youtube": "youtube", "ইউটিউব": "youtube",
    "whatsapp": "whatsapp", "হোয়াটসঅ্যাপ": "whatsapp",
    "হোয়াটস অ্যাপ": "whatsapp", "ওয়াটসঅ্যাপ": "whatsapp",
    "instagram": "instagram", "ইনস্টাগ্রাম": "instagram",
    "insta": "instagram",
    "github": "github", "গিটহাব": "github",
    "twitter": "twitter", "টুইটার": "twitter", "x": "twitter",
    "linkedin": "linkedin", "লিংকডইন": "linkedin",
    "discord": "discord", "ডিসকর্ড": "discord",
    "telegram": "telegram", "টেলিগ্রাম": "telegram",
    "netflix": "netflix", "নেটফ্লিক্স": "netflix",
    "amazon": "amazon", "অ্যামাজন": "amazon",
    "paypal": "paypal", "পেপাল": "paypal",
    "microsoft": "microsoft", "মাইক্রোসফট": "microsoft",
    "outlook": "outlook", "আউটলুক": "outlook",
    "hotmail": "outlook",
    "yahoo": "yahoo", "ইয়াহু": "yahoo",
    "reddit": "reddit", "রেডিট": "reddit",
    "spotify": "spotify", "স্পটিফাই": "spotify",
    "steam": "steam", "স্টিম": "steam",
    "bkash": "bkash", "বিকাশ": "bkash",
    "nagad": "nagad", "নগদ": "nagad",
    "rocket": "rocket", "রকেট": "rocket",
    "daraz": "daraz", "দারাজ": "daraz",
    "chatgpt": "chatgpt", "openai": "chatgpt",
    "tiktok": "tiktok", "টিকটক": "tiktok",
}

_REFUSAL_BN = (
    "দুঃখিত, এই কম্পিউটারে নিরাপদ পাসওয়ার্ড রাখার ব্যবস্থা "
    "(keyring/Windows Credential Manager) পাওয়া যাচ্ছে না, তাই আমি "
    "পাসওয়ার্ড সেভ করতে পারবো না। নিরাপত্তার জন্য আমি কখনোই "
    "পাসওয়ার্ড সাধারণ ফাইলে রাখি না। Windows-এ চালালে, অথবা "
    "'keyring' প্যাকেজ ইনস্টল থাকলে, আবার চেষ্টা করো।"
)


def normalize_site(site: str | None) -> str:
    """Canonical site key: lower-cased, alias-resolved, trimmed."""
    if not site:
        return ""
    s = str(site).strip().lower()
    s = re.sub(r"^(https?://)?(www\.)?", "", s).rstrip("/")
    s = re.sub(r"\.(com|net|org|io|co|bd)$", "", s)
    return SITE_ALIASES.get(s, s)


def _service(site: str) -> str:
    return f"{SERVICE_PREFIX}:{normalize_site(site)}"


# ---------------------------------------------------------------------------
# Backends.  Protocol: .name, .set(site, username, password),
# .get(site, username) -> str|None, .delete(site, username) -> bool.
# Backends raise RuntimeError on failure; they must never log the password.
# ---------------------------------------------------------------------------

class UnavailableBackend:
    """No OS-protected store: every write is refused, never plaintext."""

    name = "unavailable"

    def set(self, site, username, password):
        raise RuntimeError(_REFUSAL_BN)

    def get(self, site, username):
        return None

    def delete(self, site, username):
        return False


class InMemoryBackend:
    """Fake backend for tests ONLY.  Never auto-selected: passwords live
    in process memory and vanish on exit."""

    name = "memory"

    def __init__(self):
        self._store: dict[tuple[str, str], str] = {}

    def set(self, site, username, password):
        self._store[(_service(site), username)] = password

    def get(self, site, username):
        return self._store.get((_service(site), username))

    def delete(self, site, username):
        return self._store.pop((_service(site), username), None) is not None


class _KeyringBackend:
    """keyring library -> Windows Credential Manager / Secret Service /
    KWallet, whichever the OS provides."""

    name = "keyring"

    def __init__(self, keyring_module):
        self._kr = keyring_module

    def set(self, site, username, password):
        self._kr.set_password(_service(site), username, password)

    def get(self, site, username):
        return self._kr.get_password(_service(site), username)

    def delete(self, site, username):
        try:
            self._kr.delete_password(_service(site), username)
            return True
        except Exception:
            return False


class _DPAPIBackend:
    """Windows DPAPI fallback (no keyring package needed).

    The password is encrypted with CryptProtectData (bound to the
    current Windows user) and only the base64 ciphertext is kept, in a
    dedicated file next to the metadata -- never in the metadata JSON,
    never in plaintext anywhere.
    """

    name = "dpapi"

    def __init__(self, blob_path: Path):
        self._blob_path = Path(blob_path)
        self._lock = threading.Lock()

    # -- DPAPI primitives -------------------------------------------------
    @staticmethod
    def _crypt(data: bytes, protect: bool) -> bytes:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_char))]

        buf = ctypes.create_string_buffer(data, len(data))
        blob_in = DATA_BLOB(len(data), buf)
        blob_out = DATA_BLOB()
        crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
        fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
        # flags=0: user-scoped (NOT CRYPTPROTECT_LOCAL_MACHINE).
        if not fn(ctypes.byref(blob_in), None, None, None, None, 0,
                  ctypes.byref(blob_out)):
            raise RuntimeError("DPAPI operation failed")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(blob_out.pbData)  # type: ignore[attr-defined]

    # -- blob file (ciphertext only) --------------------------------------
    def _load(self) -> dict:
        try:
            return json.loads(self._blob_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _store(self, data: dict) -> None:
        self._blob_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._blob_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, self._blob_path)

    @staticmethod
    def _key(site, username) -> str:
        return f"{normalize_site(site)}\x00{username}"

    def set(self, site, username, password):
        cipher = self._crypt(password.encode("utf-8"), protect=True)
        with self._lock:
            data = self._load()
            data[self._key(site, username)] = base64.b64encode(cipher).decode()
            self._store(data)

    def get(self, site, username):
        encoded = self._load().get(self._key(site, username))
        if not encoded:
            return None
        try:
            plain = self._crypt(base64.b64decode(encoded), protect=False)
            return plain.decode("utf-8")
        except Exception:
            return None

    def delete(self, site, username):
        with self._lock:
            data = self._load()
            if data.pop(self._key(site, username), None) is None:
                return False
            self._store(data)
            return True


def _default_metadata_path() -> Path:
    env = os.environ.get("AYESHA_VAULT_METADATA")
    if env:
        return Path(env)
    if platform.system() == "Windows":
        base = Path(os.environ.get("APPDATA") or Path.home())
        return base / "Ayesha" / "vault_metadata.json"
    return Path.home() / ".ayesha" / "vault_metadata.json"


def _select_backend(metadata_path: Path):
    """keyring if a real OS backend answers, else DPAPI on Windows,
    else unavailable (refuse).  Never plaintext."""
    try:
        import keyring

        backend = keyring.get_keyring()
        mod = type(backend).__module__ or ""
        # keyring's fail/null backends mean "no usable store".
        if "fail" not in mod and "null" not in mod:
            return _KeyringBackend(keyring)
    except Exception:
        pass
    if platform.system() == "Windows":
        return _DPAPIBackend(metadata_path.parent / "vault_secrets.dpapi.json")
    return UnavailableBackend()


# ---------------------------------------------------------------------------
# Vault
# ---------------------------------------------------------------------------

class CredentialVault:
    """Saved IDs: metadata in JSON, passwords only in the OS store.

    ``backend`` / ``metadata_path`` / ``log_path`` are injectable for
    tests.  ``log_path=None`` = ``vault_audit.log`` next to the
    metadata; pass ``""`` to disable the audit file.  Audit lines hold
    site + username only -- never a password.
    """

    def __init__(self, backend=None, metadata_path=None, log_path=None):
        self._metadata_path = (Path(metadata_path) if metadata_path
                               else _default_metadata_path())
        self._backend = (backend if backend is not None
                         else _select_backend(self._metadata_path))
        if log_path is None:
            self._log_path = self._metadata_path.parent / "vault_audit.log"
        elif log_path == "":
            self._log_path = None
        else:
            self._log_path = Path(log_path)
        self._lock = threading.Lock()

    # -- plumbing ---------------------------------------------------------
    def backend_name(self) -> str:
        return getattr(self._backend, "name", "unavailable")

    def _audit(self, action: str, site: str, username: str = "") -> None:
        # Site + username ONLY.  Never pass a password here.
        line = (f"{datetime.now().isoformat(timespec='seconds')} "
                f"{action} site={site} username={username}")
        logger.info("vault %s", line)
        if self._log_path is not None:
            try:
                self._log_path.parent.mkdir(parents=True, exist_ok=True)
                with open(self._log_path, "a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            except Exception:
                pass

    def _load_metadata(self) -> list[dict]:
        try:
            data = json.loads(
                self._metadata_path.read_text(encoding="utf-8"))
            entries = data.get("entries", []) if isinstance(data, dict) else []
        except Exception:
            return []
        clean = []
        for e in entries:
            if not isinstance(e, dict) or not e.get("site"):
                continue
            # Defensive: a password key must never survive into a listing,
            # even if the file was hand-edited.
            clean.append({
                "site": normalize_site(e.get("site", "")),
                "username": str(e.get("username", "")),
                "url": str(e.get("url", "")),
                "label": str(e.get("label", "")),
            })
        return clean

    def _store_metadata(self, entries: list[dict]) -> None:
        self._metadata_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"entries": [
            {k: e.get(k, "") for k in ("site", "username", "url", "label")}
            for e in entries]}
        tmp = self._metadata_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        os.replace(tmp, self._metadata_path)
        try:  # best effort; a no-op-ish on Windows
            os.chmod(self._metadata_path, 0o600)
        except Exception:
            pass

    # -- public API -------------------------------------------------------
    def save(self, site, username, password, url="", label="") -> dict:
        site = normalize_site(site)
        username = str(username or "").strip()
        if not site or not username or not password:
            return {"ok": False,
                    "message": "সাইট, ইউজারনেম আর পাসওয়ার্ড — তিনটাই লাগবে।"}
        if self.backend_name() == "unavailable":
            self._audit("save_refused_unavailable", site, username)
            return {"ok": False, "message": _REFUSAL_BN}
        try:
            self._backend.set(site, username, password)
        except Exception:
            # Do not surface backend exception text (could echo input);
            # and do NOT fall back to any file.
            self._audit("save_failed", site, username)
            return {"ok": False, "message": _REFUSAL_BN}
        with self._lock:
            entries = [e for e in self._load_metadata()
                       if not (e["site"] == site
                               and e["username"] == username)]
            entries.append({"site": site, "username": username,
                            "url": str(url or "").strip(),
                            "label": str(label or "").strip()})
            try:
                self._store_metadata(entries)
            except Exception:
                try:  # roll back: no orphan password without metadata
                    self._backend.delete(site, username)
                except Exception:
                    pass
                return {"ok": False,
                        "message": "আইডি সেভ করা যায়নি, আবার চেষ্টা করো।"}
        self._audit("save", site, username)
        return {"ok": True,
                "message": f"{site}-এর {username} আইডিটা নিরাপদে সেভ হয়েছে।"}

    def list_sites(self) -> list[dict]:
        """Saved IDs as {site, username, url, label}.  NO passwords."""
        return self._load_metadata()

    def has(self, site) -> bool:
        site = normalize_site(site)
        return any(e["site"] == site for e in self._load_metadata())

    def get_password(self, site, username=None):
        """INTERNAL USE ONLY (auto-login).  Never speak/show/log the
        result.  Returns None if absent or no secure backend."""
        site = normalize_site(site)
        entries = [e for e in self._load_metadata() if e["site"] == site]
        if username is not None:
            entries = [e for e in entries if e["username"] == username]
        if not entries or self.backend_name() == "unavailable":
            return None
        entry = entries[0]
        try:
            password = self._backend.get(site, entry["username"])
        except Exception:
            password = None
        if password is not None:
            self._audit("password_retrieved_for_login",
                        site, entry["username"])
        return password

    def delete(self, site, username=None) -> dict:
        """Delete one saved ID (or all for the site if username is None)."""
        site = normalize_site(site)
        with self._lock:
            entries = self._load_metadata()
            targets = [e for e in entries if e["site"] == site
                       and (username is None
                            or e["username"] == username)]
            if not targets:
                return {"ok": False,
                        "message": f"{site or 'ওই সাইট'}-এর কোনো সেভ করা "
                                   "আইডি পাইনি।"}
            for e in targets:
                try:
                    self._backend.delete(site, e["username"])
                except Exception:
                    pass
            keep = [e for e in entries if e not in targets]
            try:
                self._store_metadata(keep)
            except Exception:
                return {"ok": False,
                        "message": "আইডি মুছতে সমস্যা হয়েছে, আবার চেষ্টা করো।"}
        for e in targets:
            self._audit("delete", site, e["username"])
        names = ", ".join(e["username"] for e in targets)
        return {"ok": True,
                "message": f"{site}-এর {names} আইডি মুছে দিয়েছি।"}


# ---------------------------------------------------------------------------
# Voice command parsing (Bengali / roman Bangla / English)
# ---------------------------------------------------------------------------

def _find_site(text: str) -> str | None:
    """Known site mentioned in the text (longest alias first), else a
    generic '<word> আইডি/id' capture, else None."""
    low = text.lower()
    for alias in sorted(SITE_ALIASES, key=len, reverse=True):
        if alias in low:
            # 'x' as a bare alias is too greedy inside other words.
            if alias == "x" and not re.search(r"(?<![a-z])x(?![a-z])", low):
                continue
            return SITE_ALIASES[alias]
    m = re.search(r"([a-z][a-z0-9.-]{1,30})\s*(?:আইডি|id\b)", low)
    if m and m.group(1) not in ("amar", "tomar", "ei", "my", "the"):
        return normalize_site(m.group(1))
    return None


def parse_vault_command(text: str) -> dict | None:
    """Parse a vault voice command, or None if it is not one.

    Note: "আমার পাসওয়ার্ড কী" deliberately returns None -- Ayesha never
    reveals a saved password; the coordinator should answer that she
    can log in with it but cannot say it.
    """
    if not text or not str(text).strip():
        return None
    t = str(text).strip()
    low = t.lower()
    site = _find_site(t)
    site_bn = site or "সেভ করা"

    has_id_word = bool(re.search(
        r"আইডি|পাসওয়ার্ড|\bid\b|password|credential", low))

    # 1. Delete (before save/login: "আইডি মুছে দাও" contains আইডি).
    if has_id_word and re.search(
            r"মুছে|মুছো|ডিলিট|delete|remove|muche|বাদ দাও", low):
        return {"action": "delete_id", "site": site,
                "description_bn": f"{site_bn} আইডি মুছে দেবো",
                "consequential": True}

    # 2. List (before save: "কী কী আইডি সেভ আছে" contains সেভ).
    if re.search(
            r"(কী কী|কি কি|কোন কোন|ki ki|kon kon).*(আইডি|id|সেভ|save)"
            r"|সেভ করা আইডি|save kora id|সেভ আছে|save ache"
            r"|list (my )?(ids|saved)|কী কী সেভ", low):
        return {"action": "list_ids", "site": None,
                "description_bn": "সেভ করা আইডিগুলোর নাম বলবো",
                "consequential": False}

    # 3. Save: opens the masked-entry window.  The password itself is
    #    typed there, never spoken -- so if the utterance seems to carry
    #    a password, we still only open the window and ignore the rest.
    if has_id_word and re.search(
            r"সেভ করো|সেভ কর|সেভ রাখো|যোগ করো|save|add|"
            r"মনে রাখো|mone rakho", low):
        return {"action": "save_id", "site": site,
                "description_bn": "আইডি সেভ করার নিরাপদ উইন্ডো খুলবো; "
                                  "পাসওয়ার্ডটা ওখানে নিজে টাইপ করো, "
                                  "মুখে বলো না",
                "consequential": False}

    # 4. Login: needs a login verb plus an ID/site reference, so plain
    #    "ইউটিউব খোলো" or "লগইন পেজ খোলো" are not hijacked.
    login_verb = re.search(r"লগইন|লগ ইন|log ?in|sign ?in", low)
    if login_verb and (has_id_word or site or "এটা দিয়ে" in t
                       or "eta diye" in low or "দিয়ে" in t):
        return {"action": "login", "site": site,
                "description_bn": f"{site_bn} আইডি দিয়ে লগইন করবো",
                "consequential": True}

    return None
