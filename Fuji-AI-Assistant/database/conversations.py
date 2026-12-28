"""Conversation persistence helpers on top of database.Database."""
from database.database import Database

class Conversations:
    def __init__(self, db=None):
        self.db = db or Database()

    def add(self, role: str, message: str) -> None:
        self.db.save_chat(role, message)

    def recent(self, limit: int = 20):
        return self.db.last_chat(limit)
