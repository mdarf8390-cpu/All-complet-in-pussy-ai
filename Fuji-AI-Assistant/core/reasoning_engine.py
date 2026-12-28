from __future__ import annotations

import re
import uuid
import threading

from dataclasses import dataclass, field
from typing import Dict, List, Any

from core.memory import memory
from core.context_manager import context
from core.goal_manager import goal_manager


@dataclass
class Decision:

    id: str = field(
        default_factory=lambda: str(uuid.uuid4())
    )

    user_input: str = ""

    intent: str = "unknown"

    goal: str = ""

    confidence: float = 0.0

    actions: List[Dict[str, Any]] = field(
        default_factory=list
    )

    reasoning: List[str] = field(
        default_factory=list
    )

    # True for delete/send/shell/shutdown style actions: the executor
    # must ask the user before running them.
    requires_confirmation: bool = False

    emotion: str = "neutral"


class ReasoningEngine:


    def __init__(self):

        self.lock = threading.RLock()

        self.history: List[Decision] = []


        # ======================================
        # Intent Map
        # ======================================

        self.intent_map = {


            "youtube": {

                "aliases": ["youtube", "ইউটিউব"],

                "goal": "Open YouTube",

                "priority": 8,

                "action": "youtube",

                "url": "https://youtube.com"

            },


            "google": {

                "aliases": ["google", "গুগল"],

                "goal": "Open Google",

                "priority": 7,

                "action": "google",

                "url": "https://google.com"

            },


            "chrome": {

                "aliases": ["chrome", "ক্রোম"],

                "goal": "Open Chrome",

                "priority": 6,

                "action": "chrome",

                "app": "chrome"

            },


            "notepad": {

                "aliases": ["notepad", "নোটপ্যাড"],

                "goal": "Open Notepad",

                "priority": 6,

                "action": "open",

                "app": "notepad"

            },


            "vscode": {

                "aliases": ["vscode", "vs code", "ভিএস কোড"],

                "goal": "Open Visual Studio Code",

                "priority": 6,

                "action": "open",

                "app": "vscode"

            },


            "telegram": {

                "aliases": ["telegram", "টেলিগ্রাম"],

                "goal": "Open Telegram",

                "priority": 6,

                "action": "open",

                "app": "telegram"

            },


            "discord": {

                "aliases": ["discord", "ডিসকর্ড"],

                "goal": "Open Discord",

                "priority": 6,

                "action": "open",

                "app": "discord"

            },


            "whatsapp": {

                "aliases": ["whatsapp", "হোয়াটসঅ্যাপ", "ওয়াটসঅ্যাপ"],

                "goal": "Open WhatsApp",

                "priority": 6,

                "action": "open",

                "app": "whatsapp"

            },


            "spotify": {

                "aliases": ["spotify", "স্পটিফাই"],

                "goal": "Open Spotify",

                "priority": 6,

                "action": "open",

                "app": "spotify"

            }

        }



    # Words that mean "open/launch" in English or Bengali.
    OPEN_WORDS = ("open", "launch", "start", "খোলো", "খুলো", "খুলে", "চালু", "ওপেন")
    SEARCH_WORDS = ("search", "খোঁজো", "খুঁজো", "সার্চ", "দেখাও", "play", "চালাও", "শোনাও")
    DANGEROUS_WORDS = (
        "delete", "remove file", "মুছে ফেলো", "মুছে দাও", "ডিলিট",
        "send message", "মেসেজ পাঠাও", "ম্যাসেজ পাঠাও", "shutdown",
        "শাটডাউন", "restart computer", "format", "ফরম্যাট",
    )

    def analyze(self, text: str) -> Decision:
        original = (text or "").strip()
        lowered = original.lower()
        decision = Decision(user_input=original, intent="chat", goal="Conversation")

        # Dangerous requests are flagged, never silently executed.
        if any(w in lowered for w in self.DANGEROUS_WORDS):
            decision.intent = "dangerous"
            decision.goal = "Confirm dangerous action"
            decision.requires_confirmation = True
            decision.confidence = 0.9
            decision.actions.append({"action": "dangerous", "params": original})
            decision.reasoning.append("Dangerous keyword detected; confirmation required")
            with self.lock:
                self.history.append(decision)
            return decision

        for keyword, config in self.intent_map.items():
            aliases = config.get("aliases", [keyword])
            # v2.8.4: merely MENTIONING an app ("আমি ক্রোমে
            # দেখছিলাম") must not open it — that was Chrome
            # opening while he was just talking. Need an explicit
            # open/search word, or a bare 1-2 word command.
            has_command = any(w in lowered for w in
                              self.OPEN_WORDS + self.SEARCH_WORDS)
            # v2.8.5: a bare app name ("ক্রোম") is talk, not a
            # command — never open anything without an explicit
            # open/search/play verb.
            if not has_command:
                continue
            if any(alias in lowered for alias in aliases):
                decision.intent = keyword
                decision.goal = config["goal"]
                decision.confidence = 0.95
                query = self._extract_query(original, aliases)
                action = config["action"]
                # "youtube e gan search koro" style -> search, not just open.
                if query and keyword in ("youtube", "google"):
                    action = "search"
                decision.actions.append(
                    {
                        "action": action,
                        "app": config.get("app") or (keyword if action == "search" else None),
                        "query": query,
                        "params": config.get("url"),
                    }
                )
                decision.reasoning.append(f"User requested {keyword}")
                break

        if decision.intent == "chat":
            decision.actions.append({"action": "chat", "params": original})
            decision.reasoning.append("General conversation")

        with self.lock:
            self.history.append(decision)
        return decision

    def _extract_query(self, text: str, aliases) -> str:
        """Best-effort search query: text minus app name and command words."""
        query = text
        for alias in aliases:
            query = re.sub(re.escape(alias), " ", query, flags=re.IGNORECASE)
        for word in self.OPEN_WORDS + self.SEARCH_WORDS + (
            "in", "on", "e", "koro", "kor", "dao", "এ", "তে", "করো", "কর", "দাও", "please", "প্লিজ",
        ):
            if word.isascii():
                query = re.sub(rf"\b{re.escape(word)}\b", " ", query, flags=re.IGNORECASE)
            else:
                # Bengali vowel signs break \b matching; plain replace.
                query = query.replace(word, " ")
        cleaned = " ".join(query.split()).strip(" .?!")
        return cleaned.lstrip("ে").strip()

    def prepare(self, user_input: str) -> Decision:

        return self.analyze(user_input)



    def explain(self, decision):

        return {

            "intent": decision.intent,

            "goal": decision.goal,

            "confidence": decision.confidence,

            "reasoning": decision.reasoning,

            "actions": decision.actions

        }



    def status(self):

        return {

            "history_count": len(self.history),

            "status": "running"

            if len(self.history) > 0

            else "idle"

        }



reasoning_engine = ReasoningEngine()