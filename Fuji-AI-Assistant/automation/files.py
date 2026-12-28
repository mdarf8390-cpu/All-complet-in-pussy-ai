"""Safe file helpers: list/search/read text. Deletion needs confirmation."""
import os
from pathlib import Path
from typing import Callable, List, Optional

def list_files(folder: str, limit: int = 100) -> List[str]:
    path = Path(folder).expanduser()
    if not path.is_dir():
        return []
    return [str(p) for p in sorted(path.iterdir())[:limit]]

def search_files(folder: str, pattern: str, limit: int = 50) -> List[str]:
    path = Path(folder).expanduser()
    if not path.is_dir():
        return []
    return [str(p) for p in path.rglob(pattern)][:limit]

def read_text(path: str, max_bytes: int = 200_000) -> str:
    data = Path(path).expanduser().read_bytes()[:max_bytes]
    return data.decode("utf-8", errors="replace")

def delete_file(path: str, confirm_callback: Optional[Callable[[str], bool]] = None) -> bool:
    """Delete only with explicit confirmation; never silently."""
    if confirm_callback is None or not confirm_callback(f"'{path}' ফাইলটি মুছে ফেলতে চাও?"):
        return False
    os.remove(Path(path).expanduser())
    return True
