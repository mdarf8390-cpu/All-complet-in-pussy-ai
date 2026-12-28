"""Open allowlisted applications (delegates to AutomationEngine)."""
from automation.engine import ALLOWED_APPS, AutomationEngine

_engine = AutomationEngine()

def open_app(app: str, confirm_callback=None):
    engine = AutomationEngine(confirm_callback=confirm_callback)
    return engine.execute({"action": "open", "app": app})

def allowed_apps():
    return sorted(ALLOWED_APPS)
