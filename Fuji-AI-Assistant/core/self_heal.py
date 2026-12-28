# -*- coding: utf-8 -*-
"""core/self_heal.py — v2.7.6: নিজে নিজে ঠিক হওয়া।

চালুর সময় পেছনে (background, UI আটকায় না):
* হারানো/ভাঙা সেটিংস: ayesha_settings.json না থাকলে বা ভাঙা
  JSON হলে ব্যাকআপ রেখে ঠিক ডিফল্ট বানায়; থাকলে হারানো key
  পূরণ করে, তোমার বদলানো মান ছোঁয় না।
* দরকারি ফোল্ডার (Documents/Ayesha-Data, database) না থাকলে বানায়।
* হারানো package: যা নেই শুধু সেটাই pip দিয়ে একটা একটা করে
  ইনস্টল করে (একটা ব্যর্থ হলে বাকিগুলো থামে না)।  একই package
  বারবার চেষ্টা করে লুপে পড়ে না — দিনে একবারই চেষ্টা।
  EXE (frozen) হলে pip চালায় না, শুধু জানায়।
কিছুই মোছে না; ভাঙা ফাইল .bak-<সময়> নামে থেকে যায়।
"""
from __future__ import annotations

import importlib.util
import json
import logging
import os
import pathlib
import subprocess
import sys
import threading
import time

logger = logging.getLogger("AYESHA_HEAL")
ROOT = pathlib.Path(__file__).resolve().parent.parent

REQUIRED = {  # pip নাম -> import নাম
    "customtkinter": "customtkinter", "Pillow": "PIL",
    "numpy": "numpy", "edge-tts": "edge_tts",
    "SpeechRecognition": "speech_recognition", "PyAudio": "pyaudio",
    "requests": "requests", "pyttsx3": "pyttsx3", "psutil": "psutil",
    "pyautogui": "pyautogui", "pyperclip": "pyperclip",
    "pygetwindow": "pygetwindow", "faster-whisper": "faster_whisper",
}

DEFAULT_SETTINGS = {
    "character_name": "Ayesha", "character_size": 220,
    "voice_enabled": True, "theme": "dark", "language": "bengali",
    "tts_voice": "bn-BD-NabanitaNeural", "tts_voice_key": "natural_ayesha",
    "tts_pitch": 6, "tts_rate_percent": 6,
    "avatar_variant": "kimono", "avatar_opacity": 1.0,
    "proactive": True,
    "features": {"floating_avatar": True, "voice_output": True,
                 "bangla_support": True},
}


def _data_dir() -> pathlib.Path:
    base = pathlib.Path.home() / "Documents" / "Ayesha-Data"
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError:
        base = ROOT
    return base


def heal_settings(root: pathlib.Path = ROOT) -> list:
    """সেটিংস ঠিক করা; কী কী ঠিক হলো তার তালিকা ফেরত।"""
    fixed = []
    path = root / "ayesha_settings.json"
    data = None
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("settings not an object")
        except Exception:
            backup = path.with_suffix(
                f".json.bak-{time.strftime('%Y%m%d-%H%M%S')}")
            try:
                path.replace(backup)
                fixed.append(f"ভাঙা সেটিংস ব্যাকআপ রেখেছি ({backup.name})")
            except OSError:
                pass
            data = None
    if data is None:
        data = dict(DEFAULT_SETTINGS)
        fixed.append("নতুন ঠিক সেটিংস বানিয়েছি")
    else:
        for key, value in DEFAULT_SETTINGS.items():
            if key not in data:
                data[key] = value
                fixed.append(f"সেটিংসে {key} যোগ করেছি")
        feats = data.get("features")
        if not isinstance(feats, dict):
            data["features"] = dict(DEFAULT_SETTINGS["features"])
            fixed.append("সেটিংসের features ঠিক করেছি")
    try:
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=4),
                       encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        logger.warning("settings heal write failed: %s", exc)
    return fixed


def heal_folders(root: pathlib.Path = ROOT) -> list:
    fixed = []
    for folder in (_data_dir(), root / "database"):
        try:
            if not folder.exists():
                folder.mkdir(parents=True, exist_ok=True)
                fixed.append(f"{folder.name} ফোল্ডার বানিয়েছি")
        except OSError:
            pass
    return fixed


def missing_packages() -> list:
    return [pkg for pkg, imp in REQUIRED.items()
            if importlib.util.find_spec(imp) is None]


def _attempt_state() -> dict:
    try:
        return json.loads((_data_dir() / "heal_state.json")
                          .read_text(encoding="utf-8"))
    except Exception:
        return {}


def heal_packages(install: bool = True, runner=None) -> list:
    """হারানো package ইনস্টল; দিনে একবারের বেশি একইটা নয়।"""
    missing = missing_packages()
    if not missing:
        return []
    if getattr(sys, "frozen", False):
        return [f"package নেই ({', '.join(missing)}) — EXE-তে pip "
                "চালানো যায় না, setup_and_run.bat চালাও"]
    if not install or os.environ.get("AYESHA_NO_HEAL_INSTALL") == "1":
        return [f"package নেই: {', '.join(missing)}"]
    state = _attempt_state()
    now = time.time()
    fixed = []
    for pkg in missing:
        if now - float(state.get(pkg, 0)) < 86400:
            continue  # আজ চেষ্টা হয়েছে, লুপে পড়ব না
        state[pkg] = now
        cmd = [sys.executable, "-m", "pip", "install", pkg]
        try:
            code = (runner(cmd) if runner else
                    subprocess.run(cmd, capture_output=True,
                                   timeout=600).returncode)
        except Exception as exc:
            code = 1
            logger.warning("heal install %s failed: %s", pkg, exc)
        fixed.append(f"{pkg} ইনস্টল হয়ে গেছে" if code == 0 else
                     f"{pkg} ইনস্টল হয়নি — পরে আবার চেষ্টা করব")
    try:
        (_data_dir() / "heal_state.json").write_text(
            json.dumps(state), encoding="utf-8")
    except OSError:
        pass
    return fixed


def heal_all(on_done=None, install_packages: bool = True) -> list:
    fixed = []
    for step in (lambda: heal_settings(), heal_folders,
                 lambda: heal_packages(install_packages)):
        try:
            fixed += step()
        except Exception:
            logger.exception("self-heal step failed")
    if fixed:
        logger.info("self-heal: %s", "; ".join(fixed))
    if on_done and fixed:
        try:
            on_done(fixed)
        except Exception:
            pass
    return fixed


def start_background(on_done=None) -> threading.Thread:
    thread = threading.Thread(
        target=lambda: heal_all(on_done=on_done),
        name="ayesha-self-heal", daemon=True)
    thread.start()
    return thread
