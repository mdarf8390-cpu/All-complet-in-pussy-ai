"""Ayesha bootstrap installer — যা নেই, খুঁজে বের করে ইনস্টল করে।

Windows-এ চালাও:  python bootstrap.py        (অথবা AyeshaSetup.exe)
কাজ:
  1. Python version check (3.10+)
  2. .venv তৈরি + requirements.txt-এর package ইনস্টল (যা নেই শুধু সেটা)
  3. Ollama আছে কিনা দেখা; না থাকলে winget দিয়ে ইনস্টলের চেষ্টা,
     তারপর মডেল (qwen3:1.7b) না থাকলে `ollama pull`
  4. Offline STT (ঐচ্ছিক): faster-whisper package + মডেলের নোট
  5. Tesseract OCR (ঐচ্ছিক, screen vision-এর জন্য): winget চেষ্টা
  6. মাইক/স্পিকার মৌলিক পরীক্ষা (PyAudio থাকলে)
  7. সব শেষে Ayesha (main.py) চালু করা

প্রতিটা ধাপে বাংলা বার্তা, ব্যর্থ হলে সহজ বাংলায় কারণ + পরের করণীয়,
আর সবকিছু ayesha_setup.log ফাইলে লেখা থাকে। কোনো ধাপ ব্যর্থ হলেও
যতটা সম্ভব এগিয়ে যায় — Ollama ছাড়াও Ayesha চালু হয় (fallback মোডে)।
কোনো silent/লুকানো ইনস্টল নেই: বড় ডাউনলোডের আগে অনুমতি চাওয়া হয়
(--yes দিলে অনুমতি ধরে নেওয়া হয়)।
"""

from __future__ import annotations

import argparse
import importlib.util
import logging
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOG_FILE = BASE_DIR / "ayesha_setup.log"
OLLAMA_MODEL = os.environ.get("AYESHA_OLLAMA_MODEL", "qwen3:1.7b")
IS_WINDOWS = sys.platform.startswith("win")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8")],
)
log = logging.getLogger("ayesha.bootstrap")

# pip package -> import name, for "is it already installed?" checks
REQUIRED_PACKAGES = {
    "customtkinter": "customtkinter",
    "Pillow": "PIL",
    "numpy": "numpy",
    "edge-tts": "edge_tts",
    "SpeechRecognition": "speech_recognition",
    "PyAudio": "pyaudio",
    "requests": "requests",
    "pyttsx3": "pyttsx3",
    "psutil": "psutil",
    "pyautogui": "pyautogui",
    "pyperclip": "pyperclip",
    "pygetwindow": "pygetwindow",
}
OPTIONAL_PACKAGES = {
    "faster-whisper": "faster_whisper",   # offline Bangla STT
    "pytesseract": "pytesseract",          # screen OCR
    "pywebview": "webview",                # transparent 3D VRM window
}


def say(message: str) -> None:
    print(message, flush=True)
    log.info(message)


def ask(question: str, assume_yes: bool) -> bool:
    if assume_yes:
        say(f"{question} (--yes: হ্যাঁ ধরে নেওয়া হলো)")
        return True
    try:
        answer = input(f"{question} [y/N]: ").strip().lower()
    except EOFError:
        return False
    return answer in {"y", "yes", "হ্যাঁ", "ha", "hya"}


def run(command, **kwargs) -> int:
    say("  $ " + " ".join(str(c) for c in command))
    log.info("RUN %s", command)
    try:
        result = subprocess.run(command, **kwargs)
        log.info("exit=%s", result.returncode)
        return result.returncode
    except Exception as exc:
        log.exception("command failed")
        say(f"  [সমস্যা] কমান্ড চলল না: {exc}")
        return 1


def venv_python() -> Path:
    if IS_WINDOWS:
        return BASE_DIR / ".venv" / "Scripts" / "python.exe"
    return BASE_DIR / ".venv" / "bin" / "python"


# --------------------------------------------------------------------- steps
def check_python() -> bool:
    version = sys.version_info
    say(f"[1/7] Python পরীক্ষা: {version.major}.{version.minor}.{version.micro}")
    if version < (3, 10):
        say("  [সমস্যা] Python 3.10 বা তার বেশি লাগবে।")
        say("  করণীয়: https://www.python.org/downloads/ থেকে নতুন Python ইনস্টল করো,")
        say('  ইনস্টলের সময় "Add python.exe to PATH" টিক দিও, তারপর আবার চালাও।')
        return False
    say("  ঠিক আছে।")
    return True


def ensure_venv() -> Path:
    python = venv_python()
    say("[2/7] Virtual environment (.venv) পরীক্ষা…")
    if python.exists():
        say("  আগেই আছে।")
        return python
    say("  বানাচ্ছি…")
    try:
        venv.EnvBuilder(with_pip=True).create(BASE_DIR / ".venv")
    except Exception as exc:
        say(f"  [সমস্যা] .venv বানানো গেল না: {exc}")
        say("  সিস্টেম Python দিয়েই এগোচ্ছি।")
        return Path(sys.executable)
    say("  হয়ে গেছে।")
    return python


def _installed(python: Path, import_name: str) -> bool:
    if Path(sys.executable) == python:
        return importlib.util.find_spec(import_name) is not None
    code = f"import importlib.util,sys; sys.exit(0 if importlib.util.find_spec({import_name!r}) else 1)"
    return subprocess.run([str(python), "-c", code],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def install_packages(python: Path, assume_yes: bool, with_optional: bool) -> bool:
    say("[3/7] দরকারি package পরীক্ষা…")
    wanted = dict(REQUIRED_PACKAGES)
    if with_optional:
        wanted.update(OPTIONAL_PACKAGES)
    missing = [pkg for pkg, imp in wanted.items() if not _installed(python, imp)]
    if not missing:
        say("  সব package আগেই ইনস্টল আছে।")
        return True
    say(f"  নেই এমন package: {', '.join(missing)}")
    if not ask("  এগুলো ডাউনলোড/ইনস্টল করব? (ইন্টারনেট লাগবে)", assume_yes):
        say("  ঠিক আছে, ইনস্টল ছাড়াই এগোচ্ছি — কিছু ফিচার নাও চলতে পারে।")
        return False
    run([str(python), "-m", "pip", "install", "--upgrade", "pip"])
    # v2.7.3: কণ্ঠের package আগে আলাদা করে — একটা (যেমন
    # PyAudio) ব্যর্থ হলে পুরো দল আটকে গিয়ে মেয়েলি কণ্ঠই
    # বন্ধ হয়ে যেত।
    critical = [p for p in ("edge-tts", "pyttsx3", "requests")
                if p in missing]
    rest = [p for p in missing if p not in critical]
    code = 0
    for pkg in critical:
        if run([str(python), "-m", "pip", "install", pkg]) != 0:
            code = 1
    if rest and run([str(python), "-m", "pip", "install", *rest]) != 0:
        # দল ব্যর্থ হলে একটা একটা করে, যাতে বাকিগুলো অন্তত আসে
        for pkg in rest:
            if run([str(python), "-m", "pip", "install", pkg]) != 0:
                code = 1
    if code != 0:
        say("  [সমস্যা] কিছু package ইনস্টল হয়নি। সাধারণ কারণ: ইন্টারনেট নেই,")
        say("  অথবা PyAudio-র wheel মেলেনি। PyAudio-র জন্য চেষ্টা করো:")
        say("    pip install pipwin && pipwin install pyaudio")
        say(f"  বিস্তারিত লগ: {LOG_FILE}")
        return False
    say("  সব package ইনস্টল হয়ে গেছে।")
    return True


def winget_install(package_id: str, display: str, assume_yes: bool) -> bool:
    if not IS_WINDOWS or shutil.which("winget") is None:
        return False
    if not ask(f"  winget দিয়ে {display} ইনস্টল করব?", assume_yes):
        return False
    code = run(["winget", "install", "--id", package_id, "-e",
                "--accept-source-agreements", "--accept-package-agreements"])
    return code == 0


def ensure_ollama(assume_yes: bool) -> bool:
    say("[4/7] Ollama (আয়েশার লোকাল ব্রেইন) পরীক্ষা…")
    if shutil.which("ollama") is None:
        say("  Ollama পাওয়া যায়নি।")
        if winget_install("Ollama.Ollama", "Ollama", assume_yes):
            say("  Ollama ইনস্টল হলো। (নতুন টার্মিনালে PATH আপডেট হতে পারে)")
        else:
            say("  করণীয়: https://ollama.com/download থেকে Ollama ইনস্টল করো।")
            say("  চিন্তা নেই: Ollama না থাকলেও আয়েশা ফ্রি অনলাইন মস্তিষ্কে কথা বলবে।")
            say("  ততক্ষণ Ayesha fallback মোডে চলবে (সাধারণ কথা + অ্যাপ খোলা)।")
            return False
    # Model present?
    try:
        listed = subprocess.run(["ollama", "list"], capture_output=True,
                                text=True, timeout=30).stdout
    except Exception:
        listed = ""
    if OLLAMA_MODEL.split(":")[0] in listed and OLLAMA_MODEL in listed:
        say(f"  মডেল {OLLAMA_MODEL} আগেই আছে।")
        return True
    say(f"  মডেল {OLLAMA_MODEL} নেই — ডাউনলোড করতে হবে (প্রায় 1-2 GB)।")
    if not ask("  এখনই মডেল ডাউনলোড করব?", assume_yes):
        say(f"  পরে নিজে চালাও: ollama pull {OLLAMA_MODEL}")
        return False
    code = run(["ollama", "pull", OLLAMA_MODEL])
    if code != 0:
        say("  [সমস্যা] মডেল ডাউনলোড হয়নি — ইন্টারনেট/Ollama চালু আছে কিনা দেখো।")
        say(f"  পরে আবার চেষ্টা করো: ollama pull {OLLAMA_MODEL}")
        return False
    say("  মডেল তৈরি।")
    return True


def ensure_offline_stt(python: Path, assume_yes: bool) -> None:
    say("[5/7] Offline বাংলা শোনা (ইন্টারনেট ছাড়াও চলবে)…")
    if _installed(python, "faster_whisper"):
        say("  faster-whisper আছে। মডেল একবার নেমে গেলে পুরো offline।")
    elif run([str(python), "-m", "pip", "install", "faster-whisper"]) == 0:
        say("  faster-whisper ইনস্টল হলো। মডেল প্রথমবার নিজে নেমে যাবে,")
        say("  তারপর ইন্টারনেট ছাড়াও আয়েশা শুনতে পারবে।")
    else:
        say("  faster-whisper ইনস্টল হলো না — online Google STT চলবে;")
        say("  পরে আবার setup চালালেই নিজে চেষ্টা করবে।")


def ensure_tesseract(assume_yes: bool) -> None:
    say("[6/7] Tesseract OCR (স্ক্রিন পড়ার জন্য, ঐচ্ছিক) পরীক্ষা…")
    if shutil.which("tesseract"):
        say("  Tesseract আছে।")
        return
    say("  Tesseract পাওয়া যায়নি — স্ক্রিনের লেখা পড়া (OCR) চলবে না।")
    if winget_install("UB-Mannheim.TesseractOCR", "Tesseract OCR", assume_yes):
        say("  ইনস্টল হলো। বাংলা OCR-এর জন্য 'ben' language data লাগতে পারে")
        say("  (ইনস্টলারের additional languages থেকে Bengali বেছে নিও)।")
    else:
        say("  করণীয়: https://github.com/UB-Mannheim/tesseract/wiki থেকে ইনস্টল করো,")
        say("  Bengali language data সহ।")


def check_audio(python: Path) -> None:
    say("[7/7] মাইক/স্পিকার মৌলিক পরীক্ষা…")
    code = (
        "import pyaudio; p=pyaudio.PyAudio(); "
        "ins=sum(1 for i in range(p.get_device_count()) "
        "if p.get_device_info_by_index(i)['maxInputChannels']>0); "
        "outs=sum(1 for i in range(p.get_device_count()) "
        "if p.get_device_info_by_index(i)['maxOutputChannels']>0); "
        "print(ins, outs); p.terminate()"
    )
    try:
        result = subprocess.run([str(python), "-c", code], capture_output=True,
                                text=True, timeout=30)
        if result.returncode == 0:
            ins, outs = result.stdout.split()
            say(f"  মাইক ডিভাইস: {ins}টি, স্পিকার ডিভাইস: {outs}টি।")
            if ins == "0":
                say("  [সতর্কতা] মাইক পাওয়া যায়নি — ভয়েস কমান্ড চলবে না, লেখা চলবে।")
        else:
            say("  PyAudio দিয়ে পরীক্ষা করা গেল না (package নাও থাকতে পারে)।")
    except Exception as exc:
        say(f"  অডিও পরীক্ষা করা গেল না: {exc}")


def launch(python: Path) -> int:
    say("")
    # v2.7.8: তৈরি Ayesha.exe থাকলে সেটাই চালু করো (সাধারণ
    # অ্যাপের মতো)। না থাকলে/পুরনো হলে source থেকে চালু হবে
    # আর অ্যাপের পেছনে EXE + Desktop শর্টকাট নিজে তৈরি হবে —
    # build_setup.bat আলাদা করে চালাতে হবে না।
    exe = BASE_DIR / "Ayesha.exe"
    try:
        sys.path.insert(0, str(BASE_DIR))
        from core.exe_builder import needs_build
        exe_ready = IS_WINDOWS and exe.is_file() and not needs_build()
    except Exception:
        exe_ready = False
    if exe_ready:
        say("সব তৈরি! Ayesha.exe চালু হচ্ছে…")
        log.info("launching Ayesha.exe")
        return subprocess.call([str(exe)], cwd=BASE_DIR)
    say("সব তৈরি! Ayesha চালু হচ্ছে…")
    if IS_WINDOWS:
        say("প্রথমবার বলে পেছনে Ayesha.exe আর Desktop শর্টকাট "
            "নিজে তৈরি হবে — কিছু চাপতে হবে না, একটু সময় লাগতে পারে।")
    log.info("launching main.py with %s", python)
    return subprocess.call([str(python), str(BASE_DIR / "main.py")], cwd=BASE_DIR)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Ayesha bootstrap installer")
    parser.add_argument("--yes", action="store_true",
                        help="সব ডাউনলোডে আগেই অনুমতি ধরে নাও")
    parser.add_argument("--no-launch", action="store_true",
                        help="শুধু setup করো, Ayesha চালু কোরো না")
    parser.add_argument("--with-optional", action="store_true",
                        help="ঐচ্ছিক package-ও ইনস্টল করো (offline STT/OCR/3D window)")
    parser.add_argument("--check-only", action="store_true",
                        help="শুধু কী আছে/নেই দেখাও, কিছু ইনস্টল কোরো না")
    args = parser.parse_args(argv)

    say("============================================")
    say("  Ayesha Setup — যা নেই, ইনস্টল করে দিচ্ছি")
    say("============================================")
    if not check_python():
        return 1
    if args.check_only:
        python = venv_python() if venv_python().exists() else Path(sys.executable)
        for pkg, imp in {**REQUIRED_PACKAGES, **OPTIONAL_PACKAGES}.items():
            say(f"  {pkg}: {'আছে' if _installed(python, imp) else 'নেই'}")
        say(f"  Ollama: {'আছে' if shutil.which('ollama') else 'নেই'}")
        say(f"  Tesseract: {'আছে' if shutil.which('tesseract') else 'নেই'}")
        return 0

    python = ensure_venv()
    try:  # v2.7.6: ভাঙা/হারানো সেটিংস নিজে ঠিক (ব্যাকআপসহ)
        sys.path.insert(0, str(BASE_DIR))
        from core.self_heal import heal_folders, heal_settings
        for fixed in heal_settings() + heal_folders():
            say(f"  🔧 {fixed}")
    except Exception as exc:
        say(f"  সেটিংস পরীক্ষা করা গেল না: {exc}")
    install_packages(python, args.yes, args.with_optional)
    ensure_ollama(args.yes)
    ensure_offline_stt(python, args.yes)
    ensure_tesseract(args.yes)
    check_audio(python)
    say("")
    say(f"Setup শেষ। লগ ফাইল: {LOG_FILE}")
    if args.no_launch:
        say("চালু করতে: Desktop-এর Ayesha শর্টকাট / Ayesha.exe, "
            "না থাকলে run.bat (প্রথম চালুতেই EXE নিজে তৈরি হবে)")
        return 0
    return launch(python)


if __name__ == "__main__":
    raise SystemExit(main())
