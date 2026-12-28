# -*- coding: utf-8 -*-
"""core/self_update.py — safe periodic self-update from GitHub (v2.7.5).

Arafat asked Ayesha to update herself from GitHub periodically,
safely.  Rules that keep it safe:

* Source is fixed: mdarf8390-cpu/All-complet-in-pussy-ai, branch
  main, folder Fuji-AI-Assistant/ only.  Nothing else is fetched.
* Text/code files only (.py .txt .md .json .bat .spec .example);
  binaries (apk/zip/exe/ico/png/db) are never downloaded/applied.
* User data is never touched: settings, avatar config, database/,
  memory, .env, credentials/vault, logs are excluded even if the
  repo contains them.
* Every changed .py file must compile before it replaces anything;
  one bad file aborts the whole update (nothing half-applied).
* Replaced files are backed up first under
  Documents/Ayesha-Data/update_backup/<timestamp>/.
* Writes are atomic (temp file + os.replace), size-capped
  (2 MB/file, 16 MB total), path-traversal-proof.
* Checks at most every AYESHA_UPDATE_INTERVAL_H hours (default 6),
  remembers the last applied commit, and does nothing when the
  commit is unchanged.  AYESHA_AUTO_UPDATE=0 disables it.
* Applied updates take effect on next launch (no hot-swap of
  running code); the caller is told to restart Ayesha.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import pathlib
import shutil
import threading
import time
import urllib.request

logger = logging.getLogger("AYESHA_UPDATE")

OWNER = "mdarf8390-cpu"
REPO = "All-complet-in-pussy-ai"
BRANCH = "main"
PREFIX = "Fuji-AI-Assistant/"
API = f"https://api.github.com/repos/{OWNER}/{REPO}"
RAW = f"https://raw.githubusercontent.com/{OWNER}/{REPO}/{BRANCH}/"
ALLOWED_SUFFIXES = {".py", ".txt", ".md", ".json", ".bat", ".spec",
                    ".example", ".gitignore"}
EXCLUDED_NAMES = {"ayesha_settings.json", "avatar_config.json",
                  ".env", "ayesha_actions.log", "CHECKSUMS.txt"}
EXCLUDED_DIRS = {"database", "memory", "__pycache__", ".git",
                 "ayesha-remote-app", "android-wrapper"}
MAX_FILE = 2 * 1024 * 1024
MAX_TOTAL = 16 * 1024 * 1024
ROOT = pathlib.Path(__file__).resolve().parent.parent


def _state_path() -> pathlib.Path:
    base = pathlib.Path.home() / "Documents" / "Ayesha-Data"
    try:
        base.mkdir(parents=True, exist_ok=True)
    except Exception:
        base = ROOT
    return base / "update_state.json"


def _load_state() -> dict:
    try:
        return json.loads(_state_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(state: dict) -> None:
    try:
        _state_path().write_text(json.dumps(state), encoding="utf-8")
    except Exception:
        pass


def _fetch(url: str, timeout: float = 15) -> bytes:
    req = urllib.request.Request(
        url, headers={"User-Agent": "AyeshaSelfUpdate/2.7.5",
                      "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(MAX_TOTAL + 1)


def _git_blob_sha(data: bytes) -> str:
    return hashlib.sha1(
        b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def _allowed(rel: str) -> bool:
    parts = pathlib.PurePosixPath(rel).parts
    if any(p in EXCLUDED_DIRS or p.startswith(".") and p != ".gitignore"
           for p in parts):
        return False
    if parts[-1] in EXCLUDED_NAMES:
        return False
    return pathlib.PurePosixPath(rel).suffix.lower() in ALLOWED_SUFFIXES \
        or parts[-1] == ".gitignore"


def check_and_apply(root: pathlib.Path | None = None,
                    fetch=_fetch) -> dict:
    """One update check. Returns {status, commit, changed:[...]}.

    status: disabled | up_to_date | updated | error.  Never raises.
    """
    root = pathlib.Path(root or ROOT)
    if os.environ.get("AYESHA_AUTO_UPDATE", "1") == "0":
        return {"status": "disabled", "changed": []}
    try:
        commit = json.loads(fetch(
            f"{API}/commits/{BRANCH}"))["sha"]
        state = _load_state()
        if state.get("commit") == commit:
            return {"status": "up_to_date", "commit": commit,
                    "changed": []}
        tree = json.loads(fetch(
            f"{API}/git/trees/{commit}?recursive=1"))
        changed, total = [], 0
        for entry in tree.get("tree", []):
            path = entry.get("path", "")
            if entry.get("type") != "blob" or not path.startswith(PREFIX):
                continue
            rel = path[len(PREFIX):]
            if not rel or ".." in pathlib.PurePosixPath(rel).parts:
                continue
            if not _allowed(rel) or entry.get("size", 0) > MAX_FILE:
                continue
            local = root / rel
            try:
                if local.is_file() and \
                        _git_blob_sha(local.read_bytes()) == entry["sha"]:
                    continue
            except Exception:
                pass
            total += entry.get("size", 0)
            if total > MAX_TOTAL:
                return {"status": "error", "changed": [],
                        "error": "update too large"}
            changed.append((rel, entry["sha"]))
        if not changed:
            _save_state({"commit": commit, "checked": time.time()})
            return {"status": "up_to_date", "commit": commit,
                    "changed": []}
        # Download + validate EVERYTHING before touching any file.
        downloads = {}
        for rel, sha in changed:
            data = fetch(RAW + PREFIX + rel)
            if len(data) > MAX_FILE or _git_blob_sha(data) != sha:
                return {"status": "error", "changed": [],
                        "error": f"hash mismatch {rel}"}
            data.decode("utf-8")  # text only, strict
            if rel.endswith(".py"):
                compile(data.decode("utf-8"), rel, "exec")
            downloads[rel] = data
        # Backup, then atomic replace.
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = (_state_path().parent / "update_backup" / stamp)
        for rel, data in downloads.items():
            local = root / rel
            if local.is_file():
                dest = backup / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(local, dest)
            local.parent.mkdir(parents=True, exist_ok=True)
            tmp = local.with_suffix(local.suffix + ".update-tmp")
            tmp.write_bytes(data)
            os.replace(tmp, local)
        _save_state({"commit": commit, "checked": time.time(),
                     "changed": sorted(downloads)})
        logger.info("self-update applied %s: %s", commit[:8],
                    sorted(downloads))
        return {"status": "updated", "commit": commit,
                "changed": sorted(downloads)}
    except Exception as exc:  # offline etc: stay quiet, retry later
        logger.info("self-update check skipped: %s", exc)
        return {"status": "error", "changed": [], "error": str(exc)}


def start_periodic(on_update=None) -> threading.Thread | None:
    """Background checker: first check after 60s, then every
    AYESHA_UPDATE_INTERVAL_H hours (default 6).  on_update(result)
    is called only when files actually changed."""
    if os.environ.get("AYESHA_AUTO_UPDATE", "1") == "0":
        return None
    try:
        interval = max(1.0, float(os.environ.get(
            "AYESHA_UPDATE_INTERVAL_H", "6"))) * 3600
    except ValueError:
        interval = 6 * 3600

    def loop():
        time.sleep(60)
        while True:
            result = check_and_apply()
            if result.get("status") == "updated" and on_update:
                try:
                    on_update(result)
                except Exception:
                    pass
            time.sleep(interval)

    thread = threading.Thread(target=loop, name="ayesha-self-update",
                              daemon=True)
    thread.start()
    return thread
