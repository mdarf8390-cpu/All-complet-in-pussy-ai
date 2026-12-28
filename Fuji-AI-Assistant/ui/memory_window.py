"""Memory management window for Ayesha (settings UI).

List / search everything Ayesha remembers, edit one, delete one,
delete all (strong confirmation: yes/no dialog *and* typing the
confirmation phrase), and undo the last delete.

Passwords are never shown here -- they are never stored in memory at
all (see core/long_memory.py); the credential vault is separate.

Coordinator contract::

    from ui.memory_window import open_memory_window
    result = open_memory_window(parent=None, memory=None)  # {ok, message}
    # parent=None  -> own Tk root, blocks in mainloop until closed
    # parent=<root>-> Toplevel, returns immediately (with "window")
    # memory=None  -> a default LongMemory() is created
    # No display / no tkinter -> {ok: False, message: <Bengali>}

Importing this module creates no window and needs no display.
"""

from __future__ import annotations

__all__ = ["open_memory_window", "format_memory_line",
           "DELETE_ALL_PHRASE", "validate_delete_all_confirmation"]

# Typed confirmation required (in addition to the yes/no dialog)
# before delete-all runs.
DELETE_ALL_PHRASE = "সব মুছো"


def format_memory_line(mem: dict) -> str:
    """One listbox line for a memory dict. Pure helper (headless)."""
    kind = mem.get("kind") or "fact"
    return f"[{mem.get('id')}] ({kind}) {mem.get('text', '')}"


def validate_delete_all_confirmation(typed: str) -> bool:
    """True only if the typed phrase matches exactly (headless)."""
    return (typed or "").strip() == DELETE_ALL_PHRASE


def open_memory_window(parent=None, memory=None) -> dict:
    try:
        import tkinter as tk
        from tkinter import messagebox, simpledialog
    except Exception:
        return {"ok": False,
                "message": "এই কম্পিউটারে উইন্ডো খোলা যাচ্ছে না "
                           "(tkinter নেই), তাই মেমোরি দেখা যাবে না।"}

    if memory is None:
        try:
            from core.long_memory import LongMemory
        except Exception:  # run as a loose script inside ui/
            import sys
            from pathlib import Path
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
            from core.long_memory import LongMemory
        memory = LongMemory()

    own_root = parent is None
    try:
        window = tk.Tk() if own_root else tk.Toplevel(parent)
    except Exception:
        return {"ok": False,
                "message": "ডিসপ্লে পাওয়া যাচ্ছে না, তাই মেমোরির "
                           "উইন্ডো খোলা গেল না। স্ক্রিনসহ কম্পিউটারে "
                           "আবার চেষ্টা করো।"}

    window.title("Ayesha — মেমোরি (যা যা মনে আছে)")
    window.geometry("640x480")

    status = tk.StringVar(value="")
    shown: list[dict] = []  # memories currently in the listbox, in order

    search_frame = tk.Frame(window)
    search_frame.pack(fill="x", padx=8, pady=6)
    tk.Label(search_frame, text="খুঁজো:").pack(side="left")
    search_entry = tk.Entry(search_frame)
    search_entry.pack(side="left", fill="x", expand=True, padx=4)

    list_frame = tk.Frame(window)
    list_frame.pack(fill="both", expand=True, padx=8, pady=4)
    scrollbar = tk.Scrollbar(list_frame)
    scrollbar.pack(side="right", fill="y")
    listbox = tk.Listbox(list_frame, yscrollcommand=scrollbar.set)
    listbox.pack(side="left", fill="both", expand=True)
    scrollbar.config(command=listbox.yview)

    def refresh(items=None) -> None:
        nonlocal shown
        shown = items if items is not None else \
            memory.list_memories(limit=1000)
        listbox.delete(0, tk.END)
        for mem in shown:
            listbox.insert(tk.END, format_memory_line(mem))
        if not shown:
            listbox.insert(tk.END, "(কিছু মনে নেই)")
        status.set(f"মোট {memory.count()}টি মেমোরি। "
                   "পাসওয়ার্ড এখানে কখনো থাকে না।")

    def selected():
        sel = listbox.curselection()
        if sel and sel[0] < len(shown):
            return shown[sel[0]]
        status.set("আগে তালিকা থেকে একটা মেমোরি বেছে নাও।")
        return None

    def on_search() -> None:
        query = search_entry.get().strip()
        if not query:
            refresh()
            return
        refresh(memory.recall(query, limit=100))

    def on_edit() -> None:
        mem = selected()
        if mem is None:
            return
        new_text = simpledialog.askstring(
            "মেমোরি বদলাও", "নতুন করে লিখো:",
            initialvalue=mem["text"], parent=window)
        if new_text is None:
            return
        result = memory.edit_memory(mem["id"], new_text)
        status.set(result["message"])
        if result["ok"]:
            refresh()

    def on_delete() -> None:
        mem = selected()
        if mem is None:
            return
        if not messagebox.askyesno(
                "মেমোরি মুছবে?",
                f"এটা মুছে দেবো?\n\n{mem['text']}\n\n"
                "(‘ফিরিয়ে আনো’ দিয়ে ফেরত আনা যাবে।)",
                parent=window):
            return
        result = memory.forget(mem["id"])
        status.set(result["message"])
        if result["ok"]:
            refresh()

    def on_delete_all() -> None:
        # Strong confirmation: yes/no dialog AND typed phrase.
        if not messagebox.askyesno(
                "সব মেমোরি মুছবে?",
                f"সত্যিই সব ({memory.count()}টি) মেমোরি মুছে "
                "ফেলবে? এটা অনেক বড় সিদ্ধান্ত।",
                icon="warning", parent=window):
            return
        typed = simpledialog.askstring(
            "নিশ্চিত করো",
            f"নিশ্চিত হতে ঠিক এভাবে টাইপ করো: {DELETE_ALL_PHRASE}",
            parent=window)
        if not validate_delete_all_confirmation(typed or ""):
            status.set("নিশ্চিতকরণ মেলেনি, তাই কিছু মোছা হয়নি।")
            return
        result = memory.delete_all(confirmed=True)
        status.set(result["message"])
        if result["ok"]:
            refresh()

    def on_add() -> None:
        text = simpledialog.askstring(
            "নতুন মেমোরি", "কী মনে রাখবো, লিখো:", parent=window)
        if not text or not text.strip():
            return
        result = memory.remember(text.strip())
        status.set(result.get("message", "মনে রাখলাম।")
                   if isinstance(result, dict) else "মনে রাখলাম।")
        refresh()

    def on_undo() -> None:
        result = memory.undo_last_delete()
        status.set(result["message"])
        if result["ok"]:
            refresh()

    tk.Button(search_frame, text="খুঁজো",
              command=on_search).pack(side="left", padx=2)
    tk.Button(search_frame, text="সব দেখাও",
              command=lambda: refresh()).pack(side="left", padx=2)
    search_entry.bind("<Return>", lambda _e: on_search())

    buttons = tk.Frame(window)
    buttons.pack(fill="x", padx=8, pady=6)
    for label, cmd in [("➕ নতুন যোগ করো", on_add),
                       ("বদলাও (Edit)", on_edit),
                       ("মুছো (Delete)", on_delete),
                       ("সব মুছো (Delete all)", on_delete_all),
                       ("ফিরিয়ে আনো (Undo)", on_undo),
                       ("বন্ধ করো", window.destroy)]:
        tk.Button(buttons, text=label,
                  command=cmd).pack(side="left", padx=3)

    tk.Label(window, textvariable=status, wraplength=600,
             justify="left").pack(fill="x", padx=8, pady=6, anchor="w")

    listbox.bind("<Double-Button-1>", lambda _e: on_edit())
    listbox.bind("<Delete>", lambda _e: on_delete())
    refresh()
    search_entry.focus_set()

    if own_root:
        window.mainloop()
        return {"ok": True, "message": "মেমোরির উইন্ডো বন্ধ হয়েছে।"}
    return {"ok": True, "message": "মেমোরির উইন্ডো খুলেছি।",
            "window": window}
