"""In-memory conversation history (persistent copy lives in core.memory)."""
from collections import deque
from dataclasses import dataclass, field
import time
from typing import List

@dataclass
class Turn:
    role: str
    text: str
    timestamp: float = field(default_factory=time.time)

class Conversation:
    def __init__(self, max_turns: int = 50):
        self.turns = deque(maxlen=max_turns)

    def add(self, role: str, text: str) -> Turn:
        turn = Turn(role=role, text=text)
        self.turns.append(turn)
        return turn

    def history(self, limit: int = 10) -> List[Turn]:
        return list(self.turns)[-limit:]

    def as_text(self, limit: int = 10) -> str:
        return "\n".join(f"{t.role}: {t.text}" for t in self.history(limit))

    def clear(self) -> None:
        self.turns.clear()

conversation = Conversation()
