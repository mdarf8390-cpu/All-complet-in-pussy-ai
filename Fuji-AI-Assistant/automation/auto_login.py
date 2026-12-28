"""Auto-login with a saved ID, for Ayesha.

Arafat: "আমার এই আইডিটা লগইন করো" / "তোমার কাছে যে আইডি আছে এটা দিয়ে
লগইন করো" -- Ayesha opens the site and logs in herself with the ID he
saved once in the credential vault (``core/credential_vault.py``).

Safety invariants (absolute):

* Nothing is submitted without explicit confirmation.  With
  ``confirmed=False`` this returns ``blocked=True`` plus a Bengali
  readback of site + username ONLY (the password is not even fetched
  from the vault before confirmation).  The coordinator speaks the
  readback, waits for হ্যাঁ/yes, then calls again with
  ``confirmed=True``.
* The password is never spoken, displayed, or logged.  Logs/results
  carry site + username only, and automation exception text is never
  surfaced (it could echo typed input).
* OTP / 2FA / captcha: PAUSE.  Ayesha tells Arafat in Bengali to
  complete it himself and never asks him to speak or type the OTP to
  her (``needs_otp=True`` in the result).
* Exactly ONE login attempt -- no retry loop (account-lockout risk).
  A wrong-password screen is reported, not retried.
* No pyautogui / headless: the login page is opened and Bengali manual
  instructions are returned.  The password is NOT put on the clipboard
  in that path, and the message says so.  (Clipboard paste is used
  only transiently inside the automation path for characters
  typewrite cannot produce, and is cleared/restored immediately after
  pasting -- see limitations in the module report: clipboard-history
  tools may still retain it.)

Coordinator contract::

    from automation.auto_login import login, SITE_LOGIN_URLS
    result = login(site, confirmed=False)  # blocked + readback
    result = login(site, confirmed=True)   # after হ্যাঁ/yes
    # result: {ok, message, blocked?, needs_otp?, manual?, site, username}

``site=None`` means "the ID you have": used when exactly one ID is
saved; with several saved it asks which one (site names only).

Honest limitation: filling is UI automation (pyautogui + optional OCR
label clicks), not DOM access.  It assumes the login form's first field
is focused (or findable by OCR label) and that Tab / Enter moves
username -> password -> submit, which holds for the common sites in
``SITE_LOGIN_URLS`` but can break if a site redesigns its page, shows a
cookie/consent banner first, or the browser was not ready in time.
"""

from __future__ import annotations

import logging
import os
import platform
import time
import webbrowser

try:
    from core.credential_vault import CredentialVault, normalize_site
except Exception:  # run as a loose script inside automation/
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from core.credential_vault import CredentialVault, normalize_site

__all__ = ["login", "SITE_LOGIN_URLS", "detect_challenge"]

logger = logging.getLogger("ayesha.auto_login")

SITE_LOGIN_URLS: dict[str, str] = {
    "facebook": "https://www.facebook.com/login",
    "messenger": "https://www.messenger.com/login",
    "gmail": "https://accounts.google.com/signin",
    "youtube": "https://accounts.google.com/signin?service=youtube",
    "whatsapp": "https://web.whatsapp.com/",
    "instagram": "https://www.instagram.com/accounts/login/",
    "github": "https://github.com/login",
    "twitter": "https://x.com/i/flow/login",
    "linkedin": "https://www.linkedin.com/login",
    "discord": "https://discord.com/login",
    "telegram": "https://web.telegram.org/",
    "netflix": "https://www.netflix.com/login",
    "amazon": "https://www.amazon.com/ap/signin",
    "paypal": "https://www.paypal.com/signin",
    "microsoft": "https://login.microsoftonline.com/",
    "outlook": "https://outlook.live.com/mail/",
    "yahoo": "https://login.yahoo.com/",
    "reddit": "https://www.reddit.com/login/",
    "spotify": "https://accounts.spotify.com/login",
    "steam": "https://store.steampowered.com/login/",
    "daraz": "https://www.daraz.com.bd/user/login",
    "chatgpt": "https://chatgpt.com/auth/login",
    "tiktok": "https://www.tiktok.com/login",
}

# Username and password on separate screens: Enter between them
# instead of Tab.
_TWO_STEP_SITES = {"gmail", "youtube", "microsoft", "outlook",
                   "yahoo", "amazon", "paypal"}

_CAPTCHA_WORDS = ("captcha", "recaptcha", "i'm not a robot",
                  "i am not a robot", "আমি রোবট নই", "verify you are human",
                  "are you a robot")
_OTP_WORDS = ("otp", "verification code", "security code",
              "enter the code", "enter code", "two-factor",
              "two factor", "2-step verification", "2 step verification",
              "authenticator", "one-time", "one time password",
              "ভেরিফিকেশন কোড", "যাচাইকরণ কোড", "কোডটি লিখুন")
_WRONG_WORDS = ("incorrect password", "wrong password",
                "password is incorrect", "invalid password",
                "ভুল পাসওয়ার্ড", "পাসওয়ার্ড ভুল")
_STAY_SIGNED_IN = ("stay signed in", "keep me logged in", "remember me",
                   "আমাকে মনে রাখো", "লগইন থাকুন")
_USERNAME_LABELS = ("email or phone", "email or username", "username",
                    "email", "phone number", "mobile number",
                    "ইমেইল", "ফোন")

_OTP_PAUSE_BN = (
    "লগইনের পরের ধাপে কোড/যাচাই চাইছে। এটা তুমি নিজে স্ক্রিনে "
    "সম্পূর্ণ করো — কোডটা আমাকে মুখে বলো না, চ্যাটেও লিখো না। "
    "আমি এখানেই থামলাম।")


def detect_challenge(ocr_text: str | None) -> str | None:
    """'captcha' | 'otp' | None from screen OCR text.  Pure helper."""
    if not ocr_text:
        return None
    low = ocr_text.lower()
    if any(w in low for w in _CAPTCHA_WORDS):
        return "captcha"
    if any(w in low for w in _OTP_WORDS):
        return "otp"
    return None


def _needs_clipboard(text: str) -> bool:
    """typewrite only handles plain ASCII reliably."""
    return any(ord(c) < 32 or ord(c) > 126 for c in text)


def _load_pyautogui():
    if platform.system() != "Windows" and not os.environ.get("DISPLAY"):
        return None
    try:
        import pyautogui
        pyautogui.FAILSAFE = True
        return pyautogui
    except Exception:
        return None


def _load_clipboard():
    try:
        import pyperclip
        return pyperclip
    except Exception:
        return None


def _type_text(pag, text: str, clipboard, sleep) -> bool:
    """Type text; clipboard-paste fallback for special characters.

    The clipboard is cleared/restored immediately after pasting so the
    password does not sit on it.  Never logs the text.
    """
    if not _needs_clipboard(text):
        try:
            pag.typewrite(text, interval=0.02)
            return True
        except Exception:
            pass  # fall through to paste
    if clipboard is None:
        return False
    previous = None
    try:
        previous = clipboard.paste()
    except Exception:
        previous = None
    try:
        clipboard.copy(text)
        pag.hotkey("ctrl", "v")
        sleep(0.3)
        return True
    except Exception:
        return False
    finally:
        try:
            clipboard.copy(previous if previous is not None else "")
        except Exception:
            pass


def _ocr_words(pag) -> list[dict]:
    """OCR word boxes from a screenshot, or [] if OCR is unavailable."""
    try:
        import pytesseract
        image = pag.screenshot()
        data = pytesseract.image_to_data(
            image, output_type=pytesseract.Output.DICT)
    except Exception:
        return []
    words = []
    for i, text in enumerate(data.get("text", [])):
        if text and text.strip():
            words.append({
                "text": text.strip().lower(),
                "left": data["left"][i], "top": data["top"][i],
                "width": data["width"][i], "height": data["height"][i],
            })
    return words


def _click_label(pag, phrases, x_offset=0) -> bool:
    """Click the first OCR phrase match (best effort)."""
    words = _ocr_words(pag)
    if not words:
        return False
    joined = " ".join(w["text"] for w in words)
    for phrase in phrases:
        idx = joined.find(phrase)
        if idx < 0:
            continue
        # Map the character offset back to a word.
        pos = 0
        for w in words:
            if pos + len(w["text"]) >= idx:
                pag.click(w["left"] + x_offset,
                          w["top"] + w["height"] // 2)
                return True
            pos += len(w["text"]) + 1
    return False


def _screen_text(pag, provider) -> str | None:
    if provider is not None:
        try:
            return provider()
        except Exception:
            return None
    words = _ocr_words(pag)
    return " ".join(w["text"] for w in words) if words else None


def login(site, confirmed=False, vault=None, username=None,
          opener=None, automation=None, clipboard=None,
          ocr_text_provider=None, wait_seconds=4.0, sleep=time.sleep) -> dict:
    """Log in with a saved ID.  See module docstring for the contract.

    Injection points (tests): ``vault``, ``opener(url)->bool``,
    ``automation`` (pyautogui-like object, or False for manual path),
    ``clipboard`` (pyperclip-like, or False), ``ocr_text_provider()``,
    ``sleep``.
    """
    vault = vault if vault is not None else CredentialVault()
    opener = opener if opener is not None else webbrowser.open
    site = normalize_site(site) if site else None

    # "তোমার কাছে যে আইডি আছে এটা দিয়ে লগইন করো" -- no site named.
    if not site:
        saved = vault.list_sites()
        sites = sorted({e["site"] for e in saved})
        if not sites:
            return {"ok": False, "site": None, "username": None,
                    "message": "আমার কাছে কোনো আইডি সেভ নেই। আগে বলো "
                               "'আমার আইডি সেভ করো', নিরাপদ উইন্ডোতে "
                               "নিজে টাইপ করে সেভ করো।"}
        if len(sites) > 1:
            return {"ok": False, "blocked": True, "site": None,
                    "username": None, "sites": sites,
                    "message": "আমার কাছে এই আইডিগুলো সেভ আছে: "
                               + ", ".join(sites)
                               + "। কোনটা দিয়ে লগইন করবো?"}
        site = sites[0]

    # WhatsApp Web has no password: QR scan by Arafat himself.
    if site == "whatsapp":
        if not confirmed:
            return {"ok": False, "blocked": True, "site": site,
                    "username": None,
                    "message": "WhatsApp ওয়েব খুলবো, তারপর ফোন দিয়ে "
                               "QR কোড স্ক্যান তোমাকেই করতে হবে। করবো?"}
        opener(SITE_LOGIN_URLS["whatsapp"])
        return {"ok": False, "manual": True, "needs_otp": True,
                "site": site, "username": None,
                "message": "WhatsApp ওয়েব খুলেছি। ফোনের WhatsApp থেকে "
                           "QR কোডটা নিজে স্ক্যান করো — এটা আমি করতে "
                           "পারি না, আর কোনো কোড আমাকে বলো না।"}

    entries = [e for e in vault.list_sites() if e["site"] == site]
    if username is not None:
        entries = [e for e in entries if e["username"] == username]
    if not entries:
        return {"ok": False, "site": site, "username": username,
                "message": f"{site}-এর কোনো আইডি আমার কাছে সেভ নেই। "
                           "আগে বলো 'আমার আইডি সেভ করো'।"}
    if len(entries) > 1 and username is None:
        names = [e["username"] for e in entries]
        return {"ok": False, "blocked": True, "site": site,
                "username": None, "usernames": names,
                "message": f"{site}-এর এই আইডিগুলো সেভ আছে: "
                           + ", ".join(names) + "। কোনটা দিয়ে লগইন করবো?"}
    entry = entries[0]
    username = entry["username"]

    # Confirmation gate: readback site + username ONLY.  The password
    # is deliberately not fetched yet.
    if not confirmed:
        logger.info("auto_login blocked-unconfirmed site=%s username=%s",
                    site, username)
        return {"ok": False, "blocked": True, "site": site,
                "username": username,
                "message": f"{site}-এ {username} আইডি দিয়ে লগইন করবো? "
                           "হ্যাঁ বললে লগইন করছি।"}

    url = entry.get("url") or SITE_LOGIN_URLS.get(site)
    if not url:
        if "." in site:
            url = f"https://{site}"
        else:
            return {"ok": False, "site": site, "username": username,
                    "message": f"{site}-এর লগইন ঠিকানা জানা নেই। আইডি "
                               "সেভ করার সময় লগইন URL-টা দিয়ে দাও।"}

    password = vault.get_password(site, username)
    if password is None:
        return {"ok": False, "site": site, "username": username,
                "message": f"{site}-এর সেভ করা পাসওয়ার্ড নিরাপদ স্টোর "
                           "থেকে পাওয়া গেল না। আইডিটা আবার সেভ করো।"}

    try:
        try:
            opened = opener(url)
        except Exception:
            opened = False
        if opened is False:
            return {"ok": False, "site": site, "username": username,
                    "message": f"{site}-এর লগইন পেজ খুলতে পারলাম না।"}

        pag = _load_pyautogui() if automation is None else automation
        if not pag:
            # Manual path: password is NOT placed on the clipboard.
            logger.info("auto_login manual site=%s username=%s",
                        site, username)
            return {"ok": False, "manual": True, "site": site,
                    "username": username,
                    "message": f"{site}-এর লগইন পেজ খুলেছি। এই "
                               "কম্পিউটারে অটো-টাইপ করা যাচ্ছে না, তাই "
                               f"{username} আইডি আর পাসওয়ার্ডটা নিজে "
                               "টাইপ করে লগইন করো। নিরাপত্তার জন্য "
                               "পাসওয়ার্ড ক্লিপবোর্ডে রাখিনি।"}

        clip = _load_clipboard() if clipboard is None else clipboard
        sleep(wait_seconds)

        # Best effort: click the username field by its OCR label;
        # otherwise assume the page autofocused it.
        _click_label(pag, _USERNAME_LABELS)
        if not _type_text(pag, username, clip, sleep):
            return {"ok": False, "manual": True, "site": site,
                    "username": username,
                    "message": f"{site}-এর লগইন পেজ খুলেছি, কিন্তু "
                               "আইডি টাইপ করা গেল না। নিজে টাইপ করে "
                               "লগইন করো।"}
        if site in _TWO_STEP_SITES:
            pag.press("enter")
            sleep(max(1.0, wait_seconds / 2))
        else:
            pag.press("tab")
            sleep(0.4)

        if not _type_text(pag, password, clip, sleep):
            return {"ok": False, "manual": True, "site": site,
                    "username": username,
                    "message": f"{site}-এ আইডি লিখেছি, কিন্তু "
                               "পাসওয়ার্ড টাইপ করা গেল না। পাসওয়ার্ডটা "
                               "নিজে টাইপ করো — আমাকে বলো না।"}

        # "Stay signed in" / "remember me", if OCR can see it.  Click
        # just left of the label text (the checkbox).  Best effort.
        try:
            _click_label(pag, _STAY_SIGNED_IN, x_offset=-18)
        except Exception:
            pass

        pag.press("enter")  # submit -- exactly one attempt
        sleep(max(1.5, wait_seconds / 2))
        logger.info("auto_login submitted site=%s username=%s",
                    site, username)

        screen = _screen_text(pag, ocr_text_provider)
        challenge = detect_challenge(screen)
        if challenge:
            return {"ok": False, "needs_otp": True, "site": site,
                    "username": username, "message": _OTP_PAUSE_BN}
        if screen and any(w in screen.lower() for w in _WRONG_WORDS):
            return {"ok": False, "site": site, "username": username,
                    "message": f"{site} বলছে পাসওয়ার্ড মেলেনি। আমি আর "
                               "চেষ্টা করছি না (অ্যাকাউন্ট লক হতে "
                               "পারে)। পাসওয়ার্ড বদলে থাকলে আইডিটা "
                               "আবার সেভ করো।"}
        return {"ok": True, "submitted": True, "site": site,
                "username": username,
                "message": f"{site}-এ {username} আইডি দিয়ে লগইন "
                           "পাঠিয়েছি। স্ক্রিনে কোড বা যাচাই চাইলে "
                           "সেটা নিজে সম্পূর্ণ করো, আমাকে বলো না।"}
    except Exception:
        # Never surface exception text: it could echo typed input.
        logger.info("auto_login failed site=%s username=%s",
                    site, username)
        return {"ok": False, "manual": True, "site": site,
                "username": username,
                "message": f"{site}-এ অটো-লগইন করা গেল না। লগইন পেজে "
                           "নিজে টাইপ করে লগইন করো; পাসওয়ার্ড "
                           "আমাকে বলো না।"}
    finally:
        del password  # best effort; strings are immutable
