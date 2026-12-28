"""Process listing (read-only; no kill/terminate is exposed here).

``psutil`` when installed; otherwise Linux ``/proc`` parsing or
Windows ``tasklist`` CSV parsing.  Each entry is a dict with at least
``pid`` and ``name`` (plus ``memory_mb`` / ``cpu_percent`` when known).
"""

from __future__ import annotations

import csv
import io
import os
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional


def _via_psutil(limit: int) -> Optional[List[Dict]]:
    try:
        import psutil
    except Exception:
        return None
    processes = []
    for proc in psutil.process_iter(["pid", "name", "memory_info",
                                     "cpu_percent"]):
        try:
            info = proc.info
            memory = info.get("memory_info")
            processes.append({
                "pid": info.get("pid"),
                "name": info.get("name") or "",
                "memory_mb": round(memory.rss / 1e6, 1) if memory else None,
                "cpu_percent": info.get("cpu_percent"),
            })
        except Exception:
            continue
    return processes[:limit] if limit else processes


def _via_proc(limit: int) -> List[Dict]:
    processes = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            name = (entry / "comm").read_text(encoding="utf-8").strip()
            memory_mb = None
            for line in (entry / "status").read_text(
                    encoding="utf-8", errors="replace").splitlines():
                if line.startswith("VmRSS:"):
                    memory_mb = round(int(line.split()[1]) / 1024, 1)
                    break
            processes.append({"pid": int(entry.name), "name": name,
                              "memory_mb": memory_mb, "cpu_percent": None})
        except Exception:
            continue
    processes.sort(key=lambda p: p["pid"])
    return processes[:limit] if limit else processes


def _via_tasklist(limit: int) -> List[Dict]:
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"],
                             capture_output=True, text=True, timeout=10,
                             shell=False)
        rows = list(csv.reader(io.StringIO(out.stdout)))
    except Exception:
        return []
    processes = []
    for row in rows:
        if len(row) < 5:
            continue
        try:
            memory_mb = round(
                int(row[4].replace(",", "").replace(" K", "").strip())
                / 1024, 1)
        except ValueError:
            memory_mb = None
        processes.append({"pid": int(row[1]) if row[1].isdigit() else None,
                          "name": row[0], "memory_mb": memory_mb,
                          "cpu_percent": None})
    return processes[:limit] if limit else processes


def list_processes(limit: int = 0) -> List[Dict]:
    """All processes (or the first *limit*); ``[]`` only if every
    backend fails, which on a running OS should not happen."""
    result = _via_psutil(limit)
    if result is not None:
        return result
    if sys.platform.startswith("win"):
        return _via_tasklist(limit)
    if os.path.isdir("/proc"):
        return _via_proc(limit)
    return []


def top_processes(limit: int = 5, by: str = "memory") -> List[Dict]:
    """Heaviest processes by ``memory`` (default) or ``cpu``."""
    key = "cpu_percent" if by == "cpu" else "memory_mb"
    processes = [p for p in list_processes() if p.get(key) is not None]
    processes.sort(key=lambda p: p[key], reverse=True)
    return processes[: max(0, int(limit))]


def find_process(name: str) -> List[Dict]:
    """Processes whose name contains *name* (case-insensitive)."""
    needle = (name or "").lower()
    return [p for p in list_processes()
            if needle and needle in (p.get("name") or "").lower()]


__all__ = ["list_processes", "top_processes", "find_process"]
