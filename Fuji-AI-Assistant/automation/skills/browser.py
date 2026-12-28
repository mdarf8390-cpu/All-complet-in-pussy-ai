"""Generic browser skill."""
import webbrowser
from urllib.parse import quote_plus

from automation.skills.base import BaseSkill

class BrowserSkill(BaseSkill):
    def open(self, url: str = "https://www.google.com"):
        if url.startswith(("https://", "http://")):
            webbrowser.open(url)
            return True
        return False

    def search(self, query: str):
        webbrowser.open(f"https://www.google.com/search?q={quote_plus(query)}")
        return True
