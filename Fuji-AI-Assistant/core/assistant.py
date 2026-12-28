"""AyeshaAssistant: the one facade that connects everything.

Pipeline: text -> core.reasoning_engine.analyze() -> intent actions
through automation.engine (with safety confirmation) OR chat answer
through core.brain (Ollama + graceful offline fallback) -> memory.

Used by main.py (GUI/CLI) and background_listener.py (voice).
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)


class AyeshaAssistant:
    def __init__(self, confirm_callback: Optional[Callable[[str], bool]] = None):
        self.confirm_callback = confirm_callback
        self._brain = None
        self._reasoning = None
        self._engine = None
        self._memory = None
        self._reminders = None
        self._pending = None  # (description, execute_callable) awaiting হ্যাঁ/না
        self._task_manager = None
        self._long_memory = None

    # Lazy singletons so import stays cheap/headless-safe.
    @property
    def brain(self):
        if self._brain is None:
            from core.brain import brain
            self._brain = brain
        return self._brain

    @property
    def reasoning(self):
        if self._reasoning is None:
            from core.reasoning_engine import reasoning_engine
            self._reasoning = reasoning_engine
        return self._reasoning

    @property
    def engine(self):
        if self._engine is None:
            from automation.engine import AutomationEngine
            self._engine = AutomationEngine(confirm_callback=self.confirm_callback)
        return self._engine

    @property
    def memory(self):
        if self._memory is None:
            from core.memory import memory
            self._memory = memory
        return self._memory

    @property
    def reminders(self):
        if self._reminders is None:
            from core.reminders import ReminderStore
            self._reminders = ReminderStore()
        return self._reminders

    def _handle_feature_command(self, text, confirm):
        """Reminders + screen vision; returns result dict or None."""
        try:
            from core.reminders import format_reminder_list, parse_reminder_command
            command = parse_reminder_command(text)
        except Exception:
            command = None
        if command:
            if command["action"] == "add":
                rid = self.reminders.add(command["text"], command["due_at"])
                pending = [r for r in self.reminders.list_pending() if r["id"] == rid]
                when = format_reminder_list(pending) if pending else command["text"]
                return {"reply": f"ঠিক আছে, মনে রাখলাম। {when}",
                        "intent": "reminder_add", "goal": "Set reminder",
                        "emotion": "happy", "actions": [{"ok": True, "id": rid}],
                        "requires_confirmation": False}
            if command["action"] == "list":
                return {"reply": format_reminder_list(self.reminders.list_pending()),
                        "intent": "reminder_list", "goal": "List reminders",
                        "emotion": "neutral", "actions": [],
                        "requires_confirmation": False}
            if command["action"] == "cancel":
                ok = self.reminders.cancel(command["target"])
                return {"reply": "রিমাইন্ডার বাতিল করলাম।" if ok else "ওই রিমাইন্ডারটা পেলাম না।",
                        "intent": "reminder_cancel", "goal": "Cancel reminder",
                        "emotion": "happy" if ok else "confused", "actions": [],
                        "requires_confirmation": False}
        try:
            from vision.screen_vision import describe_screen, is_screen_query
            if is_screen_query(text):
                result = describe_screen(confirm_callback=confirm)
                reply = result.get("text") or result.get("message") or "স্ক্রিন দেখতে পারলাম না।"
                return {"reply": reply, "intent": "screen_vision",
                        "goal": "Describe screen",
                        "emotion": "happy" if result.get("ok") else "confused",
                        "actions": [result], "requires_confirmation": True}
        except Exception as exc:
            logger.debug("screen vision unavailable: %s", exc)
        return None


    @property
    def task_manager(self):
        if self._task_manager is None:
            from core.task_queue import TaskManager
            self._task_manager = TaskManager()
        return self._task_manager

    @property
    def long_memory(self):
        if self._long_memory is None:
            from core.long_memory import LongMemory
            self._long_memory = LongMemory()
        return self._long_memory

    _YES = ("হ্যাঁ", "হ্যা", "yes", "করো", "ঠিক আছে", "পাঠাও", "ok", "ওকে")
    _NO = ("না", "no", "থাক", "বাতিল", "করো না", "পাঠিও না")

    def _run_confirmed(self, description, execute_fn, confirm, intent):
        """Consequential action gate: repeat understanding, ask করবো?,
        wait for হ্যাঁ/yes (dialog callback or next voice utterance)."""
        if confirm is not None:
            if confirm(f"{description} — করবো?"):
                out = execute_fn(True)
                return {"reply": out.get("message", "হয়ে গেছে।"),
                        "intent": intent, "goal": description,
                        "emotion": "happy" if out.get("ok") else "confused",
                        "actions": [out], "requires_confirmation": False}
            return {"reply": "ঠিক আছে, করলাম না।", "intent": intent,
                    "goal": description, "emotion": "neutral",
                    "actions": [], "requires_confirmation": False}
        self._pending = (description, execute_fn, intent)
        return {"reply": f"{description} — করবো? হ্যাঁ বললেই করব।",
                "intent": intent, "goal": description, "emotion": "thinking",
                "actions": [], "requires_confirmation": True}

    def _handle_pending(self, text):
        if self._pending is None:
            return None
        lowered = text.strip().lower()
        description, execute_fn, intent = self._pending
        if any(lowered == y or lowered.startswith(y + " ") for y in self._YES):
            self._pending = None
            out = execute_fn(True)
            return {"reply": out.get("message", "হয়ে গেছে।"),
                    "intent": intent, "goal": description,
                    "emotion": "happy" if out.get("ok") else "confused",
                    "actions": [out], "requires_confirmation": False}
        if any(lowered == n or lowered.startswith(n + " ") for n in self._NO):
            self._pending = None
            return {"reply": "ঠিক আছে, বাতিল করলাম।", "intent": intent,
                    "goal": description, "emotion": "neutral",
                    "actions": [], "requires_confirmation": False}
        return None  # not a yes/no: keep pending, process new utterance

    def _handle_pc_command(self, text, confirm):
        """PC automation, messaging, vault/login, browser, creative."""
        # Messaging first (WhatsApp-এ ... মেসেজ দাও)
        try:
            from automation.messaging import (confirmation_text,
                                              parse_message_command,
                                              send_message, open_service)
            msg = parse_message_command(text)
            if msg:
                if not msg.get("consequential"):
                    # v2.7.2: YouTube-এ গানের নাম থাকলে শুধু হোমপেজ
                    # নয় — send_message-এর play পথে সরাসরি বাজাই।
                    if msg["service"] == "youtube" and msg.get("message"):
                        out = send_message(msg, confirmed=True)
                    else:
                        out = open_service(msg["service"])
                    return {"reply": out.get("message", "খুলছি।"),
                            "intent": msg["service"] if msg["service"] == "youtube" else "open_service", "goal": msg["service"],
                            "emotion": "happy", "actions": [out],
                            "requires_confirmation": False}
                if not msg.get("recipient"):
                    return {"reply": "কাকে মেসেজ পাঠাবো? নামটা বলো।",
                            "intent": "message", "goal": "Ask recipient",
                            "emotion": "thinking", "actions": [],
                            "requires_confirmation": False}
                if not msg.get("message"):
                    return {"reply": f"{msg['recipient']}-কে কী লিখবো? মেসেজটা বলো।",
                            "intent": "message", "goal": "Ask message",
                            "emotion": "thinking", "actions": [],
                            "requires_confirmation": False}
                return self._run_confirmed(
                    confirmation_text(msg),
                    lambda ok: send_message(msg, confirmed=ok),
                    confirm, "message")
        except Exception as exc:
            logger.debug("messaging layer skipped: %s", exc)
        # Credential vault / auto-login
        try:
            from core.credential_vault import parse_vault_command
            vault_cmd = parse_vault_command(text)
            if vault_cmd:
                return self._handle_vault(vault_cmd, confirm)
        except Exception as exc:
            logger.debug("vault layer skipped: %s", exc)
        # Browser control (+ sequences)
        try:
            from automation.browser_control import (execute_browser_command,
                                                    execute_sequence,
                                                    parse_browser_command,
                                                    parse_sequence)
            steps = parse_sequence(text)
            if len(steps) > 1:
                consequential = any(st.get("consequential") for st in steps)
                if consequential:
                    desc = "তারপর ".join(st.get("description_bn", "") for st in steps)
                    return self._run_confirmed(
                        desc, lambda ok: execute_sequence(steps, confirmed=ok),
                        confirm, "browser_sequence")
                out = execute_sequence(steps, confirmed=False)
                return {"reply": out.get("message", "হয়ে গেছে।"),
                        "intent": "browser_sequence", "goal": "Browser sequence",
                        "emotion": "happy", "actions": [out],
                        "requires_confirmation": False}
            bcmd = parse_browser_command(text)
            if bcmd:
                if bcmd.get("consequential"):
                    return self._run_confirmed(
                        bcmd.get("description_bn", "এটা করবো"),
                        lambda ok: execute_browser_command(bcmd, confirmed=ok),
                        confirm, "browser")
                out = execute_browser_command(bcmd, confirmed=False)
                return {"reply": out.get("message", "হয়ে গেছে।"),
                        "intent": "browser", "goal": bcmd.get("action", ""),
                        "emotion": "happy", "actions": [out],
                        "requires_confirmation": False}
        except Exception as exc:
            logger.debug("browser layer skipped: %s", exc)
        # Creative / editing
        try:
            from creative import execute_creative_command, parse_creative_command
            ccmd = parse_creative_command(text)
            if ccmd:
                out = execute_creative_command(ccmd)
                return {"reply": out.get("message", "হয়ে গেছে।"),
                        "intent": "creative", "goal": ccmd.get("action", ""),
                        "emotion": "excited", "actions": [out],
                        "requires_confirmation": False}
        except Exception as exc:
            logger.debug("creative layer skipped: %s", exc)
        # Unlimited long-term memory
        try:
            from core.long_memory import (execute_memory_command,
                                          parse_memory_command)
            mcmd = parse_memory_command(text)
            if mcmd:
                if mcmd.get("consequential"):
                    return self._run_confirmed(
                        mcmd.get("description_bn", "মেমোরি বদলাবো"),
                        lambda ok: execute_memory_command(mcmd, confirmed=ok),
                        confirm, "memory")
                out = execute_memory_command(mcmd, confirmed=False)
                return {"reply": out.get("message", "মনে রাখলাম।"),
                        "intent": "memory", "goal": mcmd.get("action", ""),
                        "emotion": "happy", "actions": [out],
                        "requires_confirmation": False}
        except Exception as exc:
            logger.debug("memory layer skipped: %s", exc)
        # Background task status/cancel
        try:
            from core.task_queue import parse_task_command
            tcmd = parse_task_command(text)
            if tcmd and tcmd.get("action") in ("status", "cancel", "pause", "resume"):
                mgr = self.task_manager
                if tcmd["action"] == "status":
                    reply = mgr.status_text_bn()
                elif tcmd["action"] == "cancel":
                    reply = mgr.cancel().get("message", "বাতিল করলাম।")
                elif tcmd["action"] == "pause":
                    reply = mgr.pause().get("message", "থামিয়ে রাখলাম।")
                else:
                    reply = mgr.resume().get("message", "আবার শুরু করলাম।")
                return {"reply": reply, "intent": "task",
                        "goal": tcmd["action"], "emotion": "thinking",
                        "actions": [], "requires_confirmation": False}
        except Exception as exc:
            logger.debug("task layer skipped: %s", exc)
        # Power / wake honesty
        try:
            from system.power_wake import (execute_power_wake,
                                           parse_power_wake_command)
            pcmd = parse_power_wake_command(text)
            if pcmd:
                out = execute_power_wake(pcmd)
                return {"reply": out.get("message", ""),
                        "intent": "power_wake", "goal": pcmd.get("action", ""),
                        "emotion": "thinking", "actions": [out],
                        "requires_confirmation": False}
        except Exception as exc:
            logger.debug("power layer skipped: %s", exc)
        # General PC commands (shutdown etc. — confirmation gated)
        try:
            from automation.pc_commands import (execute_pc_command,
                                                parse_pc_command)
            cmd = parse_pc_command(text)
            if cmd:
                if cmd.get("consequential"):
                    return self._run_confirmed(
                        cmd.get("description_bn", "এটা করবো"),
                        lambda ok: execute_pc_command(cmd, confirmed=ok),
                        confirm, "pc_command")
                out = execute_pc_command(cmd, confirmed=False)
                return {"reply": out.get("message", "হয়ে গেছে।"),
                        "intent": "pc_command", "goal": cmd.get("action", ""),
                        "emotion": "happy", "actions": [out],
                        "requires_confirmation": False}
        except Exception as exc:
            logger.debug("pc command layer skipped: %s", exc)
        return None

    def _handle_vault(self, cmd, confirm):
        from core.credential_vault import CredentialVault
        vault = CredentialVault()
        action = cmd.get("action")
        site = cmd.get("site")
        if action == "save_id":
            return {"reply": "আইডি সেভের জানালা খুলছি — ওখানে নিজে পাসওয়ার্ড "
                             "টাইপ করো, মুখে বলো না।",
                    "intent": "vault", "goal": "Save ID", "emotion": "thinking",
                    "actions": [{"action": "open_vault_window"}],
                    "requires_confirmation": False}
        if action == "list_ids":
            sites = vault.list_sites()
            if not sites:
                reply = "এখনো কোনো আইডি সেভ করা নেই। 'আমার আইডি সেভ করো' বললেই জানালা খুলব।"
            else:
                reply = "সেভ করা আইডি: " + ", ".join(
                    f"{s.get('site')} ({s.get('username')})" for s in sites)
            return {"reply": reply, "intent": "vault", "goal": "List IDs",
                    "emotion": "happy", "actions": [],
                    "requires_confirmation": False}
        if action == "delete_id":
            return self._run_confirmed(
                cmd.get("description_bn", f"{site} আইডি মুছে দেবো"),
                lambda ok: vault.delete(site) if ok else {"ok": False},
                confirm, "vault")
        if action == "login":
            if not site:
                sites = vault.list_sites()
                if len(sites) == 1:
                    site = sites[0].get("site")
                elif not sites:
                    return {"reply": "আগে আইডি সেভ করতে হবে। 'আমার আইডি সেভ করো' বলো।",
                            "intent": "vault", "goal": "Login",
                            "emotion": "thinking", "actions": [],
                            "requires_confirmation": False}
                else:
                    names = ", ".join(s.get("site", "") for s in sites)
                    return {"reply": f"কোন আইডিটা লগইন করবো? সেভ আছে: {names}",
                            "intent": "vault", "goal": "Login",
                            "emotion": "thinking", "actions": [],
                            "requires_confirmation": False}
            from automation.auto_login import login
            return self._run_confirmed(
                cmd.get("description_bn", f"{site}-এ লগইন করবো"),
                lambda ok: login(site, confirmed=ok),
                confirm, "vault")
        return None

    def process(self, text: str,
                confirm_callback: Optional[Callable[[str], bool]] = None,
                on_reply_sentence=None) -> Dict[str, Any]:
        """Process one user utterance.

        Returns dict: reply, intent, goal, emotion, actions (results),
        requires_confirmation.
        """
        text = (text or "").strip()
        if not text:
            return {"reply": "কিছু বলো, আমি শুনছি।", "intent": "empty",
                    "goal": "", "emotion": "neutral", "actions": [],
                    "requires_confirmation": False}

        confirm = confirm_callback or self.confirm_callback
        # v2.8.5: "আয়েশা শোনো ইউটিউব খোলো" — the wake prefix is
        # not part of the command (it was treated as a song title).
        import re as _re
        text = _re.sub(
            r"^(আয়েশা|আইশা|ayesha|aisha)[\s,।.!-]*(শোনো|শুনো|ওঠো|"
            r"wake up)?[\s,।.!-]*", "", text, flags=_re.IGNORECASE).strip() or text
        pending_result = self._handle_pending(text)
        if pending_result is not None:
            self._remember(text, pending_result["reply"])
            return pending_result
        # v2.8.3: Bangla+English mixed (Banglish / English commands)
        # -> canonical Bangla so every parser below understands it.
        # Unknown words (song/app/person names) are preserved.
        try:
            from core.mixed_language import normalize_mixed
            text = normalize_mixed(text) or text
        except Exception as exc:
            logger.debug("mixed-language layer skipped: %s", exc)
        heard_as = ""
        # Robust understanding: correct likely STT mishearings first.
        try:
            from core.understanding import LOW_CONFIDENCE, REPEAT_REQUEST, understand
            recent = []
            try:
                recent = [c.message for c in self.memory.get_conversation(6)
                          if getattr(c, "role", "") == "user"]
            except Exception:
                pass
            understood = understand(text, context=recent)
            # v2.4: কম আত্মবিশ্বাসেও "আবার বলো" নয় — ঠিক করা
            # সবচেয়ে সম্ভাব্য অর্থ ধরেই এগিয়ে যাই (বিপজ্জনক কাজে
            # নিশ্চিতকরণের গেট আগের মতোই আছে)।
            if understood.corrections and understood.corrected != text:
                heard_as = text  # v2.8.9 brain gets heard vs meant
            text = understood.corrected or text
        except Exception as exc:
            logger.debug("understanding layer skipped: %s", exc)
        try:
            from core.character import parse_character_command
            char = parse_character_command(text)
            if char:
                result = {"reply": char["reply"],
                          "intent": "character_change",
                          "goal": char["action"], "emotion": "happy",
                          "actions": [{"action": "character_change",
                                       "mode": char["action"],
                                       "variant": char["variant"]}],
                          "requires_confirmation": False}
                self._remember(text, result["reply"])
                return result
            from core.movement import parse_movement
            move = parse_movement(text)
            if move:
                result = {"reply": move["reply"], "intent": "avatar_move",
                          "goal": move["movement"], "emotion": "excited",
                          "actions": [{"action": "avatar_move",
                                       "movement": move["movement"],
                                       "position": move["position"]}],
                          "requires_confirmation": False}
                self._remember(text, result["reply"])
                return result
            from voice.voices import is_voice_change_command
            if is_voice_change_command(text):
                result = {"reply": "ঠিক আছে, কণ্ঠ বদলে দিচ্ছি! শুনে দেখো কেমন লাগে।",
                          "intent": "voice_change", "goal": "Change voice",
                          "emotion": "happy",
                          "actions": [{"action": "voice_change"}],
                          "requires_confirmation": False}
                self._remember(text, result["reply"])
                return result
        except Exception as exc:
            logger.debug("movement/voice layer skipped: %s", exc)
        if any(p in text for p in ("মেমোরি দেখাও", "মেমোরি খোলো",
                                   "মেমোরি বদলাও", "মেমোরি মুছো",
                                   "memory দেখাও", "memory খোলো")):
            result = {"reply": "মেমোরির জানালা খুলছি — ওখানে দেখতে, "
                               "যোগ করতে, বদলাতে আর মুছতে পারবে।",
                      "intent": "memory_window", "goal": "Memory UI",
                      "emotion": "happy",
                      "actions": [{"action": "open_memory_window"}],
                      "requires_confirmation": False}
            self._remember(text, result["reply"])
            return result
        pc_result = self._handle_pc_command(text, confirm)
        if pc_result is not None:
            self._remember(text, pc_result["reply"])
            return pc_result
        feature = self._handle_feature_command(text, confirm)
        if feature is not None:
            self._remember(text, feature["reply"])
            return feature
        decision = self.reasoning.analyze(text)
        results = []
        reply = ""
        emotion = "neutral"

        if decision.intent == "chat":
            emotion = "thinking"
            if on_reply_sentence is not None:
                # v2.8.9: FIRST sentence goes to voice the moment
                # it lands (TTS synthesis of a short first clip is
                # much faster than the whole answer — voice no
                # longer trails the text). The rest is joined and
                # spoken as ONE calm part right behind it, and
                # TTS prefetches it while sentence 1 plays, so it
                # does not sound broken/stepwise (v2.8.7 concern).
                parts = []
                rest = []
                for sentence in self.brain.ask_stream(
                        text, heard_as=heard_as):
                    sentence = (sentence or "").strip()
                    if not sentence:
                        continue
                    parts.append(sentence)
                    if len(parts) == 1:
                        try:
                            on_reply_sentence(sentence)
                        except Exception:
                            pass
                    else:
                        rest.append(sentence)
                reply = " ".join(parts).strip()
                if rest:
                    try:
                        on_reply_sentence(" ".join(rest))
                    except Exception:
                        pass
            else:
                reply = " ".join(
                    self.brain.ask_stream(text, heard_as=heard_as)
                ).strip()
            emotion = "happy"
        elif decision.intent == "dangerous":
            # Never execute; ask first, and even then the engine blocks
            # shell/delete style actions without a dedicated safe path.
            results = self.engine.execute_tasks(decision.actions, confirm_callback=confirm)
            blocked = any(r.get("blocked") for r in results)
            reply = ("এটা বিপজ্জনক কাজ হতে পারে, তাই অনুমতি ছাড়া করলাম না। "
                     "সত্যিই করতে চাইলে নির্দিষ্ট করে বলো।" if blocked
                     else "ঠিক আছে, কাজটা করা হলো।")
            emotion = "confused" if blocked else "happy"
        else:
            results = self.engine.execute_tasks(decision.actions, confirm_callback=confirm)
            messages = [r.get("message", "") for r in results if r.get("message")]
            ok = any(r.get("ok") for r in results)
            reply = " ".join(messages) if messages else (
                "হয়ে গেছে।" if ok else "দুঃখিত, কাজটা করতে পারলাম না।")
            emotion = "happy" if ok else "sad"

        self._remember(text, reply)
        return {
            "streamed": bool(on_reply_sentence is not None
                             and decision.intent == "chat"),
            "reply": reply,
            "intent": decision.intent,
            "goal": decision.goal,
            "emotion": emotion,
            "actions": results,
            "requires_confirmation": bool(decision.requires_confirmation),
        }

    def _remember(self, user_text: str, reply: str) -> None:
        # v2.8.9: memory/DB writes in background (ordered by a
        # lock) — the reply/voice never waits on disk again.
        import threading as _threading
        lock = getattr(self, "_remember_lock", None)
        if lock is None:
            lock = self._remember_lock = _threading.Lock()
        def _save():
            with lock:
                try:
                    self.memory.add_conversation("user", user_text)
                    self.memory.add_conversation("assistant", reply)
                except Exception as exc:
                    logger.debug("Memory save failed: %s", exc)
                try:
                    self.long_memory.auto_capture(user_text, reply)
                except Exception as exc:
                    logger.debug("auto-capture skipped: %s", exc)
        _threading.Thread(target=_save, daemon=True,
                          name="ayesha-remember").start()

    def status(self) -> Dict[str, Any]:
        status: Dict[str, Any] = {"assistant": "Ayesha", "ready": True}
        try:
            status["brain"] = self.brain.status()
        except Exception as exc:
            status["brain"] = {"ready": False, "error": str(exc)}
        return status


# Shared instance (confirm callback can be set by the GUI).
assistant = AyeshaAssistant()
