"""Shared logging setup for Ayesha."""
import logging
import os

_configured = False

def get_logger(name: str = "ayesha") -> logging.Logger:
    global _configured
    if not _configured:
        level = os.environ.get("AYESHA_LOG_LEVEL", "INFO").upper()
        logging.basicConfig(
            level=getattr(logging, level, logging.INFO),
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )
        _configured = True
    return logging.getLogger(name)
