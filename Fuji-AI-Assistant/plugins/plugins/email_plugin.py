"""Email plugin: draft creation; sending is confirmation-gated.

Creating a draft is always safe.  ``send_email`` NEVER sends silently:
it requires (1) a ``confirm_callback`` that approves, and (2) SMTP
configuration from the environment — ``AYESHA_SMTP_HOST``,
``AYESHA_SMTP_USER``, ``AYESHA_SMTP_PASSWORD`` (optional:
``AYESHA_SMTP_PORT`` default 587, ``AYESHA_SMTP_FROM``).  Without
either, it returns a blocked result and nothing leaves the machine.
"""

from __future__ import annotations

import json
import logging
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path
from typing import Callable, Dict, Optional

logger = logging.getLogger(__name__)


def create_draft(to: str, subject: str, body: str) -> Dict:
    """Build a draft dict (no I/O, nothing sent)."""
    return {"to": str(to or "").strip(),
            "subject": str(subject or "").strip(),
            "body": str(body or ""),
            "status": "draft"}


def save_draft(draft: Dict, path: str) -> str:
    """Save a draft as JSON; returns the path written."""
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(draft, ensure_ascii=False, indent=2),
                      encoding="utf-8")
    return str(target)


def smtp_configured() -> bool:
    return bool(os.environ.get("AYESHA_SMTP_HOST")
                and os.environ.get("AYESHA_SMTP_USER")
                and os.environ.get("AYESHA_SMTP_PASSWORD"))


def send_email(to: str = "", subject: str = "", body: str = "",
               draft: Optional[Dict] = None,
               confirm_callback: Optional[Callable[[str], bool]] = None
               ) -> Dict:
    """Send only with explicit confirmation + SMTP env config.

    Returns ``{ok, blocked, message}``; blocked results mean nothing
    was sent.
    """
    if draft is not None:
        to, subject, body = draft.get("to", ""), draft.get("subject", ""), \
            draft.get("body", "")
    if not to or "@" not in to:
        return {"ok": False, "blocked": True,
                "message": "সঠিক ইমেইল ঠিকানা দাও।"}
    if confirm_callback is None:
        return {"ok": False, "blocked": True,
                "message": "অনুমতি ছাড়া ইমেইল পাঠানো যাবে না। "
                           "খসড়া তৈরি আছে, পাঠাতে অনুমতি দাও।"}
    try:
        confirmed = bool(confirm_callback(
            f"'{to}' ঠিকানায় '{subject}' বিষয়ে ইমেইল পাঠাব?"))
    except Exception:
        confirmed = False
    if not confirmed:
        return {"ok": False, "blocked": True,
                "message": "ঠিক আছে, ইমেইল পাঠালাম না।"}
    if not smtp_configured():
        return {"ok": False, "blocked": True,
                "message": "SMTP সেটআপ নেই। AYESHA_SMTP_HOST, "
                           "AYESHA_SMTP_USER ও AYESHA_SMTP_PASSWORD "
                           "environment variable বসাতে হবে।"}

    host = os.environ["AYESHA_SMTP_HOST"]
    user = os.environ["AYESHA_SMTP_USER"]
    password = os.environ["AYESHA_SMTP_PASSWORD"]
    port = int(os.environ.get("AYESHA_SMTP_PORT", "587"))
    message = EmailMessage()
    message["From"] = os.environ.get("AYESHA_SMTP_FROM", user)
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(host, port, timeout=30) as server:
            server.starttls()
            server.login(user, password)
            server.send_message(message)
    except Exception as exc:
        logger.warning("Email send failed: %s", exc)
        return {"ok": False, "blocked": False,
                "message": f"ইমেইল পাঠাতে পারলাম না: {exc}"}
    return {"ok": True, "blocked": False,
            "message": f"'{to}' ঠিকানায় ইমেইল পাঠালাম।"}


class EmailPlugin:
    name = "email"
    description_bn = "ইমেইলের খসড়া তৈরি (পাঠাতে অনুমতি লাগবে)"

    def can_handle(self, text: str) -> bool:
        lowered = str(text or "").lower()
        return "ইমেইল" in lowered or "email" in lowered or "মেইল" in lowered

    def handle(self, text: str) -> str:
        # Voice/text entry point only ever drafts; sending needs the
        # explicit send_email(..., confirm_callback=...) path.
        return ("ইমেইলের খসড়া তৈরি করতে পারি — কাকে পাঠাবে, বিষয় কী, "
                "আর কী লিখব বলো। পাঠানোর আগে তোমার অনুমতি নেব।")


email_plugin = EmailPlugin()

__all__ = ["EmailPlugin", "email_plugin", "create_draft", "save_draft",
           "send_email", "smtp_configured"]
