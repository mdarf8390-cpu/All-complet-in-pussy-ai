"""Code help: write code files, open them in an editor, scaffold projects.

Files go to the Ayesha output folder. Editors are launched guarded
(VS Code ``code`` command, Notepad on Windows, xdg-open fallback) and a
missing editor never crashes anything. Every function returns
``{ok, message, output_path}``.
"""
import shutil
import subprocess
import sys
from pathlib import Path

from . import open_result, output_dir, sanitize_filename

__all__ = ["write_code_file", "open_in_editor", "create_project_scaffold"]


def _fail(message):
    return {"ok": False, "message": message, "output_path": None}


def _safe_target(filename):
    """Resolve ``filename`` inside the output folder (no path escape)."""
    base = output_dir().resolve()
    parts = [p for p in Path(str(filename)).parts
             if p not in ("", ".", "..", "/", "\\") and ":" not in p]
    if not parts:
        parts = ["code.py"]
    target = base.joinpath(*parts)
    if base not in target.resolve().parents and target.resolve() != base:
        target = base / parts[-1]
    return target


def open_in_editor(path, editor="vscode"):
    """Open ``path`` in VS Code / Notepad / the default app. Never raises."""
    target = Path(str(path)).expanduser()
    if not target.exists():
        return _fail(f"ফাইলটা খুঁজে পেলাম না: {path} 😅")
    editor = str(editor or "default").lower()
    try:
        if editor in ("vscode", "code", "vs code"):
            code_cmd = shutil.which("code")
            if code_cmd:
                subprocess.Popen([code_cmd, str(target)],
                                 stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
                return {"ok": True,
                        "message": f"VS Code-এ খুলে দিয়েছি 💻 {target}",
                        "output_path": str(target)}
            opened = open_result(target)
            return {"ok": opened,
                    "message": "VS Code পেলাম না 😅 ডিফল্ট অ্যাপে খুলে দিলাম। "
                               "VS Code ইনস্টল থাকলে ‘code’ কমান্ডটা PATH-এ যোগ করো।"
                               if opened else
                               "VS Code পেলাম না, ফাইলটাও খুলতে পারলাম না 😔 "
                               f"ফাইলটা এখানে আছে: {target}",
                    "output_path": str(target)}
        if editor in ("notepad", "নোটপ্যাড"):
            if sys.platform.startswith("win"):
                subprocess.Popen(["notepad.exe", str(target)],
                                 stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
                return {"ok": True,
                        "message": f"Notepad-এ খুলে দিয়েছি 📝 {target}",
                        "output_path": str(target)}
            for candidate in ("gedit", "kate", "mousepad", "xed"):
                found = shutil.which(candidate)
                if found:
                    subprocess.Popen([found, str(target)],
                                     stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
                    return {"ok": True,
                            "message": f"{candidate}-এ খুলে দিয়েছি 📝 {target}",
                            "output_path": str(target)}
            opened = open_result(target)
            return {"ok": opened,
                    "message": f"ডিফল্ট এডিটরে খুলে দিয়েছি 📝 {target}" if opened
                               else f"এডিটরে খুলতে পারলাম না 😔 ফাইলটা এখানে: {target}",
                    "output_path": str(target)}
        opened = open_result(target)
        return {"ok": opened,
                "message": f"খুলে দিয়েছি 💻 {target}" if opened
                           else f"খুলতে পারলাম না 😔 ফাইলটা এখানে: {target}",
                "output_path": str(target)}
    except Exception as exc:
        return {"ok": False,
                "message": f"এডিটরে খুলতে গিয়ে সমস্যা হলো ({exc}) 😔 "
                           f"ফাইলটা এখানে আছে: {target}",
                "output_path": str(target)}


def write_code_file(filename, code, open_in=None):
    """Save ``code`` to ``filename`` in the output folder.

    ``open_in``: 'vscode', 'notepad' or None (just save).
    """
    target = _safe_target(filename or "code.py")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(code or ""), encoding="utf-8")
    except Exception as exc:
        return _fail(f"কোড ফাইলটা সেভ করতে পারলাম না ({exc}) 😔")
    message = f"কোড ফাইল বানিয়ে দিয়েছি 💻 সেভ করেছি: {target}"
    if open_in:
        opened = open_in_editor(target, open_in)
        message += " " + opened["message"]
    return {"ok": True, "message": message, "output_path": str(target)}


_PYTHON_MAIN = '''"""আমার প্রজেক্ট — Ayesha দিয়ে বানানো 🌸"""


def main():
    print("হ্যালো! প্রজেক্টটা চলছে 🎉")


if __name__ == "__main__":
    main()
'''

_HTML_INDEX = '''<!DOCTYPE html>
<html lang="bn">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>আমার ওয়েবসাইট</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <main>
    <h1>স্বাগতম 🌸</h1>
    <p>Ayesha দিয়ে বানানো আমার প্রথম ওয়েবসাইট।</p>
    <button id="helloBtn">ক্লিক করো</button>
  </main>
  <script src="script.js"></script>
</body>
</html>
'''

_HTML_CSS = '''body {
  font-family: "Hind Siliguri", "Noto Sans Bengali", sans-serif;
  background: linear-gradient(135deg, #581c87, #db2777);
  color: #fff;
  display: grid;
  place-items: center;
  min-height: 100vh;
  margin: 0;
  text-align: center;
}

button {
  background: #fbbf24;
  border: 0;
  border-radius: 999px;
  padding: 12px 28px;
  font-size: 18px;
  cursor: pointer;
}
'''

_HTML_JS = '''document.getElementById("helloBtn").addEventListener("click", () => {
  alert("হ্যালো! 🎉");
});
'''


def create_project_scaffold(name, kind="python"):
    """Create a starter project folder. kind: 'python' or 'html'.

    Existing files are never overwritten.
    """
    kind = str(kind or "python").lower()
    if kind not in ("python", "html"):
        return _fail(f"‘{kind}’ প্রজেক্ট বানাতে শিখিনি 😅 python বা html বলো।")
    folder_name = sanitize_filename(name, "my_project")
    folder = output_dir() / folder_name
    if kind == "python":
        files = {
            "main.py": _PYTHON_MAIN,
            "README.md": f"# {name}\n\nAyesha দিয়ে বানানো Python প্রজেক্ট 🌸\n\n"
                         "চালাতে: `python main.py`\n",
            "requirements.txt": "# এখানে দরকারি প্যাকেজের নাম লিখো\n",
            ".gitignore": "__pycache__/\n*.pyc\n.venv/\n",
        }
    else:
        files = {
            "index.html": _HTML_INDEX,
            "style.css": _HTML_CSS,
            "script.js": _HTML_JS,
            "README.md": f"# {name}\n\nAyesha দিয়ে বানানো ওয়েবসাইট 🌸\n\n"
                         "দেখতে: `index.html` ব্রাউজারে খোলো।\n",
        }
    created, skipped = [], []
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for filename, content in files.items():
            target = folder / filename
            if target.exists():
                skipped.append(filename)
                continue
            target.write_text(content, encoding="utf-8")
            created.append(filename)
    except Exception as exc:
        return _fail(f"প্রজেক্ট বানাতে গিয়ে সমস্যা হলো ({exc}) 😔")
    kind_bn = "Python" if kind == "python" else "ওয়েবসাইট (HTML)"
    message = (f"{kind_bn} প্রজেক্ট ‘{folder_name}’ বানিয়ে দিয়েছি 💻 "
               f"ফাইল: {', '.join(created) if created else 'আগেই ছিল'}। "
               f"ফোল্ডার: {folder}")
    if skipped:
        message += f" (আগের ফাইল ছুঁইনি: {', '.join(skipped)})"
    return {"ok": True, "message": message, "output_path": str(folder)}
