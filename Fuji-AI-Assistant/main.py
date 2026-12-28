"""Ayesha — Bangla personal assistant. THE single entry point.

Run:
    python main.py                 # GUI chat + floating avatar
    python main.py --cli "কেমন আছো"   # one-shot text answer (headless)
    python main.py --check         # status check (Ollama, voice, avatar)

Wiring: chat UI -> core.assistant.AyeshaAssistant (reasoning -> brain /
automation with safety confirmation -> memory) -> voice.tts (Edge-TTS
Bangla, offline fallback) -> ui.floating_avatar (2D sprite character,
emotion + talking animation). Optional wake-word listener
(background_listener) is OFF by default for privacy; enable with the
toggle in the GUI or AYESHA_LISTENER_ENABLED=1.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import queue
import sys
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("ayesha.main")


def load_settings() -> dict:
    settings = {
        "character_name": "Ayesha",
        "character_size": 220,
        "voice_enabled": True,
        "floating_avatar": True,
        "listener_enabled": False,
        "theme": "dark",
        "tts_voice": "bn-BD-NabanitaNeural",
        "tts_voice_key": "cute_ayesha",
        "tts_pitch": 35,
        "tts_rate_percent": 8,
        "avatar_variant": "kimono",
        "avatar_opacity": 1.0,
        "proactive": True,
    }
    path = BASE_DIR / "ayesha_settings.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        settings["character_name"] = data.get("character_name", settings["character_name"])
        settings["character_size"] = int(data.get("character_size", 220))
        settings["voice_enabled"] = bool(data.get("voice_enabled", True))
        features = data.get("features", {})
        settings["floating_avatar"] = bool(features.get("floating_avatar", True))
        settings["theme"] = data.get("theme", "dark")
        settings["tts_voice"] = data.get("tts_voice", settings["tts_voice"])
        settings["tts_voice_key"] = data.get("tts_voice_key", settings["tts_voice_key"])
        settings["tts_pitch"] = int(data.get("tts_pitch", settings["tts_pitch"]))
        settings["tts_rate_percent"] = int(data.get("tts_rate_percent", settings["tts_rate_percent"]))
        settings["avatar_variant"] = data.get("avatar_variant", "kimono")
        settings["avatar_opacity"] = float(data.get("avatar_opacity", 1.0))
        settings["proactive"] = bool(data.get("proactive", True))
    except Exception:
        pass
    try:
        import config
        settings["listener_enabled"] = bool(config.LISTENER_ENABLED)
        settings["voice_enabled"] = settings["voice_enabled"] and bool(config.VOICE_ENABLED)
        settings["floating_avatar"] = settings["floating_avatar"] and bool(config.AVATAR_ENABLED)
    except Exception:
        pass
    return settings


class AyeshaApp:
    """GUI application (CustomTkinter if present, else plain Tkinter)."""

    def __init__(self):
        self.settings = load_settings()
        self.ui_queue: "queue.Queue" = queue.Queue()
        self._confirm_event = threading.Event()
        self._confirm_result = False
        self.avatar = None
        self.tts = None
        self.listener = None
        self.voice_on = bool(self.settings["voice_enabled"])

        from core.assistant import AyeshaAssistant
        self.assistant = AyeshaAssistant(confirm_callback=self._confirm_from_worker)

        self._build_ui()
        self._init_tts()
        self._init_avatar()
        self._init_reminders()
        self._init_proactive()
        try:
            self.assistant.brain.warm_up()
        except Exception:
            pass
        try:
            # v2.7.5: GitHub থেকে নিরাপদে নিজে আপডেট (৬ ঘণ্টা পরপর,
            # ব্যাকআপসহ; ডেটা/সেটিংসে হাত নয়)। নতুন কোড পরের
            # চালুতে কাজ করবে।
            from core.self_update import start_periodic
            start_periodic(on_update=lambda r: self.ui_queue.put(
                ("reply", {"reply": "আমি GitHub থেকে নতুন আপডেট "
                           f"নিয়েছি ({len(r.get('changed', []))}টা ফাইল)। "
                           "পরেরবার চালু করলেই নতুনটা চলবে।",
                           "emotion": "happy"})))
        except Exception:
            pass
        self.remote_server = None
        import os as _os
        if _os.environ.get("AYESHA_REMOTE", "1") == "1":
            try:
                from remote.server import RemoteServer
                self.remote_server = RemoteServer(assistant=self.assistant)
                self.remote_server.start()
                self._say_system(
                    f"ফোন রিমোট চালু: {self.remote_server.url()} "
                    f"PIN: {self.remote_server.pairing_pin}")
            except Exception as exc:
                logger.warning("Phone remote unavailable: %s", exc)
        if self.settings["listener_enabled"]:
            self._set_listener(True)
        self._poll_queue()
        self._say_system(
            "হ্যালো! আমি আয়েশা। লিখে বা মাইক বাটনে কথা বলে আমাকে বলতে পারো। "
            "যেমন: 'ইউটিউবে গান খোঁজো' বা 'কেমন আছো'।"
        )

    # ------------------------------------------------------------------ UI
    # Dark premium theme (Claude/Gemini-style): deep navy-black background,
    # violet->pink->cyan gradient accents, glassy chat bubbles, chips,
    # one BIG mic toggle.  Same features as before, nothing removed.
    BG = "#070714"; SURFACE = "#12122A"; SURFACE2 = "#1B1B38"
    VIOLET = "#8B5CF6"; VIOLET_D = "#6D28D9"; PINK = "#EC4899"
    CYAN = "#22D3EE"; TEXT = "#F5F3FF"; MUTED = "#A5A3C7"

    def _gradient_bar(self, parent):
        """Thin violet->pink->cyan gradient strip (plain tk canvas)."""
        import tkinter as tk
        bar = tk.Canvas(parent, height=6, highlightthickness=0, bd=0,
                        bg=self.BG)
        bar.pack(fill="x")
        stops = [(139, 92, 246), (236, 72, 153), (34, 211, 238)]
        def draw(_e=None):
            w = max(bar.winfo_width(), 2)
            bar.delete("all")
            for x in range(0, w, 4):
                f = x / w * (len(stops) - 1)
                i = min(int(f), len(stops) - 2); r = f - i
                c = tuple(int(stops[i][k] + (stops[i + 1][k] - stops[i][k]) * r)
                          for k in range(3))
                bar.create_rectangle(x, 0, x + 4, 6, width=0,
                                     fill="#%02x%02x%02x" % c)
        bar.bind("<Configure>", draw)
        return bar

    def _build_ui(self):
        try:
            import customtkinter as ctk
            ctk.set_appearance_mode("dark")  # ultra-advanced dark premium
            try:
                ctk.set_default_color_theme("dark-blue")
            except Exception:
                pass
            self.ctk = ctk
            self.app = ctk.CTk()
            self.app.title("✨ Ayesha — Ultra Advanced AI Assistant")
            try:
                _ico = BASE_DIR / "ayesha.ico"
                if _ico.exists():
                    self.app.iconbitmap(default=str(_ico))
            except Exception:
                pass
            self.app.geometry("1100x800")
            self.app.minsize(900, 640)
            self.app.configure(fg_color=self.BG)
            self._gradient_bar(self.app)
            # ---- header: Ayesha character + title + status pills ----
            header = ctk.CTkFrame(self.app, fg_color="transparent")
            header.pack(padx=24, pady=(16, 2), fill="x")
            self._char_img = None
            try:
                from PIL import Image
                img_path = BASE_DIR / "assets" / "ayesha.png"
                if img_path.exists():
                    self._char_img = ctk.CTkImage(
                        light_image=Image.open(img_path),
                        dark_image=Image.open(img_path), size=(64, 64))
                    ctk.CTkLabel(header, image=self._char_img,
                                 text="").pack(side="left", padx=(0, 14))
            except Exception:
                ctk.CTkLabel(header, text="✨", font=("Segoe UI", 40),
                             text_color=self.VIOLET).pack(side="left",
                                                           padx=(0, 14))
            titles = ctk.CTkFrame(header, fg_color="transparent")
            titles.pack(side="left")
            ctk.CTkLabel(titles, text="Ayesha",
                         font=("Segoe UI", 34, "bold"),
                         text_color=self.TEXT).pack(anchor="w")
            ctk.CTkLabel(
                titles,
                text="Ultra Advanced AI · Phone + PC · কথা বললেই উত্তর দেবে",
                font=("Segoe UI", 13), text_color=self.MUTED).pack(anchor="w")
            self.connect_btn = ctk.CTkButton(
                header, text="📱 ফোন কানেক্ট করো", width=190, height=48,
                corner_radius=50, font=("Segoe UI", 15, "bold"),
                fg_color="#0891B2", hover_color="#06B6D4",
                command=self._show_phone_connect)
            self.connect_btn.pack(side="right", padx=6, pady=10)
            self.mic_pill = ctk.CTkLabel(
                header, text="  🌙 মাইক OFF  ", font=("Segoe UI", 13, "bold"),
                text_color=self.MUTED, fg_color=self.SURFACE2,
                corner_radius=50)
            self.mic_pill.pack(side="right", padx=6, pady=14)
            ctk.CTkLabel(header, text="  ● ONLINE  ",
                         font=("Segoe UI", 13, "bold"), text_color=self.CYAN,
                         fg_color=self.SURFACE2,
                         corner_radius=50).pack(side="right", padx=6, pady=14)
            # ---- hero greeting (Gemini-style) ----
            ctk.CTkLabel(self.app, text="হ্যালো, Arafat ✨",
                         font=("Segoe UI", 26, "bold"),
                         text_color="#C4B5FD").pack(anchor="w", padx=28,
                                                     pady=(10, 0))
            ctk.CTkLabel(self.app,
                         text="আজ আমি তোমার জন্য কী করতে পারি? মাইক ON করে "
                              "স্বাভাবিকভাবে কথা বলো — গল্প, আড্ডা, কাজ সব চলবে।",
                         font=("Segoe UI", 14),
                         text_color=self.MUTED).pack(anchor="w", padx=28,
                                                      pady=(2, 6))
            # ---- suggestion chips ----
            chips = ctk.CTkFrame(self.app, fg_color="transparent")
            chips.pack(padx=24, pady=(4, 2), fill="x")
            for label, cmd in [("📖 গল্প বলো", "একটা গল্প বলো"),
                               ("😄 কৌতুক বলো", "একটা কৌতুক বলো"),
                               ("🕐 এখন কয়টা বাজে?", "এখন কয়টা বাজে"),
                               ("🌐 Chrome খোলো", "ক্রোম খোলো"),
                               ("🎨 ছবি বানাও", "একটা সুন্দর ছবি বানাও"),
                               ("💬 কেমন আছো?", "কেমন আছো"),
                               ("🖥️ PC লক করো", "কম্পিউটার লক করো")]:
                ctk.CTkButton(
                    chips, text=label, corner_radius=50, height=38,
                    font=("Segoe UI", 13), fg_color=self.SURFACE,
                    text_color="#DDD6FE", border_width=1,
                    border_color="#3B2E6E", hover_color="#2A1B5E",
                    command=lambda c=cmd: self._send_text(c),
                ).pack(side="left", padx=4, pady=2)
            # ---- chat bubbles area ----
            self.chat_frame = ctk.CTkScrollableFrame(
                self.app, fg_color="#0D0D22", corner_radius=24,
                border_width=1, border_color="#2A2350")
            self.chat_frame.pack(padx=24, pady=(10, 10), fill="both",
                                 expand=True)
            self.chat_box = self.chat_frame  # compat alias
            # ---- input pill + send + ONE big mic toggle ----
            row = ctk.CTkFrame(self.app, fg_color="transparent")
            row.pack(padx=24, pady=(2, 6), fill="x")
            pill = ctk.CTkFrame(row, fg_color=self.SURFACE, corner_radius=50,
                                border_width=1, border_color="#4C1D95")
            pill.pack(side="left", fill="x", expand=True, padx=(0, 10))
            self.entry = ctk.CTkEntry(
                pill, placeholder_text="Ask Ayesha… আয়েশাকে কিছু বলো",
                font=("Segoe UI", 15), height=54, corner_radius=50,
                fg_color="transparent", border_width=0,
                text_color=self.TEXT, placeholder_text_color=self.MUTED)
            self.entry.pack(side="left", fill="x", expand=True, padx=(18, 6))
            self.entry.bind("<Return>", lambda _e: self._on_send())
            ctk.CTkButton(pill, text="➤", width=54, height=46,
                          corner_radius=50, font=("Segoe UI", 18, "bold"),
                          fg_color=self.VIOLET_D, hover_color=self.VIOLET,
                          command=self._on_send).pack(side="left", padx=5)
            self.mic_btn = ctk.CTkButton(
                row, text="🎤  মাইক ON করো", width=210, height=60,
                corner_radius=50, font=("Segoe UI", 17, "bold"),
                fg_color="#DB2777", hover_color="#BE185D",
                command=self._on_mic)
            self.mic_btn.pack(side="left")
            # ---- toggles / voice (all previous features kept) ----
            toggles = ctk.CTkFrame(self.app, fg_color="transparent")
            toggles.pack(padx=24, pady=(2, 4), fill="x")
            self.voice_var = ctk.BooleanVar(value=self.voice_on)
            ctk.CTkSwitch(toggles, text="কণ্ঠ (TTS)", variable=self.voice_var,
                          progress_color=self.VIOLET,
                          command=self._toggle_voice).pack(side="left", padx=8)
            self.avatar_var = ctk.BooleanVar(
                value=bool(self.settings["floating_avatar"]))
            ctk.CTkSwitch(toggles, text="ভাসমান আয়েশা",
                          variable=self.avatar_var,
                          progress_color=self.VIOLET,
                          command=self._toggle_avatar).pack(side="left", padx=8)
            self.listener_var = ctk.BooleanVar(
                value=bool(self.settings["listener_enabled"]))
            ctk.CTkSwitch(
                toggles,
                text="সবসময় শোনা (wake word) — Google STT হলে কথা Google-এ যায়",
                variable=self.listener_var, progress_color=self.PINK,
                command=self._toggle_listener,
            ).pack(side="left", padx=8)
            from voice.voices import list_voices
            self.voice_choice = ctk.CTkOptionMenu(
                toggles, values=[v.name_bn for v in list_voices()],
                fg_color=self.SURFACE2, button_color=self.VIOLET_D,
                button_hover_color=self.VIOLET, command=self._change_voice)
            current = next((v.name_bn for v in list_voices()
                            if v.key == self.settings["tts_voice_key"]),
                           "কিউট আয়েশা")
            self.voice_choice.set(current)
            self.voice_choice.pack(side="left", padx=8)
            ctk.CTkButton(toggles, text="শুনে দেখো", width=90,
                          corner_radius=50, fg_color=self.SURFACE2,
                          hover_color="#2A1B5E",
                          command=self._preview_voice).pack(side="left", padx=4)
            ctk.CTkButton(toggles, text="🧠 মেমোরি", width=100,
                          corner_radius=50, fg_color=self.SURFACE2,
                          hover_color="#2A1B5E",
                          command=self._open_memory).pack(side="left", padx=4)
            ctk.CTkButton(toggles, text="➕ আমার ছবি যোগ করো", width=150,
                          corner_radius=50, fg_color=self.SURFACE2,
                          hover_color="#2A1B5E",
                          command=self._add_my_picture).pack(side="left", padx=4)
            self.status_label = ctk.CTkLabel(
                self.app, text="", font=("Segoe UI", 12),
                text_color=self.CYAN)
            self.status_label.pack(pady=(0, 10))
        except Exception as exc:  # plain tkinter fallback (also dark)
            logger.warning("CustomTkinter unavailable (%s); using tkinter", exc)
            self._build_ui_tk()

    def _build_ui_tk(self):
        import tkinter as tk
        from tkinter import scrolledtext

        self.ctk = None
        self.chat_frame = None
        self.mic_pill = None
        self.app = tk.Tk()
        self.app.title("✨ Ayesha — Ultra Advanced AI Assistant")
        try:
            _ico = BASE_DIR / "ayesha.ico"
            if _ico.exists():
                self.app.iconbitmap(default=str(_ico))
        except Exception:
            pass
        self.app.geometry("980x720")
        self.app.configure(bg=self.BG)
        tk.Label(self.app, text="✨ Ayesha", font=("Segoe UI", 28, "bold"),
                 bg=self.BG, fg=self.TEXT).pack(anchor="w", padx=24,
                                                 pady=(16, 0))
        tk.Label(self.app, text="হ্যালো, Arafat ✨  আজ কী করতে পারি?",
                 font=("Segoe UI", 14), bg=self.BG,
                 fg=self.MUTED).pack(anchor="w", padx=24, pady=(2, 6))
        tk.Button(self.app, text="📱 ফোন কানেক্ট করো",
                  font=("Segoe UI", 15, "bold"), bg="#0891B2", fg="white",
                  activebackground="#06B6D4", relief="flat", padx=20,
                  pady=10, command=self._show_phone_connect
                  ).pack(anchor="w", padx=24, pady=6)
        chips = tk.Frame(self.app, bg=self.BG)
        chips.pack(padx=24, fill="x")
        for label, cmd in [("📖 গল্প বলো", "একটা গল্প বলো"),
                           ("😄 কৌতুক বলো", "একটা কৌতুক বলো"),
                           ("🕐 কয়টা বাজে?", "এখন কয়টা বাজে"),
                           ("💬 কেমন আছো?", "কেমন আছো")]:
            tk.Button(chips, text=label, bg=self.SURFACE, fg="#DDD6FE",
                      activebackground="#2A1B5E", relief="flat", padx=12,
                      pady=6, command=lambda c=cmd: self._send_text(c)
                      ).pack(side="left", padx=4)
        self.chat_box = scrolledtext.ScrolledText(
            self.app, font=("Segoe UI", 13), wrap="word", bg="#0D0D22",
            fg=self.TEXT, insertbackground=self.TEXT, relief="flat")
        self.chat_box.pack(padx=24, pady=12, fill="both", expand=True)
        self.chat_box.configure(state="disabled")
        row = tk.Frame(self.app, bg=self.BG)
        row.pack(padx=24, pady=8, fill="x")
        self.entry = tk.Entry(row, font=("Segoe UI", 14), bg=self.SURFACE,
                              fg=self.TEXT, insertbackground=self.TEXT,
                              relief="flat")
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 8),
                        ipady=10)
        self.entry.bind("<Return>", lambda _e: self._on_send())
        tk.Button(row, text="➤ পাঠাও", font=("Segoe UI", 13, "bold"),
                  bg=self.VIOLET_D, fg="white", activebackground=self.VIOLET,
                  relief="flat", padx=16, pady=10,
                  command=self._on_send).pack(side="left", padx=4)
        self.mic_btn = tk.Button(
            row, text="🎤  মাইক ON করো", font=("Segoe UI", 15, "bold"),
            bg="#DB2777", fg="white", activebackground="#BE185D",
            relief="flat", padx=20, pady=12, command=self._on_mic)
        self.mic_btn.pack(side="left", padx=4)
        toggles = tk.Frame(self.app, bg=self.BG)
        toggles.pack(padx=24, pady=(0, 12), fill="x")
        chk = dict(bg=self.BG, fg=self.TEXT, selectcolor=self.VIOLET_D,
                   activebackground=self.BG, activeforeground=self.TEXT)
        self.voice_var = tk.BooleanVar(value=self.voice_on)
        tk.Checkbutton(toggles, text="কণ্ঠ (TTS)", variable=self.voice_var,
                       command=self._toggle_voice, **chk).pack(side="left",
                                                                padx=8)
        self.avatar_var = tk.BooleanVar(
            value=bool(self.settings["floating_avatar"]))
        tk.Checkbutton(toggles, text="ভাসমান আয়েশা",
                       variable=self.avatar_var,
                       command=self._toggle_avatar, **chk).pack(side="left",
                                                                 padx=8)
        self.listener_var = tk.BooleanVar(
            value=bool(self.settings["listener_enabled"]))
        tk.Checkbutton(toggles, text="সবসময় শোনা (wake word)",
                       variable=self.listener_var,
                       command=self._toggle_listener, **chk).pack(side="left",
                                                                   padx=8)
        from voice.voices import list_voices
        names = [v.name_bn for v in list_voices()]
        current = next((v.name_bn for v in list_voices()
                        if v.key == self.settings["tts_voice_key"]), names[0])
        self.voice_choice_var = tk.StringVar(value=current)
        menu = tk.OptionMenu(toggles, self.voice_choice_var, *names,
                             command=self._change_voice)
        menu.configure(bg=self.SURFACE2, fg=self.TEXT, relief="flat",
                       activebackground="#2A1B5E")
        menu.pack(side="left", padx=8)
        tk.Button(toggles, text="শুনে দেখো", bg=self.SURFACE2, fg=self.TEXT,
                  relief="flat", command=self._preview_voice).pack(
                      side="left", padx=4)
        tk.Button(toggles, text="🧠 মেমোরি", bg=self.SURFACE2,
                  fg=self.TEXT, relief="flat",
                  command=self._open_memory).pack(side="left", padx=4)
        tk.Button(toggles, text="➕ আমার ছবি যোগ করো", bg=self.SURFACE2,
                  fg=self.TEXT, relief="flat",
                  command=self._add_my_picture).pack(side="left", padx=4)
        self.status_label = tk.Label(self.app, text="",
                                     font=("Segoe UI", 11), bg=self.BG,
                                     fg=self.CYAN)
        self.status_label.pack(pady=(0, 8))

    def _show_phone_connect(self):
        """📱 ফোন কানেক্ট করো বাটন: টিপলেই ফোন-PC যোগ করার
        ঠিকানা + PIN বড় করে দেখায়। ফোন থেকে PC চালানো যাবে;
        PC থেকে ফোন চালানো বন্ধই থাকবে (আরাফাতের নির্দেশ)।"""
        try:
            if getattr(self, "remote_server", None) is None:
                from remote.server import RemoteServer
                self.remote_server = RemoteServer(
                    assistant=self.assistant)
                self.remote_server.start()
            url = self.remote_server.url()
            pin = self.remote_server.pairing_pin
        except Exception as exc:
            url, pin = "", ""
            self._say_system(f"ফোন কানেক্ট চালু করা গেল না: {exc}")
            return
        self._say_system(
            f"📱 ফোন কানেক্ট: ফোনের ব্রাউজারে খোলো {url} "
            f"তারপর PIN দাও {pin} — তাহলেই ফোন থেকে PC চালাতে পারবে।")
        try:
            import tkinter as tk
            win = tk.Toplevel(self.app)
            win.title("📱 ফোন কানেক্ট করো")
            win.configure(bg=self.BG)
            win.geometry("520x380")
            try:
                _ico = BASE_DIR / "ayesha.ico"
                if _ico.exists():
                    win.iconbitmap(default=str(_ico))
            except Exception:
                pass
            tk.Label(win, text="📱 ফোন কানেক্ট করো",
                     font=("Segoe UI", 22, "bold"), bg=self.BG,
                     fg=self.TEXT).pack(pady=(18, 6))
            tk.Label(win, text="১) ফোন আর PC একই Wi-Fi-তে রাখো\n"
                               "২) ফোনের ব্রাউজারে এই ঠিকানা খোলো:",
                     font=("Segoe UI", 13), bg=self.BG, fg=self.MUTED,
                     justify="left").pack(padx=24, anchor="w")
            tk.Label(win, text=url, font=("Segoe UI", 17, "bold"),
                     bg=self.SURFACE2, fg=self.CYAN, padx=14, pady=10
                     ).pack(padx=24, pady=8, fill="x")
            tk.Label(win, text="৩) তারপর এই PIN দাও:",
                     font=("Segoe UI", 13), bg=self.BG, fg=self.MUTED
                     ).pack(padx=24, anchor="w")
            tk.Label(win, text=pin, font=("Segoe UI", 36, "bold"),
                     bg=self.SURFACE2, fg="#F9A8D4", padx=14, pady=8
                     ).pack(padx=24, pady=8, fill="x")
            def _copy():
                try:
                    self.app.clipboard_clear()
                    self.app.clipboard_append(url)
                except Exception:
                    pass
            tk.Button(win, text="ঠিকানা কপি করো", bg=self.VIOLET_D,
                      fg="white", relief="flat", padx=16, pady=8,
                      command=_copy).pack(side="left", padx=(24, 8),
                                          pady=12)
            tk.Button(win, text="বন্ধ করো", bg=self.SURFACE2,
                      fg=self.TEXT, relief="flat", padx=16, pady=8,
                      command=win.destroy).pack(side="left", pady=12)
            win.lift()
            win.focus_force()
        except Exception as exc:
            logger.debug("connect dialog failed: %s", exc)


    def _send_text(self, text):
        self._append("তুমি", text)
        self._process_async(text)

    # ------------------------------------------------------------- helpers
    def _append(self, who: str, text: str):
        """Chat bubble: user right (violet), Ayesha left (dark glass).
        Heard voice text shows as a 🎤 bubble so he sees what was heard."""
        frame = getattr(self, "chat_frame", None)
        if getattr(self, "ctk", None) is not None and frame is not None:
            ctk = self.ctk
            is_user = "তুমি" in who
            row = ctk.CTkFrame(frame, fg_color="transparent")
            row.pack(fill="x", padx=14, pady=6)
            bubble = ctk.CTkFrame(
                row, corner_radius=20,
                fg_color=self.VIOLET_D if is_user else self.SURFACE2,
                border_width=0 if is_user else 1, border_color="#3B2E6E")
            bubble.pack(side="right" if is_user else "left",
                        padx=(140, 0) if is_user else (0, 140))
            ctk.CTkLabel(
                bubble, text=who if is_user else "✨ আয়েশা",
                font=("Segoe UI", 11, "bold"),
                text_color="#DDD6FE" if is_user else self.CYAN,
            ).pack(anchor="w", padx=16, pady=(10, 0))
            ctk.CTkLabel(
                bubble, text=str(text), font=("Segoe UI", 14),
                text_color="#FFFFFF" if is_user else self.TEXT,
                wraplength=600, justify="left",
            ).pack(anchor="w", padx=16, pady=(2, 12))
            try:
                self.app.after(
                    60, lambda: frame._parent_canvas.yview_moveto(1.0))
            except Exception:
                pass
            return
        self.chat_box.configure(state="normal")
        self.chat_box.insert("end", f"{who}: {text}\n\n")
        self.chat_box.see("end")
        self.chat_box.configure(state="disabled")

    def _update_mic_ui(self, enabled: bool):
        """One big mic toggle: pink=OFF, red=ON-listening. No beeps."""
        try:
            btn = getattr(self, "mic_btn", None)
            if btn is not None:
                label = "🔴 শুনছি… বন্ধ করো" if enabled else "🎤  মাইক ON করো"
                if getattr(self, "ctk", None) is not None:
                    btn.configure(
                        text=label,
                        fg_color="#DC2626" if enabled else "#DB2777",
                        hover_color="#B91C1C" if enabled else "#BE185D")
                else:
                    btn.config(text=label,
                               bg="#DC2626" if enabled else "#DB2777")
            pill = getattr(self, "mic_pill", None)
            if pill is not None:
                pill.configure(
                    text="  🟢 শুনছি… কথা বলো  " if enabled
                    else "  🌙 মাইক OFF  ",
                    text_color="#4ADE80" if enabled else self.MUTED)
        except Exception:
            pass

    def _say_system(self, text: str):
        self._append("আয়েশা", text)

    def _set_status(self, text: str):
        try:
            if self.ctk is not None:
                self.status_label.configure(text=text)
            else:
                self.status_label.config(text=text)
        except Exception:
            pass

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "reply_sentence":
                    # Sentence 1 is spoken/shown the moment it lands.
                    self._speak(payload)
                    self._append("আয়েশা", payload)
                    self._set_status("")
                elif kind == "reply":
                    result = payload
                    # v2.7.2: কণ্ঠ আগে শুরু, লেখা সঙ্গে সঙ্গে —
                    # দুটো একসাথে, কণ্ঠ পেছনে পড়ে থাকে না।
                    if not result.get("streamed"):
                        self._speak(result["reply"])
                        self._append("আয়েশা", result["reply"])
                    self._set_emotion(result.get("emotion", "happy"))
                    self._execute_reply_actions(result)
                    self._set_status("")
                elif kind == "user":
                    self._append("🎤 তুমি (শুনেছি)", payload)
                elif kind == "status":
                    self._set_status(payload)
                elif kind == "close_app":
                    self.app.after(600, self.app.destroy)
                elif kind == "confirm":
                    self._ask_confirmation(payload)
        except queue.Empty:
            pass
        self.app.after(50, self._poll_queue)

    def _execute_reply_actions(self, result):
        for action in result.get("actions", []) or []:
            if not isinstance(action, dict):
                continue
            if action.get("action") == "avatar_move" and self.avatar is not None:
                movement = action.get("movement")
                position = action.get("position")
                movement = {"run": "run_to", "walk": "walk_to"}.get(
                    movement, movement)
                try:
                    method = getattr(self.avatar, movement, None)
                    if movement == "move_to" and method is not None:
                        method(position)
                    elif movement == "stop":
                        stop = getattr(self.avatar, "stop_moving", None)
                        if stop is not None:
                            stop()
                    elif method is not None:
                        method()
                except Exception as exc:
                    logger.debug("avatar movement failed: %s", exc)
            elif action.get("action") == "character_change" \
                    and self.avatar is not None:
                try:
                    mode = action.get("mode")
                    if mode == "switch" and action.get("variant"):
                        self.avatar.set_variant(action["variant"])
                        self.settings["avatar_variant"] = action["variant"]
                    elif mode == "next":
                        self.settings["avatar_variant"] = \
                            self.avatar.next_character()
                    elif mode == "add_picture":
                        self.avatar.add_custom_picture()
                except Exception as exc:
                    logger.debug("character change failed: %s", exc)
            elif action.get("action") == "open_memory_window":
                self._open_memory()
            elif action.get("action") == "open_vault_window":
                try:
                    from ui.vault_window import open_vault_window
                    open_vault_window(parent=self.app)
                except Exception as exc:
                    logger.debug("vault window failed: %s", exc)
            elif action.get("action") == "voice_change":
                from voice.voices import next_voice
                option = next_voice(self.settings.get("tts_voice_key", ""))
                self._apply_voice_option(option)
                try:
                    self.voice_choice.set(option.name_bn)
                except Exception:
                    pass

    def _ask_confirmation(self, description: str):
        from tkinter import messagebox
        self._confirm_result = bool(messagebox.askyesno(
            "অনুমতি দরকার",
            f"আয়েশা এই কাজটা করতে চায়:\n\n{description}\n\nঅনুমতি দেবে?",
            parent=self.app,
        ))
        self._confirm_event.set()

    def _confirm_from_worker(self, description: str) -> bool:
        """Confirmation callback usable from worker threads."""
        if threading.current_thread() is threading.main_thread():
            from tkinter import messagebox
            return bool(messagebox.askyesno("অনুমতি দরকার", description, parent=self.app))
        self._confirm_event.clear()
        self.ui_queue.put(("confirm", description))
        if not self._confirm_event.wait(timeout=60):
            return False
        return self._confirm_result

    # ----------------------------------------------------------------- TTS
    def _init_tts(self):
        try:
            from voice.tts import TextToSpeech
            self.tts = TextToSpeech(voice=self.settings["tts_voice"])
            self.tts.pitch = self.settings.get("tts_pitch", 35)
            self.tts.rate = 150 + round(self.settings.get("tts_rate_percent", 8) * 1.5)
            # সাধারণ লাইন আগেই তৈরি — বলার সময় দেরি নেই
            self.tts.prewarm([
                "হ্যালো, আমি আয়েশা।", "শুনতেছি।", "আচ্ছা, করতেছি।",
                "হয়ে গেছে।", "ঠিক আছে।", "বলো, শুনতেছি",
                "হুম, বলো?", "এই তো আমি, বলো",
                "হ্যালো! আমি আয়েশা। বলো, আজ তোমার জন্য কী করতে পারি?",
                "আমি ভালো আছি! তুমি কেমন আছো?",
                "আমার নাম আয়েশা। আমি তোমার বাংলা পার্সোনাল অ্যাসিস্ট্যান্ট।",
                "তোমাকেও ধন্যবাদ! আর কিছু লাগলে বলো।",
                "গান বাজাচ্ছি।", "খুলছি।", "এক সেকেন্ড।"])
        except Exception as exc:
            logger.warning("TTS unavailable: %s", exc)
            self.tts = None

    def _speak(self, text: str):
        if not self.voice_on or self.tts is None or not text:
            return
        try:
            self.tts.speak(
                text,
                on_start=lambda: self._avatar_call("start_talking"),
                on_done=lambda: self._avatar_call("stop_talking"),
            )
        except Exception as exc:
            logger.warning("TTS failed: %s", exc)

    def _apply_voice_option(self, option):
        self.settings["tts_voice"] = option.edge_voice
        self.settings["tts_voice_key"] = option.key
        self.settings["tts_pitch"] = option.pitch_hz
        self.settings["tts_rate_percent"] = option.rate_percent
        if self.tts is not None:
            self.tts.voice = option.edge_voice
            self.tts.pitch = option.pitch_hz
            self.tts.rate = 150 + round(option.rate_percent * 1.5)
        self._save_settings()

    def _change_voice(self, choice):
        from voice.voices import get_voice
        option = get_voice(str(choice))
        if option is not None:
            self._apply_voice_option(option)
            self._preview_voice()

    def _preview_voice(self):
        from voice.voices import PREVIEW_LINE
        was_on = self.voice_on
        self.voice_on = True
        self._speak(PREVIEW_LINE)
        self.voice_on = was_on

    def _save_settings(self):
        try:
            path = BASE_DIR / "ayesha_settings.json"
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            data["tts_voice"] = self.settings["tts_voice"]
            data["tts_voice_key"] = self.settings.get("tts_voice_key", "cute_ayesha")
            data["tts_pitch"] = self.settings.get("tts_pitch", 35)
            data["tts_rate_percent"] = self.settings.get("tts_rate_percent", 8)
            data["avatar_variant"] = self.settings.get("avatar_variant", "kimono")
            data["avatar_opacity"] = self.settings.get("avatar_opacity", 1.0)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=4),
                            encoding="utf-8")
        except Exception as exc:
            logger.debug("settings save failed: %s", exc)

    def _open_memory(self):
        """🧠 মেমোরি বাটন: দেখা/খোঁজা/যোগ/বদলানো/মোছা/ফিরিয়ে আনা।"""
        try:
            from ui.memory_window import open_memory_window
            result = open_memory_window(parent=self.app)
            if not result.get("ok"):
                self._say_system(result.get("message", "মেমোরি খোলা গেল না।"))
        except Exception as exc:
            logger.debug("memory window failed: %s", exc)
            self._say_system("মেমোরির জানালা খুলতে পারলাম না।")

    def _add_my_picture(self):
        """'আমার ছবি যোগ করো' button: own picture -> new character."""
        if self.avatar is None:
            self._init_avatar()
        if self.avatar is not None and hasattr(
                self.avatar, "add_custom_picture"):
            self.avatar.add_custom_picture()
        else:
            self._say_system("আগে ভাসমান আয়েশা চালু করো, তারপর ছবি যোগ করো।")

    def _toggle_voice(self):
        self.voice_on = bool(self.voice_var.get())

    # -------------------------------------------------------------- avatar
    def _init_avatar(self):
        if not self.settings["floating_avatar"]:
            return
        try:
            if os.environ.get("AYESHA_AVATAR_3D", "").strip() in {"1", "true", "yes"}:
                from ui.vrm_avatar.launcher import VRMAvatar
                vrm = VRMAvatar(size=360, parent=self.app)
                available, reason = vrm.is_available()
                if available:
                    self.avatar = vrm
                    self.avatar.show()
                    return
                logger.warning("3D VRM unavailable (%s); using 2D sprite", reason)
            from ui.floating_avatar import FloatingAvatar
            try:
                self.avatar = FloatingAvatar(
                    parent=self.app,
                    size=int(self.settings["character_size"]),
                    on_click_reaction=self._on_avatar_reaction,
                    on_close=self._on_avatar_close)
            except TypeError:
                self.avatar = FloatingAvatar(
                    parent=self.app,
                    size=int(self.settings["character_size"]))
            self.avatar.show()
        except Exception as exc:
            logger.warning("Avatar unavailable: %s", exc)
            self.avatar = None

    def _avatar_call(self, method: str, *args):
        if self.avatar is not None:
            try:
                getattr(self.avatar, method)(*args)
            except Exception:
                pass

    def _set_emotion(self, emotion: str):
        self._avatar_call("set_emotion", emotion)

    def _init_reminders(self):
        """Proactive reminders: fire TTS + avatar + chat at due time."""
        try:
            from core.reminders import ReminderService
            self.reminder_service = ReminderService(
                self.assistant.reminders, on_due=self._on_reminder_due)
            self.reminder_service.start()
        except Exception as exc:
            logger.warning("Reminder service unavailable: %s", exc)
            self.reminder_service = None

    def _on_reminder_due(self, reminder):
        text = reminder.get("text", "") if isinstance(reminder, dict) else str(reminder)
        self.ui_queue.put(("reply", {
            "reply": f"মনে করিয়ে দিচ্ছি: {text}", "emotion": "excited"}))

    def _on_avatar_reaction(self, text):
        self.ui_queue.put(("reply", {"reply": text, "emotion": "confused"}))

    def _on_avatar_close(self):
        # 4-5 rapid clicks: goodbye already spoken by avatar callback;
        # close the whole app.
        self.ui_queue.put(("close_app", None))

    def _init_proactive(self):
        self.proactive = None
        if not self.settings.get("proactive", True):
            return
        try:
            from core.proactive import ProactiveCompanion
            self.proactive = ProactiveCompanion(
                on_message=lambda msg: self.ui_queue.put(("reply", msg)))
            self.proactive.start()
        except Exception as exc:
            logger.warning("Proactive companion unavailable: %s", exc)

    def _toggle_avatar(self):
        if self.avatar_var.get():
            if self.avatar is None:
                self._init_avatar()
            self._avatar_call("show")
        else:
            self._avatar_call("hide")

    # ------------------------------------------------------------- listener
    def _toggle_listener(self):
        self._set_listener(bool(self.listener_var.get()))

    def _set_listener(self, enabled: bool, conversation: bool = False):
        """conversation=True (big mic button): normal talk gets a reply
        immediately, no wake word needed, until mic OFF / 'বন্ধ হয়ে যাও'.
        Wake-word checkbox keeps wake-word mode. Silent: no beep cycling,
        prompt="" so 'শুনতেছি' is said once by the UI, never repeated."""
        if enabled and self.listener is None:
            try:
                from background_listener import WakeWordListener
                self.listener = WakeWordListener(
                    on_command=self._on_voice_command,
                    on_state_change=self._on_listener_state,
                    prompt="",
                )
                self.listener.conversation_active = bool(conversation)
                self.listener.start()
                self._update_mic_ui(True)
                self._set_status(
                    "🟢 মাইক ON — স্বাভাবিকভাবে কথা বলো, আমি উত্তর দেব"
                    if conversation else
                    "Wake-word শোনা চালু আছে (আয়েশা বলে ডাকো)")
            except Exception as exc:
                self._say_system(f"শোনা চালু করা গেল না: {exc}")
                self.listener = None
                self.settings["listener_enabled"] = False
                self._update_mic_ui(False)
        elif enabled and self.listener is not None and conversation:
            self.listener.conversation_active = True
            self._update_mic_ui(True)
        elif not enabled and self.listener is not None:
            try:
                self.listener.stop()
            except Exception:
                pass
            self.listener = None
            self._update_mic_ui(False)
            self._set_status("🌙 মাইক OFF")

    WAKE_ACKS = ("শুনতেছি", "বলো, শুনতেছি", "হুম, বলো?",
                 "এই তো আমি, বলো")

    def _on_listener_state(self, state, detail=""):
        # Friendly status; ack 'শুনতেছি' ONCE per bare wake-word call,
        # never after every command (that was the repeat/beep feeling).
        friendly = {"listening": "🟢 শুনছি… কথা বলো",
                    "awake": "🟢 শুনছি…",
                    "idle": "🌙 ঘুমিয়ে আছে — আয়েশা বলে ডাকো",
                    "error": f"⚠️ মাইক সমস্যা: {detail}"}.get(state, state)
        self.ui_queue.put(("status", friendly))
        if state == "awake" and str(detail).strip().endswith("wake word"):
            import random
            self.ui_queue.put(("reply", {
                "reply": random.choice(self.WAKE_ACKS),
                "emotion": "happy", "actions": []}))

    def _on_voice_command(self, text: str):
        self.ui_queue.put(("user", text))
        self._process_async(text)

    # --------------------------------------------------------------- input
    def _on_send(self):
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        self._append("তুমি", text)
        self._process_async(text)

    def _on_mic(self):
        """একটাই মাইক বাটন, টগল: একবার চাপলে ON, আবার চাপলে OFF।"""
        import time as _t
        now = _t.time()
        if now - getattr(self, "_last_mic_tap", 0) < 0.9:
            return
        self._last_mic_tap = now
        enabled = not bool(self.settings.get("listener_enabled"))
        self.settings["listener_enabled"] = enabled
        try:
            self.listener_var.set(enabled)
        except Exception:
            pass
        self._set_listener(enabled, conversation=enabled)
        self._set_status("🟢 মাইক ON — “আয়েশা শোনো” বলো" if enabled
                         else "🌙 মাইক OFF")
        self._append("আয়েশা", "শুনতেছি" if enabled else "ঠিক আছে, মাইক বন্ধ করলাম।")

    def _process_async(self, text: str):
        if self.tts is not None:
            try:
                self.tts.stop()  # barge-in: he can interrupt anytime
            except Exception:
                pass
        if getattr(self, "proactive", None) is not None:
            try:
                self.proactive.note_user_activity(text)
            except Exception:
                pass
        self._set_status("ভাবছি…")
        self._set_emotion("thinking")

        def worker():
            try:
                result = self.assistant.process(
                    text, confirm_callback=self._confirm_from_worker,
                    on_reply_sentence=lambda s: self.ui_queue.put(
                        ("reply_sentence", s)))
            except Exception as exc:
                logger.exception("process failed")
                result = {"reply": f"দুঃখিত, একটা সমস্যা হয়েছে: {exc}",
                          "emotion": "sad"}
            self.ui_queue.put(("reply", result))

        threading.Thread(target=worker, daemon=True).start()

    def run(self):
        self.app.mainloop()


def run_cli(text: str) -> int:
    from core.assistant import AyeshaAssistant

    def confirm(description: str) -> bool:
        try:
            answer = input(f"অনুমতি দরকার: {description} [y/N] ").strip().lower()
        except EOFError:
            return False
        return answer in {"y", "yes", "হ্যাঁ"}

    result = AyeshaAssistant(confirm_callback=confirm).process(text)
    print(result["reply"])
    return 0


def run_check() -> int:
    from core.assistant import AyeshaAssistant

    status = AyeshaAssistant().status()
    print(json.dumps(status, ensure_ascii=False, indent=2, default=str))
    for label, module in (("avatar", "ui.floating_avatar"),
                          ("tts", "voice.tts"), ("stt", "voice.stt"),
                          ("listener", "background_listener")):
        try:
            __import__(module)
            print(f"{label}: import OK")
        except Exception as exc:
            print(f"{label}: unavailable ({exc})")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Ayesha — Bangla personal assistant")
    parser.add_argument("--cli", metavar="TEXT", help="one-shot text command, no GUI")
    parser.add_argument("--check", action="store_true", help="print status and exit")
    parser.add_argument("--api", action="store_true", help="run local HTTP API (localhost:8765)")
    args = parser.parse_args(argv)
    if args.check:
        return run_check()
    if args.api:
        from api.local_api import run as run_api
        return run_api()
    if args.cli:
        return run_cli(args.cli)
    try:
        AyeshaApp().run()
    except Exception as exc:
        print(f"GUI চালু করা গেল না: {exc}")
        print("হেডলেসভাবে চেষ্টা করো: python main.py --cli \"কেমন আছো\"")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
