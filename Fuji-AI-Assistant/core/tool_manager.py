"""Registry of callable tools the assistant may use."""
from typing import Any, Callable, Dict

class ToolManager:
    def __init__(self):
        self._tools: Dict[str, Callable] = {}

    def register(self, name: str, func: Callable) -> None:
        self._tools[name] = func

    def call(self, name: str, **kwargs) -> Any:
        if name not in self._tools:
            raise KeyError(f"Unknown tool: {name}")
        return self._tools[name](**kwargs)

    def names(self):
        return sorted(self._tools)

tool_manager = ToolManager()
