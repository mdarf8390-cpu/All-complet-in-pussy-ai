"""Ayesha — Bangla personal assistant. THE single entry point.

Run:
    python main.py                 # GUI chat + floating avatar
    python main.py --cli "কেমন আছো"   # one-shot text answer (headless)
    python main.py --check         # status check (Ollama, voice, avatar)

Wiring: chat UI -> core.assistant.AyeshaAssistant (reasoning -> brain /
automation with safety confirmation -> memory) -> voice.tts (Edge-TTS
Bangla, offline fallback) -> ui.floating_avatar (2D sprite character,
emotion + talking animation). The always-listening mic
(background_listener) is ON by default so voice commands work without
pressing anything; the big mic button / side-panel switch turns it
off, and that choice is remembered.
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
        "listener_enabled": True,  # সবসময় শুনবে (বড় মাইক বাটন)
        "theme": "dark",
        "tts_voice": "bn-BD-NabanitaNeural",
        "tts_voice_key": "sweet_sensitive",  # v2.8.0 মিষ্টি নরম অনুভূতি
        "tts_pitch": 8,
        "tts_rate_percent": 3,
        "avatar_variant": "kimono",
        "avatar_opacity": 1.0,
        "proactive": True,
        "screen_monitor": True,  # 👁️ সবসময় স্ক্রিন দেখা (কম GPU)
        "desktop_mate": True,  # 🪟 Desktop Mate: নিজে বসে/ঘোরে/পড়ে
        "avatar_3d": False,  # v2.8.5 native floating avatar default; web 3D opt-in only
        "cinematic": True,  # v2.8.3 Stonic-স্টাইল সিনেমাটিক স্টেজ
        "auto_start": True,  # v2.8.8 always auto-start at login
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
        # Side-panel choices persist: mic on/off, TTS, avatar on/off.
        if "listener_enabled" in data:
            settings["listener_enabled"] = bool(data["listener_enabled"])
        if "floating_avatar" in data:
            settings["floating_avatar"] = bool(data["floating_avatar"])
        if "screen_monitor" in data:
            settings["screen_monitor"] = bool(data["screen_monitor"])
        if "desktop_mate" in data:
            settings["desktop_mate"] = bool(data["desktop_mate"])
        if "avatar_3d" in data:
            settings["avatar_3d"] = bool(data["avatar_3d"])
        if "cinematic" in data:
            settings["cinematic"] = bool(data["cinematic"])
        if "auto_start" in data:
            settings["auto_start"] = bool(data["auto_start"])
        # v2.8.4 settings clean: old/messed settings reset once to
        # known-good defaults (mic+voice+avatar ON); his voice
        # choice, character and size are kept. Memory untouched.
        if int(data.get("settings_version", 0) or 0) < 289:  # v2.8.9
            for key in ("listener_enabled", "voice_enabled",
                        "floating_avatar", "desktop_mate",
                        "cinematic", "screen_monitor", "proactive",
                        "auto_start"):
                settings[key] = True
            # v2.8.5: avatar must float natively on the desktop,
            # never inside Chrome/a web window. Old avatar_3d=True
            # (webview) is reset once; AYESHA_AVATAR_3D=1 opts in.
            settings["avatar_3d"] = False
        # v2.8.0: আগের ডিফল্ট কণ্ঠ থাকলে মিষ্টি নরমটায় যাবে
        # (নিজে বেছে নেওয়া অন্য কণ্ঠ বদলাবে না)।
        if settings.get("tts_voice_key") == "natural_ayesha":
            settings["tts_voice_key"] = "sweet_sensitive"
    except Exception:
        pass
    try:
        # v2.7.9: saved choice stays, but pitch/rate always come
        # from the natural catalog shade (old 35Hz/-slow values die).
        from voice.voices import get_voice as _gv
        _opt = _gv(settings.get("tts_voice_key", "")) or _gv("sweet_sensitive")
        settings["tts_voice_key"] = _opt.key
        settings["tts_voice"] = _opt.edge_voice
        settings["tts_pitch"] = _opt.pitch_hz
        settings["tts_rate_percent"] = _opt.rate_percent
    except Exception:
        pass
    try:
        import config
        # Env var wins only when explicitly set; otherwise the saved
        # side-panel choice (default ON = always listening) stands.
        if os.environ.get("AYESHA_LISTENER_ENABLED") is not None:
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
            # v2.7.6: হারানো package/ভাঙা সেটিংস নিজে ঠিক (পেছনে)
            from core.self_heal import start_background
            start_background(on_done=lambda fixed: self.ui_queue.put(
                ("system", "🔧 নিজে ঠিক করে নিয়েছি: "
                 + "; ".join(fixed))))
        except Exception:
            pass
        try:
            # v2.8.8: auto-start always (default ON) — Windows login
            # হলেই নিজে উঠবে, অ্যাপ খুলে রাখতে হবে না, দূর থেকে
            # ডাকলেও শুনবে। Explicitly off করলে তবেই বন্ধ।
            if self.settings.get("auto_start", True):
                from system.power_wake import ensure_autostart
                threading.Thread(target=ensure_autostart, daemon=True,
                                 name="ayesha-autostart").start()
        except Exception:
            pass
        try:
            self.assistant.brain.warm_up()
        except Exception:
            pass
        try:
            # v2.7.9 offline: download/load offline STT model in
            # the background while online, ready for no-internet.
            def _preload_offline():
                try:
                    from core.connectivity import is_online
                    if is_online() and self.listener is not None:
                        self.listener.stt.preload_offline()
                except Exception:
                    pass
            threading.Thread(target=_preload_offline, daemon=True,
                             name="ayesha-offline-preload").start()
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
        try:
            # v2.7.8: প্রথম চালুতেই পেছনে Ayesha.exe + Desktop
            # শর্টকাট নিজে তৈরি হবে — build_setup.bat লাগবে না।
            # অ্যাপ আটকায় না; তৈরি হলে চ্যাটে জানিয়ে দেবে।
            from core.exe_builder import start_background as _exe_bg
            _exe_bg(on_done=lambda r: self.ui_queue.put(
                ("system",
                 "✅ Ayesha.exe তৈরি হয়ে গেছে! Desktop-এ Ayesha "
                 "শর্টকাটও আছে — এখন থেকে ওটায় ডাবল ক্লিক করলেই "
                 "চলবে, bat লাগবে না।"
                 if r.get("status") == "built" else
                 "Ayesha.exe এবার বানানো যায়নি, চিন্তা নেই — "
                 "অ্যাপ চলছে, পরে নিজে আবার চেষ্টা করব।")))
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
        self.screen_monitor = None
        if self.settings.get("screen_monitor", True):
            self._set_screen_monitor(True)
        if self.settings["listener_enabled"]:
            # Always listening from launch, conversation mode: just
            # talk / give commands ("এটা করো, ওটা করো"), no wake
            # word and no button press needed.
            self._set_listener(True, conversation=True)
        self._poll_queue()
        self._say_system(
            "হ্যালো! আমি আয়েশা। আমি শুনছি — মুখে বললেই হবে, "
            "যেমন 'গান বাজাও' বা 'কেমন আছো'। নিচের লেখার বাক্সেও "
            "লিখতে পারো।"
        )

    # ------------------------------------------------------------------ UI
    # Dark premium theme (Claude/Gemini-style): deep navy-black background,
    # violet->pink->cyan gradient accents, glassy chat bubbles, chips,
    # one BIG mic toggle.  Same features as before, nothing removed.
    # v2.7.6 Claude-like warm dark + colourful professional bubbles.
    # Solid colours only: no gradient/animation redraw -> GPU low.
    BG = "#1F1E1D"; SURFACE = "#262624"; SURFACE2 = "#30302E"
    SIDEBAR = "#171716"; BORDER = "#3A3A37"
    VIOLET = "#D97757"; VIOLET_D = "#C15F3C"; PINK = "#D97757"
    CYAN = "#A3B18A"; TEXT = "#F5F4ED"; MUTED = "#B8B5AD"
    USER_BUBBLE = "#B4532A"; USER_NAME = "#FFD9C7"      # terracotta
    AYESHA_BUBBLE = "#26332E"; AYESHA_BORDER = "#3E5C4B"  # deep sage
    AYESHA_NAME = "#9FD3AE"
    # v2.7.9 colourful emoji interface: static rainbow tints only
    # (no gradient/animation redraw -> GPU stays low).
    RAINBOW = ("#7C3AED", "#DB2777", "#EA580C", "#CA8A04",
               "#16A34A", "#0891B2", "#2563EB", "#9333EA")
    RAINBOW_TINT = ("#2E2440", "#3A2432", "#3A2A20", "#38331C",
                    "#1E3328", "#1C3038", "#202C40", "#2E2440")


    def _build_ui(self):
        """v2.7.6: Claude-like layout — left sidebar (brand, new chat,
        phone connect, memory, voice teach, settings), centred main
        column, serif greeting + suggestion cards (hide on first
        message), colourful named bubbles, big rounded composer.
        All previous features kept; static solid colours, no
        animation/gradient redraw, so GPU/CPU stay low."""
        try:
            import customtkinter as ctk
            ctk.set_appearance_mode("dark")
            try:
                ctk.set_default_color_theme("dark-blue")
            except Exception:
                pass
            self.ctk = ctk
            self.app = ctk.CTk()
            self.app.title("Ayesha — Ultra Advanced AI Assistant")
            try:
                _ico = BASE_DIR / "ayesha.ico"
                if _ico.exists():
                    self.app.iconbitmap(default=str(_ico))
            except Exception:
                pass
            self.app.geometry("1180x820")
            self.app.minsize(960, 640)
            self.app.configure(fg_color=self.BG)

            # ---------- sidebar ----------
            side = ctk.CTkFrame(self.app, fg_color=self.SIDEBAR,
                                corner_radius=0, width=248)
            side.pack(side="left", fill="y")
            side.pack_propagate(False)
            brand = ctk.CTkFrame(side, fg_color="transparent")
            brand.pack(fill="x", padx=18, pady=(18, 4))
            self._char_img = None
            try:
                from PIL import Image
                img_path = BASE_DIR / "assets" / "ayesha.png"
                if img_path.exists():
                    self._char_img = ctk.CTkImage(
                        light_image=Image.open(img_path),
                        dark_image=Image.open(img_path), size=(46, 46))
                    ctk.CTkLabel(brand, image=self._char_img,
                                 text="").pack(side="left", padx=(0, 10))
            except Exception:
                ctk.CTkLabel(brand, text="✦", font=("Segoe UI", 30),
                             text_color=self.VIOLET).pack(side="left",
                                                           padx=(0, 10))
            bt = ctk.CTkFrame(brand, fg_color="transparent")
            bt.pack(side="left")
            ctk.CTkLabel(bt, text="Ayesha", font=("Georgia", 24, "bold"),
                         text_color=self.TEXT).pack(anchor="w")
            ctk.CTkLabel(bt, text="🌈 Ultra Advanced AI ✨",
                         font=("Segoe UI", 11),
                         text_color=self.MUTED).pack(anchor="w")

            _nav_i = [0]
            def nav(text, cmd, accent=False):
                tint = self.RAINBOW_TINT[_nav_i[0] % len(self.RAINBOW_TINT)]
                _nav_i[0] += 1
                b = ctk.CTkButton(
                    side, text=text, height=42, corner_radius=12,
                    anchor="w", font=("Segoe UI", 14, "bold" if accent else "normal"),
                    fg_color=self.VIOLET_D if accent else tint,
                    hover_color=self.VIOLET if accent else self.BORDER,
                    text_color="#FFFFFF" if accent else self.TEXT,
                    command=cmd)
                b.pack(fill="x", padx=14, pady=3)
                return b

            nav("🆕  নতুন চ্যাট", self._new_chat, accent=True)
            self.connect_btn = nav("📱  ফোন কানেক্ট করো",
                                   self._show_phone_connect)
            nav("🧠  মেমোরি", self._open_memory)
            nav("🎙️  আমার কণ্ঠ শেখাও", self._enroll_voice)
            nav("➕  আমার ছবি যোগ করো", self._add_my_picture)
            nav("🛠️  হেল্প বক্স", self._open_help_box)

            # ----- ⚙️ side settings control panel (scrollable, ALL
            # settings in one place, icons on every control) -----
            ctk.CTkLabel(side, text="⚙️  সেটিংস কন্ট্রোল প্যানেল",
                         font=("Segoe UI", 13, "bold"),
                         text_color=self.TEXT).pack(anchor="w", padx=18,
                                                     pady=(16, 2))
            panel = ctk.CTkScrollableFrame(
                side, fg_color="transparent", corner_radius=0,
                scrollbar_button_color=self.SURFACE2,
                scrollbar_button_hover_color=self.BORDER)
            panel.pack(fill="both", expand=True, padx=4, pady=(0, 4))

            _sec_i = [0]
            def section(text):
                color = self.RAINBOW[_sec_i[0] % len(self.RAINBOW)]
                tint = self.RAINBOW_TINT[_sec_i[0] % len(self.RAINBOW_TINT)]
                _sec_i[0] += 1
                ctk.CTkLabel(panel, text=f"  {text}  ",
                             font=("Segoe UI", 12, "bold"),
                             text_color="#FFFFFF", fg_color=color,
                             corner_radius=50).pack(
                                 anchor="w", padx=12, pady=(16, 6))

            def switch(text, var, cmd, color=None):
                ctk.CTkSwitch(panel, text=text, variable=var,
                              progress_color=color or self.VIOLET,
                              command=cmd).pack(anchor="w", padx=16,
                                                 pady=4)

            def pbtn(text, cmd):
                b = ctk.CTkButton(panel, text=text, height=38,
                                  corner_radius=12, anchor="w",
                                  font=("Segoe UI", 13),
                                  fg_color=self.SURFACE2,
                                  hover_color=self.BORDER,
                                  text_color=self.TEXT, command=cmd)
                b.pack(fill="x", padx=12, pady=3)
                return b

            def slider(label, lo, hi, value, cmd):
                ctk.CTkLabel(panel, text=label,
                             font=("Segoe UI", 11),
                             text_color=self.MUTED).pack(
                                 anchor="w", padx=16, pady=(8, 0))
                sl = ctk.CTkSlider(panel, from_=lo, to=hi,
                                   progress_color=self.VIOLET,
                                   button_color=self.VIOLET_D,
                                   button_hover_color=self.VIOLET,
                                   command=cmd)
                sl.set(value)
                sl.pack(fill="x", padx=16, pady=(2, 4))
                return sl

            section("🎤  ভয়েস ও মাইক")
            # Big mic toggle in the panel too (mirrors the huge one
            # above the text box; both stay in sync).
            self.mic_btn_side = ctk.CTkButton(
                panel, text="🎤  মাইক ON করো", height=52,
                corner_radius=16, font=("Segoe UI", 15, "bold"),
                fg_color="#C15F3C", hover_color="#A84E32",
                command=self._on_mic)
            self.mic_btn_side.pack(fill="x", padx=12, pady=4)
            self.listener_var = ctk.BooleanVar(
                value=bool(self.settings["listener_enabled"]))
            switch("👂 সবসময় শোনা (মাইক)", self.listener_var,
                   self._toggle_listener)
            self.only_mine_var = ctk.BooleanVar(value=self._only_mine_on())
            switch("🛡️ শুধু আমার কণ্ঠ", self.only_mine_var,
                   self._toggle_only_mine, color="#4E7260")
            ctk.CTkLabel(panel, text="অন্য মানুষ/গান/শব্দ বাদ যাবে।\n"
                                     "আগে ‘আমার কণ্ঠ শেখাও’ চাপো।",
                         font=("Segoe UI", 10), text_color=self.MUTED,
                         justify="left").pack(anchor="w", padx=16,
                                               pady=(0, 4))
            pbtn("🎙️  আমার কণ্ঠ শেখাও", self._enroll_voice)

            section("🗣️  আয়েশার কণ্ঠ বদলাও")
            self.voice_var = ctk.BooleanVar(value=self.voice_on)
            switch("🔊 কণ্ঠ (TTS) চালু", self.voice_var,
                   self._toggle_voice)
            from voice.voices import female_voices, male_voices
            ctk.CTkLabel(
                panel,
                text="👩 মেয়েলি কণ্ঠের মডেল — চোখের সামনে, টিপলেই বদলাবে",
                font=("Segoe UI", 11, "bold"),
                text_color=self.MUTED).pack(anchor="w", padx=16,
                                             pady=(8, 2))
            # v2.7.9: every female model is a visible row in the
            # voice place (● = চলছে), tap = select + preview.
            self.voice_choice = None
            self.voice_row_btns = {}
            for _i, _opt in enumerate(female_voices()):
                _btn = ctk.CTkButton(
                    panel, text=f"○  👩 {_opt.name_bn}",
                    height=36, corner_radius=12, anchor="w",
                    font=("Segoe UI", 12),
                    fg_color=self.RAINBOW_TINT[_i % len(self.RAINBOW_TINT)],
                    hover_color=self.BORDER,
                    command=lambda o=_opt: self._select_voice_row(o))
                _btn.pack(fill="x", padx=12, pady=2)
                _btn._ayesha_tint = self.RAINBOW_TINT[_i % len(self.RAINBOW_TINT)]
                self.voice_row_btns[_opt.key] = _btn
            ctk.CTkLabel(panel, text="👨 ছেলেলি কণ্ঠ",
                         font=("Segoe UI", 11, "bold"),
                         text_color=self.MUTED).pack(anchor="w", padx=16,
                                                      pady=(8, 2))
            for _opt in male_voices():
                _btn = ctk.CTkButton(
                    panel, text=f"○  👨 {_opt.name_bn}",
                    height=36, corner_radius=12, anchor="w",
                    font=("Segoe UI", 12),
                    fg_color=self.SURFACE2, hover_color=self.BORDER,
                    command=lambda o=_opt: self._select_voice_row(o))
                _btn.pack(fill="x", padx=12, pady=2)
                self.voice_row_btns[_opt.key] = _btn
            self._refresh_voice_rows()
            vrow = ctk.CTkFrame(panel, fg_color="transparent")
            vrow.pack(fill="x", padx=12, pady=3)
            ctk.CTkButton(vrow, text="▶️ শুনে দেখো", height=36,
                          corner_radius=12, fg_color=self.SURFACE2,
                          hover_color=self.BORDER,
                          command=self._preview_voice).pack(
                              side="left", fill="x", expand=True,
                              padx=(0, 4))
            ctk.CTkButton(vrow, text="🔀 পরের কণ্ঠ ›", height=36,
                          corner_radius=12, fg_color=self.SURFACE2,
                          hover_color=self.BORDER,
                          command=self._next_voice).pack(
                              side="left", fill="x", expand=True,
                              padx=(4, 0))
            slider("⏩ কণ্ঠের গতি (স্বাভাবিক)", 2, 12,
                   float(self.settings.get("tts_rate_percent", 6)),
                   self._set_tts_rate)
            slider("🎵 কণ্ঠের পিচ (স্বাভাবিক)", -10, 16,
                   float(self.settings.get("tts_pitch", 6)),
                   self._set_tts_pitch)

            section("👧  ভাসমান আয়েশা (অ্যাভাটার)")
            self.avatar_var = ctk.BooleanVar(
                value=bool(self.settings["floating_avatar"]))
            switch("✨ ভাসমান আয়েশা দেখাও", self.avatar_var,
                   self._toggle_avatar)
            ctk.CTkLabel(panel, text="👗 ক্যারেক্টার বেছে নাও",
                         font=("Segoe UI", 11, "bold"),
                         text_color=self.MUTED).pack(anchor="w", padx=16,
                                                      pady=(8, 2))
            self._variant_labels = {
                "👘 কিমোনো আয়েশা": "kimono", "🖤 কালো ড্রেসের নীলা": "neela",
                "🌸 ক্লাসিক": "classic", "🌹 গোলাপি": "rose",
                "☁️ আকাশি": "sky", "🎉 উৎসব": "festive"}
            self.variant_choice = ctk.CTkOptionMenu(
                panel, values=list(self._variant_labels),
                fg_color=self.SURFACE2, button_color=self.VIOLET_D,
                button_hover_color=self.VIOLET,
                command=self._change_variant)
            cur_label = next((k for k, v in self._variant_labels.items()
                              if v == self.settings.get("avatar_variant")),
                             "👘 কিমোনো আয়েশা")
            self.variant_choice.set(cur_label)
            self.variant_choice.pack(fill="x", padx=12, pady=4)
            slider("📏 আয়েশার আকার", 140, 320,
                   float(self.settings.get("character_size", 220)),
                   self._set_avatar_size)
            slider("🫧 স্বচ্ছতা (opacity)", 0.4, 1.0,
                   float(self.settings.get("avatar_opacity", 1.0)),
                   self._set_avatar_opacity)
            pbtn("🖼️  আমার ছবি যোগ করো", self._add_my_picture)
            self.desktop_mate_var = ctk.BooleanVar(
                value=bool(self.settings.get("desktop_mate", True)))
            switch("🪟 ডেস্কটপ মেট মোড (নিজে বসে/ঘোরে)",
                   self.desktop_mate_var, self._toggle_desktop_mate,
                   color="#7A5C9E")
            ctk.CTkLabel(panel, text="টাস্কবার/জানালার ওপরে বসে পা "
                                     "দোলাবে, নিজে ঘুরবে, ছেড়ে দিলে "
                                     "পড়ে যাবে। বলো: “টাস্কবারে বসো”, "
                                     "“জানালায় বসো”, “পা দোলাও”।",
                         font=("Segoe UI", 10), text_color=self.MUTED,
                         justify="left").pack(anchor="w", padx=16,
                                               pady=(0, 4))
            pbtn("📌  টাস্কবারে বসাও", lambda: self._avatar_call(
                "sit_taskbar"))
            pbtn("🪟  জানালার ওপরে বসাও", lambda: self._avatar_call(
                "sit_window"))
            self.cinematic_var = ctk.BooleanVar(
                value=bool(self.settings.get("cinematic", True)))
            switch("🎬 সিনেমাটিক মোড (Stonic স্টাইল)",
                   self.cinematic_var, self._toggle_cinematic,
                   color="#0891B2")
            ctk.CTkLabel(panel, text="জানালার ভেতরে জ্বলজ্বলে ক্যারেক্টার "
                                     "স্টেজ — শুনলে, ভাবলে, বললে "
                                     "আলো আর ঢেউ বদলায়। বাংলা+English "
                                     "মিলিয়ে বললেও বুঝবে।",
                         font=("Segoe UI", 10), text_color=self.MUTED,
                         justify="left").pack(anchor="w", padx=16,
                                               pady=(0, 4))

            section("👁️  স্ক্রিন মনিটর")
            self.screen_monitor_var = ctk.BooleanVar(
                value=bool(self.settings.get("screen_monitor", True)))
            switch("👁️ সবসময় স্ক্রিন দেখা", self.screen_monitor_var,
                   self._toggle_screen_monitor, color="#4E7260")
            ctk.CTkLabel(panel, text="GPU খাবে না: ছোট ছবিতে বদল "
                                     "দেখলেই শুধু মাঝে মাঝে পড়ে।\n"
                                     "বলো: “Send-এ ক্লিক করো”, "
                                     "“সার্চ বাক্সে লিখো: গান”।",
                         font=("Segoe UI", 10), text_color=self.MUTED,
                         justify="left").pack(anchor="w", padx=16,
                                               pady=(0, 4))
            pbtn("🔍  এখনই স্ক্রিনটা দেখো", self._screen_now)

            section("💬  আচরণ")
            self.proactive_var = ctk.BooleanVar(
                value=bool(self.settings.get("proactive", True)))
            switch("💡 নিজে থেকে খোঁজ নেওয়া", self.proactive_var,
                   self._toggle_proactive)

            section("🔗  সংযোগ ও অন্যান্য")
            pbtn("📱  ফোন কানেক্ট করো", self._show_phone_connect)
            pbtn("🧠  মেমোরি (দেখা/বদলানো/মোছা)", self._open_memory)
            pbtn("🛠️  হেল্প বক্স (কোড ঠিক করা)", self._open_help_box)
            pbtn("🆕  নতুন চ্যাট", self._new_chat)
            ctk.CTkLabel(side, text="● ONLINE · v2.8.3",
                         font=("Segoe UI", 11, "bold"),
                         text_color=self.CYAN).pack(side="bottom",
                                                     anchor="w", padx=20,
                                                     pady=12)

            # ---------- main column ----------
            main = ctk.CTkFrame(self.app, fg_color="transparent")
            main.pack(side="left", fill="both", expand=True)
            top = ctk.CTkFrame(main, fg_color="transparent")
            self._topbar = top
            top.pack(fill="x", padx=28, pady=(14, 0))
            ctk.CTkLabel(top, text="  Ayesha · Ultra Advanced  ",
                         font=("Segoe UI", 12, "bold"),
                         text_color=self.MUTED, fg_color=self.SURFACE2,
                         corner_radius=50).pack(side="left")
            self.mic_pill = ctk.CTkLabel(
                top, text="  🌙 মাইক OFF  ", font=("Segoe UI", 12, "bold"),
                text_color=self.MUTED, fg_color=self.SURFACE2,
                corner_radius=50)
            self.mic_pill.pack(side="right")
            ctk.CTkLabel(top, text="  ● ONLINE  ",
                         font=("Segoe UI", 12, "bold"), text_color=self.CYAN,
                         fg_color=self.SURFACE2,
                         corner_radius=50).pack(side="right", padx=8)

            # 🎬 v2.8.3 Stonic-style cinematic character stage:
            # glowing particle orb + HUD rings + voice waveform,
            # reacts to listening/thinking/speaking. Toggle in panel.
            self.cinematic_stage = None
            try:
                from ui.cinematic import CinematicStage
                self.cinematic_stage = CinematicStage(main)
                if self.settings.get("cinematic", True):
                    self.cinematic_stage.pack(fill="x", padx=48,
                                              pady=(12, 2))
                self.cinematic_stage.set_state(
                    "listening" if self.settings["listener_enabled"]
                    else "idle")
            except Exception as exc:
                logger.warning("Cinematic stage unavailable: %s", exc)
                self.cinematic_stage = None

            self.hero = ctk.CTkFrame(main, fg_color="transparent")
            self.hero.pack(fill="x", padx=48, pady=(22, 4))
            ctk.CTkLabel(self.hero, text="🌈✨  হ্যালো, Arafat 👋",
                         font=("Georgia", 34, "bold"),
                         text_color=self.TEXT).pack(anchor="w")
            ctk.CTkLabel(self.hero,
                         text="আজ আমি তোমার জন্য কী করতে পারি? মাইক ON করে "
                              "স্বাভাবিকভাবে কথা বলো — গল্প, আড্ডা, কাজ সব চলবে।",
                         font=("Segoe UI", 14),
                         text_color=self.MUTED).pack(anchor="w", pady=(4, 14))
            cards = ctk.CTkFrame(self.hero, fg_color="transparent")
            cards.pack(fill="x")
            for i, (label, cmd) in enumerate([
                    ("📖  গল্প বলো", "একটা গল্প বলো"),
                    ("🎵  গান বাজাও", "গান বাজাও"),
                    ("💬  কেমন আছো?", "কেমন আছো"),
                    ("😄  কৌতুক বলো", "একটা কৌতুক বলো"),
                    ("🌐  Chrome খোলো", "ক্রোম খোলো"),
                    ("🎨  ছবি বানাও", "একটা সুন্দর ছবি বানাও")]):
                ctk.CTkButton(
                    cards, text=label, height=56, corner_radius=16,
                    anchor="w", font=("Segoe UI", 14, "bold"),
                    fg_color=self.RAINBOW_TINT[i % len(self.RAINBOW_TINT)],
                    text_color=self.TEXT,
                    border_width=2,
                    border_color=self.RAINBOW[i % len(self.RAINBOW)],
                    hover_color=self.SURFACE2,
                    command=lambda c=cmd: self._send_text(c),
                ).grid(row=i // 3, column=i % 3, sticky="ew",
                       padx=5, pady=5)
            for col in range(3):
                cards.grid_columnconfigure(col, weight=1)
            self._hero_visible = True

            self.chat_frame = ctk.CTkScrollableFrame(
                main, fg_color="transparent", corner_radius=0)
            self.chat_frame.pack(padx=36, pady=(8, 6), fill="both",
                                 expand=True)
            self.chat_box = self.chat_frame  # compat alias

            # ---------- 🎤 BIG voice bar (always visible) ----------
            # The voice/command place: huge mic button + status.
            # Always listening by default; tap to turn off/on.
            voicebar = ctk.CTkFrame(main, fg_color=self.SURFACE,
                                    corner_radius=24, border_width=1,
                                    border_color=self.BORDER)
            voicebar.pack(fill="x", padx=48, pady=(6, 8))
            self.mic_btn = ctk.CTkButton(
                voicebar, text="🎤  মাইক ON করো — কথা বলো",
                height=68, corner_radius=20,
                font=("Segoe UI", 20, "bold"),
                fg_color="#C15F3C", hover_color="#A84E32",
                command=self._on_mic)
            self.mic_btn.pack(fill="x", padx=14, pady=(12, 4))
            self.voice_hint = ctk.CTkLabel(
                voicebar,
                text="👂 আমি শুনছি — মুখে বলো: “গান বাজাও”, "
                     "“এটা করো”, “ওটা খোলো”, “কেমন আছো”",
                font=("Segoe UI", 13, "bold"), text_color=self.CYAN)
            self.voice_hint.pack(pady=(0, 12))

            # ---------- composer (text box stays, Claude-like) ----------
            composer = ctk.CTkFrame(main, fg_color=self.SURFACE,
                                    corner_radius=24, border_width=1,
                                    border_color=self.BORDER)
            composer.pack(fill="x", padx=48, pady=(2, 4))
            self.entry = ctk.CTkEntry(
                composer, placeholder_text="✍️ এখানে লিখে বলো… (বা উপরের বড় মাইকে কথা বলো)",
                font=("Segoe UI", 16), height=54, corner_radius=24,
                fg_color="transparent", border_width=0,
                text_color=self.TEXT, placeholder_text_color=self.MUTED)
            self.entry.pack(fill="x", padx=14, pady=(8, 0))
            self.entry.bind("<Return>", lambda _e: self._on_send())
            crow = ctk.CTkFrame(composer, fg_color="transparent")
            crow.pack(fill="x", padx=10, pady=(2, 10))
            ctk.CTkButton(crow, text="＋ ছবি", width=76, height=40,
                          corner_radius=50, font=("Segoe UI", 13),
                          fg_color="transparent", text_color=self.MUTED,
                          border_width=1, border_color=self.BORDER,
                          hover_color=self.SURFACE2,
                          command=self._add_my_picture).pack(side="left")
            ctk.CTkLabel(crow, text="  Ayesha Ultra  ",
                         font=("Segoe UI", 11, "bold"),
                         text_color=self.MUTED).pack(side="left", padx=8)
            ctk.CTkButton(crow, text="➤ পাঠাও", width=104, height=46,
                          corner_radius=50, font=("Segoe UI", 15, "bold"),
                          fg_color=self.VIOLET_D, hover_color=self.VIOLET,
                          command=self._on_send).pack(side="right")
            self.status_label = ctk.CTkLabel(
                main, text="", font=("Segoe UI", 12),
                text_color=self.CYAN)
            self.status_label.pack(pady=(0, 2))
            ctk.CTkLabel(main,
                         text="আয়েশা ভুল করতে পারে — গুরুত্বপূর্ণ কাজে যাচাই করে নাও।",
                         font=("Segoe UI", 10),
                         text_color=self.MUTED).pack(pady=(0, 10))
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
        self.app.title("Ayesha — Ultra Advanced AI Assistant")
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
                  font=("Segoe UI", 15, "bold"), bg="#3E5C4B", fg="white",
                  activebackground="#4E7260", relief="flat", padx=20,
                  pady=10, command=self._show_phone_connect
                  ).pack(anchor="w", padx=24, pady=6)
        chips = tk.Frame(self.app, bg=self.BG)
        chips.pack(padx=24, fill="x")
        for label, cmd in [("📖 গল্প বলো", "একটা গল্প বলো"),
                           ("😄 কৌতুক বলো", "একটা কৌতুক বলো"),
                           ("🕐 কয়টা বাজে?", "এখন কয়টা বাজে"),
                           ("💬 কেমন আছো?", "কেমন আছো")]:
            tk.Button(chips, text=label, bg=self.SURFACE, fg="#E8E6DC",
                      activebackground="#3A3A37", relief="flat", padx=12,
                      pady=6, command=lambda c=cmd: self._send_text(c)
                      ).pack(side="left", padx=4)
        self.chat_box = scrolledtext.ScrolledText(
            self.app, font=("Segoe UI", 13), wrap="word", bg="#262624",
            fg=self.TEXT, insertbackground=self.TEXT, relief="flat")
        self.chat_box.pack(padx=24, pady=12, fill="both", expand=True)
        self.chat_box.configure(state="disabled")
        # 🎤 BIG voice bar (always visible, always listening)
        self.mic_btn_side = None
        self.mic_btn = tk.Button(
            self.app, text="🎤  মাইক ON করো — কথা বলো",
            font=("Segoe UI", 18, "bold"), bg="#C15F3C", fg="white",
            activebackground="#A84E32", relief="flat", pady=16,
            command=self._on_mic)
        self.mic_btn.pack(padx=24, pady=(4, 2), fill="x")
        self.voice_hint = tk.Label(
            self.app, text="👂 আমি শুনছি — মুখে বলো: “গান বাজাও”, "
                           "“এটা করো”, “কেমন আছো”",
            font=("Segoe UI", 12, "bold"), bg=self.BG, fg=self.CYAN)
        self.voice_hint.pack(pady=(0, 6))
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
        # v2.7.9 fallback UI: female models visible in a list,
        # not hidden inside a dropdown.
        from voice.voices import female_voices, male_voices
        self._voice_list_options = female_voices() + male_voices()
        tk.Label(self.app, text="👩 মেয়েলি কণ্ঠের মডেল (টিপলেই বদলাবে):",
                 font=("Segoe UI", 11, "bold"), bg=self.BG,
                 fg=self.TEXT).pack(padx=24, anchor="w")
        self.voice_listbox = tk.Listbox(
            self.app, height=8, font=("Segoe UI", 12), bg=self.SURFACE2,
            fg=self.TEXT, selectbackground=self.VIOLET_D,
            relief="flat", activestyle="none")
        for _opt in self._voice_list_options:
            _icon = "👩" if _opt.gender == "female" else "👨"
            self.voice_listbox.insert("end", f"{_icon} {_opt.name_bn}")
        _cur = next((i for i, o in enumerate(self._voice_list_options)
                     if o.key == self.settings["tts_voice_key"]), 0)
        self.voice_listbox.selection_set(_cur)
        self.voice_listbox.see(_cur)
        self.voice_listbox.pack(padx=24, pady=(2, 6), fill="x")
        self.voice_listbox.bind("<<ListboxSelect>>",
                                self._on_voice_listbox)
        self.voice_choice = None
        tk.Button(toggles, text="শুনে দেখো", bg=self.SURFACE2, fg=self.TEXT,
                  relief="flat", command=self._preview_voice).pack(
                      side="left", padx=4)
        tk.Button(toggles, text="🧠 মেমোরি", bg=self.SURFACE2,
                  fg=self.TEXT, relief="flat",
                  command=self._open_memory).pack(side="left", padx=4)
        tk.Button(toggles, text="➕ আমার ছবি যোগ করো", bg=self.SURFACE2,
                  fg=self.TEXT, relief="flat",
                  command=self._add_my_picture).pack(side="left", padx=4)
        tk.Button(toggles, text="🎙️ আমার কণ্ঠ শেখাও", bg=self.SURFACE2,
                  fg=self.TEXT, relief="flat",
                  command=self._enroll_voice).pack(side="left", padx=4)
        tk.Button(toggles, text="＋ নতুন চ্যাট", bg=self.SURFACE2,
                  fg=self.TEXT, relief="flat",
                  command=self._new_chat).pack(side="left", padx=4)
        self.only_mine_var = tk.BooleanVar(value=self._only_mine_on())
        tk.Checkbutton(toggles, text="🛡️ শুধু আমার কণ্ঠ",
                       variable=self.only_mine_var,
                       command=self._toggle_only_mine, **chk).pack(
                           side="left", padx=8)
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
                     bg=self.SURFACE2, fg="#E8B4A0", padx=14, pady=8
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
        self._cinematic("thinking")
        self._append("তুমি", text)
        self._process_async(text)

    # ------------------------------------------------------------- helpers
    def _hide_hero(self):
        if getattr(self, "_hero_visible", False):
            try:
                self.hero.pack_forget()
            except Exception:
                pass
            self._hero_visible = False

    def _new_chat(self):
        """＋ নতুন চ্যাট: বাবল মুছে hero আবার দেখাও (মেমোরি থাকে)।"""
        frame = getattr(self, "chat_frame", None)
        if getattr(self, "ctk", None) is not None and frame is not None:
            for child in list(frame.winfo_children()):
                child.destroy()
            if not getattr(self, "_hero_visible", False):
                try:
                    _anchor = getattr(self, "cinematic_stage", None)
                    if _anchor is not None and \
                            self.settings.get("cinematic", True):
                        self.hero.pack(fill="x", padx=48,
                                       pady=(22, 4),
                                       after=_anchor.canvas)
                    else:
                        self.hero.pack(fill="x", padx=48,
                                       pady=(22, 4),
                                       after=self._topbar)
                    self._hero_visible = True
                except Exception:
                    pass
        else:
            try:
                self.chat_box.configure(state="normal")
                self.chat_box.delete("1.0", "end")
                self.chat_box.configure(state="disabled")
            except Exception:
                pass
        self._set_status("নতুন চ্যাট শুরু হলো")

    def _copy_text(self, text: str):
        try:
            self.app.clipboard_clear()
            self.app.clipboard_append(str(text))
            self._set_status("কপি হয়ে গেছে ✓")
        except Exception:
            pass

    def _append(self, who: str, text: str):
        """Colourful professional named bubbles: আরাফাত = terracotta
        (right), আয়েশা = deep sage (left), name chip on every
        bubble, copy button under Ayesha's.  Solid colours only."""
        is_user = "তুমি" in who
        if is_user:
            self._hide_hero()
        frame = getattr(self, "chat_frame", None)
        if getattr(self, "ctk", None) is not None and frame is not None:
            ctk = self.ctk
            name = "🎤 আরাফাত" if "🎤" in who else \
                ("🧑 আরাফাত" if is_user else "✨👩 আয়েশা")
            row = ctk.CTkFrame(frame, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=6)
            bubble = ctk.CTkFrame(
                row, corner_radius=20,
                fg_color=self.USER_BUBBLE if is_user else self.AYESHA_BUBBLE,
                border_width=1,
                border_color=self.VIOLET if is_user else self.AYESHA_BORDER)
            bubble.pack(side="right" if is_user else "left",
                        padx=(160, 0) if is_user else (0, 160))
            ctk.CTkLabel(
                bubble, text=name, font=("Segoe UI", 11, "bold"),
                text_color=self.USER_NAME if is_user else self.AYESHA_NAME,
            ).pack(anchor="w", padx=16, pady=(10, 0))
            ctk.CTkLabel(
                bubble, text=str(text), font=("Segoe UI", 14),
                text_color="#FFFFFF" if is_user else self.TEXT,
                wraplength=620, justify="left",
            ).pack(anchor="w", padx=16, pady=(2, 6 if not is_user else 12))
            if not is_user:
                ctk.CTkButton(
                    bubble, text="⧉ কপি", width=64, height=26,
                    corner_radius=50, font=("Segoe UI", 11),
                    fg_color="transparent", text_color=self.MUTED,
                    hover_color=self.SURFACE2,
                    command=lambda t=str(text): self._copy_text(t),
                ).pack(anchor="w", padx=12, pady=(0, 8))
            try:
                self.app.after(
                    60, lambda: frame._parent_canvas.yview_moveto(1.0))
            except Exception:
                pass
            return
        name = "🎤 আরাফাত" if "🎤" in who else \
            ("আরাফাত" if is_user else "✨ আয়েশা")
        self.chat_box.configure(state="normal")
        self.chat_box.insert("end", f"{name}: {text}\n\n")
        self.chat_box.see("end")
        self.chat_box.configure(state="disabled")

    def _update_mic_ui(self, enabled: bool):
        """Big mic toggle(s): terracotta=OFF, red=ON-listening.
        Main voice-bar button and side-panel button stay in sync;
        the hint line always says whether she is listening."""
        label = ("🔴 শুনছি… কথা বলো (বন্ধ করতে চাপো)" if enabled
                 else "🎤  মাইক ON করো — কথা বলো")
        hint = ("👂 আমি শুনছি — মুখে বলো: “গান বাজাও”, “এটা করো”, "
                "“ওটা খোলো”, “কেমন আছো”" if enabled else
                "🌙 মাইক বন্ধ — উপরের বড় বাটন চাপলেই আবার শুনব, "
                "নিচে লিখেও বলতে পারো")
        for btn in (getattr(self, "mic_btn", None),
                    getattr(self, "mic_btn_side", None)):
            if btn is None:
                continue
            try:
                if getattr(self, "ctk", None) is not None:
                    btn.configure(
                        text=label,
                        fg_color="#DC2626" if enabled else "#C15F3C",
                        hover_color="#B91C1C" if enabled else "#A84E32")
                else:
                    btn.config(text=label,
                               bg="#DC2626" if enabled else "#C15F3C")
            except Exception:
                pass
        try:
            hint_lbl = getattr(self, "voice_hint", None)
            if hint_lbl is not None:
                if getattr(self, "ctk", None) is not None:
                    hint_lbl.configure(text=hint)
                else:
                    hint_lbl.config(text=hint)
        except Exception:
            pass
        try:
            pill = getattr(self, "mic_pill", None)
            if pill is not None:
                pill.configure(
                    text="  🟢 শুনছি… কথা বলো  " if enabled
                    else "  🌙 মাইক OFF  ",
                    text_color="#9FD3AE" if enabled else self.MUTED)
        except Exception:
            pass
        try:
            self.listener_var.set(bool(enabled))
        except Exception:
            pass
        self._cinematic("listening" if enabled else "idle")

    def _say_system(self, text: str):
        # Safe from any thread (voice listener calls this too).
        if threading.current_thread() is threading.main_thread():
            self._append("আয়েশা", text)
        else:
            self.ui_queue.put(("system", text))

    def _set_status(self, text: str):
        if "ভাবছি" in (text or ""):
            self._cinematic("thinking")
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
                elif kind == "system":
                    self._append("আয়েশা", payload)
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
        self.app.after(40, self._poll_queue)  # v2.8.9 reply/voice sooner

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
            # v2.7.6: কণ্ঠের তালিকার স্বাভাবিক pitch/rate-ই চলবে —
            # পুরনো সেভ করা চিকন/ধীর মান আর নয়।
            try:
                from voice.voices import get_voice
                opt = get_voice(self.settings.get("tts_voice_key", ""))
                if opt is not None:
                    self.settings["tts_voice"] = opt.edge_voice
                    self.tts.voice = opt.edge_voice
                    self.settings["tts_pitch"] = opt.pitch_hz
                    self.settings["tts_rate_percent"] = opt.rate_percent
            except Exception:
                pass
            self.tts.pitch = self.settings.get("tts_pitch", 6)
            self.tts.rate = 150 + round(self.settings.get("tts_rate_percent", 6) * 1.5)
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
            def _started():
                self._avatar_call("start_talking")
                self._cinematic("speaking", level=0.85)
            def _finished():
                self._avatar_call("stop_talking")
                self._cinematic(
                    "listening" if self.settings.get("listener_enabled")
                    else "idle")
            self.tts.speak(text, on_start=_started, on_done=_finished)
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
        self._refresh_voice_rows()
        self._save_settings()

    def _select_voice_row(self, option):
        """Visible voice row tapped: select it and let him hear it."""
        self._apply_voice_option(option)
        self._say_system(f"কণ্ঠ বদলে দিলাম: {option.name_bn}")
        self._preview_voice()

    def _on_voice_listbox(self, _event=None):
        try:
            idx = self.voice_listbox.curselection()[0]
            self._select_voice_row(self._voice_list_options[idx])
        except Exception:
            pass

    def _refresh_voice_rows(self):
        """● on the running voice, ○ on the rest (both UIs)."""
        current = self.settings.get("tts_voice_key", "")
        for key, btn in getattr(self, "voice_row_btns", {}).items():
            try:
                from voice.voices import get_voice
                opt = get_voice(key)
                icon = "👩" if opt.gender == "female" else "👨"
                mark = "●" if key == current else "○"
                btn.configure(
                    text=f"{mark}  {icon} {opt.name_bn}",
                    fg_color=self.VIOLET_D if key == current
                    else getattr(btn, "_ayesha_tint", self.SURFACE2))
            except Exception:
                pass
        try:
            for i, opt in enumerate(self._voice_list_options):
                if opt.key == current:
                    self.voice_listbox.selection_clear(0, "end")
                    self.voice_listbox.selection_set(i)
                    self.voice_listbox.see(i)
        except Exception:
            pass

    def _change_voice(self, choice):
        from voice.voices import get_voice
        option = get_voice(str(choice))
        if option is not None:
            self._apply_voice_option(option)
            self._preview_voice()

    def _next_voice(self):
        from voice.voices import next_voice
        option = next_voice(self.settings.get("tts_voice_key", ""))
        self._apply_voice_option(option)
        try:
            self.voice_choice.set(option.name_bn)
        except Exception:
            pass
        self._say_system(f"কণ্ঠ বদলে দিলাম: {option.name_bn}")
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
            # v2.8.4: write ONLY clean known keys (old legacy junk
            # merged back in every save was part of the mess).
            data = {"settings_version": 289}  # v2.8.9
            data["tts_voice"] = self.settings["tts_voice"]
            data["tts_voice_key"] = self.settings.get("tts_voice_key", "sweet_sensitive")
            data["desktop_mate"] = bool(
                self.settings.get("desktop_mate", True))
            data["tts_pitch"] = self.settings.get("tts_pitch", 6)
            data["tts_rate_percent"] = self.settings.get("tts_rate_percent", 6)
            data["avatar_variant"] = self.settings.get("avatar_variant", "kimono")
            data["avatar_opacity"] = self.settings.get("avatar_opacity", 1.0)
            data["listener_enabled"] = bool(
                self.settings.get("listener_enabled", True))
            data["voice_enabled"] = bool(self.voice_on)
            data["floating_avatar"] = bool(
                self.settings.get("floating_avatar", True))
            data["proactive"] = bool(self.settings.get("proactive", True))
            data["character_size"] = int(
                self.settings.get("character_size", 220))
            data["screen_monitor"] = bool(
                self.settings.get("screen_monitor", True))
            data["cinematic"] = bool(self.settings.get("cinematic", True))
            data["auto_start"] = bool(self.settings.get("auto_start", True))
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

    def _open_help_box(self):
        """🛠️ হেল্প বক্স: প্রস্তাব -> অনুমতি -> ব্যাকআপ+টেস্ট+বদল।"""
        try:
            from ui.help_box_window import open_help_box
            open_help_box(parent=self.app,
                          on_message=lambda t: self.ui_queue.put(
                              ("system", t)))
        except Exception as exc:
            logger.debug("help box failed: %s", exc)
            self._say_system("হেল্প বক্স খুলতে পারলাম না।")

    def _add_my_picture(self):
        """'আমার ছবি যোগ করো' button: own picture -> new character."""
        if self.avatar is None:
            self._init_avatar()
        if self.avatar is not None and hasattr(
                self.avatar, "add_custom_picture"):
            self.avatar.add_custom_picture()
        else:
            self._say_system("আগে ভাসমান আয়েশা চালু করো, তারপর ছবি যোগ করো।")


    # ------------------------------------------------- শুধু আমার কণ্ঠ
    def _only_mine_on(self) -> bool:
        try:
            from voice.speaker import only_mine
            return bool(only_mine())
        except Exception:
            return False

    def _toggle_only_mine(self):
        try:
            from voice.speaker import is_enrolled, set_only_mine
            if not is_enrolled():
                self.only_mine_var.set(False)
                self._say_system("আগে ‘🎙️ আমার কণ্ঠ শেখাও’ চাপো — "
                                 "তারপর শুধু তোমার কণ্ঠই শুনব।")
                return
            on = bool(self.only_mine_var.get())
            set_only_mine(on)
            self._say_system("🛡️ শুধু তোমার কণ্ঠ শুনব — অন্য মানুষ, গান "
                             "আর আশপাশের শব্দ বাদ।" if on else
                             "শুধু-আমার-কণ্ঠ বন্ধ — এখন সব শুনব।")
        except Exception as exc:
            logger.debug("only-mine toggle failed: %s", exc)

    def _enroll_voice(self):
        """🎙️ আমার কণ্ঠ শেখাও: ৮ সেকেন্ড শুনে ছাপ শেখা (ফোনের মতো)।"""
        if getattr(self, "_enrolling", False):
            return
        self._enrolling = True
        was_listening = bool(self.settings.get("listener_enabled"))
        if was_listening:
            self._set_listener(False)
        self._say_system("🎙️ কণ্ঠ শেখাচ্ছি — এখন ৮ সেকেন্ড ধরে তিনবার বলো: "
                         "‘আয়েশা, আমি আরাফাত, আমার কথা শোনো।’")
        self._set_status("🎙️ শুনছি… তিনবার বলো")

        def worker():
            ok = False
            try:
                import time as _t; _t.sleep(0.7)  # listener মাইক ছাড়ুক
                from voice.speaker import enroll
                from voice.stt import SpeechToText
                pcm = SpeechToText().record_seconds(8.0)
                ok = bool(enroll(pcm))
            except Exception as exc:
                logger.warning("voice enroll failed: %s", exc)
            def done():
                self._enrolling = False
                try:
                    self.only_mine_var.set(self._only_mine_on())
                except Exception:
                    pass
                self._say_system(
                    "✅ তোমার কণ্ঠ শিখে ফেলেছি! এখন থেকে শুধু তোমার "
                    "কথাই শুনব — অন্য মানুষ, গান আর আশপাশের শব্দ বাদ।"
                    if ok else
                    "কণ্ঠটা ঠিকমতো শিখতে পারলাম না — শব্দ কম থাকতে "
                    "আবার ‘আমার কণ্ঠ শেখাও’ চাপো আর জোরে বলো।")
                self._set_status("")
                if was_listening:
                    self._set_listener(True, conversation=True)
            try:
                self.app.after(0, done)
            except Exception:
                done()
        threading.Thread(target=worker, daemon=True).start()

    def _toggle_voice(self):
        self.voice_on = bool(self.voice_var.get())
        self.settings["voice_enabled"] = self.voice_on
        self._save_settings()

    # ------------------------------------------- side-panel settings
    def _set_tts_rate(self, value):
        try:
            self.settings["tts_rate_percent"] = int(round(float(value)))
            if self.tts is not None:
                self.tts.rate = 150 + round(
                    self.settings["tts_rate_percent"] * 1.5)
            self._save_settings()
        except Exception:
            pass

    def _set_tts_pitch(self, value):
        try:
            self.settings["tts_pitch"] = int(round(float(value)))
            if self.tts is not None:
                self.tts.pitch = self.settings["tts_pitch"]
            self._save_settings()
        except Exception:
            pass

    def _change_variant(self, choice):
        variant = getattr(self, "_variant_labels", {}).get(
            str(choice), str(choice))
        self.settings["avatar_variant"] = variant
        self._avatar_call("set_variant", variant)
        self._save_settings()
        self._say_system(f"👗 ক্যারেক্টার বদলে দিলাম: {choice}")

    def _set_avatar_size(self, value):
        try:
            self.settings["character_size"] = int(round(float(value)))
            self._avatar_call("set_size",
                              self.settings["character_size"])
            self._save_settings()
        except Exception:
            pass

    def _set_avatar_opacity(self, value):
        try:
            self.settings["avatar_opacity"] = round(float(value), 2)
            self._avatar_call("set_opacity",
                              self.settings["avatar_opacity"])
            self._save_settings()
        except Exception:
            pass

    def _toggle_proactive(self):
        try:
            on = bool(self.proactive_var.get())
        except Exception:
            on = not bool(self.settings.get("proactive", True))
        self.settings["proactive"] = on
        self._save_settings()
        if on and getattr(self, "proactive", None) is None:
            self._init_proactive()
        elif not on and getattr(self, "proactive", None) is not None:
            try:
                self.proactive.stop()
            except Exception:
                pass
            self.proactive = None
        self._say_system("💡 নিজে থেকে খোঁজ নেওয়া চালু।" if on
                         else "💡 নিজে থেকে খোঁজ নেওয়া বন্ধ।")

    # -------------------------------------------------------------- avatar
    def _init_avatar(self):
        if not self.settings["floating_avatar"]:
            return
        try:
            # v2.8.5: NATIVE floating desktop avatar by default
            # (frameless, transparent, always-on-top Tk window that
            # sits/walks on the taskbar — Desktop Mate style).
            # The web/3D viewer is opt-in ONLY via env, so she can
            # never appear inside Chrome or a web page again.
            env3d = os.environ.get("AYESHA_AVATAR_3D", "").strip().lower()
            want_3d = env3d in {"1", "true", "yes"}
            if want_3d:
                try:
                    import webview  # noqa: F401  transparent 3D window
                    from ui.vrm_avatar.launcher import VRMAvatar
                    vrm = VRMAvatar(size=360, parent=self.app)
                    available, reason = vrm.is_available()
                    if available:
                        vrm.show()  # raises if no webview window;
                        # never opens Chrome (v2.8.4)
                        self.avatar = vrm
                        return
                    logger.warning("3D unavailable (%s); sprite", reason)
                except Exception as exc:
                    logger.warning("3D window unavailable (%s); sprite "
                                   "until pywebview installs", exc)
            from ui.floating_avatar import FloatingAvatar
            try:
                self.avatar = FloatingAvatar(
                    parent=self.app,
                    size=int(self.settings["character_size"]),
                    on_click_reaction=self._on_avatar_reaction,
                    on_close=self._on_avatar_close,
                    desktop_mate=bool(
                        self.settings.get("desktop_mate", True)))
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

    # --------------------------------------- 👁️ screen monitor
    def _set_screen_monitor(self, enabled: bool):
        try:
            if enabled:
                if getattr(self, "screen_monitor", None) is None:
                    from vision.screen_monitor import ScreenMonitor
                    self.screen_monitor = ScreenMonitor()
                self.screen_monitor.start()
            elif getattr(self, "screen_monitor", None) is not None:
                self.screen_monitor.stop()
        except Exception as exc:
            logger.warning("screen monitor unavailable: %s", exc)

    def _toggle_screen_monitor(self):
        try:
            on = bool(self.screen_monitor_var.get())
        except Exception:
            on = not bool(self.settings.get("screen_monitor", True))
        self.settings["screen_monitor"] = on
        self._save_settings()
        self._set_screen_monitor(on)
        self._say_system(
            "👁️ স্ক্রিন দেখা চালু — GPU খাবে না, বদল হলেই শুধু "
            "মাঝে মাঝে পড়ব। যেখানে বলবে ঠিক সেখানে ক্লিক/লিখব।"
            if on else "👁️ স্ক্রিন দেখা বন্ধ করলাম।")

    def _screen_now(self):
        def worker():
            els = []
            try:
                if getattr(self, "screen_monitor", None) is None:
                    self._set_screen_monitor(True)
                els = self.screen_monitor.refresh_now()
            except Exception:
                pass
            self.ui_queue.put(("system",
                f"🔍 স্ক্রিনে {len(els)}টা লেখা/বাটন দেখতে পাচ্ছি। "
                "নাম ধরে বললেই ঠিক সেখানে ক্লিক বা লিখে দেব।"
                if els else
                "🔍 স্ক্রিনের লেখা পড়তে পারলাম না (OCR নেই/বন্ধ)।"))
        threading.Thread(target=worker, daemon=True).start()

    def _screen_command(self, cmd) -> bool:
        """Click/type exactly where told.  Returns True if handled."""
        def worker():
            reply = self._run_screen_command(cmd)
            self.ui_queue.put(("reply", {"reply": reply,
                                         "emotion": "happy"}))
        threading.Thread(target=worker, daemon=True).start()
        return True

    def _run_screen_command(self, cmd) -> str:
        try:
            import pyautogui as pag
        except Exception:
            return ("মাউস/কীবোর্ড চালানোর অংশটা পাওয়া যাচ্ছে না "
                    "(pyautogui নেই) — setup আবার চালাও।")
        from automation.screen_agent import (ScreenAgent,
                                             is_consequential_text)
        from vision.screen_monitor import find_unique, zone_point
        agent = ScreenAgent(
            confirm_callback=self._confirm_from_worker)

        def click_point(x, y, what):
            if is_consequential_text(what) and not \
                    self._confirm_from_worker(
                        f"গুরুত্বপূর্ণ জায়গা: ‘{what}’-এ ক্লিক করবো?"):
                return f"‘{what}’-এ ক্লিক করলাম না — তুমি হ্যাঁ বলোনি।"
            pag.click(int(x), int(y))
            return None

        def find_target(target):
            els, age = ([], 1e9)
            if getattr(self, "screen_monitor", None) is not None:
                els, age = self.screen_monitor.elements()
            el, matches = find_unique(els, target)
            if el is None and age > 20:  # stale cache: look again
                if getattr(self, "screen_monitor", None) is not None:
                    els = self.screen_monitor.refresh_now()
                else:
                    from automation.screen_agent import \
                        ocr_screen_elements
                    els = ocr_screen_elements()
                el, matches = find_unique(els, target)
            return el, matches

        try:
            if cmd["action"] == "click":
                if cmd.get("coords"):
                    x, y = cmd["coords"]
                    err = click_point(x, y, f"{x},{y}")
                    return err or f"🖱️ ঠিক {x},{y} জায়গায় ক্লিক করলাম।"
                if cmd.get("zone"):
                    w, h = pag.size()
                    x, y = zone_point(cmd["zone"], w, h)
                    err = click_point(x, y, cmd["zone"])
                    return err or f"🖱️ {cmd['zone']} ক্লিক করলাম।"
                target = cmd["target"]
                el, matches = find_target(target)
                if el is None:
                    if len(matches) > 1:
                        names = ", ".join(
                            str(m.get("text", ""))[:30]
                            for m in matches[:4])
                        return (f"‘{target}’ একাধিক জায়গায় আছে "
                                f"({names}) — কোনটা বলো, "
                                "আন্দাজে ক্লিক করবো না।")
                    return (f"স্ক্রিনে ‘{target}’ খুঁজে পেলাম না — "
                            "ক্লিক করলাম না। নামটা ঠিকমতো বলো।")
                cx, cy = el.get("center") or (el.get("x", 0),
                                               el.get("y", 0))
                err = click_point(cx, cy, target)
                return err or f"🖱️ ‘{target}’-এ ঠিক ক্লিক করলাম।"
            # type exactly where told
            target = cmd.get("target")
            if target:
                el, matches = find_target(target)
                if el is None:
                    return (f"স্ক্রিনে ‘{target}’ খুঁজে পেলাম না — "
                            "লিখলাম না। আগে ওই বাক্সে ক্লিক করে "
                            "বলো ‘এখানে লিখো: …’।")
                cx, cy = el.get("center") or (el.get("x", 0),
                                               el.get("y", 0))
                err = click_point(cx, cy, target)
                if err:
                    return err
                import time as _t; _t.sleep(0.25)
            result = agent.type_into_focused(
                cmd["text"], confirmed=bool(cmd.get("send")))
            if not result.get("ok"):
                return result.get("message", "লিখতে পারলাম না।")
            if cmd.get("send"):
                pag.press("enter")
                return f"⌨️ লিখে পাঠিয়ে দিলাম: {cmd['text']}"
            where = f"‘{target}’-এ " if target else ""
            return f"⌨️ {where}লিখলাম: {cmd['text']} (পাঠাইনি)"
        except Exception as exc:
            return f"স্ক্রিনে কাজ করতে গিয়ে সমস্যা হলো: {exc}"

    def _toggle_desktop_mate(self):
        on = bool(self.desktop_mate_var.get())
        self.settings["desktop_mate"] = on
        self._save_settings()
        self._avatar_call("set_desktop_mate", on)
        self._say_system("🪟 ডেস্কটপ মেট মোড চালু — আয়েশা নিজে "
                         "বসবে, ঘুরবে, পা দোলাবে।" if on else
                         "🪟 ডেস্কটপ মেট মোড বন্ধ।")

    def _cinematic(self, state=None, level=None):
        stage = getattr(self, "cinematic_stage", None)
        if stage is None:
            return
        try:
            if state:
                stage.set_state(state)
            if level is not None:
                stage.set_level(level)
        except Exception:
            pass

    def _toggle_cinematic(self):
        on = bool(self.cinematic_var.get())
        self.settings["cinematic"] = on
        self._save_settings()
        stage = getattr(self, "cinematic_stage", None)
        if stage is not None:
            try:
                if on:
                    stage.pack(fill="x", padx=48, pady=(12, 2),
                               before=self.hero)
                else:
                    stage.pack_forget()
            except Exception:
                pass
        self._say_system("🎬 সিনেমাটিক মোড চালু — স্টেজে আয়েশা "
                         "জ্বলজ্বল করবে।" if on else
                         "🎬 সিনেমাটিক মোড বন্ধ।")

    def _toggle_avatar(self):
        on = bool(self.avatar_var.get())
        self.settings["floating_avatar"] = on
        self._save_settings()
        if on:
            if self.avatar is None:
                self._init_avatar()
            self._avatar_call("show")
        else:
            self._avatar_call("hide")

    # ------------------------------------------------------------- listener
    def _toggle_listener(self):
        enabled = bool(self.listener_var.get())
        self.settings["listener_enabled"] = enabled
        self._save_settings()
        self._set_listener(enabled, conversation=enabled)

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
                    on_barge_in=self._on_barge_in,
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
                    "ignored": "🛡️ অন্য কণ্ঠ/শব্দ বাদ দিলাম — শুধু তোমারটাই শুনছি",
                    "error": f"⚠️ মাইক সমস্যা: {detail}"}.get(state, state)
        self.ui_queue.put(("status", friendly))
        if state == "awake" and str(detail).strip().endswith("wake word"):
            import random
            self.ui_queue.put(("reply", {
                "reply": random.choice(self.WAKE_ACKS),
                "emotion": "happy", "actions": []}))

    def _on_barge_in(self, pcm: bytes):
        """v2.7.9 barge-in like Muse: he starts talking while
        Ayesha is speaking -> she stops at once and listens.
        Her own voice from the speakers must not stop her:
        enrolled voiceprint decides when available; otherwise his
        voice must clearly rise above the echo level of her voice.
        Background work keeps running — only speech stops."""
        tts = self.tts
        if tts is None or not tts.is_speaking:
            self._echo_rms = None
            self._barge_hits = 0
            return
        import time as _t
        if _t.time() - getattr(tts, "speaking_since", 0) < 0.15:  # v2.8.7
            return  # her first syllable, not him
        stop = False
        try:
            from voice.speaker import is_enrolled, score
            if is_enrolled():
                sc = score(pcm)
                stop = sc is not None and sc >= 0.26  # v2.8.7 his voice = stop now
            else:
                from voice.audio_processing import rms
                level = rms(pcm)
                if getattr(self, "_echo_rms", None) is None:
                    self._echo_rms = max(level, 0.01)
                    self._barge_hits = 0
                    return
                # v2.8.7 raw level now: his voice over her echo
                # stops her in ~240 ms; a loud onset stops at once.
                if level >= max(0.06, self._echo_rms * 2.2):
                    stop = True
                elif level >= max(0.02, self._echo_rms * 1.45):
                    self._barge_hits = getattr(self, "_barge_hits", 0) + 1
                    stop = self._barge_hits >= 2
                else:
                    self._barge_hits = 0
                    # track echo level slowly (her voice varies)
                    self._echo_rms = self._echo_rms * 0.8 + level * 0.2
        except Exception:
            stop = False
        if stop:
            self._echo_rms = None
            self._barge_hits = 0
            try:
                tts.stop()
            except Exception:
                pass
            self._avatar_call("stop_talking")
            self.ui_queue.put(("status", "🟢 শুনছি… বলো"))

    def _is_own_echo(self, text: str) -> bool:
        """v2.8.6: shared echo guard — last ~16 sentences she
        spoke (any TTS instance), Bangla mis-hearings folded.
        Her own voice is never a command; she will not answer
        herself in a loop."""
        try:
            from voice.echo_guard import is_echo, register_spoken
            if is_echo(text):
                return True
            # Also honour this instance's current/last text.
            tts = self.tts
            spoken = getattr(tts, "current_text", "") or \
                getattr(tts, "last_spoken_text", "")
            if spoken:
                register_spoken(spoken)
                return is_echo(text)
        except Exception:
            pass
        return False

    def _on_voice_command(self, text: str):
        if self._is_own_echo(text):
            return  # নিজের কণ্ঠের প্রতিধ্বনি — নির্দেশ নয়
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
        self._save_settings()
        try:
            self.listener_var.set(enabled)
        except Exception:
            pass
        self._set_listener(enabled, conversation=enabled)
        self._set_status("🟢 মাইক ON — “আয়েশা শোনো” বলো" if enabled
                         else "🌙 মাইক OFF")
        self._append("আয়েশা", "শুনতেছি" if enabled else "ঠিক আছে, মাইক বন্ধ করলাম।")

    def _process_async(self, text: str):
        low = (text or "").strip()
        # v2.8.3: mixed Bangla+English understood everywhere, and
        # "সিনেমাটিক মোড চালু/বন্ধ" / "cinematic mode on/off" works.
        try:
            from core.mixed_language import normalize_mixed
            low = normalize_mixed(low) or low
        except Exception:
            pass
        if "সিনেমাটিক" in low:
            on = not any(w in low for w in ("বন্ধ", "off", "নিভাও"))
            try:
                self.cinematic_var.set(on)
            except Exception:
                pass
            self._toggle_cinematic()
            return
        if "হেল্প বক্স" in low:
            try:
                self.app.after(0, self._open_help_box)
            except Exception:
                self._open_help_box()
            return
        if any(p in low for p in ("আমার কণ্ঠ শেখাও", "আমার কণ্ঠ শেখো",
                                  "কণ্ঠ শেখাও", "আমার গলা শেখো")):
            self._enroll_voice()
            return
        if "শুধু আমার কণ্ঠ বন্ধ" in low or "আমার কণ্ঠ বন্ধ করো" in low:
            try:
                from voice.speaker import set_only_mine
                set_only_mine(False)
                self.only_mine_var.set(False)
            except Exception:
                pass
            self._say_system("শুধু-আমার-কণ্ঠ বন্ধ — এখন সব শুনব।")
            return
        if "শুধু আমার কণ্ঠ" in low or "শুধু আমার কথা শোনো" in low:
            try:
                self.only_mine_var.set(True)
            except Exception:
                pass
            self._toggle_only_mine()
            return
        if "ভয়েস" in low or "কণ্ঠ" in low:
            # নাম ধরে কণ্ঠ: "রূপসী ভয়েস দাও" / "কণ্ঠ বদলাও" = পরেরটা
            try:
                from voice.voices import list_voices
                named = next((v for v in list_voices()
                              if v.name_bn.split(" ")[0] in low
                              and "বদলাও" not in low), None)
            except Exception:
                named = None
            if named is not None:
                self._apply_voice_option(named)
                try:
                    self.voice_choice.set(named.name_bn)
                except Exception:
                    pass
                self._say_system(f"কণ্ঠ বদলে দিলাম: {named.name_bn}")
                self._preview_voice()
                return
            if "বদলাও" in low:
                self._next_voice()
                return
        if "কণ্ঠ ভুলে যাও" in low:
            try:
                from voice.speaker import forget
                forget()
                self.only_mine_var.set(False)
            except Exception:
                pass
            self._say_system("তোমার কণ্ঠের ছাপ মুছে ফেললাম। আবার শেখাতে "
                             "বলো ‘আমার কণ্ঠ শেখাও’।")
            return
        try:
            from vision.screen_monitor import parse_screen_command
            _scmd = parse_screen_command(low)
        except Exception:
            _scmd = None
        if _scmd is not None:
            self._screen_command(_scmd)
            return
        if any(p in low for p in ("স্ক্রিন দেখা বন্ধ", "স্ক্রিন মনিটর বন্ধ")):
            self.settings["screen_monitor"] = False
            self._save_settings()
            self._set_screen_monitor(False)
            try:
                self.screen_monitor_var.set(False)
            except Exception:
                pass
            self._say_system("👁️ স্ক্রিন দেখা বন্ধ করলাম।")
            return
        if any(p in low for p in ("স্ক্রিন দেখা চালু", "স্ক্রিন মনিটর চালু",
                                  "সবসময় স্ক্রিন দেখো")):
            self.settings["screen_monitor"] = True
            self._save_settings()
            self._set_screen_monitor(True)
            try:
                self.screen_monitor_var.set(True)
            except Exception:
                pass
            self._say_system("👁️ স্ক্রিন দেখা চালু — যেখানে বলবে "
                             "ঠিক সেখানে ক্লিক/লিখব।")
            return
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
