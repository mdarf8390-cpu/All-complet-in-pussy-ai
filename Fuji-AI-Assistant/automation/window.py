"""Window helpers delegating to services.window (graceful if absent)."""

def _service():
    from services.window import WindowService
    return WindowService()

def list_windows():
    try:
        return [w.title for w in _service().get_all_windows()]
    except Exception:
        return []

def activate(title: str) -> bool:
    try:
        return bool(_service().activate(title))
    except Exception:
        return False

def close(title: str, confirm_callback=None) -> bool:
    if confirm_callback is None or not confirm_callback(f"'{title}' উইন্ডো বন্ধ করতে চাও?"):
        return False
    try:
        return bool(_service().close(title))
    except Exception:
        return False
