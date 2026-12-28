# -*- coding: utf-8 -*-
"""core/help_box.py — v2.7.6 হেল্প বক্স: নিরাপদে নিজের কোড বদলানো।

আরাফাত হেল্প বক্সে বলবে কী বদলাতে/যোগ করতে চায়।  ফ্রি মস্তিষ্ক
একটা ছোট প্রস্তাব বানায় (কোন ফাইল, ঠিক কোন লেখাটা বদলে কী হবে)।
প্রস্তাব দেখে আরাফাত অনুমতি দিলেই কেবল বদল লাগে, আর তখন:
  1. আগের ফাইল ব্যাকআপ (Documents/Ayesha-Data/code_backup/<সময়>/)
  2. বদল atomic-ভাবে লেখা
  3. py_compile + টেস্ট চালানো
  4. টেস্ট ব্যর্থ হলে ব্যাকআপ থেকে আগেরটাই ফিরিয়ে আনা (rollback)
নিরাপত্তা: শুধু প্রজেক্টের .py/.txt/.md ফাইল; সেটিংস/ডেটাবেস/
গোপন ফাইল ছোঁয়া যায় না; বিপজ্জনক কোড (shell চালানো, eval,
ফাইল মোছা, নেটওয়ার্কে পাঠানো) প্রস্তাবে থাকলে বাতিল।
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import py_compile
import re
import shutil
import subprocess
import sys
import time

logger = logging.getLogger("AYESHA_HELPBOX")
ROOT = pathlib.Path(__file__).resolve().parent.parent
ALLOWED_SUFFIXES = {".py", ".txt", ".md"}
DENIED_NAMES = {"ayesha_settings.json", "avatar_config.json", ".env",
                "CHECKSUMS.txt"}
DENIED_DIRS = {"database", "memory", "__pycache__", ".git",
               "ayesha-remote-app", "android-wrapper", ".venv"}
DANGEROUS = re.compile(
    r"\b(os\.system|subprocess|eval\s*\(|exec\s*\(|__import__"
    r"|shutil\.rmtree|os\.remove|os\.unlink|socket|urllib\.request"
    r"|requests\.(post|put|delete)|open\s*\([^)]*['\"][wa])")


def _backup_dir() -> pathlib.Path:
    base = (pathlib.Path.home() / "Documents" / "Ayesha-Data"
            / "code_backup" / time.strftime("%Y%m%d-%H%M%S"))
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError:
        base = ROOT / ".code_backup" / time.strftime("%Y%m%d-%H%M%S")
        base.mkdir(parents=True, exist_ok=True)
    return base


def check_target(rel_path: str, root: pathlib.Path = ROOT) -> pathlib.Path:
    """বদলানো যাবে এমন ফাইল কিনা যাচাই; না হলে ValueError।"""
    rel = pathlib.PurePosixPath(str(rel_path).replace("\\", "/"))
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("প্রজেক্টের বাইরের ফাইল বদলানো যাবে না")
    if rel.suffix not in ALLOWED_SUFFIXES:
        raise ValueError("শুধু .py/.txt/.md ফাইল বদলানো যাবে")
    if rel.name in DENIED_NAMES or DENIED_DIRS & set(rel.parts):
        raise ValueError("এই ফাইলটা হেল্প বক্স ছুঁতে পারবে না")
    target = (root / rel).resolve()
    if root.resolve() not in target.parents and target != root.resolve():
        raise ValueError("প্রজেক্টের বাইরের ফাইল বদলানো যাবে না")
    if not target.is_file():
        raise ValueError(f"ফাইলটা পাওয়া যায়নি: {rel}")
    return target


def validate_edit(rel_path: str, find: str, replace: str,
                  root: pathlib.Path = ROOT) -> pathlib.Path:
    target = check_target(rel_path, root)
    if not find or find not in target.read_text(encoding="utf-8"):
        raise ValueError("যে লেখাটা বদলানোর কথা, সেটা ফাইলে হুবহু নেই")
    if DANGEROUS.search(replace or ""):
        raise ValueError("প্রস্তাবে বিপজ্জনক কোড আছে — বাতিল করলাম")
    if len(replace or "") > 20000:
        raise ValueError("বদলটা অনেক বড় — ছোট করে বলো")
    return target


def apply_edit(rel_path: str, find: str, replace: str,
               root: pathlib.Path = ROOT, run_tests: bool = True,
               test_runner=None) -> dict:
    """ব্যাকআপ -> বদল -> compile+টেস্ট -> ব্যর্থ হলে rollback।"""
    target = validate_edit(rel_path, find, replace, root)
    original = target.read_text(encoding="utf-8")
    backup = _backup_dir() / target.name
    shutil.copy2(target, backup)
    updated = original.replace(find, replace, 1)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(updated, encoding="utf-8")
    os.replace(tmp, target)

    def rollback(reason: str) -> dict:
        shutil.copy2(backup, target)
        return {"ok": False, "file": str(rel_path),
                "message": f"বদলটা কাজ করেনি ({reason}) — আগের "
                           f"ফাইলটাই ফিরিয়ে দিয়েছি। ব্যাকআপ: {backup}"}

    if target.suffix == ".py":
        try:
            py_compile.compile(str(target), doraise=True)
        except Exception as exc:
            return rollback(f"কোডে ভুল: {exc}")
    if run_tests:
        ok, detail = (test_runner(root) if test_runner
                      else _run_tests(root))
        if not ok:
            return rollback(f"টেস্ট ব্যর্থ: {detail}")
    return {"ok": True, "file": str(rel_path), "backup": str(backup),
            "message": f"হয়ে গেছে! {rel_path} বদলে দিয়েছি, টেস্টও "
                       f"পাস করেছে। আগেরটা ব্যাকআপে আছে: {backup}"}


def _run_tests(root: pathlib.Path):
    """দ্রুত টেস্ট: v2.7.x সিরিজ (পুরো স্যুট ধীর)।"""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s",
             str(root / "tests"), "-p", "test_v27*.py", "-q"],
            capture_output=True, text=True, timeout=180, cwd=root)
        tail = (result.stderr or result.stdout or "").strip().splitlines()
        return result.returncode == 0, tail[-1] if tail else ""
    except Exception as exc:
        return False, str(exc)


def propose(request: str, chat_fn=None,
            root: pathlib.Path = ROOT) -> dict:
    """মস্তিষ্ক দিয়ে ছোট বদলের প্রস্তাব; লাগানো হয় না, শুধু প্রস্তাব।"""
    request = (request or "").strip()
    if not request:
        return {"ok": False, "message": "কী বদলাতে চাও লিখে বলো।"}
    # কোন ফাইলের কথা বলা হয়েছে বুঝলে তার লেখা মস্তিষ্ককে দিই
    context = ""
    for match in re.findall(r"[\w./-]+\.(?:py|txt|md)", request):
        try:
            target = check_target(match, root)
            context = (f"\n\nফাইল {match}:\n"
                       + target.read_text(encoding="utf-8")[:12000])
            break
        except Exception:
            continue
    prompt = (
        "তুমি Ayesha অ্যাপের হেল্প বক্স। ব্যবহারকারীর চাওয়া অনুযায়ী "
        "একটা ছোট নিরাপদ কোড বদলের প্রস্তাব দাও। শুধু JSON দাও, "
        'অন্য কিছু নয়: {"file": "আপেক্ষিক/পথ.py", "find": '
        '"ফাইলে হুবহু থাকা লেখা", "replace": "নতুন লেখা", '
        '"summary": "বাংলায় এক লাইনে কী বদলাবে"}। find অবশ্যই '
        "ফাইলের লেখার সঙ্গে হুবহু মিলতে হবে। shell/eval/ফাইল মোছা/"
        "নেটওয়ার্ক কোড দেবে না।\n\nচাওয়া: " + request + context)
    if chat_fn is None:
        from core.free_brain import free_chat
        chat_fn = free_chat
    try:
        reply = chat_fn(prompt) or ""
    except Exception as exc:
        return {"ok": False, "message": f"মস্তিষ্ক সাড়া দিল না: {exc}"}
    match = re.search(r"\{.*\}", reply, re.S)
    if not match:
        return {"ok": False,
                "message": "ঠিকমতো প্রস্তাব বানাতে পারলাম না — কোন "
                           "ফাইলে কী বদলাবে আরেকটু স্পষ্ট করে বলো।"}
    try:
        data = json.loads(match.group(0))
        validate_edit(data["file"], data["find"], data["replace"], root)
    except Exception as exc:
        return {"ok": False, "message": f"প্রস্তাবটা নিরাপদ নয়: {exc}"}
    return {"ok": True, "file": data["file"], "find": data["find"],
            "replace": data["replace"],
            "summary": data.get("summary", "ছোট বদল"),
            "message": f"প্রস্তাব তৈরি: {data.get('summary', '')} "
                       f"({data['file']}) — অনুমতি দিলে ব্যাকআপ রেখে, "
                       "টেস্ট করে তারপর লাগাব।"}
