"""Long-term user facts (name, preferences) in SQLite."""
from database.database import Database

class UserMemory:
    def __init__(self, db=None):
        self.db = db or Database()

    def remember(self, key: str, value: str) -> None:
        self.db.save_memory("user", f"user:{key}", value)

    def recall(self, key: str, default=None):
        value = self.db.get_memory(f"user:{key}")
        return default if value is None else value
