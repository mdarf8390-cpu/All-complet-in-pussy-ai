"""Media playback helpers (open local file / URL with default player)."""
import os
import subprocess
import sys
import webbrowser

def play(target: str) -> bool:
    if target.startswith(("https://", "http://")):
        return bool(webbrowser.open(target))
    if not os.path.exists(target):
        return False
    try:
        if sys.platform.startswith("win"):
            os.startfile(target)  # noqa: S606 - user-requested local file
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
        return True
    except Exception:
        return False
