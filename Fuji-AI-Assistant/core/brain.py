"""
=========================================================
AYESHA AI
Production Brain V6 FIXED
=========================================================
"""

from __future__ import annotations

import json
import logging
import os
import time
import threading
try:
    import requests
except ImportError:  # pragma: no cover
    requests = None

from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional

from core.memory import memory
from core.context_manager import context
from core.reasoning_engine import reasoning_engine
from core.prompt_builder import prompt_builder
from core.json_parser import json_parser
from core.performance import SentenceStreamer, split_sentences

logger = logging.getLogger("AYESHA_BRAIN")


# =========================================================
# Configuration
# =========================================================

try:
    import config as _config
    OLLAMA_URL = _config.OLLAMA_URL.rstrip("/") + "/api/generate"
    OLLAMA_BASE = _config.OLLAMA_URL.rstrip("/")
    MODEL = _config.MODEL_NAME
    REQUEST_TIMEOUT = _config.OLLAMA_TIMEOUT
except Exception:  # pragma: no cover - config always present in repo
    OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
    OLLAMA_BASE = "http://127.0.0.1:11434"
    MODEL = "qwen3:1.7b"
    REQUEST_TIMEOUT = 60

MAX_HISTORY = 100

MAX_RETRY = 2


# --- Speed knobs (read at call time so env/tests can override) -------------
def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def context_char_budget() -> int:
    """Max chars of history/context sent to the model (smaller=faster)."""
    return max(500, _env_int("AYESHA_CONTEXT_CHARS", 1600))  # v2.8.9 faster prompt


def max_tokens() -> int:
    """Reply length cap; short replies start speaking sooner."""
    return max(16, _env_int("AYESHA_MAX_TOKENS", 100))  # v2.8.9 short reply, voice sooner


def keep_alive() -> str:
    """How long Ollama keeps the model loaded after a request."""
    return os.environ.get("AYESHA_KEEP_ALIVE", "10m") or "10m"


def ollama_options(**extra) -> dict:
    """v2.7.5 GPU cap: Ollama defaults to offloading EVERY layer
    to the GPU, which pinned Arafat's GPU at 90-100%.  Default is
    now CPU-only (num_gpu=0) so average GPU stays well under
    30-50%; the free online brains answer first anyway and Ollama
    is only a hedged fallback.  Set AYESHA_OLLAMA_GPU_LAYERS to a
    small number (e.g. 8) to give some layers back to the GPU."""
    opts = {
        "temperature": 0.45, "top_p": 0.9,
        "num_ctx": max(512, _env_int("AYESHA_NUM_CTX", 1024)),
        "num_predict": max_tokens(),
        "num_thread": max(1, min(4, (os.cpu_count() or 4) - 1)),
        "num_gpu": max(0, _env_int("AYESHA_OLLAMA_GPU_LAYERS", 0)),
    }
    opts.update(extra)
    return opts


def trim_context(turns, char_budget=None, max_turns=None):
    """Keep only the newest *turns* fitting the char budget.

    Turns may be strings, dicts ({"answer": ...}) or BrainResponse.
    Returns a list of strings, oldest-first.  Trimming history is the
    single biggest prompt-processing speedup on a small local model.
    """
    if char_budget is None:
        char_budget = context_char_budget()
    if max_turns is None:
        max_turns = max(1, _env_int("AYESHA_CONTEXT_TURNS", 4))  # v2.8.9
    texts = []
    for turn in turns or []:
        if isinstance(turn, str):
            text = turn
        elif isinstance(turn, dict):
            text = str(turn.get("answer") or turn.get("raw") or "")
        else:
            data = getattr(turn, "data", None) or {}
            text = str(data.get("answer") or getattr(turn, "raw", "") or "")
        text = text.strip()
        if text:
            texts.append(text)
    kept, used = [], 0
    for text in reversed(texts[-max_turns:]):
        if kept and used + len(text) > char_budget:
            break
        kept.append(text[:char_budget])
        used += len(text)
    return list(reversed(kept))



# =========================================================
# System Prompt
# =========================================================

SYSTEM_PROMPT = """
You are AYESHA.

Advanced personal AI assistant.

Understand user intention.

Return ONLY valid JSON.

Format:

{
"intent":"",
"goal":"",
"priority":1,
"answer":"",
"tasks":[]
}
"""



# =========================================================
# Brain Response
# =========================================================

@dataclass
class BrainResponse:

    success: bool = False

    raw: str = ""

    data: Dict[str,Any] = field(default_factory=dict)

    latency: float = 0.0

    retries: int = 0

    error: str = ""



# =========================================================
# Brain
# =========================================================

class Brain:


    def __init__(self):

        self.url = OLLAMA_URL

        self.model = MODEL

        self.lock = threading.RLock()

        self.history: List[BrainResponse] = []

        self.cache: Dict[str,BrainResponse] = {}

        self._ping_cache = (0.0, False)  # (monotonic time, result)
        self._warm_thread = None



    # =====================================================
    # Ollama Check
    # =====================================================

    def ping(self, max_age: float = 30.0):  # v2.8.9 fewer round-trips
        """Ollama reachable?  Cached for *max_age*s so checking before
        every reply does not add a round-trip to the reply latency."""
        now = time.monotonic()
        cached_at, cached = self._ping_cache
        if now - cached_at < max_age:
            return cached
        result = False
        if requests is not None:
            try:
                r = requests.get(OLLAMA_BASE + "/api/tags", timeout=0.6)  # v2.8.9
                result = r.status_code == 200
            except Exception:
                result = False
        self._ping_cache = (now, result)
        return result

    def warm_up(self):
        """Load the model into RAM in a background thread (non-blocking).

        Call once at app start: the first real question then skips the
        multi-second model-load.  keep_alive keeps it warm afterwards.
        Returns the thread (or the already-running one); never raises.
        """
        if self._warm_thread is not None and self._warm_thread.is_alive():
            return self._warm_thread

        def _warm():
            if requests is None:
                return
            try:
                requests.post(
                    self.url,
                    json={"model": self.model, "prompt": "হাই",
                          "stream": False, "keep_alive": keep_alive(),
                          "options": ollama_options(num_predict=1)},
                    timeout=REQUEST_TIMEOUT,
                )
                self._ping_cache = (time.monotonic(), True)
                logger.info("brain warm-up done (model %s kept %s)",
                            self.model, keep_alive())
            except Exception as exc:
                logger.info("brain warm-up skipped (Ollama offline?): %s", exc)

        self._warm_thread = threading.Thread(
            target=_warm, name="ayesha-brain-warmup", daemon=True)
        self._warm_thread.start()
        return self._warm_thread



    # =====================================================
    # Build Prompt
    # =====================================================

    def build_prompt(self,text:str):


        try:

            memory_data = memory.statistics()

        except Exception:

            memory_data = {}



        try:

            context_data = context.build_context()

        except Exception:

            context_data = {}



        prompt = prompt_builder.build(

            user_text=text,

            memory_data=memory_data,

            context_data=context_data,

            skills=[],

            history=trim_context(self.history)

        )
        budget = context_char_budget() + len(text) + 500
        if len(prompt) > budget:
            # Keep the system head and the user/instruction tail; the
            # bulky memory/context middle is what slows the model down.
            prompt = prompt[:500] + "\n…\n" + prompt[-(budget - 500):]
        return prompt



    # =====================================================
    # Send Request
    # =====================================================

    def _request(self,prompt:str):

        start=time.time()


        payload={

            "model":self.model,

            "prompt":prompt,

            "stream":False,

            "format":"json",

            "keep_alive": keep_alive(),

            "options": ollama_options(temperature=0.3)

        }


        try:


            response=requests.post(

                self.url,

                json=payload,

                timeout=REQUEST_TIMEOUT

            )


            response.raise_for_status()


            result=response.json()


            raw=result.get(
                "response",
                ""
            )


            data=json_parser.parse(raw)



            if data is None:

                return BrainResponse(

                    success=False,

                    raw=raw,

                    error="JSON ERROR",

                    latency=time.time()-start

                )



            brain_response=BrainResponse(

                success=True,

                raw=raw,

                data=data,

                latency=time.time()-start

            )


            self.history.append(brain_response)



            if len(self.history)>MAX_HISTORY:

                self.history.pop(0)



            return brain_response



        except Exception as e:


            return BrainResponse(

                success=False,

                error=str(e),

                latency=time.time()-start

            )



    # =====================================================
    # Ask
    # =====================================================

    def ask(self,text:str):


        if text in self.cache:

            return self.cache[text]



        prompt=self.build_prompt(text)


        last=None


        for attempt in range(MAX_RETRY):


            result=self._request(prompt)


            result.retries=attempt



            if result.success:


                self.cache[text]=result

                return result



            last=result



        return last




    # =====================================================
    # Plain-text answer with graceful offline fallback
    # =====================================================

    def _offline_answer(self, text: str = "") -> str:
        # Ollama off != silent: converse locally (story/joke/feelings/
        # everyday talk) via core.local_chat, like the phone app.
        try:
            from core.local_chat import fallback_reply
            return fallback_reply(text)
        except Exception:
            return "শুনতেছি, বলো। আমি আছি তোমার পাশে।"

    def _stream_prompt(self, text: str, heard_as: str = "") -> str:
        history = trim_context(self.history)
        history_block = ""
        if history:
            history_block = "আগের কথা:\n" + "\n".join(history) + "\n\n"
        return (
            "তুমি আয়েশা, আরাফাতের বাংলা পার্সোনাল অ্যাসিস্ট্যান্ট। "
            "বাংলায়, বন্ধুসুলভভাবে, Muse-এর মতো স্বাভাবিক আর "
            "সংক্ষেপে উত্তর দাও — সাধারণত ১-২ বাক্যে, প্রথম বাক্যেই "
            "সরাসরি উত্তর, এদিক-সেদিক অনেক কথা নয়। ছোট ছোট স্বাভাবিক "
            "বাক্যে, কথ্য বাংলায়, কমা-দাঁড়ির স্বাভাবিক বিরতিসহ — "
            "একদম মানুষের মতো, ভাঙা বা ধীর নয়। মিষ্টি, নরম, "
            "অনুভূতি-ভরা সুরে বলো; মন খারাপে সান্ত্বনা, খুশিতে "
            "উজ্জ্বল — রোবটের মতো শুকনো নয়। বিস্তারিত/গল্প "
            "চাইলে তবেই বেশি। শুধু উত্তরটাই বলো। "
            "বাংলা-ইংরেজি মিলিয়ে বললেও পুরো বুঝবে; উত্তর মূলত "
            "বাংলায়, স্বাভাবিক ইংরেজি শব্দ মিশিয়ে বলতে পারো।\n\n"
            + (f"ভয়েসে শোনা গেছে: {heard_as} — সম্ভাব্য অর্থ ধরে "
               "উত্তর দাও, আবার বলতে বলবে না।\n" if heard_as else "")
            + f"{history_block}আরাফাত: {text}\nআয়েশা:"
        )

    def ask_stream(self, text: str, heard_as: str = ""):
        """Yield answer sentences as they are generated.

        Fast-path intents and the offline fallback yield instantly;
        otherwise Ollama streams (stream=true) and each complete
        sentence is yielded the moment it lands, so TTS can start
        speaking sentence 1 while the model writes the rest.  This is
        the main perceived-speed win over waiting for the full reply.
        """
        text = (text or "").strip()
        if not text:
            yield "কিছু বলো, আমি শুনছি।"
            return
        local = self._local_answer(text)
        if local is not None:
            yield from split_sentences(local)
            return
        # v2.7.4: ফ্রি অনলাইন মস্তিষ্ক আর নিজের PC-র Ollama
        # একসাথে দৌড়ায় — যে আগে প্রথম বাক্য দেবে, তার উত্তরই
        # বলা শুরু হবে। আগে ফ্রি মস্তিষ্কের জন্য পুরো অপেক্ষা
        # করে তারপর Ollama-তে যাওয়া হতো, তাই কণ্ঠ দেরিতে আসত।
        import queue as _queue
        events: "_queue.Queue" = _queue.Queue()
        stop_ollama = threading.Event()

        def _free_producer():
            try:
                from core.free_brain import free_chat
                free = free_chat(text, heard_as=heard_as)  # v2.8.9
            except Exception:
                free = None
            if free:
                for sentence in split_sentences(free):
                    events.put(("free", sentence))
            events.put(("free", None))

        def _ollama_producer():
            collected = []
            # v2.7.5 hedge: give the free brains a head start.  If
            # one answers within ~0.7s Ollama never even starts --
            # before, it generated a full reply on the GPU for
            # EVERY message even when it lost the race.
            if stop_ollama.wait(0.25):  # v2.8.9 hedge 0.7->0.25s, CPU-only so GPU stays low
                events.put(("ollama", None))
                return
            try:
                if requests is None or not self.ping():
                    events.put(("ollama", None))
                    return
                payload = {
                    "model": self.model,
                    "prompt": self._stream_prompt(text, heard_as),
                    "stream": True,
                    "keep_alive": keep_alive(),
                    "options": ollama_options(),
                }
                streamer = SentenceStreamer()
                with requests.post(self.url, json=payload, stream=True,
                                   timeout=(2, REQUEST_TIMEOUT)) as response:
                    response.raise_for_status()
                    for line in response.iter_lines():
                        if stop_ollama.is_set():
                            response.close()  # loser: stop GPU/CPU work
                            break
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except (ValueError, TypeError):
                            continue
                        piece = chunk.get("response", "")
                        if piece:
                            collected.append(piece)
                            for sentence in streamer.feed(piece):
                                events.put(("ollama", sentence))
                        if chunk.get("done"):
                            break
                for sentence in streamer.flush():
                    events.put(("ollama", sentence))
                full = "".join(collected).strip()
                if full:
                    events.put(("ollama_full", full))
            except Exception as exc:
                logger.warning("ollama stream failed: %s", exc)
                self._ping_cache = (0.0, False)
            events.put(("ollama", None))

        threading.Thread(target=_free_producer, daemon=True,
                         name="ayesha-brain-free").start()
        threading.Thread(target=_ollama_producer, daemon=True,
                         name="ayesha-brain-ollama").start()
        winner = None
        finished = set()
        spoken = []
        deadline = time.monotonic() + 8  # v2.8.9 never hang silent; local fallback after
        while len(finished) < 2:
            timeout = max(0.1, deadline - time.monotonic())
            try:
                source, sentence = events.get(timeout=timeout)
            except Exception:
                break
            if source == "ollama_full":
                if winner == "ollama":
                    self.history.append(BrainResponse(
                        success=True, raw=sentence,
                        data={"answer": sentence}))
                continue
            if sentence is None:
                finished.add(source)
                if winner == source:
                    break
                continue
            if winner is None:
                winner = source
                if winner != "ollama":
                    stop_ollama.set()  # free brain won: cancel Ollama
            if source != winner:
                continue
            spoken.append(sentence)
            yield sentence
        if not spoken:
            yield from split_sentences(self._offline_answer(text))
            return
        if winner == "free":
            full = " ".join(spoken).strip()
            self.history.append(BrainResponse(
                success=True, raw=full, data={"answer": full}))
        if len(self.history) > MAX_HISTORY:
            del self.history[:-MAX_HISTORY]

    def ask_text(self, text: str) -> str:
        """Return a spoken-style Bengali answer (joined ask_stream).

        Uses Ollama when reachable; otherwise answers common things
        locally and honestly explains that the local model is offline
        instead of crashing or echoing the user.
        """
        return " ".join(self.ask_stream(text)).strip()

    def _local_answer(self, text: str):
        """Fast-path answers that never need the LLM (instant reply)."""
        import datetime

        t = text.lower().strip()
        if t.strip(" ।.!?,") in {"আয়েশা", "আয়েশা শোনো", "শোনো", "ayesha"}:
            return "শুনতেছি, বলো।"
        if any(w in t for w in ("কেমন আছো", "kemon acho", "how are you")):
            return "আমি ভালো আছি! তুমি কেমন আছো?"
        if any(w in t for w in ("আমার নাম", "amar nam", "my name")):
            return "তোমার নাম আরাফাত।"
        if any(w in t for w in ("তোমার নাম", "tomar nam", "your name", "তুমি কে")):
            return "আমার নাম আয়েশা। আমি তোমার বাংলা পার্সোনাল অ্যাসিস্ট্যান্ট।"
        if any(w in t for w in ("কয়টা বাজে", "কটা বাজে", "সময় কত",
                                "এখন কয়টা", "what time", "time now")):
            now = datetime.datetime.now()
            return f"এখন সময় {now.strftime('%I:%M %p')}।"
        if any(w in t for w in ("কী বার", "কি বার", "কিবার", "কোন বার")):
            days = ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার",
                    "শুক্রবার", "শনিবার", "রবিবার"]
            today = datetime.datetime.now().weekday()
            if "গতকাল" in t:
                return f"গতকাল {days[(today - 1) % 7]} ছিল।"
            if any(w in t for w in ("আগামীকাল", "কালকে", "কাল কি",
                                    "কাল কী")):
                return f"কাল {days[(today + 1) % 7]}।"
            return f"আজ {days[today]}।"
        if any(w in t for w in ("আজ তারিখ", "আজকে তারিখ", "কত তারিখ",
                                "what date", "today's date")):
            now = datetime.datetime.now()
            return f"আজ {now.strftime('%d %B %Y')}।"
        if t in {"হাই", "হ্যালো", "hello", "hi", "আসসালামু আলাইকুম",
                 "সালাম", "শুভ সকাল", "শুভ রাত্রি"}:
            return "হ্যালো! আমি আয়েশা। বলো, আজ তোমার জন্য কী করতে পারি?"
        if t in {"বাই", "বিদায়", "bye"}:
            return "বিদায়! আবার ডেকো, আমি এখানেই আছি।"
        if any(w in t for w in ("ধন্যবাদ", "thank")):
            return "তোমাকেও ধন্যবাদ! আর কিছু লাগলে বলো।"
        if any(w in t for w in ("কী করতে পারো", "কি করতে পারো",
                                "help", "সাহায্য")):
            return (
                "আমি কথা বলতে পারি, YouTube/Google খুলতে পারি, অ্যাপ চালু "
                "করতে পারি, সময়-তারিখ বলতে পারি, আর Ollama চালু থাকলে "
                "যেকোনো প্রশ্নের উত্তর দিতে পারি।"
            )
        return None

    # =====================================================
    # Status
    # =====================================================

    def status(self):

        return {

            "module":"Brain",

            "model":self.model,

            "history":len(self.history),

            "cache":len(self.cache),

            "ollama":self.ping(),

            "keep_alive":keep_alive(),

            "max_tokens":max_tokens(),

            "context_chars":context_char_budget(),

            "ready":True

        }



# =========================================================
# Singleton
# =========================================================

brain=Brain()