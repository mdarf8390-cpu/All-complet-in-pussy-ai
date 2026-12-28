"""DeepSeek plugin — আসল HTTP কল, env key দিয়ে।

Key না থাকলে ভুয়া সফল উত্তর না দিয়ে পরিষ্কার বাংলায় জানিয়ে দেয়।
Config (env): DEEPSEEK_API_KEY (আবশ্যক), DEEPSEEK_MODEL (ঐচ্ছিক, default deepseek-chat)।
"""

import os

import requests


class DeepSeekPlugin:
    def __init__(self, api_key=None, model=None):
        self.api_key = api_key or os.environ.get("DEEPSEEK_API_KEY", "")
        self.model = model or os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

    def generate(self, prompt: str) -> str:
        if not self.api_key:
            return ("DeepSeek plugin ব্যবহার করতে DEEPSEEK_API_KEY environment "
                    "variable-এ আপনার API key বসাতে হবে। এখনো কোনো key "
                    "দেওয়া হয়নি, তাই এই plugin উত্তর দিতে পারছে না।")
        try:
            resp = requests.post(
                "https://api.deepseek.com/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model,
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=60,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
        except Exception as exc:
            return f"দুঃখিত, DeepSeek-এর সাথে যোগাযোগ করা যাচ্ছে না ({exc})।"
