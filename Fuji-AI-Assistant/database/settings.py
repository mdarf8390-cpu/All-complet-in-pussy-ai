"""Key/value settings stored in SQLite."""
from database.database import Database

class Settings:
    def __init__(self, db=None):
        self.db = db or Database()

    def get(self, key: str, default=None):
        value = self.db.get_setting(key)
        return default if value is None else value

    def set(self, key: str, value) -> None:
        self.db.set_setting(key, value)
