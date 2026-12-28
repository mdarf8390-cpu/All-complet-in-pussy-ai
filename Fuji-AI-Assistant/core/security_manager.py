"""Password gate for sensitive tasks. Password comes from environment
AYESHA_MASTER_PASSWORD; if unset, verification always fails (safe default).
No hardcoded secrets.
"""

from __future__ import annotations

import hmac
import os
from typing import Optional


class SecurityManager:
    def __init__(self, master_password: Optional[str] = None):
        self.master_password = (
            master_password
            if master_password is not None
            else os.environ.get("AYESHA_MASTER_PASSWORD", "")
        )
        self.pending_task = None
        self.is_waiting = False

    def request_approval(self, task_data):
        """কাজটি হোল্ড করে রাখা"""
        self.pending_task = task_data
        self.is_waiting = True
        return "⚠️ এই কাজটি করার জন্য পাসওয়ার্ড প্রয়োজন। অনুগ্রহ করে পাসওয়ার্ডটি দিন।"

    def verify(self, password):
        """পাসওয়ার্ড ভেরিফাই করা (constant-time compare)."""
        if (
            self.is_waiting
            and self.master_password
            and password
            and hmac.compare_digest(str(password), self.master_password)
        ):
            task = self.pending_task
            self.reset()
            return True, task
        return False, None

    def reset(self):
        self.pending_task = None
        self.is_waiting = False


security_manager = SecurityManager()
