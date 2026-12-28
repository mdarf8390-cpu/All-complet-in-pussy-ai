"""গান সত্যিই বাজানো (PC) — search পেজে থেমে থাকা নয়।

v2.5: প্রথম ফলাফলের videoId বের করে watch লিংক খুলি।
v2.7.2: resolve আরও শক্ত — একাধিক প্যাটার্ন, watch?v= fallback,
ছোট timeout, ফলাফল cache; autoplay প্যারামিটারসহ সরাসরি play।
Stdlib only, key লাগে না।
"""
from __future__ import annotations

import re
import time
import urllib.request
from urllib.parse import quote_plus

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36")
_CACHE: dict[str, tuple[float, str]] = {}
_CACHE_TTL = 3600.0

_PATTERNS = (
    r'"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"',
    r'"compactVideoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"',
    r'"playlistVideoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"',
    r'/watch\?v=([A-Za-z0-9_-]{11})',
    r'"videoId":"([A-Za-z0-9_-]{11})"',
)


def _fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": _UA, "Accept-Language": "bn,en;q=0.9",
        "Cookie": "CONSENT=YES+1; SOCS=CAI"})
    with urllib.request.urlopen(req, timeout=6) as resp:
        return resp.read(2_500_000).decode("utf-8", "ignore")


def resolve_video_id(query: str) -> str | None:
    """প্রথম ফলাফলের videoId; ব্যর্থ হলে None।"""
    query = (query or "").strip()
    if not query:
        return None
    hit = _CACHE.get(query.lower())
    if hit and time.time() - hit[0] < _CACHE_TTL:
        return hit[1]
    urls = (
        # sp=EgIQAQ%3D%3D -> শুধু video ফলাফল (channel/playlist বাদ)
        "https://www.youtube.com/results?search_query="
        + quote_plus(query) + "&hl=en&sp=EgIQAQ%253D%253D",
        "https://www.youtube.com/results?search_query="
        + quote_plus(query) + "&hl=en",
        "https://music.youtube.com/search?q=" + quote_plus(query),
    )
    for url in urls:
        try:
            html = _fetch(url)
        except Exception:
            continue
        for pattern in _PATTERNS:
            for vid in re.findall(pattern, html):
                if vid and len(vid) == 11:
                    _CACHE[query.lower()] = (time.time(), vid)
                    return vid
    return None


def play_url(query: str, music: bool = False) -> str:
    """বাজানোর URL: watch লিংক (autoplay), না হলে search fallback।"""
    vid = resolve_video_id(query)
    if vid:
        host = "music.youtube.com" if music else "www.youtube.com"
        return f"https://{host}/watch?v={vid}&autoplay=1&feature=share"
    if music:
        return "https://music.youtube.com/search?q=" + quote_plus(query)
    return ("https://www.youtube.com/results?search_query="
            + quote_plus(query))
