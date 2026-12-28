"""Windows PC automation commands for Ayesha (Bangla + English).

Design (Arafat's core rule): whatever he says, Ayesha does it on his
computer -- any task, even shutdown -- but ALWAYS with confirmation before
consequential actions.  She repeats what she understood
(``description_bn``), asks "করবো?", and only executes after হ্যাঁ/yes.

Contract used by the coordinator:

    cmd = parse_pc_command(text)          # dict or None (not a PC command)
    # if cmd["consequential"]: speak cmd["description_bn"] + " করবো?",
    # wait for হ্যাঁ/yes, then:
    result = execute_pc_command(cmd, confirmed=True)
    # result: {"ok": bool, "message": str, "blocked": bool (optional)}

Safety invariants enforced here, even if the caller forgets:
  * A consequential command executed with ``confirmed=False`` does nothing
    and returns ``blocked=True``.
  * ``delete`` never touches anything outside the user's home directory,
    and never the home dir itself, a drive root, the Windows directory,
    or a top-level user folder (Desktop/Documents/...).
  * ``run_command`` refuses a small catastrophic denylist (format drive,
    ``del /s /q C:\\``, ``rm -rf /``, diskpart clean, bcdedit delete...)
    even when confirmed.
  * Shutdown/restart use a 15-second cancellable countdown
    (``shutdown /s /t 15``); "শাটডাউন বাতিল করো" / ``cancel_shutdown``
    runs ``shutdown /a``.
  * Every executed/blocked/refused action is appended to
    ``ayesha_actions.log`` in the current working directory.

Stdlib only.  Importable headless on Linux: Windows-only actions degrade
with a clear Bengali message and do nothing.  Optional helpers (pyautogui,
Pillow, psutil, pyperclip, pycaw) are imported lazily if present.
"""

from __future__ import annotations

import importlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

__all__ = ["ACTIONS", "parse_pc_command", "execute_pc_command"]

LOG_FILENAME = "ayesha_actions.log"
SHUTDOWN_COUNTDOWN_SECONDS = 15

# ---------------------------------------------------------------------------
# Action catalogue: name -> {description_bn, consequential, example}
# ``consequential`` here is the default; parse may raise it per-command
# (e.g. hotkey "close window"), never lower it below this default.
# ---------------------------------------------------------------------------
ACTIONS: dict[str, dict] = {
    "open_app":          {"description_bn": "অ্যাপ খোলা", "consequential": False, "example": "নোটপ্যাড খোলো / open chrome"},
    "close_app":         {"description_bn": "অ্যাপ বন্ধ করা (সেভ না করা কাজ হারাতে পারে)", "consequential": True, "example": "নোটপ্যাড বন্ধ করো"},
    "open_website":      {"description_bn": "ওয়েবসাইট খোলা", "consequential": False, "example": "ইউটিউব খোলো / open youtube.com"},
    "open_file":         {"description_bn": "ফাইল খোলা", "consequential": False, "example": "ফাইল খোলো report.pdf"},
    "open_folder":       {"description_bn": "ফোল্ডার খোলা", "consequential": False, "example": "ডেস্কটপ ফোল্ডার খোলো"},
    "create_folder":     {"description_bn": "নতুন ফোল্ডার বানানো", "consequential": False, "example": "ডেস্কটপে নতুন ফোল্ডার বানাও প্রজেক্ট"},
    "create_file":       {"description_bn": "নতুন ফাইল বানানো", "consequential": False, "example": "নতুন ফাইল বানাও নোট.txt"},
    "rename":            {"description_bn": "ফাইল/ফোল্ডারের নাম বদলানো", "consequential": True, "example": "rename old.txt to new.txt"},
    "move":              {"description_bn": "ফাইল/ফোল্ডার সরানো", "consequential": True, "example": "report.pdf ডেস্কটপে সরাও"},
    "copy":              {"description_bn": "ফাইল/ফোল্ডার কপি করা", "consequential": False, "example": "copy report.pdf to desktop"},
    "delete":            {"description_bn": "ফাইল/ফোল্ডার ডিলিট করা", "consequential": True, "example": "report.pdf ডিলিট করো"},
    "volume_up":         {"description_bn": "ভলিউম বাড়ানো", "consequential": False, "example": "ভলিউম বাড়াও"},
    "volume_down":       {"description_bn": "ভলিউম কমানো", "consequential": False, "example": "ভলিউম কমাও"},
    "volume_set":        {"description_bn": "ভলিউম নির্দিষ্ট মানে সেট করা", "consequential": False, "example": "ভলিউম ৫০ করো"},
    "mute":              {"description_bn": "শব্দ বন্ধ/চালু (mute/unmute)", "consequential": False, "example": "মিউট করো"},
    "brightness_up":     {"description_bn": "ব্রাইটনেস বাড়ানো", "consequential": False, "example": "ব্রাইটনেস বাড়াও"},
    "brightness_down":   {"description_bn": "ব্রাইটনেস কমানো", "consequential": False, "example": "ব্রাইটনেস কমাও"},
    "brightness_set":    {"description_bn": "ব্রাইটনেস নির্দিষ্ট মানে সেট করা", "consequential": False, "example": "ব্রাইটনেস ৭০ করো"},
    "screenshot":        {"description_bn": "স্ক্রিনশট নেওয়া (Pictures/Ayesha-তে সেভ)", "consequential": False, "example": "স্ক্রিনশট নাও"},
    "type_text":         {"description_bn": "অন্য অ্যাপে লেখা টাইপ করা", "consequential": True, "example": "টাইপ করো হ্যালো"},
    "press_key":         {"description_bn": "কীবোর্ডের কী চাপা", "consequential": False, "example": "এন্টার চাপো / press ctrl+c"},
    "hotkey":            {"description_bn": "শর্টকাট (কপি/পেস্ট/সেভ/উইন্ডো বন্ধ ইত্যাদি)", "consequential": False, "example": "কপি করো / সেভ করো"},
    "mouse_click":       {"description_bn": "মাউস ক্লিক করা", "consequential": True, "example": "ক্লিক করো / ডাবল ক্লিক করো"},
    "mouse_move":        {"description_bn": "মাউস সরানো", "consequential": False, "example": "মাউস মাঝখানে নাও"},
    "search_files":      {"description_bn": "নাম দিয়ে ফাইল খোঁজা", "consequential": False, "example": "ফাইল খুঁজো report"},
    "search_web":        {"description_bn": "ওয়েবে সার্চ করা", "consequential": False, "example": "গুগলে খুঁজো আজকের খবর"},
    "play_media":        {"description_bn": "গান/ভিডিও চালানো বা মিডিয়া কী (play/pause/next/prev)", "consequential": False, "example": "গান চালাও লোফি / পরের গান"},
    "lock":              {"description_bn": "কম্পিউটার লক করা", "consequential": False, "example": "লক করো"},
    "sleep":             {"description_bn": "কম্পিউটার স্লিপে পাঠানো", "consequential": True, "example": "স্লিপ মোডে যাও"},
    "restart":           {"description_bn": "কম্পিউটার রিস্টার্ট (১৫ সেকেন্ড countdown, বাতিল করা যায়)", "consequential": True, "example": "রিস্টার্ট করো"},
    "shutdown":          {"description_bn": "কম্পিউটার বন্ধ (১৫ সেকেন্ড countdown, বাতিল করা যায়)", "consequential": True, "example": "কম্পিউটার বন্ধ করো"},
    "cancel_shutdown":   {"description_bn": "চলমান শাটডাউন/রিস্টার্ট countdown বাতিল করা", "consequential": False, "example": "শাটডাউন বাতিল করো"},
    "run_command":       {"description_bn": "কমান্ড চালানো (হুবহু কমান্ড দেখিয়ে নিশ্চিত করা হয়)", "consequential": True, "example": "কমান্ড চালাও: ipconfig"},
    "system_info":       {"description_bn": "ব্যাটারি/CPU/RAM/ডিস্কের তথ্য", "consequential": False, "example": "ব্যাটারি কত আছে"},
    "empty_recycle_bin": {"description_bn": "রিসাইকেল বিন খালি করা", "consequential": True, "example": "রিসাইকেল বিন খালি করো"},
    "wifi_on":           {"description_bn": "ওয়াইফাই চালু করা", "consequential": False, "example": "ওয়াইফাই চালু করো"},
    "wifi_off":          {"description_bn": "ওয়াইফাই বন্ধ করা (ইন্টারনেট কেটে যাবে)", "consequential": True, "example": "ওয়াইফাই বন্ধ করো"},
    "clipboard_read":    {"description_bn": "ক্লিপবোর্ডে কী আছে পড়া", "consequential": False, "example": "ক্লিপবোর্ড পড়ো"},
    "clipboard_write":   {"description_bn": "ক্লিপবোর্ডে লেখা রাখা", "consequential": False, "example": "ক্লিপবোর্ডে লেখো হ্যালো"},
}

# alias -> (display name, launch target, process image for taskkill)
APP_ALIASES: dict[str, tuple[str, str, str]] = {
    "নোটপ্যাড": ("Notepad", "notepad", "notepad.exe"),
    "notepad": ("Notepad", "notepad", "notepad.exe"),
    "ক্যালকুলেটর": ("Calculator", "calc", "CalculatorApp.exe"),
    "calculator": ("Calculator", "calc", "CalculatorApp.exe"),
    "calc": ("Calculator", "calc", "CalculatorApp.exe"),
    "ক্রোম": ("Chrome", "chrome", "chrome.exe"),
    "chrome": ("Chrome", "chrome", "chrome.exe"),
    "google chrome": ("Chrome", "chrome", "chrome.exe"),
    "এজ": ("Edge", "msedge", "msedge.exe"),
    "edge": ("Edge", "msedge", "msedge.exe"),
    "microsoft edge": ("Edge", "msedge", "msedge.exe"),
    "ফায়ারফক্স": ("Firefox", "firefox", "firefox.exe"),
    "firefox": ("Firefox", "firefox", "firefox.exe"),
    "ভিএস কোড": ("VS Code", "code", "Code.exe"),
    "vs code": ("VS Code", "code", "Code.exe"),
    "vscode": ("VS Code", "code", "Code.exe"),
    "code": ("VS Code", "code", "Code.exe"),
    "ওয়ার্ড": ("Word", "winword", "WINWORD.EXE"),
    "word": ("Word", "winword", "WINWORD.EXE"),
    "microsoft word": ("Word", "winword", "WINWORD.EXE"),
    "এক্সেল": ("Excel", "excel", "EXCEL.EXE"),
    "excel": ("Excel", "excel", "EXCEL.EXE"),
    "পাওয়ারপয়েন্ট": ("PowerPoint", "powerpnt", "POWERPNT.EXE"),
    "powerpoint": ("PowerPoint", "powerpnt", "POWERPNT.EXE"),
    "পেইন্ট": ("Paint", "mspaint", "mspaint.exe"),
    "paint": ("Paint", "mspaint", "mspaint.exe"),
    "ফাইল এক্সপ্লোরার": ("File Explorer", "explorer", "explorer.exe"),
    "file explorer": ("File Explorer", "explorer", "explorer.exe"),
    "explorer": ("File Explorer", "explorer", "explorer.exe"),
    "কমান্ড প্রম্পট": ("Command Prompt", "cmd", "cmd.exe"),
    "command prompt": ("Command Prompt", "cmd", "cmd.exe"),
    "cmd": ("Command Prompt", "cmd", "cmd.exe"),
    "পাওয়ারশেল": ("PowerShell", "powershell", "powershell.exe"),
    "powershell": ("PowerShell", "powershell", "powershell.exe"),
    "সেটিংস": ("Settings", "ms-settings:", "SystemSettings.exe"),
    "settings": ("Settings", "ms-settings:", "SystemSettings.exe"),
    "টাস্ক ম্যানেজার": ("Task Manager", "taskmgr", "Taskmgr.exe"),
    "task manager": ("Task Manager", "taskmgr", "Taskmgr.exe"),
    "স্পটিফাই": ("Spotify", "spotify", "Spotify.exe"),
    "spotify": ("Spotify", "spotify", "Spotify.exe"),
    "ভিএলসি": ("VLC", "vlc", "vlc.exe"),
    "vlc": ("VLC", "vlc", "vlc.exe"),
    "হোয়াটসঅ্যাপ": ("WhatsApp", "whatsapp:", "WhatsApp.exe"),
    "whatsapp": ("WhatsApp", "whatsapp:", "WhatsApp.exe"),
    "টেলিগ্রাম": ("Telegram", "telegram", "Telegram.exe"),
    "telegram": ("Telegram", "telegram", "Telegram.exe"),
    "ডিসকর্ড": ("Discord", "discord", "Discord.exe"),
    "discord": ("Discord", "discord", "Discord.exe"),
    "জুম": ("Zoom", "zoom", "Zoom.exe"),
    "zoom": ("Zoom", "zoom", "Zoom.exe"),
    "ফটোশপ": ("Photoshop", "photoshop", "Photoshop.exe"),
    "photoshop": ("Photoshop", "photoshop", "Photoshop.exe"),
    "obs": ("OBS Studio", "obs64", "obs64.exe"),
    "ক্যামেরা": ("Camera", "microsoft.windows.camera:", "WindowsCamera.exe"),
    "camera": ("Camera", "microsoft.windows.camera:", "WindowsCamera.exe"),
}

SITE_ALIASES: dict[str, tuple[str, str]] = {
    "ইউটিউব": ("YouTube", "https://www.youtube.com"),
    "youtube": ("YouTube", "https://www.youtube.com"),
    "গুগল": ("Google", "https://www.google.com"),
    "google": ("Google", "https://www.google.com"),
    "ফেসবুক": ("Facebook", "https://www.facebook.com"),
    "facebook": ("Facebook", "https://www.facebook.com"),
    "জিমেইল": ("Gmail", "https://mail.google.com"),
    "gmail": ("Gmail", "https://mail.google.com"),
    "গিটহাব": ("GitHub", "https://github.com"),
    "github": ("GitHub", "https://github.com"),
    "চ্যাটজিপিটি": ("ChatGPT", "https://chatgpt.com"),
    "chatgpt": ("ChatGPT", "https://chatgpt.com"),
    "ইনস্টাগ্রাম": ("Instagram", "https://www.instagram.com"),
    "instagram": ("Instagram", "https://www.instagram.com"),
    "টুইটার": ("X (Twitter)", "https://x.com"),
    "twitter": ("X (Twitter)", "https://x.com"),
    "লিংকডইন": ("LinkedIn", "https://www.linkedin.com"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com"),
    "নেটফ্লিক্স": ("Netflix", "https://www.netflix.com"),
    "netflix": ("Netflix", "https://www.netflix.com"),
    "দারাজ": ("Daraz", "https://www.daraz.com.bd"),
    "daraz": ("Daraz", "https://www.daraz.com.bd"),
    "উইকিপিডিয়া": ("Wikipedia", "https://bn.wikipedia.org"),
    "wikipedia": ("Wikipedia", "https://en.wikipedia.org"),
    "রেডিট": ("Reddit", "https://www.reddit.com"),
    "reddit": ("Reddit", "https://www.reddit.com"),
    "প্রথম আলো": ("প্রথম আলো", "https://www.prothomalo.com"),
    "prothom alo": ("প্রথম আলো", "https://www.prothomalo.com"),
    "stackoverflow": ("Stack Overflow", "https://stackoverflow.com"),
}

# location key -> folder under home
LOCATIONS: dict[str, str] = {
    "desktop": "Desktop", "documents": "Documents", "downloads": "Downloads",
    "pictures": "Pictures", "music": "Music", "videos": "Videos", "home": "",
}
_LOCATION_PHRASES: list[tuple[str, str]] = sorted([
    ("ডেস্কটপে", "desktop"), ("ডেস্কটপ", "desktop"), ("desktop", "desktop"),
    ("ডকুমেন্টসে", "documents"), ("ডকুমেন্টে", "documents"),
    ("ডকুমেন্টস", "documents"), ("ডকুমেন্ট", "documents"),
    ("documents", "documents"), ("document", "documents"),
    ("ডাউনলোডসে", "downloads"), ("ডাউনলোডে", "downloads"),
    ("ডাউনলোডস", "downloads"), ("ডাউনলোড", "downloads"),
    ("downloads", "downloads"), ("download", "downloads"),
    ("পিকচারসে", "pictures"), ("পিকচারস", "pictures"),
    ("ছবির ফোল্ডার", "pictures"), ("pictures", "pictures"),
    ("মিউজিক ফোল্ডার", "music"), ("music folder", "music"),
    ("ভিডিও ফোল্ডার", "videos"), ("videos", "videos"),
    ("হোমে", "home"), ("home folder", "home"),
], key=lambda p: -len(p[0]))

# macro -> (keys, Bengali label, consequential)
HOTKEYS: dict[str, tuple[tuple[str, ...], str, bool]] = {
    "copy":       (("ctrl", "c"), "কপি", False),
    "paste":      (("ctrl", "v"), "পেস্ট", False),
    "cut":        (("ctrl", "x"), "কাট", False),
    "save":       (("ctrl", "s"), "সেভ", False),
    "undo":       (("ctrl", "z"), "আনডু", False),
    "redo":       (("ctrl", "y"), "রিডু", False),
    "select_all": (("ctrl", "a"), "সব সিলেক্ট", False),
    "close_window": (("alt", "f4"), "উইন্ডো বন্ধ", True),
    "switch_window": (("alt", "tab"), "উইন্ডো বদলানো", False),
    "new_tab":    (("ctrl", "t"), "নতুন ট্যাব", False),
    "close_tab":  (("ctrl", "w"), "ট্যাব বন্ধ", True),
    "minimize":   (("win", "down"), "উইন্ডো মিনিমাইজ", False),
    "show_desktop": (("win", "d"), "ডেস্কটপ দেখানো", False),
}

KEY_ALIASES: dict[str, str] = {
    "এন্টার": "enter", "enter": "enter", "return": "enter",
    "এসকেপ": "esc", "esc": "esc", "escape": "esc",
    "ট্যাব": "tab", "tab": "tab",
    "স্পেস": "space", "space": "space", "spacebar": "space",
    "ব্যাকস্পেস": "backspace", "backspace": "backspace",
    "ডিলিট": "delete", "delete": "delete", "del": "delete",
    "উপরে": "up", "up": "up", "নিচে": "down", "down": "down",
    "বামে": "left", "left": "left", "ডানে": "right", "right": "right",
    "হোম": "home", "home": "home", "এন্ড": "end", "end": "end",
    "pageup": "pageup", "page up": "pageup",
    "pagedown": "pagedown", "page down": "pagedown",
    **{f"f{i}": f"f{i}" for i in range(1, 13)},
}
_MODIFIERS = {"ctrl", "control", "alt", "shift", "win", "windows", "meta", "cmd"}

# Catastrophic commands refused even after confirmation.
_DENYLIST: list[tuple[re.Pattern, str]] = [
    (re.compile(r"(?i)\bformat\s+[a-z]:"), "ড্রাইভ ফরম্যাট"),
    (re.compile(r"(?i)\b(del|erase)\b[^&|;]*\s/[sq]\b[^&|;]*[a-z]:\\*\*?(\s|$)"), "ড্রাইভের সব ফাইল মোছা"),
    (re.compile(r"(?i)\b(rd|rmdir)\b[^&|;]*\s/s\b[^&|;]*[a-z]:\\*\*?(\s|$)"), "ড্রাইভের সব ফোল্ডার মোছা"),
    (re.compile(r"(?i)\brm\s+(-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r)\s+/(?:\s|\*|$)"), "রুট ডিরেক্টরি মোছা (rm -rf /)"),
    (re.compile(r"(?i)\bdiskpart\b[^&|;]*\bclean\b|^\s*clean\s*$"), "diskpart clean (পুরো ডিস্ক মোছা)"),
    (re.compile(r"(?i)\bbcdedit\b[^&|;]*\bdelete\b"), "বুট কনফিগারেশন মোছা (bcdedit delete)"),
    (re.compile(r"(?i)\bmkfs(\.\w+)?\b"), "ফাইলসিস্টেম ফরম্যাট (mkfs)"),
    (re.compile(r"(?i)\bdd\b[^&|;]*\bof=/dev/"), "ডিস্কে সরাসরি লেখা (dd)"),
    (re.compile(r"(?i)\bvssadmin\b[^&|;]*delete\s+shadows"), "সব শ্যাডো কপি/ব্যাকআপ মোছা"),
    (re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:"), "ফর্ক বোমা"),
]

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_TO_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def _bn_num(n: int) -> str:
    return str(n).translate(_TO_BN_DIGITS)


def _is_windows() -> bool:
    return sys.platform.startswith("win")


def _home() -> Path:
    return Path(os.path.expanduser("~"))


def _optional(module_name: str):
    """Import an optional dependency, or return None if unavailable."""
    try:
        return importlib.import_module(module_name)
    except Exception:
        return None


def _which(name: str):
    return shutil.which(name)


def _windows_only(action_bn: str) -> dict:
    return {"ok": False,
            "message": f"দুঃখিত, {action_bn} শুধু Windows কম্পিউটারে করা যায়; "
                       f"এই কম্পিউটার Windows নয় বলে কিছু করিনি।"}


def _log(action: str, params: dict, confirmed: bool, result: dict) -> None:
    try:
        line = json.dumps({
            "time": datetime.now().isoformat(timespec="seconds"),
            "action": action,
            "params": params,
            "confirmed": bool(confirmed),
            "ok": bool(result.get("ok")),
            "blocked": bool(result.get("blocked", False)),
            "message": str(result.get("message", ""))[:300],
        }, ensure_ascii=False)
        with open(LOG_FILENAME, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass  # logging must never break the action itself


def _make(action: str, params: dict, description_bn: str,
          consequential: bool | None = None) -> dict:
    if consequential is None:
        consequential = ACTIONS[action]["consequential"]
    return {"action": action, "params": params,
            "description_bn": description_bn, "consequential": bool(consequential)}


def _clean_name(name: str) -> str:
    name = name.strip().strip("\"'“”‘’").strip()
    name = re.sub(r"^(আমার|the|a|an)\s+", "", name)
    name = re.sub(r"\s+(ফাইলটা|ফাইলটি|ফোল্ডারটা|ফোল্ডারটি|টা|টি)$", "", name)
    name = re.sub(r"^(ফাইল|ফোল্ডার|file|folder)\s+", "", name)
    return name.strip(" ।.,")


def _extract_location(t: str) -> tuple[str | None, str]:
    """Pull a known location phrase out of *t*; return (key, remainder)."""
    for phrase, key in _LOCATION_PHRASES:
        m = re.search(r"(?:^|\s)" + re.escape(phrase) + r"(?:-এ|-তে|তে|এ)?(?=\s|$)", t)
        if m:
            rest = (t[:m.start()] + " " + t[m.end():])
            rest = re.sub(r"\s+", " ", rest).strip()
            rest = re.sub(r"^(থেকে|তে|এ)\s+", "", rest)
            rest = re.sub(r"\s+(থেকে|তে|এ)$", "", rest)
            return key, rest
    return None, t


def _resolve_path(name: str, location: str | None = None) -> Path:
    """Resolve a spoken file/folder name to a concrete path."""
    name = _clean_name(name)
    loc_key = name.lower() if name.lower() in LOCATIONS else None
    if loc_key is None:  # Bangla location name, e.g. ডেস্কটপ
        loc_key = next((k for phrase, k in _LOCATION_PHRASES
                        if phrase == name), None)
    if loc_key is not None:
        folder = LOCATIONS[loc_key]
        return _home() / folder if folder else _home()
    p = Path(os.path.expandvars(os.path.expanduser(name)))
    if p.is_absolute():
        return p
    if location:
        folder = LOCATIONS.get(location, "")
        return (_home() / folder / name) if folder else (_home() / name)
    # Bare name: prefer an existing match in the usual user folders.
    for folder in ("", "Desktop", "Documents", "Downloads", "Pictures"):
        cand = (_home() / folder / name) if folder else (_home() / name)
        if cand.exists():
            return cand
    return _home() / name


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


def _delete_guard(path: Path) -> str | None:
    """Return a Bengali refusal reason, or None if deletion may proceed."""
    home = _home()
    try:
        resolved = path.resolve()
    except OSError:
        resolved = Path(os.path.abspath(str(path)))
    if resolved.parent == resolved:
        return "ড্রাইভের রুট ডিলিট করা যাবে না।"
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
    if windir and _is_within(resolved, Path(windir)):
        return "Windows সিস্টেম ফোল্ডারের কিছু ডিলিট করা যাবে না।"
    if resolved == home.resolve():
        return "তোমার পুরো হোম ফোল্ডার ডিলিট করা যাবে না।"
    if not _is_within(resolved, home):
        return ("নিরাপত্তার জন্য হোম ফোল্ডারের বাইরের কিছু আমি ডিলিট করি না "
                f"({resolved})। দরকার হলে নিজে হাতে মুছো।")
    if resolved.parent == home.resolve() and resolved.name in (
            "Desktop", "Documents", "Downloads", "Pictures", "Music",
            "Videos", "AppData"):
        return f"{resolved.name} ফোল্ডারটা পুরোপুরি ডিলিট করা যাবে না।"
    return None


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
_MAX_WORDS = 14  # longer utterances are chat, not commands (explicit
                 # type/run/search prefixes are exempt)


def parse_pc_command(text: str) -> dict | None:
    """Parse a short Bangla/English utterance into a PC command dict.

    Returns ``{action, params, description_bn, consequential}`` or None
    when the text is not (confidently) a PC command -- chat, questions
    ("কম্পিউটার বন্ধ করতে পারো?"), and long sentences return None.
    """
    if not text or not isinstance(text, str):
        return None
    original = re.sub(r"\s+", " ", text).strip()
    if not original:
        return None
    # Matching copy: lowercased, Bangla digits -> ASCII, trailing
    # sentence punctuation removed (kept in `original` for exact text).
    t = original.lower().translate(_BN_DIGITS).strip(" ।.!")

    # -- explicit-prefix commands (exact text preserved, any length) -----
    m = re.match(r"(?i)(?:কমান্ড চালাও|command chalao|run command|কমান্ড)\s*[:：]\s*(.+)$", original) \
        or re.match(r"(?i)(?:কমান্ড চালাও|command chalao|run command)\s+(.+)$", original)
    if m:
        command = m.group(1).strip()
        return _make("run_command", {"command": command},
                     f"এই কমান্ডটা চালাবো: {command}")
    m = re.match(r"(?i)(?:ক্লিপবোর্ডে (?:লেখো|কপি করো|রাখো)|copy to clipboard)\s*[:：]?\s*(.+)$", original)
    if m:
        value = m.group(1).strip()
        return _make("clipboard_write", {"text": value},
                     f"ক্লিপবোর্ডে এই লেখাটা রাখবো: {value}")
    m = re.match(r"(?i)(?:টাইপ করো|টাইপ কর|type|লিখে দাও)\s*[:：]?\s*(.+)$", original)
    if m:
        value = m.group(1).strip()
        return _make("type_text", {"text": value},
                     f"সামনের অ্যাপে টাইপ করবো: {value}")

    # -- safe queries (may be phrased as questions) -----------------------
    if len(t.split()) <= 8 and re.search(
            r"ক্লিপবোর্ড\s*(পড়ো|দেখাও|কী আছে|কি আছে)|clipboard\s*(read|show)|"
            r"what'?s in (the )?clipboard", t):
        return _make("clipboard_read", {}, "ক্লিপবোর্ডে কী আছে পড়ে শোনাবো")
    if len(t.split()) <= 8 and re.search(
            r"ব্যাটারি|র‌্যাম|মেমোরি কত|ডিস্ক কত|সিস্টেম তথ্য|"
            r"\b(battery|ram|cpu|system info|storage)\b", t):
        return _make("system_info", {},
                     "ব্যাটারি, CPU, RAM আর ডিস্কের তথ্য বলবো")

    # -- conservative chat guards -----------------------------------------
    if "?" in original or re.search(
            r"পারো|পারবে|কীভাবে|কিভাবে|how to|can you|could you", t):
        return None
    if len(t.split()) > _MAX_WORDS:
        return None

    # -- cancel shutdown (before shutdown itself) -------------------------
    if re.search(r"(শাটডাউন|shutdown|রিস্টার্ট|restart)\s*বাতিল|cancel\s+(shutdown|restart)|"
                 r"^বাতিল( করো)?$", t):
        return _make("cancel_shutdown", {},
                     "চলমান শাটডাউন/রিস্টার্ট countdown বাতিল করবো")

    # -- power -------------------------------------------------------------
    if re.search(r"কম্পিউটার বন্ধ|পিসি বন্ধ|শাটডাউন|shutdown|shut down|"
                 r"computer bondho|pc bondho|বন্ধ করো কম্পিউটার", t):
        return _make("shutdown", {},
                     "কম্পিউটার বন্ধ করবো — ১৫ সেকেন্ড countdown থাকবে, "
                     "এর মধ্যে 'শাটডাউন বাতিল করো' বললে বাতিল হয়ে যাবে")
    if re.search(r"রিস্টার্ট|restart|reboot|কম্পিউটার আবার চালু", t):
        return _make("restart", {},
                     "কম্পিউটার রিস্টার্ট করবো — ১৫ সেকেন্ড countdown থাকবে, "
                     "এর মধ্যে 'শাটডাউন বাতিল করো' বললে বাতিল হয়ে যাবে")
    if re.search(r"স্লিপ মোড|sleep mode|^sleep$|কম্পিউটার ঘুম|পিসি ঘুম|ঘুম পাড়াও", t):
        return _make("sleep", {}, "কম্পিউটার স্লিপ মোডে পাঠাবো")
    if re.search(r"(?:^|\s)(লক|lock)(?:\s|$|করো)|স্ক্রিন লক|screen lock", t):
        return _make("lock", {}, "কম্পিউটার লক করবো")

    # -- screenshot / recycle bin / wifi ----------------------------------
    if re.search(r"স্ক্রিনশট|screenshot|screen shot|স্ক্রিনের ছবি", t):
        return _make("screenshot", {},
                     "স্ক্রিনশট নিয়ে Pictures/Ayesha ফোল্ডারে সেভ করবো")
    if re.search(r"রিসাইকেল বিন খালি|empty (the )?recycle|recycle bin খালি", t):
        return _make("empty_recycle_bin", {},
                     "রিসাইকেল বিন খালি করবো — ভেতরের সবকিছু চিরতরে মুছে যাবে")
    if re.search(r"ওয়াইফাই|wifi|wi-fi", t):
        if re.search(r"চালু|on\b|খোলো", t):
            return _make("wifi_on", {}, "ওয়াইফাই চালু করবো")
        if re.search(r"বন্ধ|off\b", t):
            return _make("wifi_off", {}, "ওয়াইফাই বন্ধ করবো — ইন্টারনেট কেটে যাবে")

    # -- volume / brightness ----------------------------------------------
    m = re.search(r"(?:ভলিউম|volume|শব্দ|আওয়াজ)\s*(?:set\s*)?(?:to\s*)?(\d{1,3})\s*%?", t) \
        or re.search(r"set volume to\s*(\d{1,3})", t)
    if m and re.search(r"ভলিউম|volume|শব্দ|আওয়াজ", t):
        level = max(0, min(100, int(m.group(1))))
        return _make("volume_set", {"level": level},
                     f"ভলিউম {_bn_num(level)} করবো")
    if re.search(r"আনমিউট|unmute", t):
        return _make("mute", {"unmute": True}, "শব্দ আবার চালু করবো (unmute)")
    if re.search(r"মিউট|mute", t):
        return _make("mute", {}, "শব্দ বন্ধ করবো (mute)")
    if re.search(r"(ভলিউম|volume|শব্দ|আওয়াজ).*(বাড়াও|বাড়া|up|barao|জোরে)|volume up", t):
        return _make("volume_up", {}, "ভলিউম বাড়াবো")
    if re.search(r"(ভলিউম|volume|শব্দ|আওয়াজ).*(কমাও|কমা|down|komao|আস্তে)|volume down", t):
        return _make("volume_down", {}, "ভলিউম কমাবো")
    m = re.search(r"(?:ব্রাইটনেস|brightness)\s*(?:set\s*)?(?:to\s*)?(\d{1,3})\s*%?", t)
    if m:
        level = max(0, min(100, int(m.group(1))))
        return _make("brightness_set", {"level": level},
                     f"ব্রাইটনেস {_bn_num(level)} করবো")
    if re.search(r"(ব্রাইটনেস|brightness|স্ক্রিনের আলো).*(বাড়াও|বাড়া|up|barao)", t):
        return _make("brightness_up", {}, "ব্রাইটনেস বাড়াবো")
    if re.search(r"(ব্রাইটনেস|brightness|স্ক্রিনের আলো).*(কমাও|কমা|down|komao)", t):
        return _make("brightness_down", {}, "ব্রাইটনেস কমাবো")

    # -- media keys / play --------------------------------------------------
    if re.search(r"পরের গান|next (song|track)|পরের ট্র্যাক", t):
        return _make("play_media", {"mode": "next"}, "পরের গানে যাবো")
    if re.search(r"আগের গান|previous (song|track)|prev (song|track)", t):
        return _make("play_media", {"mode": "prev"}, "আগের গানে ফিরবো")
    if re.search(r"গান থামাও|পজ করো|pause|গান বন্ধ করো|play ?pause", t) or re.fullmatch(r"গান চালু করো", t):
        return _make("play_media", {"mode": "play_pause"},
                     "গান/ভিডিও play-pause করবো")
    # v2.7.2: "গান বাজাও/শোনাও" ধরনের সব রূপই সরাসরি play —
    # আগে এগুলো কোনো parser-এই ধরত না, শুধু YouTube খুলত।
    _play_verb = r"(?:চালাও|চালু করো|বাজাও|বাজিয়ে দাও|শোনাও|লাগাও|play করো)"
    m = re.match(r"(?:ইউটিউবে|youtube-এ|youtube এ)\s+(.+?)\s*(?:" + _play_verb + r"|খুঁজো|দেখাও|সার্চ করো)$", t) \
        or re.match(r"(?:একটা\s+)?(?:গান|মিউজিক|song|music)\s+" + _play_verb + r"\s+(.+)$", t) \
        or re.match(r"play\s+(?:a\s+|the\s+)?(.+?)(?:\s+on youtube)?$", t) \
        or re.match(r"(?:একটা\s+)?(.+?)\s+গান(?:টা)?\s+" + _play_verb + r"$", t) \
        or re.match(r"(.+?)\s+" + _play_verb + r"\s+গান(?:টা)?$", t)
    if m:
        query = _clean_name(m.group(1))
        if query.lower() in ("song", "music", "গান", "মিউজিক", "একটা"):
            query = "বাংলা জনপ্রিয় গান"
        elif not re.search(r"গান|song|music", query, re.I):
            query = query + " গান"
        return _make("play_media", {"mode": "youtube_search", "query": query},
                     f"ইউটিউবে '{query}' সরাসরি চালাবো")
    if re.fullmatch(r"(?:একটা\s+)?(?:গান|মিউজিক|song|music)\s+" + _play_verb, t) \
            or re.fullmatch(r"play\s+(?:a\s+)?(?:song|music)", t):
        return _make("play_media",
                     {"mode": "youtube_search",
                      "query": "বাংলা জনপ্রিয় গান"},
                     "ইউটিউবে বাংলা গান সরাসরি চালাবো")

    # -- mouse --------------------------------------------------------------
    if re.search(r"ডাবল ক্লিক|double click", t):
        return _make("mouse_click", {"button": "left", "clicks": 2},
                     "মাউস দিয়ে ডাবল ক্লিক করবো")
    if re.search(r"রাইট ক্লিক|right click", t):
        return _make("mouse_click", {"button": "right", "clicks": 1},
                     "মাউস দিয়ে রাইট ক্লিক করবো")
    if re.match(r"^(ক্লিক করো|click|মাউস ক্লিক করো)$", t):
        return _make("mouse_click", {"button": "left", "clicks": 1},
                     "মাউস দিয়ে ক্লিক করবো")
    m = re.search(r"মাউস\s+(মাঝখানে|কেন্দ্রে|উপরে বামে|উপরে ডানে|নিচে বামে|নিচে ডানে)|"
                  r"mouse\s+(?:to\s+)?(center|centre|top left|top right|bottom left|bottom right)", t)
    if m:
        pos_bn = {"মাঝখানে": "center", "কেন্দ্রে": "center",
                  "উপরে বামে": "top_left", "উপরে ডানে": "top_right",
                  "নিচে বামে": "bottom_left", "নিচে ডানে": "bottom_right"}
        raw = m.group(1) or m.group(2)
        position = pos_bn.get(raw, raw.replace(" ", "_").replace("centre", "center"))
        return _make("mouse_move", {"position": position},
                     "মাউস কার্সর সরাবো")

    # -- hotkey macros (exact-ish, before file copy etc.) -------------------
    macro_patterns = [
        (r"^(কপি করো|copy)$", "copy"), (r"^(পেস্ট করো|paste)$", "paste"),
        (r"^(কাট করো|cut)$", "cut"), (r"^(সেভ করো|save|সংরক্ষণ করো)$", "save"),
        (r"^(আনডু করো|আনডু|undo)$", "undo"), (r"^(রিডু করো|রিডু|redo)$", "redo"),
        (r"^(সব সিলেক্ট করো|select all)$", "select_all"),
        (r"^(উইন্ডো বন্ধ করো|close window)$", "close_window"),
        (r"^(উইন্ডো বদলাও|switch window)$", "switch_window"),
        (r"^(নতুন ট্যাব খোলো|নতুন ট্যাব|new tab)$", "new_tab"),
        (r"^(ট্যাব বন্ধ করো|close tab)$", "close_tab"),
        (r"^(মিনিমাইজ করো|minimize)$", "minimize"),
        (r"^(ডেস্কটপ দেখাও|show desktop)$", "show_desktop"),
    ]
    for pattern, macro in macro_patterns:
        if re.match(pattern, t):
            _keys, label, consequential = HOTKEYS[macro]
            return _make("hotkey", {"macro": macro},
                         f"{label} করবো", consequential=consequential)

    # -- press key ------------------------------------------------------------
    m = re.match(r"^(ctrl|control|alt|shift|win|windows)\s*\+\s*([a-z0-9]+)$", t) \
        or re.match(r"^press\s+(.+)$", t) \
        or re.match(r"^(.+?)\s+(?:কী\s+)?(?:চাপো|দাও)$", t)
    if m:
        combo = "+".join(g for g in m.groups() if g).replace(" ", "+")
        parts = [p.strip() for p in combo.split("+")]
        keys = []
        valid = True
        for part in parts:
            if part in _MODIFIERS:
                keys.append("win" if part in ("windows", "meta", "cmd") else
                            "ctrl" if part == "control" else part)
            elif part in KEY_ALIASES:
                keys.append(KEY_ALIASES[part])
            elif len(part) == 1 and part.isalnum():
                keys.append(part)
            else:
                valid = False
        if valid and keys:
            consequential = keys == ["alt", "f4"]
            return _make("press_key", {"keys": keys},
                         f"{'+'.join(keys)} কী চাপবো",
                         consequential=consequential)

    # -- search ---------------------------------------------------------------
    m = re.match(r"(?:ফাইল খুঁজো|ফাইল খোঁজো|ফাইল সার্চ করো)\s+(.+)$", t) \
        or re.match(r"(.+?)\s+ফাইল\s+(?:খুঁজো|খোঁজো)$", t) \
        or re.match(r"(?:search|find)\s+files?\s+(?:for\s+)?(.+)$", t)
    if m:
        query = _clean_name(m.group(1))
        return _make("search_files", {"query": query},
                     f"'{query}' নামের ফাইল খুঁজবো")
    m = re.match(r"(?:গুগলে|ওয়েবে|ইন্টারনেটে)\s+(?:খুঁজো|খোঁজো|সার্চ করো)\s+(.+)$", t) \
        or re.match(r"(?:search web|web search|google|গুগল সার্চ করো|সার্চ করো)\s+(.+)$", t)
    if m:
        query = _clean_name(m.group(1))
        return _make("search_web", {"query": query},
                     f"ওয়েবে '{query}' সার্চ করবো")

    # -- file / folder operations ---------------------------------------------
    location, rest = _extract_location(t)

    m = re.match(r"(?:নতুন\s+)?ফোল্ডার\s+(?:বানাও|তৈরি করো)\s+(.+)$", rest) \
        or re.match(r"(.+?)\s+নামে\s+(?:নতুন\s+)?ফোল্ডার\s+(?:বানাও|তৈরি করো)$", rest) \
        or re.match(r"create\s+(?:a\s+)?folder\s+(.+)$", rest)
    if m:
        name = _clean_name(m.group(1))
        loc = location or "desktop"
        return _make("create_folder", {"name": name, "location": loc},
                     f"{LOCATIONS[loc] or 'হোম'}-এ '{name}' নামে নতুন ফোল্ডার বানাবো")
    m = re.match(r"(?:নতুন\s+)?ফাইল\s+(?:বানাও|তৈরি করো)\s+(.+)$", rest) \
        or re.match(r"(.+?)\s+নামে\s+(?:নতুন\s+)?ফাইল\s+(?:বানাও|তৈরি করো)$", rest) \
        or re.match(r"create\s+(?:a\s+)?file\s+(.+)$", rest)
    if m:
        name = _clean_name(m.group(1))
        loc = location or "desktop"
        return _make("create_file", {"name": name, "location": loc},
                     f"{LOCATIONS[loc] or 'হোম'}-এ '{name}' নামে নতুন ফাইল বানাবো")

    m = re.match(r"rename\s+(.+?)\s+to\s+(.+)$", t) \
        or re.match(r"(.+?)\s+রিনেম\s+করো\s+(.+)$", t) \
        or re.match(r"(.+?)(?:-এর|\s+এর)?\s+নাম\s+বদলে\s+(.+?)\s+করো$", t)
    if m:
        source, new_name = _clean_name(m.group(1)), _clean_name(m.group(2))
        return _make("rename", {"source": source, "new_name": new_name},
                     f"'{source}'-এর নাম বদলে '{new_name}' করবো")

    m = re.match(r"move\s+(.+?)\s+to\s+(.+)$", t) \
        or re.match(r"(.+?)\s+মুভ\s+করো\s+(.+)$", t)
    if m:
        source, dest = _clean_name(m.group(1)), _clean_name(m.group(2))
        return _make("move", {"source": source, "destination": dest},
                     f"'{source}' সরিয়ে '{dest}'-এ নেবো")
    if location and re.search(r"\s(সরাও|নিয়ে যাও)$", rest):
        source = _clean_name(re.sub(r"\s(সরাও|নিয়ে যাও)$", "", rest))
        dest = LOCATIONS[location] or "home"
        return _make("move", {"source": source, "destination": dest},
                     f"'{source}' সরিয়ে {dest}-এ নেবো")

    m = re.match(r"copy\s+(.+?)\s+to\s+(.+)$", t) \
        or re.match(r"(.+?)\s+কপি\s+করো\s+(.+)$", t)
    if m:
        source, dest = _clean_name(m.group(1)), _clean_name(m.group(2))
        dest = re.sub(r"(তে|এ)$", "", dest).strip()
        return _make("copy", {"source": source, "destination": dest},
                     f"'{source}' কপি করে '{dest}'-এ রাখবো")

    m = re.match(r"(?:ডিলিট করো|মুছে ফেলো)\s+(.+)$", rest) \
        or re.match(r"delete\s+(.+)$", rest) \
        or re.match(r"(.+?)\s+(?:ডিলিট করো|মুছে ফেলো|delete করো)$", rest)
    if m:
        name = _clean_name(re.sub(r"^থেকে\s+", "", m.group(1)))
        params = {"name": name}
        if location:
            params["location"] = location
        where = f" {LOCATIONS[location]} থেকে" if location else ""
        return _make("delete", params, f"'{name}'{where} ডিলিট করবো")

    m = re.match(r"ফোল্ডার\s+খোলো\s+(.+)$", rest) \
        or re.match(r"open\s+(.+?)\s+folder$", rest) \
        or (re.match(r"(.+?)\s+ফোল্ডার\s+খোলো$", rest))
    if m:
        name = _clean_name(m.group(1))
        return _make("open_folder", {"name": name, "location": location},
                     f"'{name}' ফোল্ডার খুলবো")
    if location and re.match(r"^(ফোল্ডার\s+)?(খোলো|খুলো|open)$", rest):
        folder = LOCATIONS[location] or "হোম"
        return _make("open_folder", {"name": folder, "location": None},
                     f"{folder} ফোল্ডার খুলবো")
    m = re.match(r"ফাইল\s+খোলো\s+(.+)$", rest) \
        or re.match(r"open\s+file\s+(.+)$", rest) \
        or re.match(r"(.+?)\s+ফাইলটা?\s+খোলো$", rest)
    if m:
        name = _clean_name(m.group(1))
        return _make("open_file", {"name": name, "location": location},
                     f"'{name}' ফাইল খুলবো")

    # -- close app --------------------------------------------------------------
    m = re.match(r"(.+?)\s+(?:বন্ধ করো|bondho koro|close করো)$", t) \
        or re.match(r"close\s+(.+)$", t)
    if m:
        target = _clean_name(m.group(1))
        if target in APP_ALIASES:
            display = APP_ALIASES[target][0]
            return _make("close_app", {"app": target},
                         f"{display} বন্ধ করবো — সেভ না করা কাজ হারাতে পারে")
        if re.fullmatch(r"[a-z0-9 ._-]+", target):  # any named (Latin) app
            return _make("close_app", {"app": target},
                         f"{target} বন্ধ করবো — সেভ না করা কাজ হারাতে পারে")
        return None  # unknown Bangla noun + বন্ধ করো: probably chat

    # -- open app / website -------------------------------------------------------
    m = re.match(r"(.+?)\s+(?:খোলো|খুলো|চালু করো|kholo)$", t) \
        or re.match(r"(?:open|launch|start)\s+(.+)$", t)
    if m:
        target = _clean_name(m.group(1))
        target = re.sub(r"\s+(অ্যাপটা|অ্যাপ|app|ওয়েবসাইটটা|ওয়েবসাইট|website)$", "", target)
        if target in SITE_ALIASES:
            display, url = SITE_ALIASES[target]
            return _make("open_website", {"site": display, "url": url},
                         f"{display} ওয়েবসাইট খুলবো")
        if re.fullmatch(r"(?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)+(?:/\S*)?", target):
            url = target if target.startswith("http") else "https://" + target
            return _make("open_website", {"site": target, "url": url},
                         f"{target} ওয়েবসাইট খুলবো")
        loc_key, _ = _extract_location(target)
        if loc_key and target in [p for p, _k in _LOCATION_PHRASES]:
            folder = LOCATIONS[loc_key] or "হোম"
            return _make("open_folder", {"name": folder, "location": None},
                         f"{folder} ফোল্ডার খুলবো")
        if target in APP_ALIASES:
            display = APP_ALIASES[target][0]
            return _make("open_app", {"app": target}, f"{display} খুলবো")
        if re.fullmatch(r"[a-z0-9 ._-]+", target):  # any named (Latin) app
            return _make("open_app", {"app": target}, f"{target} অ্যাপ খুলবো")
        return None  # unknown Bangla noun + খোলো: probably chat

    # -- bare domain ---------------------------------------------------------------
    if re.fullmatch(r"(?:www\.)?[\w-]+\.(?:com|net|org|io|bd|co|edu|gov|info|me|app)(?:/\S*)?", t):
        return _make("open_website", {"site": t, "url": "https://" + t},
                     f"{t} ওয়েবসাইট খুলবো")
    return None


# ---------------------------------------------------------------------------
# Execution helpers
# ---------------------------------------------------------------------------
def _powershell(script: str, timeout: int = 20) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-Command", script],
        capture_output=True, text=True, timeout=timeout)


def _send_keys_windows(codes: list[int]) -> None:
    """Send multimedia/volume virtual keys via WScript.Shell SendKeys."""
    presses = "".join(
        f"$w.SendKeys([char]{code});" for code in codes)
    _powershell(f"$w = New-Object -ComObject WScript.Shell; {presses}")


def _open_path(path: Path) -> dict:
    if not path.exists():
        return {"ok": False, "message": f"'{path}' খুঁজে পাইনি।"}
    try:
        if _is_windows():
            os.startfile(str(path))  # noqa: S606 - user's own file/folder
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        elif _which("xdg-open"):
            subprocess.Popen(["xdg-open", str(path)])
        else:
            return {"ok": False,
                    "message": f"এই সিস্টেমে ফাইল খোলার উপায় পাইনি; পথটা হলো: {path}"}
    except Exception as exc:
        return {"ok": False, "message": f"খুলতে পারিনি: {exc}"}
    return {"ok": True, "message": f"খুলেছি: {path}"}


def _open_url(url: str, label_bn: str) -> dict:
    try:
        opened = webbrowser.open(url)
    except Exception:
        opened = False
    if opened:
        return {"ok": True, "message": f"{label_bn} খুলেছি।"}
    return {"ok": False,
            "message": f"ব্রাউজার খুলতে পারিনি; লিংকটা হলো: {url}"}


def _pyautogui():
    return _optional("pyautogui")


def _no_pyautogui(what_bn: str) -> dict:
    return {"ok": False,
            "message": f"{what_bn} করতে pyautogui লাগবে, যেটা এখন ইনস্টল নেই। "
                       f"'pip install pyautogui' দিলে পারবো।"}


# ---------------------------------------------------------------------------
# Handlers: each takes params dict, returns result dict.
# ---------------------------------------------------------------------------
def _h_open_app(p: dict) -> dict:
    app = str(p.get("app", "")).strip().lower()
    display, target, _proc = APP_ALIASES.get(app, (app, app, app + ".exe"))
    if _is_windows():
        try:
            subprocess.Popen(["cmd", "/c", "start", "", target], shell=False)
        except Exception as exc:
            return {"ok": False, "message": f"{display} খুলতে পারিনি: {exc}"}
        return {"ok": True, "message": f"{display} খুলছি।"}
    exe = _which(target.split(":")[0])
    if exe:
        subprocess.Popen([exe])
        return {"ok": True, "message": f"{display} খুলছি।"}
    return {"ok": False,
            "message": f"এই কম্পিউটারে {display} খুঁজে পাইনি (Windows অ্যাপ হলে "
                       f"শুধু Windows-এই খুলবে)।"}


def _h_close_app(p: dict) -> dict:
    app = str(p.get("app", "")).strip().lower()
    display, _target, proc = APP_ALIASES.get(
        app, (app, app, app if app.endswith(".exe") else app + ".exe"))
    if not _is_windows():
        return _windows_only(f"{display} বন্ধ করা")
    try:
        result = subprocess.run(["taskkill", "/IM", proc],
                                capture_output=True, text=True, timeout=20)
        if result.returncode != 0:  # confirmed already: force-close
            result = subprocess.run(["taskkill", "/F", "/IM", proc],
                                    capture_output=True, text=True, timeout=20)
    except Exception as exc:
        return {"ok": False, "message": f"{display} বন্ধ করতে পারিনি: {exc}"}
    if result.returncode == 0:
        return {"ok": True, "message": f"{display} বন্ধ করেছি।"}
    return {"ok": False,
            "message": f"{display} বন্ধ করতে পারিনি — হয়তো চলছেই না, "
                       f"বা নামটা মেলেনি ({proc})।"}


def _h_open_website(p: dict) -> dict:
    return _open_url(str(p.get("url", "")), str(p.get("site", "ওয়েবসাইট")))


def _h_open_file(p: dict) -> dict:
    return _open_path(_resolve_path(str(p.get("name", "")), p.get("location")))


def _h_open_folder(p: dict) -> dict:
    return _open_path(_resolve_path(str(p.get("name", "")), p.get("location")))


def _h_create_folder(p: dict) -> dict:
    path = _resolve_path(str(p.get("name", "")), p.get("location") or "desktop")
    if path.exists():
        return {"ok": False, "message": f"'{path}' আগেই আছে।"}
    try:
        path.mkdir(parents=True)
    except Exception as exc:
        return {"ok": False, "message": f"ফোল্ডার বানাতে পারিনি: {exc}"}
    return {"ok": True, "message": f"ফোল্ডার বানিয়েছি: {path}"}


def _h_create_file(p: dict) -> dict:
    path = _resolve_path(str(p.get("name", "")), p.get("location") or "desktop")
    if path.exists():
        return {"ok": False, "message": f"'{path}' আগেই আছে, ওভাররাইট করিনি।"}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    except Exception as exc:
        return {"ok": False, "message": f"ফাইল বানাতে পারিনি: {exc}"}
    return {"ok": True, "message": f"ফাইল বানিয়েছি: {path}"}


def _dest_path(source: Path, destination: str) -> Path:
    dest = _resolve_path(destination)
    is_location = destination.strip().lower() in LOCATIONS or \
        destination.strip() in [p for p, _k in _LOCATION_PHRASES]
    if dest.is_dir() or is_location:
        return dest / source.name
    return dest


def _h_rename(p: dict) -> dict:
    source = _resolve_path(str(p.get("source", "")))
    new_name = _clean_name(str(p.get("new_name", "")))
    if not source.exists():
        return {"ok": False, "message": f"'{source}' খুঁজে পাইনি।"}
    if not new_name or "/" in new_name or "\\" in new_name:
        return {"ok": False, "message": "নতুন নামটা ঠিকমতো বুঝিনি।"}
    dest = source.parent / new_name
    if dest.exists():
        return {"ok": False, "message": f"'{dest}' আগেই আছে, নাম বদলাইনি।"}
    try:
        source.rename(dest)
    except Exception as exc:
        return {"ok": False, "message": f"নাম বদলাতে পারিনি: {exc}"}
    return {"ok": True, "message": f"নাম বদলেছি: {dest}"}


def _h_move(p: dict) -> dict:
    source = _resolve_path(str(p.get("source", "")))
    if not source.exists():
        return {"ok": False, "message": f"'{source}' খুঁজে পাইনি।"}
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
    if source.parent == source or (windir and _is_within(source, Path(windir))):
        return {"ok": False, "message": "সিস্টেমের জিনিস সরানো যাবে না।"}
    dest = _dest_path(source, str(p.get("destination", "")))
    if dest.exists():
        return {"ok": False, "message": f"'{dest}' আগেই আছে, সরাইনি।"}
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(dest))
    except Exception as exc:
        return {"ok": False, "message": f"সরাতে পারিনি: {exc}"}
    return {"ok": True, "message": f"সরিয়েছি: {dest}"}


def _h_copy(p: dict) -> dict:
    source = _resolve_path(str(p.get("source", "")))
    if not source.exists():
        return {"ok": False, "message": f"'{source}' খুঁজে পাইনি।"}
    dest = _dest_path(source, str(p.get("destination", "")))
    if dest.exists():
        return {"ok": False, "message": f"'{dest}' আগেই আছে, ওভাররাইট করিনি।"}
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(str(source), str(dest))
        else:
            shutil.copy2(str(source), str(dest))
    except Exception as exc:
        return {"ok": False, "message": f"কপি করতে পারিনি: {exc}"}
    return {"ok": True, "message": f"কপি করেছি: {dest}"}


def _h_delete(p: dict) -> dict:
    raw = str(p.get("name", "")).strip()
    # A Windows drive/UNC path is never inside this home on POSIX, and a
    # path through a Windows system directory is refused everywhere.
    if re.match(r"(?i)^([a-z]:[\\/]windows([\\/]|$)|windows[\\/])", raw) or \
            (not _is_windows() and re.match(r"(?i)^([a-z]:[\\/]|\\\\)", raw)):
        return {"ok": False, "blocked": True,
                "message": "Windows সিস্টেম ফোল্ডারের কিছু ডিলিট করা যাবে না।"}
    path = _resolve_path(raw, p.get("location"))
    refusal = _delete_guard(path)
    if refusal:
        return {"ok": False, "blocked": True, "message": refusal}
    if not path.exists():
        return {"ok": False, "message": f"'{path}' খুঁজে পাইনি, ডিলিট করার কিছু নেই।"}
    try:
        if path.is_dir():
            shutil.rmtree(str(path))
        else:
            path.unlink()
    except Exception as exc:
        return {"ok": False, "message": f"ডিলিট করতে পারিনি: {exc}"}
    return {"ok": True, "message": f"ডিলিট করেছি: {path}"}


# Volume virtual-key codes: mute 173, down 174, up 175.
def _volume_keys(codes: list[int], done_bn: str) -> dict:
    if _is_windows():
        try:
            _send_keys_windows(codes)
        except Exception as exc:
            return {"ok": False, "message": f"ভলিউম বদলাতে পারিনি: {exc}"}
        return {"ok": True, "message": done_bn}
    if _which("pactl"):
        try:
            for code in codes:
                arg = {173: "toggle", 174: "-5%", 175: "+5%"}[code]
                what = "set-sink-mute" if code == 173 else "set-sink-volume"
                subprocess.run(["pactl", what, "@DEFAULT_SINK@", arg],
                               capture_output=True, timeout=10)
        except Exception as exc:
            return {"ok": False, "message": f"ভলিউম বদলাতে পারিনি: {exc}"}
        return {"ok": True, "message": done_bn}
    return {"ok": False,
            "message": "এই কম্পিউটারে ভলিউম বদলানোর উপায় পাইনি "
                       "(Windows-এ এটা কাজ করবে)।"}


def _h_volume_up(p: dict) -> dict:
    return _volume_keys([175, 175], "ভলিউম বাড়িয়েছি।")


def _h_volume_down(p: dict) -> dict:
    return _volume_keys([174, 174], "ভলিউম কমিয়েছি।")


def _h_mute(p: dict) -> dict:
    # SendKeys mute key toggles; unmute is the same key.
    return _volume_keys([173], "শব্দ চালু করেছি।" if p.get("unmute")
                        else "শব্দ বন্ধ করেছি (mute)।")


def _h_volume_set(p: dict) -> dict:
    level = max(0, min(100, int(p.get("level", 50))))
    pycaw = _optional("pycaw.pycaw")
    if _is_windows() and pycaw is not None:
        try:
            from comtypes import CLSCTX_ALL  # type: ignore
            devices = pycaw.AudioUtilities.GetSpeakers()
            interface = devices.Activate(
                pycaw.IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = interface.QueryInterface(pycaw.IAudioEndpointVolume)
            volume.SetMasterVolumeLevelScalar(level / 100.0, None)
            return {"ok": True, "message": f"ভলিউম {_bn_num(level)} করেছি।"}
        except Exception:
            pass  # fall through to key presses
    if _is_windows():
        # Approximate: 50 downs reach 0, each up press is ~2%.
        codes = [174] * 50 + [175] * round(level / 2)
        result = _volume_keys(codes, f"ভলিউম প্রায় {_bn_num(level)} করেছি।")
        return result
    if _which("pactl"):
        try:
            subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@",
                            f"{level}%"], capture_output=True, timeout=10)
            return {"ok": True, "message": f"ভলিউম {_bn_num(level)} করেছি।"}
        except Exception as exc:
            return {"ok": False, "message": f"ভলিউম সেট করতে পারিনি: {exc}"}
    return {"ok": False,
            "message": "এই কম্পিউটারে ভলিউম সেট করার উপায় পাইনি "
                       "(Windows-এ এটা কাজ করবে)।"}


def _brightness_windows(level: int | None, delta: int = 0) -> dict:
    if not _is_windows():
        return {"ok": False,
                "message": "ব্রাইটনেস বদলানো শুধু Windows ল্যাপটপের স্ক্রিনে "
                           "করা যায়; এই কম্পিউটারে পারিনি।"}
    try:
        if level is None:
            current = _powershell(
                "(Get-WmiObject -Namespace root/WMI "
                "-Class WmiMonitorBrightness).CurrentBrightness")
            level = int(current.stdout.strip().splitlines()[0]) + delta
        level = max(0, min(100, level))
        result = _powershell(
            "(Get-WmiObject -Namespace root/WMI "
            "-Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, "
            f"{level})")
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip()[:200])
    except Exception:
        return {"ok": False,
                "message": "ব্রাইটনেস বদলাতে পারিনি — বাইরের মনিটরে এটা "
                           "সাধারণত কাজ করে না, ল্যাপটপের নিজের স্ক্রিনে করে।"}
    return {"ok": True, "message": f"ব্রাইটনেস {_bn_num(level)} করেছি।"}


def _h_brightness_up(p: dict) -> dict:
    return _brightness_windows(None, +10)


def _h_brightness_down(p: dict) -> dict:
    return _brightness_windows(None, -10)


def _h_brightness_set(p: dict) -> dict:
    return _brightness_windows(int(p.get("level", 50)))


def _h_screenshot(p: dict) -> dict:
    folder = _home() / "Pictures" / "Ayesha"
    filename = "screenshot_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".png"
    path = folder / filename
    try:
        folder.mkdir(parents=True, exist_ok=True)
        image_grab = _optional("PIL.ImageGrab")
        if image_grab is not None:
            image_grab.grab().save(str(path))
        else:
            gui = _pyautogui()
            if gui is None:
                return {"ok": False,
                        "message": "স্ক্রিনশট নিতে Pillow বা pyautogui লাগবে, "
                                   "যার কোনোটাই এখন ইনস্টল নেই। "
                                   "'pip install Pillow' দিলে পারবো।"}
            gui.screenshot(str(path))
    except Exception as exc:
        return {"ok": False, "message": f"স্ক্রিনশট নিতে পারিনি: {exc}"}
    return {"ok": True, "message": f"স্ক্রিনশট সেভ করেছি: {path}",
            "path": str(path)}


def _h_type_text(p: dict) -> dict:
    text = str(p.get("text", ""))
    gui = _pyautogui()
    if gui is None:
        return _no_pyautogui("টাইপ করা")
    try:
        if any(ord(ch) > 127 for ch in text):
            # pyautogui.typewrite is ASCII-only; paste Bangla via clipboard.
            pyperclip = _optional("pyperclip")
            if pyperclip is not None:
                pyperclip.copy(text)
                gui.hotkey("ctrl", "v")
                return {"ok": True, "message": f"টাইপ করেছি: {text}"}
            gui.write(text, interval=0.01)
            return {"ok": True,
                    "message": f"টাইপ করার চেষ্টা করেছি: {text} "
                               f"(বাংলা অক্ষর না উঠলে pyperclip ইনস্টল কোরো)"}
        gui.write(text, interval=0.01)
    except Exception as exc:
        return {"ok": False, "message": f"টাইপ করতে পারিনি: {exc}"}
    return {"ok": True, "message": f"টাইপ করেছি: {text}"}


def _h_press_key(p: dict) -> dict:
    keys = [str(k) for k in p.get("keys", [])]
    if not keys:
        return {"ok": False, "message": "কোন কী চাপবো বুঝিনি।"}
    gui = _pyautogui()
    if gui is None:
        return _no_pyautogui("কী চাপা")
    try:
        if len(keys) == 1:
            gui.press(keys[0])
        else:
            gui.hotkey(*keys)
    except Exception as exc:
        return {"ok": False, "message": f"কী চাপতে পারিনি: {exc}"}
    return {"ok": True, "message": f"{'+'.join(keys)} চেপেছি।"}


def _h_hotkey(p: dict) -> dict:
    macro = str(p.get("macro", ""))
    if macro not in HOTKEYS:
        return {"ok": False, "message": f"'{macro}' শর্টকাটটা চিনি না।"}
    keys, label, _cons = HOTKEYS[macro]
    gui = _pyautogui()
    if gui is None:
        return _no_pyautogui(f"{label} করা")
    try:
        gui.hotkey(*keys)
    except Exception as exc:
        return {"ok": False, "message": f"{label} করতে পারিনি: {exc}"}
    return {"ok": True, "message": f"{label} করেছি।"}


def _h_mouse_click(p: dict) -> dict:
    gui = _pyautogui()
    if gui is None:
        return _no_pyautogui("মাউস ক্লিক করা")
    try:
        gui.click(button=str(p.get("button", "left")),
                  clicks=int(p.get("clicks", 1)))
    except Exception as exc:
        return {"ok": False, "message": f"ক্লিক করতে পারিনি: {exc}"}
    return {"ok": True, "message": "ক্লিক করেছি।"}


def _h_mouse_move(p: dict) -> dict:
    gui = _pyautogui()
    if gui is None:
        return _no_pyautogui("মাউস সরানো")
    try:
        width, height = gui.size()
        margin = 5
        positions = {
            "center": (width // 2, height // 2),
            "top_left": (margin, margin),
            "top_right": (width - margin, margin),
            "bottom_left": (margin, height - margin),
            "bottom_right": (width - margin, height - margin),
        }
        x, y = positions.get(str(p.get("position", "center")),
                             positions["center"])
        gui.moveTo(x, y, duration=0.3)
    except Exception as exc:
        return {"ok": False, "message": f"মাউস সরাতে পারিনি: {exc}"}
    return {"ok": True, "message": "মাউস সরিয়েছি।"}


_SKIP_DIRS = {"appdata", "node_modules", ".git", "__pycache__", ".cache",
              "venv", ".venv", "site-packages"}


def _h_search_files(p: dict) -> dict:
    query = str(p.get("query", "")).lower()
    home = _home()
    results: list[str] = []
    scanned = 0
    for root, dirs, files in os.walk(home):
        depth = len(Path(root).relative_to(home).parts) if root != str(home) else 0
        dirs[:] = [d for d in dirs
                   if not d.startswith(".") and d.lower() not in _SKIP_DIRS]
        if depth >= 6:
            dirs[:] = []
        for name in files + dirs:
            scanned += 1
            if query in name.lower():
                results.append(str(Path(root) / name))
                if len(results) >= 10:
                    break
        if len(results) >= 10 or scanned > 30000:
            break
    if not results:
        return {"ok": True, "results": [],
                "message": f"'{p.get('query')}' নামে কোনো ফাইল পাইনি।"}
    listing = "\n".join(f"{i}. {r}" for i, r in enumerate(results, 1))
    return {"ok": True, "results": results,
            "message": f"{_bn_num(len(results))}টা পেয়েছি:\n{listing}"}


def _h_search_web(p: dict) -> dict:
    query = str(p.get("query", ""))
    return _open_url("https://www.google.com/search?q=" + quote_plus(query),
                     f"'{query}' সার্চ")


def _h_play_media(p: dict) -> dict:
    mode = str(p.get("mode", ""))
    if mode == "youtube_search":
        # v2.5: search পেজ নয় — প্রথম ফলাফল সরাসরি বাজাই
        query = str(p.get("query", ""))
        try:
            from automation.youtube_play import play_url
        except Exception:
            from youtube_play import play_url  # type: ignore
        return _open_url(play_url(query), f"ইউটিউবে '{query}' চালিয়ে")
    # Media keys: play/pause 179, next 176, previous 177.
    codes = {"play_pause": 179, "next": 176, "prev": 177}
    labels = {"play_pause": "play-pause করেছি।", "next": "পরের গানে গেছি।",
              "prev": "আগের গানে ফিরেছি।"}
    if mode not in codes:
        return {"ok": False, "message": "কী চালাবো বুঝিনি।"}
    gui = _pyautogui()
    if gui is not None:
        key = {"play_pause": "playpause", "next": "nexttrack",
               "prev": "prevtrack"}[mode]
        try:
            gui.press(key)
            return {"ok": True, "message": labels[mode]}
        except Exception:
            pass
    if _is_windows():
        try:
            _send_keys_windows([codes[mode]])
            return {"ok": True, "message": labels[mode]}
        except Exception as exc:
            return {"ok": False, "message": f"মিডিয়া কী পাঠাতে পারিনি: {exc}"}
    return {"ok": False,
            "message": "এই কম্পিউটারে মিডিয়া কী পাঠানোর উপায় পাইনি "
                       "(Windows-এ বা pyautogui থাকলে কাজ করবে)।"}


def _h_lock(p: dict) -> dict:
    if _is_windows():
        try:
            subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"])
        except Exception as exc:
            return {"ok": False, "message": f"লক করতে পারিনি: {exc}"}
        return {"ok": True, "message": "কম্পিউটার লক করেছি।"}
    if _which("loginctl"):
        result = subprocess.run(["loginctl", "lock-session"],
                                capture_output=True, timeout=10)
        if result.returncode == 0:
            return {"ok": True, "message": "কম্পিউটার লক করেছি।"}
    return _windows_only("কম্পিউটার লক করা")


def _h_sleep(p: dict) -> dict:
    if not _is_windows():
        return _windows_only("স্লিপ মোডে পাঠানো")
    try:
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState",
                          "0,1,0"])
    except Exception as exc:
        return {"ok": False, "message": f"স্লিপে পাঠাতে পারিনি: {exc}"}
    return {"ok": True, "message": "কম্পিউটার স্লিপ মোডে যাচ্ছে।"}


def _shutdown_like(flag: str, verb_bn: str) -> dict:
    if not _is_windows():
        return _windows_only(f"কম্পিউটার {verb_bn} করা")
    try:
        result = subprocess.run(
            ["shutdown", flag, "/t", str(SHUTDOWN_COUNTDOWN_SECONDS),
             "/c", "Ayesha: countdown cholche, batil korte bolo "
                   "'shutdown batil koro'"],
            capture_output=True, text=True, timeout=20)
    except Exception as exc:
        return {"ok": False, "message": f"{verb_bn} শুরু করতে পারিনি: {exc}"}
    if result.returncode != 0:
        return {"ok": False,
                "message": f"{verb_bn} শুরু হয়নি: "
                           f"{(result.stderr or result.stdout).strip()[:200]}"}
    return {"ok": True,
            "message": f"ঠিক আছে, {_bn_num(SHUTDOWN_COUNTDOWN_SECONDS)} সেকেন্ডে "
                       f"কম্পিউটার {verb_bn} হবে। বাতিল করতে চাইলে এখনই বলো "
                       f"'শাটডাউন বাতিল করো'।"}


def _h_shutdown(p: dict) -> dict:
    return _shutdown_like("/s", "বন্ধ")


def _h_restart(p: dict) -> dict:
    return _shutdown_like("/r", "রিস্টার্ট")


def _h_cancel_shutdown(p: dict) -> dict:
    if not _is_windows():
        return _windows_only("শাটডাউন বাতিল করা")
    try:
        result = subprocess.run(["shutdown", "/a"],
                                capture_output=True, text=True, timeout=20)
    except Exception as exc:
        return {"ok": False, "message": f"বাতিল করতে পারিনি: {exc}"}
    if result.returncode == 0:
        return {"ok": True, "message": "শাটডাউন বাতিল করেছি, চিন্তা নেই।"}
    return {"ok": False,
            "message": "বাতিল করার মতো কোনো শাটডাউন countdown চলছিল না।"}


def _h_run_command(p: dict) -> dict:
    command = str(p.get("command", "")).strip()
    if not command:
        return {"ok": False, "message": "কোন কমান্ড চালাবো বুঝিনি।"}
    for pattern, what_bn in _DENYLIST:
        if pattern.search(command):
            return {"ok": False, "blocked": True,
                    "message": f"এই কমান্ডটা আমি চালাবো না — এটা {what_bn} "
                               f"জাতীয় ধ্বংসাত্মক কাজ, নিশ্চিত করলেও না। "
                               f"সত্যিই দরকার হলে নিজে হাতে কোরো।"}
    try:
        result = subprocess.run(command, shell=True, capture_output=True,
                                text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return {"ok": False,
                "message": "কমান্ডটা ৬০ সেকেন্ডেও শেষ হয়নি, থামিয়ে দিয়েছি।"}
    except Exception as exc:
        return {"ok": False, "message": f"কমান্ড চালাতে পারিনি: {exc}"}
    output = (result.stdout or "") + (result.stderr or "")
    output = output.strip()[:1500]
    message = f"কমান্ড চলেছে (exit code {result.returncode})।"
    if output:
        message += f"\n{output}"
    return {"ok": result.returncode == 0, "message": message,
            "returncode": result.returncode, "output": output}


def _h_system_info(p: dict) -> dict:
    lines: list[str] = []
    psutil = _optional("psutil")
    if psutil is not None:
        try:
            battery = psutil.sensors_battery()
            if battery is not None:
                plugged = "চার্জে আছে" if battery.power_plugged else "ব্যাটারিতে চলছে"
                lines.append(f"ব্যাটারি: {_bn_num(round(battery.percent))}% ({plugged})")
            lines.append(f"CPU ব্যবহার: {_bn_num(round(psutil.cpu_percent(interval=0.2)))}%")
            mem = psutil.virtual_memory()
            lines.append(f"RAM: {mem.used / 1e9:.1f}/{mem.total / 1e9:.1f} GB "
                         f"({_bn_num(round(mem.percent))}% ব্যবহৃত)")
        except Exception:
            lines = []
    if not lines:
        lines.append(f"সিস্টেম: {platform.system()} {platform.release()}")
        lines.append(f"CPU কোর: {_bn_num(os.cpu_count() or 0)}টা")
        if _is_windows():
            try:
                result = _powershell(
                    "(Get-CimInstance Win32_Battery).EstimatedChargeRemaining")
                pct = result.stdout.strip().splitlines()[0].strip()
                if pct.isdigit():
                    lines.append(f"ব্যাটারি: {_bn_num(int(pct))}%")
            except Exception:
                pass
    try:
        disk = shutil.disk_usage(str(_home()))
        lines.append(f"ডিস্ক ফাঁকা: {disk.free / 1e9:.1f} GB "
                     f"(মোট {disk.total / 1e9:.1f} GB)")
    except Exception:
        pass
    return {"ok": True, "message": "\n".join(lines)}


def _h_empty_recycle_bin(p: dict) -> dict:
    if not _is_windows():
        return _windows_only("রিসাইকেল বিন খালি করা")
    try:
        result = _powershell("Clear-RecycleBin -Force -ErrorAction Stop")
    except Exception as exc:
        return {"ok": False, "message": f"রিসাইকেল বিন খালি করতে পারিনি: {exc}"}
    if result.returncode == 0:
        return {"ok": True, "message": "রিসাইকেল বিন খালি করেছি।"}
    return {"ok": False,
            "message": "রিসাইকেল বিন খালি করতে পারিনি — হয়তো আগেই খালি ছিল।"}


def _wifi(enable: bool) -> dict:
    verb_bn = "চালু" if enable else "বন্ধ"
    if not _is_windows():
        return _windows_only(f"ওয়াইফাই {verb_bn} করা")
    try:
        result = subprocess.run(
            ["netsh", "interface", "set", "interface", "Wi-Fi",
             "enabled" if enable else "disabled"],
            capture_output=True, text=True, timeout=20)
    except Exception as exc:
        return {"ok": False, "message": f"ওয়াইফাই {verb_bn} করতে পারিনি: {exc}"}
    if result.returncode == 0:
        return {"ok": True, "message": f"ওয়াইফাই {verb_bn} করেছি।"}
    return {"ok": False,
            "message": f"ওয়াইফাই {verb_bn} করতে পারিনি — এতে সাধারণত "
                       f"administrator অধিকার লাগে, আর অ্যাডাপ্টারের নাম "
                       f"'Wi-Fi' না-ও হতে পারে।"}


def _h_wifi_on(p: dict) -> dict:
    return _wifi(True)


def _h_wifi_off(p: dict) -> dict:
    return _wifi(False)


def _h_clipboard_read(p: dict) -> dict:
    pyperclip = _optional("pyperclip")
    if pyperclip is not None:
        try:
            value = pyperclip.paste()
            return {"ok": True,
                    "message": f"ক্লিপবোর্ডে আছে: {value}" if value
                    else "ক্লিপবোর্ড খালি।"}
        except Exception:
            pass
    if _is_windows():
        try:
            result = _powershell("Get-Clipboard")
            value = result.stdout.strip()
            return {"ok": True,
                    "message": f"ক্লিপবোর্ডে আছে: {value}" if value
                    else "ক্লিপবোর্ড খালি।"}
        except Exception:
            pass
    return {"ok": False,
            "message": "ক্লিপবোর্ড পড়তে পারিনি — 'pip install pyperclip' "
                       "দিলে পারবো।"}


def _h_clipboard_write(p: dict) -> dict:
    text = str(p.get("text", ""))
    pyperclip = _optional("pyperclip")
    if pyperclip is not None:
        try:
            pyperclip.copy(text)
            return {"ok": True, "message": "ক্লিপবোর্ডে রেখেছি।"}
        except Exception:
            pass
    if _is_windows():
        try:
            escaped = text.replace("'", "''")
            result = _powershell(f"Set-Clipboard -Value '{escaped}'")
            if result.returncode == 0:
                return {"ok": True, "message": "ক্লিপবোর্ডে রেখেছি।"}
        except Exception:
            pass
    return {"ok": False,
            "message": "ক্লিপবোর্ডে লিখতে পারিনি — 'pip install pyperclip' "
                       "দিলে পারবো।"}


_HANDLERS = {
    "open_app": _h_open_app, "close_app": _h_close_app,
    "open_website": _h_open_website, "open_file": _h_open_file,
    "open_folder": _h_open_folder, "create_folder": _h_create_folder,
    "create_file": _h_create_file, "rename": _h_rename, "move": _h_move,
    "copy": _h_copy, "delete": _h_delete,
    "volume_up": _h_volume_up, "volume_down": _h_volume_down,
    "volume_set": _h_volume_set, "mute": _h_mute,
    "brightness_up": _h_brightness_up, "brightness_down": _h_brightness_down,
    "brightness_set": _h_brightness_set, "screenshot": _h_screenshot,
    "type_text": _h_type_text, "press_key": _h_press_key,
    "hotkey": _h_hotkey, "mouse_click": _h_mouse_click,
    "mouse_move": _h_mouse_move, "search_files": _h_search_files,
    "search_web": _h_search_web, "play_media": _h_play_media,
    "lock": _h_lock, "sleep": _h_sleep, "restart": _h_restart,
    "shutdown": _h_shutdown, "cancel_shutdown": _h_cancel_shutdown,
    "run_command": _h_run_command, "system_info": _h_system_info,
    "empty_recycle_bin": _h_empty_recycle_bin, "wifi_on": _h_wifi_on,
    "wifi_off": _h_wifi_off, "clipboard_read": _h_clipboard_read,
    "clipboard_write": _h_clipboard_write,
}


def execute_pc_command(cmd: dict, confirmed: bool = False) -> dict:
    """Execute a parsed command, honouring the confirmation gate.

    Consequential commands with ``confirmed=False`` do nothing and return
    ``{"ok": False, "blocked": True, ...}`` -- the caller should speak
    ``cmd["description_bn"]`` + " করবো?", wait for হ্যাঁ/yes, then call
    again with ``confirmed=True``.  Every outcome is logged to
    ``ayesha_actions.log`` in the current working directory.
    """
    if not isinstance(cmd, dict) or cmd.get("action") not in _HANDLERS:
        result = {"ok": False, "blocked": True,
                  "message": "এই কমান্ডটা আমি চিনি না, কিছু করিনি।"}
        _log(str((cmd or {}).get("action", "?")), {}, confirmed, result)
        return result
    action = cmd["action"]
    params = cmd.get("params") or {}
    # Never let a caller downgrade a consequential action.
    consequential = bool(cmd.get("consequential")) or \
        bool(ACTIONS[action]["consequential"])
    if consequential and not confirmed:
        description = cmd.get("description_bn") or ACTIONS[action]["description_bn"]
        result = {"ok": False, "blocked": True,
                  "message": f"নিশ্চিত করা হয়নি বলে কিছু করিনি। "
                             f"আমি বুঝেছি: {description}। করবো?"}
        _log(action, params, confirmed, result)
        return result
    try:
        result = _HANDLERS[action](params)
    except Exception as exc:  # a handler bug must not crash Ayesha
        result = {"ok": False, "message": f"কাজটা করতে গিয়ে সমস্যা হলো: {exc}"}
    result.setdefault("blocked", False)
    _log(action, params, confirmed, result)
    return result
