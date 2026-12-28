"""Gemini plugin — আসল HTTP কল, env key দিয়ে।

Key না থাকলে ভুয়া সফল উত্তর না দিয়ে পরিষ্কার বাংলায় জানিয়ে দেয়।
Config (env): GEMINI_API_KEY (আবশ্যক), GEMINI_MODEL (ঐচ্ছিক, default gemini-2.0-flash)।
"""

import os

import requests


class GeminiPlugin:
    def __init__(self, api_key=None, model=None):
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY", "")
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")

    def generate(self, prompt: str) -> str:
        if not self.api_key:
            return ("Gemini plugin ব্যবহার করতে GEMINI_API_KEY environment "
                    "variable-এ আপনার API key বসাতে হবে। এখনো কোনো key "
                    "দেওয়া হয়নি, তাই এই plugin উত্তর দিতে পারছে না।")
        try:
            resp = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.model}:generateContent",
                headers={"x-goog-api-key": self.api_key},
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=60,
            )
            resp.raise_for_status()
            parts = resp.json()["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts)
        except Exception as exc:
            return f"দুঃখিত, Gemini-এর সাথে যোগাযোগ করা যাচ্ছে না ({exc})।"
