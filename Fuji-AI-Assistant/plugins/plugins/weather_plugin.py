"""Weather plugin via Open-Meteo (free, no API key).

Defaults to Dhaka; a city name is resolved through Open-Meteo's free
geocoding API.  Offline / unknown city -> a clear Bengali message,
never a fabricated forecast.

    ঢাকার আবহাওয়া কেমন?  /  weather in Chattogram
"""

from __future__ import annotations

import json
import logging
import re
import urllib.parse
import urllib.request
from typing import Dict, Optional

from utils.helpers import to_bengali_digits

logger = logging.getLogger(__name__)

DHAKA = {"name": "ঢাকা", "latitude": 23.8103, "longitude": 90.4125}
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"

# WMO weather codes -> Bengali description.
_WMO_BN = {
    0: "পরিষ্কার আকাশ", 1: "প্রায় পরিষ্কার", 2: "আংশিক মেঘলা",
    3: "মেঘলা", 45: "কুয়াশা", 48: "কুয়াশা", 51: "হালকা গুঁড়ি বৃষ্টি",
    53: "গুঁড়ি বৃষ্টি", 55: "ঘন গুঁড়ি বৃষ্টি", 61: "হালকা বৃষ্টি",
    63: "বৃষ্টি", 65: "ভারী বৃষ্টি", 71: "হালকা তুষার", 73: "তুষার",
    75: "ভারী তুষার", 80: "হালকা বৃষ্টির ঝাপটা", 81: "বৃষ্টির ঝাপটা",
    82: "ভারী বৃষ্টির ঝাপটা", 95: "বজ্রঝড়", 96: "শিলাবৃষ্টিসহ বজ্রঝড়",
    99: "শিলাবৃষ্টিসহ বজ্রঝড়",
}

OFFLINE_MESSAGE_BN = ("দুঃখিত, আবহাওয়ার তথ্য আনতে পারলাম না — "
                      "ইন্টারনেট সংযোগ আছে কিনা দেখো।")


def _get_json(url: str, timeout: float = 10.0) -> Optional[dict]:
    try:
        request = urllib.request.Request(
            url, headers={"User-Agent": "Ayesha-Bangla-Assistant"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        logger.info("Weather fetch failed: %s", exc)
        return None


def geocode(city: str) -> Optional[Dict]:
    """City name -> {name, latitude, longitude} or None."""
    query = urllib.parse.urlencode(
        {"name": city, "count": 1, "language": "bn", "format": "json"})
    data = _get_json(f"{GEOCODE_URL}?{query}")
    results = (data or {}).get("results") or []
    if not results:
        return None
    first = results[0]
    return {"name": first.get("name", city),
            "latitude": first["latitude"], "longitude": first["longitude"]}


def get_weather(latitude: float = DHAKA["latitude"],
                longitude: float = DHAKA["longitude"],
                place_name: str = DHAKA["name"]) -> Dict:
    """Current weather dict: {ok, place, temperature_c, description_bn,
    humidity, wind_kmh} or {ok: False, message_bn}."""
    query = urllib.parse.urlencode({
        "latitude": latitude, "longitude": longitude,
        "current": "temperature_2m,relative_humidity_2m,weather_code,"
                   "wind_speed_10m",
        "timezone": "auto",
    })
    data = _get_json(f"{FORECAST_URL}?{query}")
    current = (data or {}).get("current")
    if not current:
        return {"ok": False, "message_bn": OFFLINE_MESSAGE_BN}
    return {
        "ok": True,
        "place": place_name,
        "temperature_c": current.get("temperature_2m"),
        "humidity": current.get("relative_humidity_2m"),
        "wind_kmh": current.get("wind_speed_10m"),
        "description_bn": _WMO_BN.get(current.get("weather_code"),
                                      "আবহাওয়া জানা নেই"),
    }


def weather_bn(city: Optional[str] = None) -> str:
    """Speakable Bengali weather line for *city* (default Dhaka)."""
    if city:
        place = geocode(city)
        if place is None:
            return f"দুঃখিত, '{city}' জায়গাটা খুঁজে পেলাম না।"
        result = get_weather(place["latitude"], place["longitude"],
                             place["name"])
    else:
        result = get_weather()
    if not result["ok"]:
        return result["message_bn"]
    temp = to_bengali_digits(round(result["temperature_c"]))
    text = (f"{result['place']}য় এখন {result['description_bn']}, "
            f"তাপমাত্রা {temp}° সেলসিয়াস")
    if result.get("humidity") is not None:
        text += f", আর্দ্রতা {to_bengali_digits(result['humidity'])}%"
    return text + "।"


class WeatherPlugin:
    name = "weather"
    description_bn = "আবহাওয়ার খবর (Open-Meteo, ডিফল্ট ঢাকা)"

    def can_handle(self, text: str) -> bool:
        lowered = str(text or "").lower()
        return "আবহাওয়া" in lowered or "আবহাওয়া" in lowered \
            or "weather" in lowered

    def handle(self, text: str) -> str:
        match = re.search(r"weather in ([A-Za-z ]+)", str(text), re.I)
        if match:
            return weather_bn(match.group(1).strip())
        # "ঢাকার আবহাওয়া" / "চট্টগ্রামে আবহাওয়া" -> try the place word.
        match = re.search(r"^(\S+?)(?:র|ে|তে|য়)?\s+আবহাওয়া", str(text).strip())
        if match and match.group(1) not in ("আজকের", "আজ", "এখনকার"):
            return weather_bn(match.group(1))
        return weather_bn()


weather_plugin = WeatherPlugin()

__all__ = ["WeatherPlugin", "weather_plugin", "get_weather",
           "weather_bn", "geocode", "DHAKA"]
