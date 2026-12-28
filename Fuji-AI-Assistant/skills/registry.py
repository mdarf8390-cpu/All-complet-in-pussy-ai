"""Skill registry: named skills -> real actions.

App/browser skills delegate to ``automation.engine.AutomationEngine``
(with its allowlist + confirmation safety).  File/media/system skills
delegate to the equally real handlers in ``automation.files`` /
``automation.media`` / ``automation.system`` / ``system.*`` — the
engine has no such actions, and faking them through it would be a lie.
Dangerous skills (delete, shutdown, restart) require a
``confirm_callback`` and are blocked without one.

The human-readable catalogue lives in ``skills/*.json`` (name,
description_bn, examples, action) and is merged over the built-in
definitions by :func:`list_skills`; a test keeps the two in sync.

    from skills.registry import list_skills, run_skill
    run_skill("search_youtube", query="লোফি গান")
    run_skill("list_files", folder="~/Downloads")
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

_SKILLS_DIR = Path(__file__).resolve().parent
_CATEGORIES = ("apps", "browser", "files", "media", "system")

# name -> definition.  "command" = AutomationEngine action dict template;
# "handler" = key into _HANDLERS below.
_BUILTIN: Dict[str, Dict[str, Any]] = {
    # -- apps (AutomationEngine) --
    "open_notepad": {"category": "apps", "description_bn": "নোটপ্যাড খোলো",
                     "examples": ["নোটপ্যাড খোলো", "open notepad"],
                     "command": {"action": "open", "app": "notepad"}},
    "open_calculator": {"category": "apps", "description_bn": "ক্যালকুলেটর খোলো",
                        "examples": ["ক্যালকুলেটর খোলো"],
                        "command": {"action": "open", "app": "calculator"}},
    "open_vscode": {"category": "apps", "description_bn": "VS Code খোলো",
                    "examples": ["ভিএস কোড খোলো", "open vscode"],
                    "command": {"action": "open", "app": "vscode"}},
    "open_telegram": {"category": "apps", "description_bn": "টেলিগ্রাম খোলো",
                      "examples": ["টেলিগ্রাম খোলো"],
                      "command": {"action": "open", "app": "telegram"}},
    "open_whatsapp": {"category": "apps", "description_bn": "হোয়াটসঅ্যাপ খোলো",
                      "examples": ["হোয়াটসঅ্যাপ খোলো"],
                      "command": {"action": "open", "app": "whatsapp"}},
    "open_discord": {"category": "apps", "description_bn": "ডিসকর্ড খোলো",
                     "examples": ["ডিসকর্ড খোলো"],
                     "command": {"action": "open", "app": "discord"}},
    # -- browser (AutomationEngine) --
    "open_youtube": {"category": "browser", "description_bn": "ইউটিউব খোলো",
                     "examples": ["ইউটিউব খোলো"],
                     "command": {"action": "open", "app": "youtube"}},
    "search_youtube": {"category": "browser",
                       "description_bn": "ইউটিউবে খোঁজো (query দাও)",
                       "examples": ["ইউটিউবে লোফি গান খোঁজো"],
                       "command": {"action": "search", "app": "youtube"}},
    "search_google": {"category": "browser",
                      "description_bn": "গুগলে খোঁজো (query দাও)",
                      "examples": ["গুগলে আবহাওয়া খোঁজো"],
                      "command": {"action": "search", "app": "google"}},
    "open_chrome": {"category": "browser", "description_bn": "ক্রোম খোলো",
                    "examples": ["ক্রোম খোলো"],
                    "command": {"action": "open", "app": "chrome"}},
    "open_url": {"category": "browser",
                 "description_bn": "নির্দিষ্ট URL খোলো (url দাও)",
                 "examples": ["https://example.com খোলো"],
                 "command": {"action": "open_url"}},
    # -- files --
    "open_explorer": {"category": "files",
                      "description_bn": "ফাইল এক্সপ্লোরার খোলো",
                      "examples": ["এক্সপ্লোরার খোলো", "ফাইল খোলো"],
                      "command": {"action": "open", "app": "explorer"}},
    "list_files": {"category": "files",
                   "description_bn": "ফোল্ডারের ফাইল তালিকা দেখাও (folder দাও)",
                   "examples": ["ডাউনলোড ফোল্ডারের ফাইল দেখাও"],
                   "handler": "list_files"},
    "search_files": {"category": "files",
                     "description_bn": "ফোল্ডারে ফাইল খোঁজো (folder, pattern দাও)",
                     "examples": ["ডকুমেন্টে *.pdf খোঁজো"],
                     "handler": "search_files"},
    "read_text_file": {"category": "files",
                       "description_bn": "টেক্সট ফাইল পড়ো (path দাও)",
                       "examples": ["notes.txt পড়ো"],
                       "handler": "read_text_file"},
    "delete_file": {"category": "files",
                    "description_bn": "ফাইল মুছো — অনুমতি লাগবে (path দাও)",
                    "examples": ["old.txt মুছে ফেলো"],
                    "handler": "delete_file", "dangerous": True},
    # -- media --
    "play_media": {"category": "media",
                   "description_bn": "গান/ভিডিও ফাইল বা URL চালাও (target দাও)",
                   "examples": ["গানটা চালাও"],
                   "handler": "play_media"},
    "search_song_youtube": {"category": "media",
                            "description_bn": "ইউটিউবে গান খোঁজো (query দাও)",
                            "examples": ["রবীন্দ্রসংগীত চালাও"],
                            "command": {"action": "search", "app": "youtube"}},
    "open_spotify": {"category": "media", "description_bn": "স্পটিফাই খোলো",
                     "examples": ["স্পটিফাই খোলো"],
                     "command": {"action": "open", "app": "spotify"}},
    # -- system --
    "system_info": {"category": "system",
                    "description_bn": "কম্পিউটারের তথ্য দেখাও",
                    "examples": ["সিস্টেমের তথ্য দাও"],
                    "handler": "system_info"},
    "get_volume": {"category": "system", "description_bn": "ভলিউম কত জানাও",
                   "examples": ["ভলিউম কত?"], "handler": "get_volume"},
    "set_volume": {"category": "system",
                   "description_bn": "ভলিউম বসাও (level ০-১০০ দাও)",
                   "examples": ["ভলিউম ৫০ করো"], "handler": "set_volume"},
    "get_brightness": {"category": "system",
                       "description_bn": "উজ্জ্বলতা কত জানাও",
                       "examples": ["ব্রাইটনেস কত?"],
                       "handler": "get_brightness"},
    "set_brightness": {"category": "system",
                       "description_bn": "উজ্জ্বলতা বসাও (level ০-১০০ দাও)",
                       "examples": ["ব্রাইটনেস ৭০ করো"],
                       "handler": "set_brightness"},
    "current_wifi": {"category": "system",
                     "description_bn": "কোন ওয়াই-ফাইয়ে আছি জানাও",
                     "examples": ["কোন ওয়াইফাইয়ে কানেক্টেড?"],
                     "handler": "current_wifi"},
    "lock_screen": {"category": "system", "description_bn": "স্ক্রিন লক করো",
                    "examples": ["স্ক্রিন লক করো"], "handler": "lock_screen"},
    "shutdown_pc": {"category": "system",
                    "description_bn": "কম্পিউটার বন্ধ করো — অনুমতি লাগবে",
                    "examples": ["কম্পিউটার বন্ধ করো"],
                    "handler": "shutdown_pc", "dangerous": True},
    "restart_pc": {"category": "system",
                   "description_bn": "কম্পিউটার রিস্টার্ট করো — অনুমতি লাগবে",
                   "examples": ["কম্পিউটার রিস্টার্ট করো"],
                   "handler": "restart_pc", "dangerous": True},
}


def _load_json_catalogue() -> Dict[str, Dict[str, Any]]:
    catalogue: Dict[str, Dict[str, Any]] = {}
    for category in _CATEGORIES:
        path = _SKILLS_DIR / f"{category}.json"
        try:
            entries = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Skill catalogue %s unreadable: %s", path, exc)
            continue
        for entry in entries:
            if isinstance(entry, dict) and entry.get("name"):
                catalogue[entry["name"]] = {**entry, "category": category}
    return catalogue


def list_skills(category: Optional[str] = None) -> List[Dict[str, Any]]:
    """All skills as dicts (name, category, description_bn, examples,
    action, dangerous), optionally filtered by category."""
    catalogue = _load_json_catalogue()
    skills = []
    for name, definition in sorted(_BUILTIN.items()):
        if category and definition["category"] != category:
            continue
        described = catalogue.get(name, {})
        skills.append({
            "name": name,
            "category": definition["category"],
            "description_bn": described.get(
                "description_bn", definition["description_bn"]),
            "examples": described.get("examples", definition["examples"]),
            "action": described.get(
                "action", definition.get("command")
                or {"handler": definition.get("handler")}),
            "dangerous": bool(definition.get("dangerous")),
        })
    return skills


def get_skill(name: str) -> Optional[Dict[str, Any]]:
    for skill in list_skills():
        if skill["name"] == name:
            return skill
    return None


# -- handlers (lazy imports keep this module headless/cheap) ----------------
def _h_list_files(folder: str = ".", limit: int = 100, **_kw):
    from automation.files import list_files
    files = list_files(folder, limit=limit)
    return {"ok": True, "result": files,
            "message": f"{folder}-এ {len(files)}টি আইটেম আছে।"}


def _h_search_files(folder: str = ".", pattern: str = "*", limit: int = 50,
                    **_kw):
    from automation.files import search_files
    files = search_files(folder, pattern, limit=limit)
    return {"ok": True, "result": files,
            "message": f"{len(files)}টি ফাইল পেলাম।"}


def _h_read_text_file(path: str = "", **_kw):
    from automation.files import read_text
    try:
        text = read_text(path)
    except Exception as exc:
        return {"ok": False, "message": f"ফাইল পড়তে পারলাম না: {exc}"}
    return {"ok": True, "result": text, "message": text[:500]}


def _h_delete_file(path: str = "", confirm_callback=None, **_kw):
    from automation.files import delete_file
    ok = delete_file(path, confirm_callback=confirm_callback)
    return {"ok": ok, "blocked": not ok,
            "message": "ফাইল মুছে ফেললাম।" if ok
                       else "অনুমতি ছাড়া ফাইল মুছলাম না।"}


def _h_play_media(target: str = "", **_kw):
    from automation.media import play
    ok = bool(target) and play(target)
    return {"ok": ok, "message": "চালালাম।" if ok else "চালাতে পারলাম না।"}


def _h_system_info(**_kw):
    from automation.system import system_info
    info = system_info()
    return {"ok": True, "result": info, "message": str(info)}


def _h_get_volume(**_kw):
    from system.volume import get_volume
    level = get_volume()
    return {"ok": level is not None, "result": level,
            "message": f"ভলিউম {level}%।" if level is not None
                       else "ভলিউম জানতে পারলাম না।"}


def _h_set_volume(level=None, **_kw):
    from system.volume import set_volume
    ok = level is not None and set_volume(level)
    return {"ok": ok, "message": f"ভলিউম {level}% করলাম।" if ok
                                 else "ভলিউম বদলাতে পারলাম না।"}


def _h_get_brightness(**_kw):
    from system.brightness import get_brightness
    level = get_brightness()
    return {"ok": level is not None, "result": level,
            "message": f"উজ্জ্বলতা {level}%।" if level is not None
                       else "উজ্জ্বলতা জানতে পারলাম না।"}


def _h_set_brightness(level=None, **_kw):
    from system.brightness import set_brightness
    ok = level is not None and set_brightness(level)
    return {"ok": ok, "message": f"উজ্জ্বলতা {level}% করলাম।" if ok
                                 else "উজ্জ্বলতা বদলাতে পারলাম না।"}


def _h_current_wifi(**_kw):
    from system.wifi import current_ssid
    ssid = current_ssid()
    return {"ok": ssid is not None, "result": ssid,
            "message": f"ওয়াই-ফাই: {ssid}" if ssid
                       else "কোনো ওয়াই-ফাইয়ে কানেক্টেড নও মনে হচ্ছে।"}


def _h_lock_screen(**_kw):
    from system.pc_control import lock_screen
    return lock_screen()


def _h_shutdown_pc(confirm_callback=None, **_kw):
    from system.pc_control import shutdown
    return shutdown(confirm_callback=confirm_callback)


def _h_restart_pc(confirm_callback=None, **_kw):
    from system.pc_control import restart
    return restart(confirm_callback=confirm_callback)


_HANDLERS: Dict[str, Callable[..., Dict[str, Any]]] = {
    "list_files": _h_list_files,
    "search_files": _h_search_files,
    "read_text_file": _h_read_text_file,
    "delete_file": _h_delete_file,
    "play_media": _h_play_media,
    "system_info": _h_system_info,
    "get_volume": _h_get_volume,
    "set_volume": _h_set_volume,
    "get_brightness": _h_get_brightness,
    "set_brightness": _h_set_brightness,
    "current_wifi": _h_current_wifi,
    "lock_screen": _h_lock_screen,
    "shutdown_pc": _h_shutdown_pc,
    "restart_pc": _h_restart_pc,
}


def run_skill(name: str, confirm_callback: Optional[Callable[[str], bool]] = None,
              engine=None, **kwargs) -> Dict[str, Any]:
    """Run skill *name*; always returns ``{ok, message, ...}``.

    Engine skills go through ``AutomationEngine`` (injectable for
    tests); dangerous skills are blocked without *confirm_callback*.
    """
    definition = _BUILTIN.get(name)
    if definition is None:
        return {"ok": False, "message": f"'{name}' নামে কোনো স্কিল নেই।"}

    if "command" in definition:
        command = dict(definition["command"])
        for key in ("app", "query", "url", "text", "target"):
            if kwargs.get(key) is not None:
                command[key] = kwargs[key]
        if engine is None:
            from automation.engine import AutomationEngine
            engine = AutomationEngine(confirm_callback=confirm_callback)
        if confirm_callback is not None and hasattr(engine, "execute_tasks"):
            results = engine.execute_tasks(
                [command], confirm_callback=confirm_callback)
            return results[0] if results else {"ok": False, "message": ""}
        return engine.execute(command)

    handler = _HANDLERS[definition["handler"]]
    try:
        return handler(confirm_callback=confirm_callback, **kwargs)
    except Exception as exc:
        logger.exception("Skill %s failed", name)
        return {"ok": False, "message": f"স্কিলটা চালাতে সমস্যা হলো: {exc}"}


__all__ = ["list_skills", "get_skill", "run_skill"]
