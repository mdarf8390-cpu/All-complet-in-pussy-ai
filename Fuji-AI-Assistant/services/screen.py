"""Screen service — minimal screenshot/size helpers (lazy PIL import)।"""


class ScreenService:
    def size(self):
        """(width, height) অথবা পাওয়া না গেলে None।"""
        try:
            import pyautogui

            width, height = pyautogui.size()
            return int(width), int(height)
        except Exception:
            return None

    def screenshot(self, path: str = "screenshot.png"):
        """Screenshot সেভ করে path ফেরত দাও; ব্যর্থ হলে None।"""
        try:
            from PIL import ImageGrab

            ImageGrab.grab().save(path)
            return path
        except Exception:
            return None
