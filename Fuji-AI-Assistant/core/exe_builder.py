# -*- coding: utf-8 -*-
"""core/exe_builder.py — Ayesha.exe নিজে নিজে বানানো (v2.7.8).

আরাফাতের চাওয়া: PC অ্যাপ যেন সাধারণ অ্যাপের মতো হয়, bat-এর
ঝামেলা না থাকে। আগে আলাদা করে build_setup.bat চালাতে হতো।
এখন প্রথমবার Ayesha চালু হলেই (setup_and_run.bat / run.bat /
python main.py — যেভাবেই হোক) পেছনে নিজে থেকে:

  1. PyInstaller না থাকলে শুধু সেটাই ইনস্টল করে,
  2. build_app.spec দিয়ে আইকনসহ Ayesha.exe বানায়,
  3. Desktop + Start Menu-তে "Ayesha" শর্টকাট বানায়।

অ্যাপ খুলতে দেরি হয় না — বিল্ড পেছনে চলে, শেষ হলে চ্যাটে
জানিয়ে দেয়। তারপর থেকে Desktop শর্টকাট / Ayesha.exe ডাবল
ক্লিক করলেই চলবে, bat লাগবে না।

নিরাপত্তা/হালকা রাখা:
* শুধু Windows-এ, শুধু source থেকে চালালে (frozen EXE নিজেকে
  আবার বানায় না)। AYESHA_AUTO_EXE=0 দিলে বন্ধ।
* কোড বদলালে (self-update/নতুন zip) পরের source-চালুতে
  fingerprint মিলিয়ে নিজে আবার বানায়; কোড না বদলালে বানায় না।
* একসঙ্গে দুটো বিল্ড নয় (lock ফাইল, পুরনো lock নিজে ছাড়ে)।
* বিল্ড ব্যর্থ হলে অ্যাপ থামে না; ১ ঘণ্টা পরের আগে আবার
  চেষ্টা করে না, যাতে CPU/ইন্টারনেটে চাপ না পড়ে।
* PyInstaller প্রসেস below-normal priority-তে চলে, যাতে
  কথা বলা/অন্য কাজে ল্যাগ না হয়। GPU এতে লাগেই না।
* Ayesha.exe তখন চলমান থাকলে (ফাইল lock) নতুনটা
  Ayesha.new.exe হয়ে থাকে; অ্যাপ বন্ধ হলেই নিজে বদলে যায়।
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import time

logger = logging.getLogger("AYESHA_EXE")
ROOT = pathlib.Path(__file__).resolve().parent.parent
STAMP_NAME = ".ayesha-exe-stamp.json"
LOCK_NAME = ".ayesha-exe-build.lock"
PENDING_NAME = ".ayesha-exe-pending.json"
RETRY_AFTER_S = 3600
LOCK_STALE_S = 1800
# Fingerprint-এ শুধু অ্যাপের আসল কোড; টেস্ট/ডেটা/লগ বাদ।
_SKIP_DIRS = {"tests", "__pycache__", ".venv", "dist", "build",
              ".git", "database", "ayesha-remote-app",
              "android-wrapper", "legacy"}
_SKIP_FILES = {"ayesha_settings.json", "avatar_config.json"}


def _is_windows() -> bool:
    return sys.platform.startswith("win")


def source_fingerprint(root: pathlib.Path | None = None) -> str:
    """অ্যাপ কোডের ছাপ — কোড বদলালেই বদলায়, ডেটা বদলালে নয়।"""
    root = pathlib.Path(root or ROOT)
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root)
        if any(part in _SKIP_DIRS or part.startswith(".")
               for part in rel.parts):
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        digest.update(str(rel).encode())
        digest.update(hashlib.sha256(data).digest())
    for extra in ("build_app.spec", "requirements.txt"):
        path = root / extra
        if path.is_file():
            digest.update(extra.encode())
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _read_json(path: pathlib.Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_json(path: pathlib.Path, data: dict) -> None:
    try:
        path.write_text(json.dumps(data), encoding="utf-8")
    except Exception:
        pass


def needs_build(root: pathlib.Path | None = None,
                now: float | None = None) -> bool:
    """EXE নেই / পুরনো কোডের / ছোট-ভাঙা হলে True।"""
    root = pathlib.Path(root or ROOT)
    if os.environ.get("AYESHA_AUTO_EXE", "1") == "0":
        return False
    exe = root / "Ayesha.exe"
    stamp = _read_json(root / STAMP_NAME)
    if exe.is_file() and exe.stat().st_size > 1_000_000 and \
            stamp.get("fingerprint") == source_fingerprint(root):
        return False
    # ব্যর্থ বিল্ড বারবার চেষ্টা করে CPU খাবে না।
    last_fail = float(stamp.get("last_failed_at") or 0)
    if last_fail and (now or time.time()) - last_fail < RETRY_AFTER_S \
            and exe.is_file():
        return False
    if last_fail and (now or time.time()) - last_fail < 600:
        return False
    return True


def ensure_icon(root: pathlib.Path) -> pathlib.Path:
    icon = root / "ayesha.ico"
    if not icon.is_file():
        b64 = root / "ayesha.ico.b64"
        if b64.is_file():
            icon.write_bytes(base64.b64decode(
                b64.read_text(encoding="utf-8")))
    return icon


def make_shortcuts(root: pathlib.Path) -> bool:
    """Desktop + Start Menu শর্টকাট (আইকনসহ)। Windows ছাড়া নয়।"""
    if not _is_windows():
        return False
    exe = root / "Ayesha.exe"
    icon = ensure_icon(root)
    script = (
        "$w=New-Object -ComObject WScript.Shell;"
        "foreach($d in @([Environment]::GetFolderPath('Desktop'),"
        "[Environment]::GetFolderPath('Programs'))){"
        "$s=$w.CreateShortcut($d+'\\Ayesha.lnk');"
        f"$s.TargetPath='{exe}';$s.WorkingDirectory='{root}';"
        f"$s.IconLocation='{icon},0';"
        "$s.Description='Ayesha - Bangla AI Assistant';$s.Save()}"
    )
    try:
        return subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            timeout=60).returncode == 0
    except Exception as exc:
        logger.warning("shortcut failed: %s", exc)
        return False


def _run_low_priority(command, cwd, log_file) -> int:
    """Below-normal priority-তে চালাও, যাতে ল্যাগ না হয়।"""
    with open(log_file, "ab") as log:
        proc = subprocess.Popen(command, cwd=str(cwd),
                                stdout=log, stderr=log)
        try:
            import psutil
            proc_ps = psutil.Process(proc.pid)
            if _is_windows():
                proc_ps.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
            else:
                proc_ps.nice(10)
        except Exception:
            pass
        return proc.wait()


def _swap_when_free(root: pathlib.Path) -> None:
    """চলমান EXE বন্ধ হলেই Ayesha.new.exe জায়গা নেবে।"""
    new = root / "Ayesha.new.exe"
    exe = root / "Ayesha.exe"
    pending = _read_json(root / PENDING_NAME)
    for _ in range(24 * 60):  # সর্বোচ্চ ~২৪ ঘণ্টা অপেক্ষা
        try:
            os.replace(new, exe)
            break
        except OSError:
            time.sleep(60)
    else:
        return
    _write_json(root / STAMP_NAME, {
        "fingerprint": pending.get("fingerprint", ""),
        "built_at": time.time()})
    try:
        (root / PENDING_NAME).unlink()
    except OSError:
        pass
    make_shortcuts(root)


def build_exe(root: pathlib.Path | None = None,
              python: str | None = None) -> dict:
    """আসল বিল্ড। কখনো raise করে না; {status, ...} ফেরত দেয়।"""
    root = pathlib.Path(root or ROOT)
    python = python or sys.executable
    lock = root / LOCK_NAME
    try:
        if lock.is_file() and \
                time.time() - lock.stat().st_mtime < LOCK_STALE_S:
            return {"status": "already_building"}
        lock.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass
    log_file = root / "ayesha_exe_build.log"
    fingerprint = source_fingerprint(root)
    try:
        ensure_icon(root)
        # PyInstaller আছে কিনা দেখো; না থাকলে শুধু সেটাই নামাও।
        probe = subprocess.run(
            [python, "-c", "import PyInstaller"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if probe.returncode != 0:
            if _run_low_priority(
                    [python, "-m", "pip", "install", "pyinstaller"],
                    root, log_file) != 0:
                raise RuntimeError("PyInstaller install failed")
        if _run_low_priority(
                [python, "-m", "PyInstaller", "--clean",
                 "--noconfirm", "build_app.spec"],
                root, log_file) != 0:
            raise RuntimeError("PyInstaller build failed")
        built = root / "dist" / "Ayesha.exe"
        if not built.is_file() or built.stat().st_size < 1_000_000:
            raise RuntimeError("built Ayesha.exe missing/too small")
        try:
            os.replace(built, root / "Ayesha.exe")
            swapped = True
        except OSError:
            # EXE এখন চলছে — বন্ধ হলেই বদলে যাবে।
            shutil.copy2(built, root / "Ayesha.new.exe")
            _write_json(root / PENDING_NAME,
                        {"fingerprint": fingerprint})
            threading.Thread(target=_swap_when_free, args=(root,),
                             daemon=True).start()
            swapped = False
        if swapped:
            _write_json(root / STAMP_NAME, {
                "fingerprint": fingerprint, "built_at": time.time()})
            make_shortcuts(root)
        logger.info("Ayesha.exe built (swapped=%s)", swapped)
        return {"status": "built", "swapped": swapped}
    except Exception as exc:
        logger.warning("Ayesha.exe build failed: %s", exc)
        stamp = _read_json(root / STAMP_NAME)
        stamp["last_failed_at"] = time.time()
        _write_json(root / STAMP_NAME, stamp)
        return {"status": "error", "error": str(exc)}
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def start_background(on_done=None,
                     root: pathlib.Path | None = None
                     ) -> threading.Thread | None:
    """প্রথম চালুতে পেছনে বিল্ড শুরু করো; অ্যাপ আটকাবে না।"""
    root = pathlib.Path(root or ROOT)
    if not _is_windows() or getattr(sys, "frozen", False):
        return None
    if not needs_build(root):
        # EXE আগেই আছে — শর্টকাট হারিয়ে গেলে ফিরিয়ে দাও।
        make_shortcuts(root)
        return None

    def work():
        result = build_exe(root)
        if on_done:
            try:
                on_done(result)
            except Exception:
                pass

    thread = threading.Thread(target=work, name="ayesha-exe-build",
                              daemon=True)
    thread.start()
    return thread


if __name__ == "__main__":
    # হাতে বিল্ড: python -m core.exe_builder
    print(build_exe())
