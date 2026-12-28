"""Read-only system info. No shutdown/restart/shell is exposed here."""
import platform
import shutil

def system_info() -> dict:
    usage = shutil.disk_usage("/")
    info = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "disk_free_gb": round(usage.free / 1e9, 1),
        "disk_total_gb": round(usage.total / 1e9, 1),
    }
    try:
        import psutil
        info["cpu_percent"] = psutil.cpu_percent(interval=0.2)
        info["memory_percent"] = psutil.virtual_memory().percent
        info["battery_percent"] = getattr(psutil.sensors_battery(), "percent", None)
    except Exception:
        pass
    return info
