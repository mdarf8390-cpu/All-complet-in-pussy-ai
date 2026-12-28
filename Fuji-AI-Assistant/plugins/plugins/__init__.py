"""Ayesha feature plugins (calculator, calendar, weather, translator,
news, email).

Each plugin exposes ``name``, ``description_bn``, ``can_handle(text)``
and ``handle(text) -> str`` so a router can dispatch a Bengali command
to the first plugin that claims it::

    from plugins.plugins import PLUGINS, route
    route("হিসাব করো ২+৩")   # -> "২+৩ = ৫"
    route("কেমন আছো")        # -> None (no plugin claims it; chat brain)

Note: the parent ``plugins`` package holds the LLM provider plugins
(qwen/openai/gemini/deepseek); this nested package holds feature
plugins.  All imports here are headless-safe (no network/GUI at import).
"""

from typing import List, Optional

from plugins.plugins.calculator_plugin import CalculatorPlugin
from plugins.plugins.calendar_plugin import CalendarPlugin
from plugins.plugins.email_plugin import EmailPlugin
from plugins.plugins.news_plugin import NewsPlugin
from plugins.plugins.translator_plugin import TranslatorPlugin
from plugins.plugins.weather_plugin import WeatherPlugin

PLUGINS: List = [
    CalculatorPlugin(),
    CalendarPlugin(),
    WeatherPlugin(),
    TranslatorPlugin(),
    NewsPlugin(),
    EmailPlugin(),
]


def route(text: str) -> Optional[str]:
    """First claiming plugin's reply, or None if none claims *text*."""
    for plugin in PLUGINS:
        try:
            if plugin.can_handle(text):
                return plugin.handle(text)
        except Exception:
            continue
    return None


__all__ = ["PLUGINS", "route", "CalculatorPlugin", "CalendarPlugin",
           "WeatherPlugin", "TranslatorPlugin", "NewsPlugin", "EmailPlugin"]
