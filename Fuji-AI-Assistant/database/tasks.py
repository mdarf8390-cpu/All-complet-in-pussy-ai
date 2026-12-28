"""Task records stored as memories with category 'task'."""
import json
import time
import uuid

from database.database import Database

class Tasks:
    def __init__(self, db=None):
        self.db = db or Database()

    def add(self, title: str, priority: int = 1) -> str:
        task_id = str(uuid.uuid4())
        self.db.save_memory("task", f"task:{task_id}", json.dumps(
            {"id": task_id, "title": title, "priority": priority,
             "status": "pending", "created": time.time()}, ensure_ascii=False))
        return task_id

    def get(self, task_id: str):
        raw = self.db.get_memory(f"task:{task_id}")
        return json.loads(raw) if raw else None
