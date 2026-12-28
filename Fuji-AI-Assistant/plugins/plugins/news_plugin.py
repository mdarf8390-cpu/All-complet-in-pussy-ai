"""News plugin: headlines from an RSS feed (stdlib urllib + XML).

Default feed is BBC Bangla.  Offline / bad feed -> clear Bengali
message.  ``parse_rss`` is pure and separately testable.

    আজকের খবর বলো  /  news
"""

from __future__ import annotations

import logging
import urllib.request
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional

from utils.helpers import to_bengali_digits

logger = logging.getLogger(__name__)

DEFAULT_FEED_URL = "https://feeds.bbci.co.uk/bengali/rss.xml"
OFFLINE_MESSAGE_BN = ("দুঃখিত, খবর আনতে পারলাম না — "
                      "ইন্টারনেট সংযোগ আছে কিনা দেখো।")


def parse_rss(xml_text: str, limit: int = 5) -> List[Dict[str, str]]:
    """RSS XML -> [{title, link, description}, ...]. Bad XML -> []."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        if not title:
            continue
        items.append({
            "title": title,
            "link": (item.findtext("link") or "").strip(),
            "description": (item.findtext("description") or "").strip(),
        })
        if len(items) >= max(1, int(limit)):
            break
    return items


def fetch_news(feed_url: str = DEFAULT_FEED_URL, limit: int = 5,
               timeout: float = 10.0) -> Dict:
    """``{ok, items}`` or ``{ok: False, message_bn}``; never raises."""
    try:
        request = urllib.request.Request(
            feed_url, headers={"User-Agent": "Ayesha-Bangla-Assistant"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            xml_text = response.read().decode("utf-8", errors="replace")
    except Exception as exc:
        logger.info("News fetch failed: %s", exc)
        return {"ok": False, "items": [], "message_bn": OFFLINE_MESSAGE_BN}
    items = parse_rss(xml_text, limit=limit)
    if not items:
        return {"ok": False, "items": [], "message_bn": OFFLINE_MESSAGE_BN}
    return {"ok": True, "items": items}


def headlines_bn(limit: int = 5, feed_url: str = DEFAULT_FEED_URL) -> str:
    result = fetch_news(feed_url=feed_url, limit=limit)
    if not result["ok"]:
        return result["message_bn"]
    lines = ["আজকের প্রধান খবর:"]
    for index, item in enumerate(result["items"], start=1):
        lines.append(f"{to_bengali_digits(index)}. {item['title']}")
    return "\n".join(lines)


class NewsPlugin:
    name = "news"
    description_bn = "খবরের শিরোনাম (BBC বাংলা RSS)"

    def can_handle(self, text: str) -> bool:
        lowered = str(text or "").lower()
        return "খবর" in lowered or "সংবাদ" in lowered or "news" in lowered

    def handle(self, text: str) -> str:
        return headlines_bn()


news_plugin = NewsPlugin()

__all__ = ["NewsPlugin", "news_plugin", "fetch_news", "parse_rss",
           "headlines_bn", "DEFAULT_FEED_URL"]
