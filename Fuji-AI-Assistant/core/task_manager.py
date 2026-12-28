"""Simple task list backed by core.memory."""
from core.memory import memory

class TaskManager:
    def add(self, title: str, priority: int = 1):
        return memory.add_task(title, success=False, result={"priority": priority, "status": "pending"})

    def pending(self):
        return memory.last_tasks(20) if hasattr(memory, "last_tasks") else []

    def complete(self, task_id: str) -> bool:
        tasks = getattr(memory, "tasks", None)
        if isinstance(tasks, list):
            for task in tasks:
                if isinstance(task, dict) and task.get("id") == task_id:
                    task["status"] = "done"
                    memory.save()
                    return True
        return False

task_manager = TaskManager()
