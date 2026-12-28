"""Unlimited long-term memory for Ayesha (SQLite-backed).

Whatever Arafat tells her to remember, she remembers -- there is no
practical cap (SQLite, indexed; FTS5 full-text search when the local
SQLite build provides it, LIKE/token scan otherwise).

Data folder (survives restart / reinstall of the app itself)::

    $AYESHA_DATA_DIR/ayesha_memory.sqlite3          if env var set
    ~/Documents/Ayesha-Data/ayesha_memory.sqlite3   otherwise
    ~/.ayesha/ayesha_memory.sqlite3                 fallback if the
                                                    Documents folder
                                                    cannot be created

Coordinator contract::

    mem = LongMemory()                      # or LongMemory(db_path)
    mem.remember(text, kind='fact', tags=None, source='dictated')
        -> {ok, message, id}   kinds: fact/preference/person/date/
                               note/routine (summary is internal)
    mem.recall(query, limit=5)
        -> [{id, text, kind, created, tags, score}, ...]
    mem.answer_from_memory(question) -> str | None   (Bengali)
    mem.list_memories(kind=None, limit=20) -> [dict, ...]
    mem.count() -> int
    mem.forget(query_or_id) -> {ok, message[, candidates]}
        # soft-delete (trash); ambiguous -> candidates, deletes nothing
    mem.edit_memory(id_or_query, new_text) -> {ok, message[, candidates]}
        # keeps edit_history; ambiguous -> candidates, changes nothing
    mem.delete_all(confirmed=False) -> {ok, message}
        # blocked unless confirmed=True (coordinator double-confirms);
        # soft-delete, so undo_last_delete() can restore the batch
    mem.undo_last_delete() -> {ok, message}
    mem.export_backup(path=None) -> {ok, message, path}  # sqlite + JSON
    mem.import_backup(path) -> {ok, message, imported, skipped}
    mem.summarize_old(keep_recent=500) -> {ok, message}
        # clusters old memories into kind='summary' records and flags
        # originals archived=1 -- never hard-deletes
    mem.auto_capture(user_text, assistant_reply='') -> [captured, ...]

    cmd = parse_memory_command(text)   # dict or None
    # {action: remember|recall|list|forget|export|edit|search|
    #          delete_all|undo, text/query, description_bn,
    #  consequential: bool}   (forget/edit/delete_all -> True)
    execute_memory_command(cmd, memory=None, confirmed=False)
        -> {ok, message, ...}  consequential + unconfirmed -> blocked

Security invariant: passwords / OTPs are NEVER stored here.  Dictated
text that looks like a password/OTP with a value is refused (Bengali
message directing Arafat to the credential vault window) and the
value is never echoed back.  The vault (core/credential_vault.py) is
the only place secrets live.

Limitations: recall is keyword/token-overlap scoring (Bangla/English
normalised tokens, light Bangla suffix stripping, recency boost), not
true semantic embeddings -- a paraphrase sharing no keywords with the
stored fact may be missed.  ``LongMemory(embedder=...)`` is accepted
as a future hook but currently unused.

Soft-deleted rows stay in a trash state (``deleted_at`` set) so undo
works; ``purge_trash(older_than_days=30)`` hard-deletes old trash if
the coordinator ever wants that.  Nothing purges automatically.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import sqlite3
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

__all__ = ["LongMemory", "parse_memory_command", "execute_memory_command",
           "default_data_dir", "looks_like_secret"]

KINDS = ("fact", "preference", "person", "date", "note", "routine",
         "summary")

_DB_NAME = "ayesha_memory.sqlite3"

_SECRET_REFUSAL = (
    "এটা পাসওয়ার্ড/ওটিপির মতো শোনাচ্ছে, তাই মেমোরিতে রাখলাম না — "
    "পাসওয়ার্ড কখনো মেমোরিতে রাখা হয় না। নিরাপদ ভল্ট উইন্ডোতে "
    "টাইপ করে সেভ করো, মুখে বা চ্যাটে বলো না।")

# ----------------------------------------------------------------------
# Normalisation / tokens
# ----------------------------------------------------------------------

_STOPWORDS = {
    # Bangla function words / question words
    "আমার", "আমি", "তোমার", "তুমি", "তোর", "আপনার", "আপনি", "কী", "কি",
    "কেন", "কখন", "কোথায়", "কেমন", "মনে", "আছে", "আছো", "হলো", "হয়",
    "হচ্ছে", "এটা", "ওটা", "সেটা", "একটা", "একটি", "আর", "এবং", "বা",
    "না", "নেই", "তো", "যে", "সে", "তার", "তারা", "আমরা", "বলো",
    "বল", "জানো", "জানিস", "পারো", "দাও", "করো", "রাখো", "রেখো",
    # English
    "the", "a", "an", "is", "are", "was", "were", "my", "i", "me",
    "you", "your", "what", "when", "where", "who", "do", "does",
    "did", "remember", "please", "of", "to", "in", "on", "at",
    "and", "or", "it", "this", "that",
}

# Light Bangla suffix stripping so বোনের/বোনকে/বোন match each other.
_SUFFIXES = ("গুলোর", "গুলোকে", "গুলো", "দেরকে", "দের", "ের", "এর",
             "কে", "তে", "টা", "টি")


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = text.lower()
    text = re.sub(r"[^\w\s\u0980-\u09FF]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def _stem(token: str) -> str:
    for suf in _SUFFIXES:
        if token.endswith(suf) and len(token) - len(suf) >= 2:
            return token[: -len(suf)]
    return token


def _tokens(text: str, drop_stopwords: bool = True) -> list[str]:
    out = []
    for tok in _normalize(text).split():
        if drop_stopwords and tok in _STOPWORDS:
            continue
        out.append(_stem(tok))
    return out


# ----------------------------------------------------------------------
# Password / OTP guard
# ----------------------------------------------------------------------

_SECRET_KEYWORD = (
    r"(?:password|passwd|pwd|passcode|পাসওয়ার্ড|পাসওয়ার্ড|পাসওয়ার্ডটা|"
    r"otp|ওটিপি|ও\.টি\.পি|pin\s*code|পিন\s*কোড|verification\s*code|"
    r"ভেরিফিকেশন\s*কোড|secret\s*code|সিক্রেট\s*কোড)")
_SECRET_PATTERNS = [
    # keyword + separator/copula + value:  "password is abc123",
    # "পাসওয়ার্ড হলো xyz", "otp: 123456"
    re.compile(_SECRET_KEYWORD +
               r"\s*(?:[:=]|is|হলো|হচ্ছে|হয়|টা\s*হলো)?\s*[:=]\s*\S+",
               re.IGNORECASE),
    re.compile(_SECRET_KEYWORD +
               r"\s+(?:is|হলো|হচ্ছে|হয়)\s+\S+", re.IGNORECASE),
    # keyword directly followed by a value-like token (has a digit, or
    # a long alphanumeric run): "আমার পাসওয়ার্ড abc12345", "otp 482913"
    re.compile(_SECRET_KEYWORD +
               r"\s+(?=[A-Za-z0-9@#_.\-]*\d)[A-Za-z0-9@#_.\-]{4,}",
               re.IGNORECASE),
    re.compile(_SECRET_KEYWORD + r"\s+[A-Za-z][A-Za-z0-9@#_.\-]{7,}",
               re.IGNORECASE),
    # bare OTP phrasing: "123456 কোডটা" / "code 123456"
    re.compile(r"\b(?:code|কোড)\s*[:=]?\s*\d{4,8}\b", re.IGNORECASE),
    re.compile(r"\b\d{4,8}\b\s*(?:otp|ওটিপি)", re.IGNORECASE),
]


def looks_like_secret(text: str) -> bool:
    """True if dictated text looks like a password/OTP *with a value*.

    Merely mentioning the word ("পাসওয়ার্ড ভুলে গেছি") is fine.
    """
    if not text:
        return False
    return any(p.search(text) for p in _SECRET_PATTERNS)


# ----------------------------------------------------------------------
# Data folder
# ----------------------------------------------------------------------

def default_data_dir() -> Path:
    env = os.environ.get("AYESHA_DATA_DIR")
    if env:
        return Path(env).expanduser()
    docs = Path.home() / "Documents" / "Ayesha-Data"
    try:
        docs.mkdir(parents=True, exist_ok=True)
        return docs
    except OSError:
        fallback = Path.home() / ".ayesha"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def _resolve_db_path(db_path) -> Path:
    if db_path is None:
        return default_data_dir() / _DB_NAME
    p = Path(db_path).expanduser()
    if p.suffix.lower() in (".sqlite3", ".sqlite", ".db") or p.is_file():
        return p
    return p / _DB_NAME


# ----------------------------------------------------------------------
# LongMemory
# ----------------------------------------------------------------------

class LongMemory:
    def __init__(self, db_path=None, embedder=None):
        # embedder: future semantic-recall hook, currently unused.
        self.embedder = embedder
        self.db_path = _resolve_db_path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path),
                                     check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self.fts_available = False
        with self._lock:
            try:
                self._conn.execute("PRAGMA journal_mode=WAL")
            except sqlite3.Error:
                pass
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    normalized TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'fact',
                    tags TEXT NOT NULL DEFAULT '[]',
                    source TEXT NOT NULL DEFAULT 'dictated',
                    created REAL NOT NULL,
                    updated REAL NOT NULL,
                    archived INTEGER NOT NULL DEFAULT 0,
                    deleted_at REAL,
                    edit_history TEXT NOT NULL DEFAULT '[]'
                );
                CREATE INDEX IF NOT EXISTS idx_mem_normalized
                    ON memories(normalized);
                CREATE INDEX IF NOT EXISTS idx_mem_kind
                    ON memories(kind, archived, deleted_at);
                CREATE INDEX IF NOT EXISTS idx_mem_created
                    ON memories(created);
            """)
            try:
                self._conn.execute(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts "
                    "USING fts5(text, tags, tokenize='unicode61')")
                self.fts_available = True
            except sqlite3.Error:
                self.fts_available = False
            self._conn.commit()

    # -- internals -----------------------------------------------------

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _fts_add(self, row_id: int, text: str, tags: list) -> None:
        if not self.fts_available:
            return
        self._conn.execute("DELETE FROM memories_fts WHERE rowid=?",
                           (row_id,))
        self._conn.execute(
            "INSERT INTO memories_fts(rowid, text, tags) VALUES (?,?,?)",
            (row_id, text, " ".join(tags)))

    def _fts_remove(self, row_id: int) -> None:
        if self.fts_available:
            self._conn.execute("DELETE FROM memories_fts WHERE rowid=?",
                               (row_id,))

    @staticmethod
    def _row_to_dict(row, score=None) -> dict:
        d = {"id": row["id"], "text": row["text"], "kind": row["kind"],
             "created": row["created"], "updated": row["updated"],
             "tags": json.loads(row["tags"] or "[]"),
             "source": row["source"],
             "archived": bool(row["archived"])}
        if score is not None:
            d["score"] = round(float(score), 4)
        return d

    def _active_rows(self):
        return self._conn.execute(
            "SELECT * FROM memories WHERE deleted_at IS NULL").fetchall()

    def _find_duplicate(self, text: str, normalized: str):
        """Exact-normalised or near-identical (token Jaccard >= 0.9)."""
        row = self._conn.execute(
            "SELECT * FROM memories WHERE normalized=? "
            "AND deleted_at IS NULL ORDER BY id LIMIT 1",
            (normalized,)).fetchone()
        if row:
            return row
        new_tokens = set(_tokens(text, drop_stopwords=False))
        if len(new_tokens) < 3:
            return None
        for cand in self._candidate_rows(text, limit=50):
            cand_tokens = set(_tokens(cand["text"],
                                       drop_stopwords=False))
            if not cand_tokens:
                continue
            jaccard = (len(new_tokens & cand_tokens) /
                       len(new_tokens | cand_tokens))
            if jaccard >= 0.9:
                return cand
        return None

    def _candidate_rows(self, query: str, limit: int = 200):
        """Candidate rows via FTS5 prefix match, else LIKE token scan."""
        tokens = _tokens(query)
        rows = []
        if tokens and self.fts_available:
            match = " OR ".join(
                '"' + t.replace('"', '""') + '"*' for t in tokens[:20])
            try:
                rows = self._conn.execute(
                    "SELECT m.* FROM memories_fts f "
                    "JOIN memories m ON m.id = f.rowid "
                    "WHERE memories_fts MATCH ? AND m.deleted_at IS NULL "
                    "LIMIT ?", (match, limit)).fetchall()
            except sqlite3.Error:
                rows = []
        if not rows and tokens:
            # FTS unavailable, or stemming mismatch: LIKE scan on the
            # stemmed tokens (catches বোন inside বোনের).
            clauses = " OR ".join("m.normalized LIKE ?" for _ in tokens[:10])
            params = [f"%{t}%" for t in tokens[:10]]
            rows = self._conn.execute(
                f"SELECT m.* FROM memories m WHERE m.deleted_at IS NULL "
                f"AND ({clauses}) LIMIT ?", (*params, limit)).fetchall()
        return rows

    def _resolve(self, id_or_query):
        """Resolve id / exact text / unique strong match.

        Returns (row, candidates): row set on unique resolution;
        candidates non-empty (and row None) when ambiguous.
        """
        if isinstance(id_or_query, int) or (
                isinstance(id_or_query, str)
                and id_or_query.strip().isdigit()):
            row = self._conn.execute(
                "SELECT * FROM memories WHERE id=? "
                "AND deleted_at IS NULL", (int(id_or_query),)).fetchone()
            return row, []
        query = str(id_or_query or "").strip()
        if not query:
            return None, []
        normalized = _normalize(query)
        exact = self._conn.execute(
            "SELECT * FROM memories WHERE normalized=? "
            "AND deleted_at IS NULL", (normalized,)).fetchall()
        if len(exact) == 1:
            return exact[0], []
        if len(exact) > 1:
            return None, [self._row_to_dict(r) for r in exact]
        scored = self.recall(query, limit=10)
        strong = [s for s in scored if s["score"] >= 0.5]
        if len(strong) == 1:
            row = self._conn.execute(
                "SELECT * FROM memories WHERE id=?",
                (strong[0]["id"],)).fetchone()
            return row, []
        if len(strong) > 1:
            # A clear winner (much stronger than runner-up) resolves.
            if strong[0]["score"] >= strong[1]["score"] + 0.35:
                row = self._conn.execute(
                    "SELECT * FROM memories WHERE id=?",
                    (strong[0]["id"],)).fetchone()
                return row, []
            return None, strong
        return None, []

    # -- core API ------------------------------------------------------

    def remember(self, text, kind="fact", tags=None,
                 source="dictated") -> dict:
        text = (text or "").strip()
        if not text:
            return {"ok": False, "message": "কী মনে রাখবো, সেটা বলো।",
                    "id": None}
        if looks_like_secret(text):
            return {"ok": False, "message": _SECRET_REFUSAL, "id": None}
        if kind not in KINDS:
            kind = "fact"
        tags = [str(t).strip() for t in (tags or []) if str(t).strip()]
        normalized = _normalize(text)
        now = time.time()
        with self._lock:
            dup = self._find_duplicate(text, normalized)
            if dup is not None:
                merged = sorted(set(json.loads(dup["tags"] or "[]"))
                                | set(tags))
                self._conn.execute(
                    "UPDATE memories SET updated=?, tags=?, archived=0 "
                    "WHERE id=?", (now, json.dumps(merged,
                                                   ensure_ascii=False),
                                   dup["id"]))
                self._fts_add(dup["id"], dup["text"], merged)
                self._conn.commit()
                return {"ok": True,
                        "message": "এটা আগেই মনে আছে, আবার মনে করিয়ে "
                                   "দিলে — তারিখটা হালনাগাদ করে রাখলাম।",
                        "id": dup["id"]}
            cur = self._conn.execute(
                "INSERT INTO memories(text, normalized, kind, tags, "
                "source, created, updated) VALUES (?,?,?,?,?,?,?)",
                (text, normalized, kind,
                 json.dumps(tags, ensure_ascii=False), source, now, now))
            row_id = cur.lastrowid
            self._fts_add(row_id, text, tags)
            self._conn.commit()
        return {"ok": True, "message": f"মনে রেখেছি: {text}", "id": row_id}

    def recall(self, query, limit=5) -> list[dict]:
        query = (query or "").strip()
        q_tokens = set(_tokens(query))
        if not q_tokens:
            return []
        now = time.time()
        with self._lock:
            rows = self._candidate_rows(query)
        scored = []
        q_norm = _normalize(query)
        for row in rows:
            doc_tokens = set(_tokens(row["text"]))
            doc_tokens |= set(_tokens(" ".join(
                json.loads(row["tags"] or "[]"))))
            overlap = len(q_tokens & doc_tokens)
            if overlap == 0:
                continue
            score = overlap / len(q_tokens)
            if q_norm and q_norm in row["normalized"]:
                score += 0.3
            age_days = max(0.0, (now - row["updated"]) / 86400.0)
            score += 0.15 * math.exp(-age_days / 90.0)  # recency boost
            if row["archived"]:
                score *= 0.5
            scored.append(self._row_to_dict(row, score=score))
        scored.sort(key=lambda d: (d["score"], d["updated"]),
                    reverse=True)
        return scored[: max(0, int(limit))]

    def answer_from_memory(self, question) -> str | None:
        hits = [h for h in self.recall(question, limit=3)
                if h["score"] >= 0.34]
        if not hits:
            return None
        if len(hits) == 1:
            return f"হ্যাঁ, মনে আছে। তুমি বলেছিলে: {hits[0]['text']}"
        lines = "\n".join(f"- {h['text']}" for h in hits)
        return f"হ্যাঁ, মনে আছে। তুমি বলেছিলে:\n{lines}"

    def list_memories(self, kind=None, limit=20) -> list[dict]:
        with self._lock:
            if kind:
                rows = self._conn.execute(
                    "SELECT * FROM memories WHERE deleted_at IS NULL "
                    "AND archived=0 AND kind=? "
                    "ORDER BY updated DESC LIMIT ?",
                    (kind, int(limit))).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM memories WHERE deleted_at IS NULL "
                    "AND archived=0 ORDER BY updated DESC LIMIT ?",
                    (int(limit),)).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def count(self) -> int:
        with self._lock:
            return self._conn.execute(
                "SELECT COUNT(*) FROM memories WHERE deleted_at IS NULL "
                "AND archived=0").fetchone()[0]

    # -- edit / delete / undo ------------------------------------------

    def forget(self, query_or_id) -> dict:
        """Soft-delete one memory (undoable). Ambiguous -> candidates."""
        with self._lock:
            row, candidates = self._resolve(query_or_id)
            if candidates:
                return {"ok": False,
                        "message": "কোনটা ভুলে যাবো বুঝতে পারছি না — "
                                   "একাধিক মিল আছে, নির্দিষ্ট করে বলো।",
                        "candidates": candidates}
            if row is None:
                return {"ok": False,
                        "message": "এরকম কিছু মনে নেই, তাই ভুলে যাওয়ার "
                                   "কিছু নেই।"}
            self._soft_delete([row["id"]], time.time())
            self._conn.commit()
            return {"ok": True,
                    "message": f"ভুলে গেছি: {row['text']} "
                               "(ভুল হলে ‘ফিরিয়ে আনো’ বললেই ফেরত আসবে।)",
                    "id": row["id"]}

    def _soft_delete(self, ids, when: float) -> None:
        for row_id in ids:
            self._conn.execute(
                "UPDATE memories SET deleted_at=? WHERE id=?",
                (when, row_id))
            self._fts_remove(row_id)

    def delete_all(self, confirmed=False) -> dict:
        if not confirmed:
            return {"ok": False, "blocked": True,
                    "message": "সব মেমোরি মুছে ফেলা অনেক বড় সিদ্ধান্ত — "
                               "নিশ্চিত হলে আবার নিশ্চিত করে বলো।"}
        with self._lock:
            ids = [r[0] for r in self._conn.execute(
                "SELECT id FROM memories WHERE deleted_at IS NULL")]
            if not ids:
                return {"ok": True, "message": "মেমোরিতে কিছুই নেই।",
                        "deleted": 0}
            self._soft_delete(ids, time.time())
            self._conn.commit()
        return {"ok": True,
                "message": f"সব মেমোরি মুছে ফেলেছি ({len(ids)}টি)। "
                           "‘ফিরিয়ে আনো’ বললে ফেরত আসবে।",
                "deleted": len(ids)}

    def undo_last_delete(self) -> dict:
        with self._lock:
            row = self._conn.execute(
                "SELECT MAX(deleted_at) FROM memories "
                "WHERE deleted_at IS NOT NULL").fetchone()
            if not row or row[0] is None:
                return {"ok": False,
                        "message": "ফিরিয়ে আনার মতো মুছে ফেলা কিছু নেই।"}
            when = row[0]
            rows = self._conn.execute(
                "SELECT * FROM memories WHERE deleted_at=?",
                (when,)).fetchall()
            for r in rows:
                self._conn.execute(
                    "UPDATE memories SET deleted_at=NULL WHERE id=?",
                    (r["id"],))
                self._fts_add(r["id"], r["text"],
                              json.loads(r["tags"] or "[]"))
            self._conn.commit()
        return {"ok": True,
                "message": f"ফিরিয়ে এনেছি ({len(rows)}টি মেমোরি)।",
                "restored": len(rows)}

    def purge_trash(self, older_than_days=30) -> dict:
        """Hard-delete soft-deleted rows older than the retention."""
        cutoff = time.time() - older_than_days * 86400
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM memories WHERE deleted_at IS NOT NULL "
                "AND deleted_at < ?", (cutoff,))
            self._conn.commit()
            n = cur.rowcount
        return {"ok": True, "message": f"পুরনো ট্র্যাশ থেকে {n}টি "
                                       "স্থায়ীভাবে মুছেছি।", "purged": n}

    def edit_memory(self, id_or_query, new_text) -> dict:
        new_text = (new_text or "").strip()
        if not new_text:
            return {"ok": False, "message": "নতুন করে কী রাখবো, বলো।"}
        if looks_like_secret(new_text):
            return {"ok": False, "message": _SECRET_REFUSAL}
        with self._lock:
            row, candidates = self._resolve(id_or_query)
            if candidates:
                return {"ok": False,
                        "message": "কোনটা বদলাবো বুঝতে পারছি না — "
                                   "একাধিক মিল আছে, নির্দিষ্ট করে বলো।",
                        "candidates": candidates}
            if row is None:
                return {"ok": False,
                        "message": "এরকম কিছু মনে নেই, তাই বদলানোর "
                                   "কিছু নেই।"}
            history = json.loads(row["edit_history"] or "[]")
            history.append({"old_text": row["text"],
                            "edited_at": time.time()})
            tags = json.loads(row["tags"] or "[]")
            self._conn.execute(
                "UPDATE memories SET text=?, normalized=?, updated=?, "
                "archived=0, edit_history=? WHERE id=?",
                (new_text, _normalize(new_text), time.time(),
                 json.dumps(history, ensure_ascii=False), row["id"]))
            self._fts_add(row["id"], new_text, tags)
            self._conn.commit()
        return {"ok": True,
                "message": f"বদলে রেখেছি: {new_text}", "id": row["id"]}

    # -- backup / restore ----------------------------------------------

    def export_backup(self, path=None) -> dict:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        if path is None:
            sqlite_path = (self.db_path.parent / "backups" /
                           f"ayesha_memory_backup_{stamp}.sqlite3")
        else:
            p = Path(path).expanduser()
            if p.suffix.lower() in (".sqlite3", ".sqlite", ".db"):
                sqlite_path = p
            elif p.suffix.lower() == ".json":
                sqlite_path = p.with_suffix(".sqlite3")
            else:  # directory
                sqlite_path = p / f"ayesha_memory_backup_{stamp}.sqlite3"
        json_path = sqlite_path.with_suffix(".json")
        sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            dest = sqlite3.connect(str(sqlite_path))
            try:
                self._conn.backup(dest)
            finally:
                dest.close()
            rows = self._conn.execute(
                "SELECT * FROM memories WHERE deleted_at IS NULL "
                "ORDER BY id").fetchall()
            payload = {"exported_at": time.time(),
                       "memories": [
                           {**self._row_to_dict(r),
                            "edit_history": json.loads(
                                r["edit_history"] or "[]")}
                           for r in rows]}
        json_path.write_text(json.dumps(payload, ensure_ascii=False,
                                        indent=2), encoding="utf-8")
        return {"ok": True,
                "message": f"মেমোরির ব্যাকআপ নিয়েছি: {sqlite_path} "
                           f"(JSON: {json_path})",
                "path": str(sqlite_path), "json_path": str(json_path)}

    def import_backup(self, path) -> dict:
        p = Path(path).expanduser()
        if not p.exists():
            return {"ok": False,
                    "message": "ব্যাকআপ ফাইলটা খুঁজে পাচ্ছি না।",
                    "imported": 0, "skipped": 0}
        records = []
        try:
            if p.suffix.lower() == ".json":
                data = json.loads(p.read_text(encoding="utf-8"))
                records = data.get("memories", data) \
                    if isinstance(data, dict) else data
            else:
                src = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
                src.row_factory = sqlite3.Row
                try:
                    rows = src.execute(
                        "SELECT * FROM memories "
                        "WHERE deleted_at IS NULL").fetchall()
                finally:
                    src.close()
                records = [{"text": r["text"], "kind": r["kind"],
                            "tags": json.loads(r["tags"] or "[]"),
                            "source": r["source"],
                            "created": r["created"],
                            "archived": bool(r["archived"]),
                            "edit_history": json.loads(
                                r["edit_history"] or "[]")}
                           for r in rows]
        except Exception:
            return {"ok": False,
                    "message": "ব্যাকআপ ফাইলটা পড়তে পারলাম না।",
                    "imported": 0, "skipped": 0}
        imported = skipped = 0
        with self._lock:
            for rec in records:
                text = (rec.get("text") or "").strip()
                if not text or looks_like_secret(text):
                    skipped += 1
                    continue
                if self._find_duplicate(text, _normalize(text)):
                    skipped += 1
                    continue
                now = time.time()
                created = rec.get("created") or now
                tags = rec.get("tags") or []
                cur = self._conn.execute(
                    "INSERT INTO memories(text, normalized, kind, tags, "
                    "source, created, updated, archived, edit_history) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (text, _normalize(text),
                     rec.get("kind") if rec.get("kind") in KINDS
                     else "fact",
                     json.dumps(tags, ensure_ascii=False),
                     rec.get("source") or "import", created, now,
                     1 if rec.get("archived") else 0,
                     json.dumps(rec.get("edit_history") or [],
                                ensure_ascii=False)))
                self._fts_add(cur.lastrowid, text, tags)
                imported += 1
            self._conn.commit()
        return {"ok": True,
                "message": f"ব্যাকআপ থেকে {imported}টি মেমোরি ফিরিয়ে "
                           f"এনেছি ({skipped}টি আগেই ছিল/বাদ)।",
                "imported": imported, "skipped": skipped}

    # -- summarisation ---------------------------------------------------

    def summarize_old(self, keep_recent=500) -> dict:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM memories WHERE deleted_at IS NULL "
                "AND archived=0 AND kind != 'summary' "
                "ORDER BY created DESC").fetchall()
            old = rows[max(0, int(keep_recent)):]
            if not old:
                return {"ok": True,
                        "message": "সারসংক্ষেপ করার মতো পুরনো মেমোরি "
                                   "নেই।", "summarized": 0}
            groups: dict[tuple, list] = {}
            for r in old:
                tags = json.loads(r["tags"] or "[]")
                key = (r["kind"], tags[0] if tags else "")
                groups.setdefault(key, []).append(r)
            now = time.time()
            for (kind, tag), items in groups.items():
                snippets = "; ".join(
                    (r["text"][:120] + "…") if len(r["text"]) > 120
                    else r["text"] for r in items)
                label = f"{kind}" + (f"/{tag}" if tag else "")
                text = (f"সারসংক্ষেপ ({label}, {len(items)}টি): "
                        f"{snippets}")
                tags = ["summary", kind] + ([tag] if tag else [])
                cur = self._conn.execute(
                    "INSERT INTO memories(text, normalized, kind, tags, "
                    "source, created, updated) VALUES (?,?,?,?,?,?,?)",
                    (text, _normalize(text), "summary",
                     json.dumps(tags, ensure_ascii=False),
                     "summarize", now, now))
                self._fts_add(cur.lastrowid, text, tags)
                for r in items:
                    self._conn.execute(
                        "UPDATE memories SET archived=1 WHERE id=?",
                        (r["id"],))
            self._conn.commit()
        return {"ok": True,
                "message": f"{len(old)}টি পুরনো মেমোরি "
                           f"{len(groups)}টি সারসংক্ষেপে গুছিয়ে "
                           "রেখেছি (আসলগুলো আর্কাইভে আছে, মোছা হয়নি)।",
                "summarized": len(old), "summaries": len(groups)}

    # -- auto capture ----------------------------------------------------

    def auto_capture(self, user_text, assistant_reply="") -> list[str]:
        """Detect important facts in conversation and remember them."""
        text = (user_text or "").strip()
        if not text:
            return []
        low = text.lower()
        # Ignore greetings / questions / plain commands.
        if re.match(r"^(হ্যালো|হাই|hello|hi|আসসালামু|সালাম|ধন্যবাদ|"
                    r"thanks|thank you|শুভ)\b", low):
            return []
        explicit = re.search(r"মনে\s*(?:রাখো|রেখো|রাখিস|রাখবেন)\s*[:ঃ]?\s*"
                             r"(?:যে\s*)?(.+)", text)
        is_question = text.endswith(("?", "？")) or bool(re.search(
            r"(কী|কি|কেন|কখন|কোথায়|কেমন)\s*[?？]?\s*$", text))
        if is_question and not explicit:
            return []
        if not explicit and re.search(
                r"(খোলো|চালাও|বন্ধ\s*করো|পাঠাও|দেখাও|বাজাও|থামো|"
                r"open|play|stop|send)\s*[।.]?\s*$", low):
            return []

        captured: list[tuple[str, str]] = []  # (text, kind)
        if explicit:
            captured.append((explicit.group(1).strip(" ।."), "fact"))
        else:
            patterns = [
                (r"আমার\s+নাম\s+(?:হলো\s+|হচ্ছে\s+)?(.+)", "person"),
                (r"আমার\s+(বোন|ভাই|মা|বাবা|স্ত্রী|স্বামী|ছেলে|মেয়ে|"
                 r"বন্ধু|দাদা|দাদি|নানা|নানি)(?:ের|এর|র)?\s+নাম\s+"
                 r"(?:হলো\s+)?(.+)", "person"),
                (r"আমার\s+জন্মদিন\s+(?:হলো\s+)?(.+)", "date"),
                (r"আমি\s+(.+?)\s+(?:পছন্দ\s*করি|ভালোবাসি|ভালো\s*লাগে)",
                 "preference"),
                (r"আমার\s+প্রিয়\s+(.+)", "preference"),
                (r"আমার\s+(?:ফোন|মোবাইল)\s*(?:নম্বর|নাম্বার)?\s*"
                 r"(?:হলো\s*)?(\+?[\d\- ]{8,})", "fact"),
                (r"আমার\s+ঠিকানা\s+(?:হলো\s+)?(.+)", "fact"),
                (r"আমি\s+(.+?)(?:তে|য়)?\s+থাকি", "fact"),
                (r"আমার\s+(?:পরীক্ষা|ইন্টারভিউ|মিটিং)\s+(.+)", "date"),
                (r"প্রতিদিন\s+(.+)", "routine"),
                (r"আমার\s+পেশা\s+(?:হলো\s+)?(.+)", "fact"),
                (r"my name is (.+)", "person"),
                (r"i (?:like|love) (.+)", "preference"),
                (r"my birthday is (.+)", "date"),
            ]
            for pat, kind in patterns:
                if re.search(pat, text, re.IGNORECASE):
                    captured.append((text.strip(" ।."), kind))
                    break
            if not captured and re.search(
                    r"(?:\+880|880|0)1[3-9]\d{8}", text):
                captured.append((text.strip(" ।."), "fact"))

        out = []
        for fact, kind in captured:
            if not fact or looks_like_secret(fact):
                continue
            result = self.remember(fact, kind=kind, source="auto")
            if result["ok"]:
                out.append(fact)
        return out


# ----------------------------------------------------------------------
# Voice command parsing
# ----------------------------------------------------------------------

def _cmd(action, description_bn, consequential=False, **kw):
    return {"action": action, "description_bn": description_bn,
            "consequential": consequential, **kw}


def parse_memory_command(text) -> dict | None:
    t = (text or "").strip()
    if not t:
        return None
    low = t.lower()

    # delete-all (strong, consequential) -- check before forget/list
    if re.search(r"সব\s*(?:মেমোরি|স্মৃতি)?\s*(?:ডিলিট|মুছে|মুছো|"
                 r"ডিলিট\s*করো|মুছে\s*ফেলো|মুছে\s*দাও)", t) or \
            re.search(r"(?:সব|সবকিছু)\s+ভুলে\s*যাও", t) or \
            "delete all memor" in low:
        return _cmd("delete_all", "সব মেমোরি মুছে ফেলা", True,
                    text="", query="", all=True)

    # undo
    if re.search(r"^(?:ফিরিয়ে\s*আনো|ফেরত\s*আনো|undo)\b", low) or \
            low.strip(" ।.") in ("undo", "ফিরিয়ে আনো"):
        return _cmd("undo", "শেষ মুছে ফেলা মেমোরি ফিরিয়ে আনা",
                    text="", query="")

    # edit: মেমোরি বদলাও: পুরনো -> নতুন
    m = re.search(r"মেমোরি\s*বদলাও\s*[:ঃ]?\s*(.+?)\s*(?:->|=>|→|"
                  r"এর\s*বদলে)\s*(.+)", t)
    if m:
        return _cmd("edit", "মেমোরি বদলানো", True,
                    query=m.group(1).strip(" ।."),
                    old_text=m.group(1).strip(" ।."),
                    new_text=m.group(2).strip(" ।."),
                    text=m.group(2).strip(" ।."))
    # ওটা বদলে ... রাখো  /  X বদলে Y রাখো
    m = re.search(r"(.+?)\s+বদলে\s+(.+?)\s+রাখো\s*[।.]?$", t)
    if m:
        old = m.group(1).strip(" ।.")
        if old in ("ওটা", "এটা", "সেটা"):
            old = ""
        return _cmd("edit", "মেমোরি বদলানো", True, query=old,
                    old_text=old, new_text=m.group(2).strip(" ।."),
                    text=m.group(2).strip(" ।."))

    # export
    if re.search(r"মেমোরি.*ব্যাকআপ|ব্যাকআপ.*মেমোরি", t) or \
            "memory backup" in low:
        return _cmd("export", "মেমোরির ব্যাকআপ নেওয়া", text="",
                    query="")

    # search: মেমোরি খুঁজো ...
    m = re.search(r"মেমোরি(?:তে)?\s*(?:খুঁজো|খুঁজে\s*দেখো|সার্চ\s*করো)"
                  r"\s*[:ঃ]?\s*(.+)", t)
    if m:
        q = m.group(1).strip(" ।.?")
        return _cmd("search", "মেমোরিতে খোঁজা", text=q, query=q)

    # list
    if re.search(r"কী\s*কী\s*মনে\s*আছে|কি\s*কি\s*মনে\s*আছে|"
                 r"(?:সব\s*)?মেমোরি\s*(?:দেখাও|বলো|শোনাও)|"
                 r"তোমার\s*কী\s*মনে\s*আছে", t):
        return _cmd("list", "মনে থাকা সবকিছু দেখানো", text="",
                    query="")

    # forget: এটা ভুলে যাও: X / ভুলে যাও X / X ভুলে যাও
    m = re.search(r"ভুলে\s*যাও\s*[:ঃ]\s*(.+)", t)
    if not m:
        m = re.search(r"^ভুলে\s*যাও\s+(.+)", t)
    if m:
        q = m.group(1).strip(" ।.")
        return _cmd("forget", "একটি মেমোরি ভুলে যাওয়া", True,
                    text=q, query=q)
    m = re.search(r"^(.+?)\s+ভুলে\s*যাও\s*[।.]?$", t)
    if m and m.group(1).strip() not in ("এটা", "ওটা", "সেটা"):
        q = m.group(1).strip(" ।.")
        return _cmd("forget", "একটি মেমোরি ভুলে যাওয়া", True,
                    text=q, query=q)
    if re.search(r"(?:এটা|ওটা)\s+ভুলে\s*যাও", t):
        return _cmd("forget", "একটি মেমোরি ভুলে যাওয়া", True,
                    text="", query="")

    # remember: মনে রাখো / মনে রেখো ...
    m = re.search(r"মনে\s*(?:রাখো|রেখো|রাখিস|রাখবেন)\s*[:ঃ]?\s*"
                  r"(?:যে\s*)?(.+)", t)
    if m:
        fact = m.group(1).strip(" ।.")
        if fact:
            return _cmd("remember", "নতুন কিছু মনে রাখা", text=fact,
                        query=fact)
    m = re.search(r"^remember\s+(?:that\s+)?(.+)", low)
    if m:
        return _cmd("remember", "নতুন কিছু মনে রাখা",
                    text=m.group(1).strip(" ."),
                    query=m.group(1).strip(" ."))

    # recall: ... মনে আছে?
    if "মনে আছে" in t or "মনে পড়ে" in t:
        q = re.sub(r"মনে\s*(?:আছে|পড়ে)\s*(?:কি|কী)?", "", t)
        q = q.strip(" ।.?")
        return _cmd("recall", "মেমোরি থেকে মনে করা", text=q, query=q)

    return None


def execute_memory_command(cmd, memory=None, confirmed=False) -> dict:
    if not cmd or not isinstance(cmd, dict):
        return {"ok": False, "message": "মেমোরির নির্দেশ বুঝতে "
                                        "পারলাম না।"}
    mem = memory if memory is not None else LongMemory()
    action = cmd.get("action")
    text = cmd.get("text") or cmd.get("query") or ""

    if cmd.get("consequential") and not confirmed:
        return {"ok": False, "blocked": True,
                "message": f"নিশ্চিত না হলে এটা করবো না: "
                           f"{cmd.get('description_bn', action)}। "
                           "নিশ্চিত হলে আবার বলো।"}

    if action == "remember":
        return mem.remember(text)
    if action in ("recall", "search"):
        hits = mem.recall(text)
        answer = mem.answer_from_memory(text)
        return {"ok": bool(hits),
                "message": answer or "এটা আমার মনে নেই।",
                "results": hits, "memories": hits}
    if action == "list":
        items = mem.list_memories(limit=50)
        if not items:
            return {"ok": True, "message": "এখনো কিছু মনে রাখিনি।",
                    "memories": []}
        lines = "\n".join(f"- {i['text']}" for i in items)
        return {"ok": True,
                "message": f"আমার মনে আছে ({len(items)}টি):\n{lines}",
                "memories": items}
    if action == "forget":
        if cmd.get("all"):
            return mem.delete_all(confirmed=confirmed)
        if not text:
            return {"ok": False,
                    "message": "কোনটা ভুলে যাবো, নির্দিষ্ট করে বলো।"}
        return mem.forget(text)
    if action == "delete_all":
        return mem.delete_all(confirmed=confirmed)
    if action == "edit":
        old = cmd.get("old_text") or cmd.get("query") or ""
        new = cmd.get("new_text") or cmd.get("text") or ""
        if not old:
            return {"ok": False,
                    "message": "কোন মেমোরিটা বদলাবো, নির্দিষ্ট করে "
                               "বলো (যেমন: মেমোরি বদলাও: পুরনো -> "
                               "নতুন)।"}
        return mem.edit_memory(old, new)
    if action == "undo":
        return mem.undo_last_delete()
    if action == "export":
        return mem.export_backup()
    return {"ok": False, "message": "মেমোরির নির্দেশ বুঝতে পারলাম না।"}
