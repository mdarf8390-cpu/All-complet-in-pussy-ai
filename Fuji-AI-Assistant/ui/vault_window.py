"""Masked-entry window for saving IDs into Ayesha's credential vault.

This window is the ONLY place a password is ever entered: a local
tkinter field with ``show='*'``.  The password is never spoken, never
typed in chat, never displayed back, and the entry is cleared as soon
as Save is pressed.  There is deliberately no "show password" toggle.

Coordinator contract::

    from ui.vault_window import open_vault_window
    result = open_vault_window(parent=None)   # {ok, message}
    # parent=None  -> own Tk root, blocks in mainloop until closed
    #                 (call from a UI thread / pass the avatar root)
    # parent=<root>-> Toplevel, returns immediately
    # No display / no tkinter -> {ok: False, message: <Bengali>} and
    # nothing is stored anywhere.

Importing this module creates no window and needs no display.
"""

from __future__ import annotations

__all__ = ["open_vault_window", "validate_fields"]


def validate_fields(site: str, username: str, password: str) -> str | None:
    """Bengali error message, or None if the fields are acceptable.
    Pure helper (unit-testable headless).  Never echoes the password."""
    if not (site or "").strip():
        return "সাইটের নাম লিখো (যেমন facebook, gmail)।"
    if not (username or "").strip():
        return "ইউজারনেম / ইমেইল / ফোন নম্বর লিখো।"
    if not password:
        return "পাসওয়ার্ড লিখো।"
    return None


def open_vault_window(parent=None, vault=None, site_hint: str = "") -> dict:
    """Show the save/delete/list window for saved IDs.

    ``vault`` is injectable for tests; by default a real
    ``CredentialVault`` (keyring / DPAPI / refuse) is used.
    """
    try:
        import tkinter as tk
        from tkinter import messagebox
    except Exception:
        return {"ok": False,
                "message": "এই কম্পিউটারে উইন্ডো খোলা যাচ্ছে না "
                           "(tkinter নেই), তাই আইডি সেভ করা যাবে না। "
                           "পাসওয়ার্ড মুখে বা চ্যাটে বলো না।"}

    if vault is None:
        try:
            from core.credential_vault import CredentialVault
        except Exception:  # run as a loose script inside ui/
            import sys
            from pathlib import Path
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
            from core.credential_vault import CredentialVault
        vault = CredentialVault()

    own_root = parent is None
    try:
        window = tk.Tk() if own_root else tk.Toplevel(parent)
    except Exception:
        return {"ok": False,
                "message": "ডিসপ্লে পাওয়া যাচ্ছে না, তাই নিরাপদ উইন্ডো "
                           "খোলা গেল না। পাসওয়ার্ড মুখে বা চ্যাটে "
                           "বলো না — স্ক্রিনসহ কম্পিউটারে আবার চেষ্টা করো।"}

    window.title("Ayesha — আইডি সেভ করো (নিরাপদ)")
    window.resizable(False, False)

    status = tk.StringVar(value=(
        "পাসওয়ার্ড এখানেই টাইপ করো — মুখে বলো না, চ্যাটে লিখো না।"
        if vault.backend_name() != "unavailable" else
        "সতর্কতা: এই কম্পিউটারে নিরাপদ স্টোর (keyring/DPAPI) নেই, "
        "তাই সেভ করা যাবে না।"))

    fields: dict[str, "tk.Entry"] = {}
    rows = [
        ("site", "সাইট (facebook / gmail / ...):", False),
        ("username", "ইউজারনেম / ইমেইল / ফোন:", False),
        ("password", "পাসওয়ার্ড:", True),          # masked, always
        ("url", "লগইন URL (ঐচ্ছিক):", False),
        ("label", "নাম/লেবেল (ঐচ্ছিক):", False),
    ]
    for i, (key, label, masked) in enumerate(rows):
        tk.Label(window, text=label, anchor="w").grid(
            row=i, column=0, sticky="w", padx=8, pady=4)
        entry = tk.Entry(window, width=38, show="*" if masked else "")
        entry.grid(row=i, column=1, padx=8, pady=4)
        fields[key] = entry
    if site_hint:
        fields["site"].insert(0, site_hint)

    listbox = tk.Listbox(window, width=52, height=6)
    listbox.grid(row=len(rows) + 1, column=0, columnspan=2,
                 padx=8, pady=4, sticky="we")

    def refresh_list() -> None:
        listbox.delete(0, tk.END)
        for e in vault.list_sites():
            # Site + username only -- a password is never displayed.
            listbox.insert(tk.END, f"{e['site']}  —  {e['username']}")
        if listbox.size() == 0:
            listbox.insert(tk.END, "(কোনো আইডি সেভ নেই)")

    def on_save() -> None:
        site = fields["site"].get()
        username = fields["username"].get()
        password = fields["password"].get()
        # Clear the masked field immediately, whatever happens next.
        fields["password"].delete(0, tk.END)
        error = validate_fields(site, username, password)
        if error:
            status.set(error)
            return
        result = vault.save(site, username, password,
                            url=fields["url"].get(),
                            label=fields["label"].get())
        del password  # best effort; never kept around
        status.set(result["message"])
        refresh_list()

    def on_delete() -> None:
        selection = listbox.curselection()
        entries = vault.list_sites()
        if selection and selection[0] < len(entries):
            target = entries[selection[0]]
        elif fields["site"].get().strip():
            target = {"site": fields["site"].get().strip(),
                      "username": fields["username"].get().strip() or None}
        else:
            status.set("মুছতে হলে তালিকা থেকে আইডি বেছে নাও, "
                       "অথবা সাইটের নাম লিখো।")
            return
        # Confirmation shows site + username only, never a password.
        if not messagebox.askyesno(
                "আইডি মুছবে?",
                f"{target['site']} — {target['username'] or 'সব আইডি'} "
                "মুছে দেবো?",
                parent=window):
            return
        result = vault.delete(target["site"], target["username"])
        status.set(result["message"])
        refresh_list()

    buttons = tk.Frame(window)
    buttons.grid(row=len(rows), column=0, columnspan=2, pady=6)
    tk.Button(buttons, text="সেভ করো", width=14,
              command=on_save).pack(side="left", padx=4)
    tk.Button(buttons, text="তালিকা দেখাও", width=14,
              command=refresh_list).pack(side="left", padx=4)
    tk.Button(buttons, text="আইডি মুছো", width=14,
              command=on_delete).pack(side="left", padx=4)
    tk.Button(buttons, text="বন্ধ করো", width=14,
              command=window.destroy).pack(side="left", padx=4)

    tk.Label(window, textvariable=status, wraplength=420,
             justify="left").grid(row=len(rows) + 2, column=0,
                                   columnspan=2, padx=8, pady=6,
                                   sticky="w")
    refresh_list()
    fields["site"].focus_set()

    if own_root:
        window.mainloop()
        return {"ok": True, "message": "আইডির উইন্ডো বন্ধ হয়েছে।"}
    return {"ok": True, "message": "আইডির উইন্ডো খুলেছি।",
            "window": window}
