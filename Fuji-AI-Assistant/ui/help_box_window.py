# -*- coding: utf-8 -*-
"""ui/help_box_window.py — 🛠️ হেল্প বক্স জানালা (v2.7.6).

লিখে বলো কী বদলাতে চাও -> প্রস্তাব দেখো -> অনুমতি দিলে ব্যাকআপ
রেখে বদল + টেস্ট, ব্যর্থ হলে আগেরটাই ফেরত (core/help_box.py)।
"""
from __future__ import annotations

import threading


def open_help_box(parent=None, on_message=None):
    import tkinter as tk

    win = tk.Toplevel(parent) if parent is not None else tk.Tk()
    win.title("🛠️ হেল্প বক্স — আয়েশাকে বদলাও")
    win.configure(bg="#1F1E1D")
    win.geometry("640x560")
    state = {"proposal": None}

    tk.Label(win, text="🛠️ হেল্প বক্স", font=("Segoe UI", 20, "bold"),
             bg="#1F1E1D", fg="#F5F4ED").pack(anchor="w", padx=20,
                                               pady=(16, 2))
    tk.Label(win, text="কী বদলাতে বা যোগ করতে চাও লিখে বলো। প্রস্তাব "
                       "দেখে অনুমতি দিলেই ব্যাকআপ রেখে, টেস্ট করে "
                       "তারপর বদলাব — ভুল হলে আগেরটাই ফিরবে।",
             font=("Segoe UI", 11), bg="#1F1E1D", fg="#B8B5AD",
             wraplength=580, justify="left").pack(anchor="w", padx=20)
    entry = tk.Entry(win, font=("Segoe UI", 13), bg="#262624",
                     fg="#F5F4ED", insertbackground="#F5F4ED",
                     relief="flat")
    entry.pack(fill="x", padx=20, pady=12, ipady=10)
    entry.insert(0, "যেমন: main.py-তে শুভেচ্ছা লেখাটা বদলে দাও")
    out = tk.Text(win, font=("Segoe UI", 12), bg="#262624", fg="#F5F4ED",
                  relief="flat", wrap="word", height=14)
    out.pack(fill="both", expand=True, padx=20, pady=(0, 10))

    def show(text):
        out.configure(state="normal")
        out.insert("end", text + "\n\n")
        out.see("end")
        out.configure(state="disabled")
        if on_message:
            on_message(text)

    def propose():
        request = entry.get().strip()
        show(f"তুমি: {request}\nভাবছি…")
        apply_btn.configure(state="disabled")

        def worker():
            from core.help_box import propose as make_proposal
            result = make_proposal(request)
            def done():
                state["proposal"] = result if result.get("ok") else None
                show(result.get("message", ""))
                if result.get("ok"):
                    show(f"ফাইল: {result['file']}\n"
                         f"আগে: {result['find'][:300]}\n"
                         f"পরে: {result['replace'][:300]}")
                    apply_btn.configure(state="normal")
            win.after(0, done)
        threading.Thread(target=worker, daemon=True).start()

    def apply():
        proposal = state.get("proposal")
        if not proposal:
            return
        apply_btn.configure(state="disabled")
        show("ব্যাকআপ রেখে বদলাচ্ছি আর টেস্ট করছি…")

        def worker():
            from core.help_box import apply_edit
            result = apply_edit(proposal["file"], proposal["find"],
                                proposal["replace"])
            win.after(0, lambda: show(result.get("message", "")))
        threading.Thread(target=worker, daemon=True).start()

    row = tk.Frame(win, bg="#1F1E1D")
    row.pack(fill="x", padx=20, pady=(0, 16))
    tk.Button(row, text="প্রস্তাব বানাও", font=("Segoe UI", 12, "bold"),
              bg="#C15F3C", fg="white", relief="flat", padx=18, pady=10,
              command=propose).pack(side="left")
    apply_btn = tk.Button(row, text="✅ অনুমতি দিলাম, বদলাও",
                          font=("Segoe UI", 12, "bold"), bg="#3E5C4B",
                          fg="white", relief="flat", padx=18, pady=10,
                          state="disabled", command=apply)
    apply_btn.pack(side="left", padx=10)
    tk.Button(row, text="বন্ধ করো", bg="#30302E", fg="#F5F4ED",
              relief="flat", padx=16, pady=10,
              command=win.destroy).pack(side="left")
    win.lift()
    win.focus_force()
    return win
