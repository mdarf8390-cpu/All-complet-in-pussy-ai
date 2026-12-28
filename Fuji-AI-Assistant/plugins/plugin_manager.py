"""Plugin manager — headless-safe, কোনো GUI/network ছাড়াই import হয়।

Default plugin Qwen (local Ollama)। Cloud plugin (OpenAI/Gemini/DeepSeek)
register করা থাকে, কিন্তু তাদের API key env-এ না থাকলে তারা পরিষ্কার
বাংলায় জানিয়ে দেয় — ভুয়া উত্তর দেয় না।
"""

from typing import Dict, Optional

from plugins.deepseek_plugin import DeepSeekPlugin
from plugins.gemini_plugin import GeminiPlugin
from plugins.openai_plugin import OpenAIPlugin
from plugins.qwen_plugin import QwenPlugin


class PluginManager:
    def __init__(self):
        self.plugins: Dict[str, object] = {}
        for name, plugin in [
            ("qwen", QwenPlugin()),
            ("openai", OpenAIPlugin()),
            ("gemini", GeminiPlugin()),
            ("deepseek", DeepSeekPlugin()),
        ]:
            self.register(name, plugin)
        self.current = self.plugins["qwen"]
        self.current_name = "qwen"

    def register(self, name: str, plugin) -> None:
        self.plugins[name] = plugin

    def use(self, name: str) -> bool:
        """Plugin বদলাও। অজানা নাম হলে crash না করে False ফেরত দাও।"""
        if name not in self.plugins:
            return False
        self.current = self.plugins[name]
        self.current_name = name
        return True

    def ask(self, prompt: str) -> str:
        if self.current is None:
            return "কোনো AI plugin বেছে নেওয়া হয়নি।"
        try:
            return self.current.generate(prompt)
        except Exception as exc:  # plugin নিজে সামলালেও শেষ রক্ষা
            return f"দুঃখিত, plugin-এ সমস্যা হয়েছে ({exc})।"

    def available(self):
        return list(self.plugins.keys())
