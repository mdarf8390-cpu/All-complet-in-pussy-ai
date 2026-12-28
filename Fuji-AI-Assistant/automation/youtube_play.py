"""v2.5: গান সত্যিই বাজানো (PC) — search পেজে থেমে থাকা নয়।

আগে "ইউটিউবে X চালাও" শুধু results পেজ খুলত, play হতো না।
এখন প্রথম ফলাফলের videoId বের করে watch লিংক খুলি — খুললেই
বাজে (autoplay)। id বের করা না গেলে search পেজই fallback।
Stdlib only, key লাগে না।
"""
from __future__ import annotations

import re
import urllib.request
from urllib.parse import quote_plus

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


def resolve_video_id(query: str) -> str | None:
    """প্রথম ফলাফলের videoId; ব্যর্থ হলে None।"""
    for url in (
        "https://www.youtube.com/results?search_query="
        + quote_plus(query) + "&hl=en",
        "https://music.youtube.com/search?q=" + quote_plus(query),
    ):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": _UA, "Accept-Language": "bn,en",
                "Cookie": "CONSENT=YES+1"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                html = resp.read(2_500_000).decode("utf-8", "ignore")
            m = re.search(
                r'"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"', html)
            if m:
                return m.group(1)
            m = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', html)
            if m:
                return m.group(1)
        except Exception:
            continue
    return None


def play_url(query: str, music: bool = False) -> str:
    """বাজানোর URL: watch লিংক (autoplay), না হলে search fallback।"""
    vid = resolve_video_id(query)
    if vid:
        host = "music.youtube.com" if music else "www.youtube.com"
        return f"https://{host}/watch?v={vid}&autoplay=1"
    if music:
        return "https://music.youtube.com/search?q=" + quote_plus(query)
    return ("https://www.youtube.com/results?search_query="
            + quote_plus(query))
