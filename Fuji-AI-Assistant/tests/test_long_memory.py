"""Tests for unlimited long-term memory (core/long_memory.py)
and the memory window helpers (ui/memory_window.py).

Tmp SQLite DBs only; no GUI, no network. A sentinel password is
asserted never stored / echoed.
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.long_memory import (LongMemory, parse_memory_command,
                              execute_memory_command, looks_like_secret)
from ui.memory_window import (format_memory_line,
                              validate_delete_all_confirmation,
                              DELETE_ALL_PHRASE)

SECRET = "S3ntinel-Pass-9876"


class LongMemoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "ayesha_memory.sqlite3"
        self.mem = LongMemory(self.db)

    def tearDown(self):
        self.mem.close()
        self.tmp.cleanup()

    # -- remember / recall -------------------------------------------
    def test_remember_recall_bangla(self):
        r = self.mem.remember("আমার বোনের নাম রিয়া", kind="person")
        self.assertTrue(r["ok"])
        self.assertIsNotNone(r["id"])
        hits = self.mem.recall("বোনের নাম")
        self.assertTrue(hits)
        self.assertIn("রিয়া", hits[0]["text"])
        self.assertEqual(hits[0]["kind"], "person")
        self.assertIn("score", hits[0])
        self.assertIn("created", hits[0])
        self.assertIn("tags", hits[0])

    def test_answer_from_memory(self):
        self.mem.remember("আমার বোনের নাম রিয়া", kind="person")
        ans = self.mem.answer_from_memory("আমার বোনের নাম মনে আছে?")
        self.assertIsNotNone(ans)
        self.assertIn("রিয়া", ans)
        self.assertIsNone(
            self.mem.answer_from_memory("মঙ্গল গ্রহের রাজধানী কী?"))

    def test_dedup_near_identical(self):
        a = self.mem.remember("আমার বোনের নাম রিয়া")
        b = self.mem.remember("আমার বোনের নাম রিয়া।")
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(self.mem.count(), 1)
        # A genuinely different fact is not deduped away.
        self.mem.remember("আমার ভাইয়ের নাম রাফি")
        self.assertEqual(self.mem.count(), 2)

    def test_password_refusal(self):
        for text in (f"আমার পাসওয়ার্ড হলো {SECRET}",
                     f"my password is {SECRET}",
                     "otp 482913",
                     f"password: {SECRET}"):
            r = self.mem.remember(text)
            self.assertFalse(r["ok"], text)
            self.assertNotIn(SECRET, r["message"])
            self.assertTrue(looks_like_secret(text))
        self.assertEqual(self.mem.count(), 0)
        # Merely mentioning the word is allowed.
        self.assertFalse(looks_like_secret("আমি পাসওয়ার্ড ভুলে গেছি"))
        self.assertTrue(self.mem.remember("আমি পাসওয়ার্ড ভুলে গেছি")["ok"])

    def test_list_and_count(self):
        self.mem.remember("আমি চা পছন্দ করি", kind="preference")
        self.mem.remember("কাল পরীক্ষা", kind="date")
        self.assertEqual(self.mem.count(), 2)
        self.assertEqual(len(self.mem.list_memories()), 2)
        prefs = self.mem.list_memories(kind="preference")
        self.assertEqual(len(prefs), 1)
        self.assertIn("চা", prefs[0]["text"])

    def test_persistence_across_instances(self):
        self.mem.remember("আমার জন্মদিন ৫ মে", kind="date")
        self.mem.close()
        mem2 = LongMemory(self.db)  # simulated restart
        try:
            self.assertEqual(mem2.count(), 1)
            self.assertIn("৫ মে", mem2.recall("জন্মদিন")[0]["text"])
        finally:
            mem2.close()
        self.mem = LongMemory(self.db)  # for tearDown

    # -- forget / undo / delete_all ----------------------------------
    def test_forget_exact_and_undo(self):
        self.mem.remember("আমার বোনের নাম রিয়া")
        r = self.mem.forget("আমার বোনের নাম রিয়া")
        self.assertTrue(r["ok"])
        self.assertEqual(self.mem.count(), 0)
        self.assertEqual(self.mem.recall("বোনের নাম"), [])
        u = self.mem.undo_last_delete()
        self.assertTrue(u["ok"])
        self.assertEqual(self.mem.count(), 1)
        self.assertIn("রিয়া", self.mem.recall("বোনের নাম")[0]["text"])

    def test_forget_ambiguous_deletes_nothing(self):
        self.mem.remember("কাল গণিত পরীক্ষা আছে")
        self.mem.remember("পরশু ইংরেজি পরীক্ষা আছে")
        r = self.mem.forget("পরীক্ষা")
        self.assertFalse(r["ok"])
        self.assertGreaterEqual(len(r["candidates"]), 2)
        self.assertEqual(self.mem.count(), 2)

    def test_forget_by_id(self):
        rid = self.mem.remember("একটা নোট", kind="note")["id"]
        self.assertTrue(self.mem.forget(rid)["ok"])
        self.assertEqual(self.mem.count(), 0)

    def test_delete_all_gate_and_undo(self):
        self.mem.remember("এক")
        self.mem.remember("দুই")
        blocked = self.mem.delete_all()  # unconfirmed
        self.assertFalse(blocked["ok"])
        self.assertEqual(self.mem.count(), 2)
        done = self.mem.delete_all(confirmed=True)
        self.assertTrue(done["ok"])
        self.assertEqual(self.mem.count(), 0)
        self.assertTrue(self.mem.undo_last_delete()["ok"])
        self.assertEqual(self.mem.count(), 2)

    def test_undo_with_nothing_deleted(self):
        self.assertFalse(self.mem.undo_last_delete()["ok"])

    # -- edit ----------------------------------------------------------
    def test_edit_memory_keeps_history(self):
        rid = self.mem.remember("আমার বোনের নাম রিয়া")["id"]
        r = self.mem.edit_memory(rid, "আমার বোনের নাম রিয়া আক্তার")
        self.assertTrue(r["ok"])
        self.assertIn("আক্তার", self.mem.recall("বোনের নাম")[0]["text"])
        self.assertEqual(self.mem.count(), 1)

    def test_edit_ambiguous_changes_nothing(self):
        self.mem.remember("কাল গণিত পরীক্ষা আছে")
        self.mem.remember("পরশু ইংরেজি পরীক্ষা আছে")
        r = self.mem.edit_memory("পরীক্ষা", "কোনো পরীক্ষা নেই")
        self.assertFalse(r["ok"])
        self.assertGreaterEqual(len(r["candidates"]), 2)
        texts = [m["text"] for m in self.mem.list_memories()]
        self.assertNotIn("কোনো পরীক্ষা নেই", texts)

    def test_edit_password_refused(self):
        rid = self.mem.remember("একটা নোট")["id"]
        r = self.mem.edit_memory(rid, f"password is {SECRET}")
        self.assertFalse(r["ok"])
        self.assertNotIn(SECRET, r["message"])

    # -- export / import ---------------------------------------------
    def test_export_import_roundtrip(self):
        self.mem.remember("আমার বোনের নাম রিয়া", kind="person")
        self.mem.remember("আমি চা পছন্দ করি", kind="preference")
        out = self.mem.export_backup(Path(self.tmp.name) / "backup.sqlite3")
        self.assertTrue(out["ok"])
        self.assertTrue(Path(out["path"]).exists())
        self.assertTrue(Path(out["json_path"]).exists())

        other = LongMemory(Path(self.tmp.name) / "other.sqlite3")
        try:
            imp = other.import_backup(out["path"])
            self.assertTrue(imp["ok"])
            self.assertEqual(imp["imported"], 2)
            self.assertIn("রিয়া", other.recall("বোনের নাম")[0]["text"])
            # Re-import dedups.
            again = other.import_backup(out["json_path"])
            self.assertEqual(again["imported"], 0)
        finally:
            other.close()

    # -- summarize -----------------------------------------------------
    def test_summarize_archives_not_deletes(self):
        for i in range(10):
            self.mem.remember(f"পুরনো তথ্য নম্বর {i} ঢাকা", kind="fact")
        r = self.mem.summarize_old(keep_recent=3)
        self.assertTrue(r["ok"])
        self.assertEqual(r["summarized"], 7)
        summaries = self.mem.list_memories(kind="summary")
        self.assertTrue(summaries)
        # 3 recent + summary record(s) remain active; originals archived
        # (still in DB, recallable at lower score, not hard-deleted).
        self.assertEqual(self.mem.count(), 3 + len(summaries))
        self.assertTrue(self.mem.recall("পুরনো তথ্য"))

    # -- auto_capture --------------------------------------------------
    def test_auto_capture_positives(self):
        self.assertTrue(self.mem.auto_capture("আমার নাম আরাফাত"))
        self.assertTrue(self.mem.auto_capture("আমি চা পছন্দ করি"))
        self.assertTrue(
            self.mem.auto_capture("আমার জন্মদিন ৫ মে"))
        self.assertTrue(
            self.mem.auto_capture("আমার বোনের নাম রিয়া"))
        self.assertTrue(
            self.mem.auto_capture("মনে রাখো কাল পরীক্ষা"))
        self.assertGreaterEqual(self.mem.count(), 5)

    def test_auto_capture_negatives(self):
        for text in ("হ্যালো, কেমন আছো?",
                     "তুমি কেমন আছো?",
                     "গান চালাও",
                     "আমি ভালো আছি",
                     f"আমার পাসওয়ার্ড হলো {SECRET}"):
            self.assertEqual(self.mem.auto_capture(text), [], text)
        self.assertEqual(self.mem.count(), 0)

    # -- command parsing / execution -----------------------------------
    def test_parse_commands(self):
        cases = [
            ("মনে রাখো আমার বোনের নাম রিয়া", "remember", False),
            ("মনে রেখো কাল পরীক্ষা", "remember", False),
            ("আমার বোনের নাম মনে আছে?", "recall", False),
            ("তোমার কী কী মনে আছে", "list", False),
            ("এটা ভুলে যাও: কাল পরীক্ষা", "forget", True),
            ("সব ভুলে যাও", "delete_all", True),
            ("মেমোরি ব্যাকআপ নাও", "export", False),
            ("মেমোরি বদলাও: পুরনো নাম -> নতুন নাম", "edit", True),
            ("ওটা বদলে রিয়া আক্তার রাখো", "edit", True),
            ("মেমোরি খুঁজো বোনের নাম", "search", False),
            ("সব মেমোরি ডিলিট করো", "delete_all", True),
            ("ফিরিয়ে আনো", "undo", False),
            ("undo", "undo", False),
        ]
        for text, action, consequential in cases:
            cmd = parse_memory_command(text)
            self.assertIsNotNone(cmd, text)
            self.assertEqual(cmd["action"], action, text)
            self.assertEqual(cmd["consequential"], consequential, text)
            self.assertTrue(cmd["description_bn"], text)
        cmd = parse_memory_command("মনে রাখো আমার বোনের নাম রিয়া")
        self.assertIn("রিয়া", cmd["text"])
        cmd = parse_memory_command("মেমোরি বদলাও: পুরনো -> নতুন")
        self.assertEqual(cmd["old_text"], "পুরনো")
        self.assertEqual(cmd["new_text"], "নতুন")
        self.assertIsNone(parse_memory_command("আজ আবহাওয়া কেমন"))
        self.assertIsNone(parse_memory_command(""))

    def test_execute_commands_and_gates(self):
        cmd = parse_memory_command("মনে রাখো আমার বোনের নাম রিয়া")
        self.assertTrue(
            execute_memory_command(cmd, memory=self.mem)["ok"])
        cmd = parse_memory_command("আমার বোনের নাম মনে আছে?")
        r = execute_memory_command(cmd, memory=self.mem)
        self.assertTrue(r["ok"])
        self.assertIn("রিয়া", r["message"])
        # forget is consequential: unconfirmed blocked, confirmed works
        cmd = parse_memory_command("এটা ভুলে যাও: আমার বোনের নাম রিয়া")
        blocked = execute_memory_command(cmd, memory=self.mem)
        self.assertFalse(blocked["ok"])
        self.assertEqual(self.mem.count(), 1)
        done = execute_memory_command(cmd, memory=self.mem,
                                      confirmed=True)
        self.assertTrue(done["ok"])
        self.assertEqual(self.mem.count(), 0)
        # undo via command
        cmd = parse_memory_command("ফিরিয়ে আনো")
        self.assertTrue(
            execute_memory_command(cmd, memory=self.mem)["ok"])
        self.assertEqual(self.mem.count(), 1)
        # delete_all gate via command
        cmd = parse_memory_command("সব মেমোরি ডিলিট করো")
        self.assertFalse(
            execute_memory_command(cmd, memory=self.mem)["ok"])
        self.assertEqual(self.mem.count(), 1)
        self.assertTrue(execute_memory_command(
            cmd, memory=self.mem, confirmed=True)["ok"])
        self.assertEqual(self.mem.count(), 0)
        # edit gate via command
        execute_memory_command(
            parse_memory_command("ফিরিয়ে আনো"), memory=self.mem)
        cmd = parse_memory_command(
            "মেমোরি বদলাও: আমার বোনের নাম রিয়া -> "
            "আমার বোনের নাম রিয়া আক্তার")
        self.assertFalse(
            execute_memory_command(cmd, memory=self.mem)["ok"])
        self.assertTrue(execute_memory_command(
            cmd, memory=self.mem, confirmed=True)["ok"])
        self.assertIn("আক্তার",
                      self.mem.recall("বোনের নাম")[0]["text"])
        # list / search / export
        r = execute_memory_command(
            parse_memory_command("তোমার কী কী মনে আছে"),
            memory=self.mem)
        self.assertTrue(r["ok"] and r["memories"])
        r = execute_memory_command(
            parse_memory_command("মেমোরি খুঁজো বোন"), memory=self.mem)
        self.assertTrue(r["ok"] and r["results"])


class MemoryWindowHelpersTest(unittest.TestCase):
    def test_format_line(self):
        line = format_memory_line(
            {"id": 3, "kind": "person", "text": "আমার বোনের নাম রিয়া"})
        self.assertIn("রিয়া", line)
        self.assertIn("3", line)

    def test_delete_all_confirmation(self):
        self.assertTrue(
            validate_delete_all_confirmation(DELETE_ALL_PHRASE))
        self.assertFalse(validate_delete_all_confirmation("হ্যাঁ"))
        self.assertFalse(validate_delete_all_confirmation(""))


if __name__ == "__main__":
    unittest.main()
