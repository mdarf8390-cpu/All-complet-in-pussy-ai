"""Tests for core.task_queue — multitasking background tasks + barge-in.

No GUI/mic/network. Deterministic: threading.Events gate the slow tasks,
short sleeps only for "must NOT have happened yet" assertions.
Run:  python -m pytest tests/test_task_queue.py   (or unittest).
"""
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.task_queue import (  # noqa: E402
    BargeIn,
    TaskCancelled,
    TaskManager,
    parse_task_command,
)


class FakeTTS:
    def __init__(self):
        self.stop_calls = 0

    def stop(self):
        self.stop_calls += 1


class TaskManagerTestCase(unittest.TestCase):
    def setUp(self):
        self.completed = []
        self.completed_event = threading.Event()

        def on_complete(task):
            self.completed.append(task)
            self.completed_event.set()

        self.on_complete = on_complete
        self.managers = []

    def make_manager(self, max_workers=2, on_complete=True):
        manager = TaskManager(
            on_complete=self.on_complete if on_complete else None,
            max_workers=max_workers,
        )
        self.managers.append(manager)
        return manager

    def tearDown(self):
        for manager in self.managers:
            manager.shutdown()


class TestBasicExecution(TaskManagerTestCase):
    def test_quick_task_completes_with_result_and_callback(self):
        manager = self.make_manager()
        task_id = manager.submit("যোগফল বের করা", lambda a, b: a + b, 20, 22)
        status = manager.wait(task_id, timeout=5)
        self.assertEqual(status["state"], "done")
        self.assertEqual(status["result"], 42)
        self.assertEqual(status["progress"], 100)
        self.assertEqual(status["name"], "যোগফল বের করা")
        self.assertIsNotNone(status["started"])
        self.assertIsNotNone(status["finished"])
        self.assertGreaterEqual(status["finished"], status["started"])
        self.assertTrue(self.completed_event.wait(5))
        self.assertEqual(len(self.completed), 1)
        self.assertEqual(self.completed[0]["id"], task_id)
        self.assertEqual(self.completed[0]["state"], "done")
        self.assertEqual(self.completed[0]["result"], 42)

    def test_plain_function_without_progress_param_is_called_plainly(self):
        manager = self.make_manager()
        task_id = manager.submit("সাধারণ কাজ", lambda x=1: x * 3, x=7)
        self.assertEqual(manager.wait(task_id, timeout=5)["result"], 21)

    def test_failed_task_reports_error_and_fires_callback(self):
        manager = self.make_manager()

        def boom():
            raise ValueError("কিছু একটা ভুল হয়েছে")

        task_id = manager.submit("ব্যর্থ কাজ", boom)
        status = manager.wait(task_id, timeout=5)
        self.assertEqual(status["state"], "failed")
        self.assertIn("ValueError", status["error"])
        self.assertIn("কিছু একটা ভুল হয়েছে", status["error"])
        self.assertTrue(self.completed_event.wait(5))
        self.assertEqual(self.completed[0]["state"], "failed")

    def test_status_single_list_and_unknown(self):
        manager = self.make_manager()
        first = manager.submit("প্রথম কাজ", lambda: 1)
        second = manager.submit("দ্বিতীয় কাজ", lambda: 2)
        manager.wait(first, timeout=5)
        manager.wait(second, timeout=5)
        all_tasks = manager.status()
        self.assertEqual([t["id"] for t in all_tasks], [first, second])
        self.assertEqual(manager.status(first)["name"], "প্রথম কাজ")
        self.assertIsNone(manager.status(9999))
        self.assertIsNone(manager.wait(9999, timeout=0.1))
        for key in ("id", "name", "state", "progress", "note",
                    "result", "error", "started", "finished"):
            self.assertIn(key, all_tasks[0])


class TestMultitasking(TaskManagerTestCase):
    def test_conversation_stays_responsive_while_slow_task_runs(self):
        manager = self.make_manager(max_workers=2)
        release = threading.Event()
        slow_started = threading.Event()

        def slow(report_progress):
            slow_started.set()
            report_progress(10, "ভাবছি")
            release.wait(5)
            report_progress(90, "প্রায় শেষ")
            return "ধীর উত্তর"

        slow_id = manager.submit("গভীর ভাবনা", slow)
        self.assertTrue(slow_started.wait(5))

        # Meanwhile Arafat asks another question: status and a quick task
        # must answer immediately, without waiting for the slow one.
        started_at = time.monotonic()
        status = manager.status(slow_id)
        self.assertLess(time.monotonic() - started_at, 1.0)
        self.assertEqual(status["state"], "running")
        self.assertEqual(status["progress"], 10)
        self.assertEqual(status["note"], "ভাবছি")

        quick_id = manager.submit("ছোট প্রশ্নের উত্তর", lambda: "ঢাকা")
        quick = manager.wait(quick_id, timeout=5)
        self.assertEqual(quick["state"], "done")
        self.assertEqual(quick["result"], "ঢাকা")
        # Slow task is still running in the background.
        self.assertEqual(manager.status(slow_id)["state"], "running")

        release.set()
        slow_status = manager.wait(slow_id, timeout=5)
        self.assertEqual(slow_status["state"], "done")
        self.assertEqual(slow_status["result"], "ধীর উত্তর")

    def test_progress_reporting_mid_task(self):
        manager = self.make_manager()
        reported = threading.Event()
        release = threading.Event()

        def work(report_progress):
            report_progress(40, "অর্ধেকের কাছাকাছি")
            reported.set()
            release.wait(5)
            report_progress(100)
            return "শেষ"

        task_id = manager.submit("রিপোর্ট তৈরি", work)
        self.assertTrue(reported.wait(5))
        status = manager.status(task_id)
        self.assertEqual(status["progress"], 40)
        self.assertEqual(status["note"], "অর্ধেকের কাছাকাছি")
        release.set()
        self.assertEqual(manager.wait(task_id, timeout=5)["progress"], 100)

    def test_multiple_tasks_queue_in_order(self):
        manager = self.make_manager(max_workers=1)
        gate = threading.Event()
        order = []

        def make_job(n):
            def job():
                if n == 1:
                    gate.wait(5)  # hold the single worker
                order.append(n)
                return n
            return job

        ids = [manager.submit(f"কাজ {n}", make_job(n)) for n in (1, 2, 3)]
        # Workers busy: later tasks sit in the queue.
        deadline = time.monotonic() + 5
        while manager.status(ids[0])["state"] != "running":
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.005)
        self.assertEqual(manager.status(ids[1])["state"], "queued")
        self.assertEqual(manager.status(ids[2])["state"], "queued")
        gate.set()
        for task_id in ids:
            self.assertEqual(manager.wait(task_id, timeout=5)["state"], "done")
        self.assertEqual(order, [1, 2, 3])
        self.assertEqual(len(self.completed), 3)


class TestCancelAndPause(TaskManagerTestCase):
    def test_cancel_queued_task_never_runs(self):
        manager = self.make_manager(max_workers=1)
        gate = threading.Event()
        ran = []
        first = manager.submit("প্রথম কাজ", lambda: gate.wait(5))
        second = manager.submit("দ্বিতীয় কাজ", lambda: ran.append(True))
        deadline = time.monotonic() + 5
        while manager.status(first)["state"] != "running":
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.005)

        result = manager.cancel(second)
        self.assertTrue(result["ok"])
        self.assertIn("বাতিল", result["message"])
        self.assertEqual(manager.status(second)["state"], "cancelled")
        gate.set()
        manager.wait(first, timeout=5)
        time.sleep(0.1)
        self.assertEqual(ran, [])
        # Callback fired for the cancelled task too.
        self.assertIn("cancelled", [t["state"] for t in self.completed])

    def test_cooperative_cancel_running_task(self):
        manager = self.make_manager()
        started = threading.Event()

        def loop(report_progress):
            started.set()
            for i in range(1000):
                report_progress(min(i, 99), "চলছে")  # raises when cancelled
                time.sleep(0.005)
            return "শেষ হওয়ার কথা নয়"

        task_id = manager.submit("লম্বা কাজ", loop)
        self.assertTrue(started.wait(5))
        result = manager.cancel(task_id)
        self.assertTrue(result["ok"])
        status = manager.wait(task_id, timeout=5)
        self.assertEqual(status["state"], "cancelled")
        self.assertIsNone(status["result"])
        self.assertTrue(manager.is_cancelled(task_id))

    def test_cancel_defaults_to_latest_active_and_rejects_finished(self):
        manager = self.make_manager()
        done_id = manager.submit("শেষ কাজ", lambda: 1)
        manager.wait(done_id, timeout=5)
        self.assertFalse(manager.cancel(done_id)["ok"])
        self.assertFalse(manager.cancel(9999)["ok"])
        self.assertFalse(manager.cancel()["ok"])  # nothing active

        gate = threading.Event()
        running_id = manager.submit("চলমান কাজ", lambda: gate.wait(5))
        deadline = time.monotonic() + 5
        while manager.status(running_id)["state"] != "running":
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.005)
        self.assertTrue(manager.cancel()["ok"])  # latest active
        gate.set()
        self.assertEqual(manager.wait(running_id, timeout=5)["state"],
                         "cancelled")

    def test_pause_and_resume_queued_task(self):
        manager = self.make_manager(max_workers=1)
        gate = threading.Event()
        ran = threading.Event()
        first = manager.submit("প্রথম কাজ", lambda: gate.wait(5))
        second = manager.submit("দ্বিতীয় কাজ", lambda: ran.set())
        deadline = time.monotonic() + 5
        while manager.status(first)["state"] != "running":
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.005)

        self.assertTrue(manager.pause(second)["ok"])
        self.assertEqual(manager.status(second)["state"], "paused")
        self.assertFalse(manager.pause(second)["ok"])  # already paused
        gate.set()
        manager.wait(first, timeout=5)
        # Held in the queue even though the worker is now free.
        self.assertFalse(ran.wait(0.2))
        self.assertEqual(manager.status(second)["state"], "paused")

        self.assertTrue(manager.resume(second)["ok"])
        self.assertTrue(ran.wait(5))
        self.assertEqual(manager.wait(second, timeout=5)["state"], "done")
        self.assertFalse(manager.resume(second)["ok"])  # no longer paused

    def test_pause_and_resume_running_task_cooperatively(self):
        manager = self.make_manager()
        reached = threading.Event()
        proceed = threading.Event()
        finished = threading.Event()

        def work(wait_if_paused):
            reached.set()
            proceed.wait(5)
            wait_if_paused()  # blocks here while paused
            finished.set()
            return "হয়ে গেছে"

        task_id = manager.submit("থামানো যায় এমন কাজ", work)
        self.assertTrue(reached.wait(5))
        self.assertTrue(manager.pause(task_id)["ok"])
        self.assertEqual(manager.status(task_id)["state"], "paused")
        proceed.set()
        self.assertFalse(finished.wait(0.2))  # held by wait_if_paused
        self.assertTrue(manager.resume(task_id)["ok"])
        status = manager.wait(task_id, timeout=5)
        self.assertEqual(status["state"], "done")
        self.assertEqual(status["result"], "হয়ে গেছে")

    def test_cancel_while_paused_wakes_and_cancels(self):
        manager = self.make_manager()
        reached = threading.Event()
        proceed = threading.Event()

        def work(wait_if_paused):
            reached.set()
            proceed.wait(5)
            wait_if_paused()
            return "হওয়ার কথা নয়"

        task_id = manager.submit("থামিয়ে বাতিল", work)
        self.assertTrue(reached.wait(5))
        manager.pause(task_id)
        proceed.set()
        time.sleep(0.1)  # let it settle into wait_if_paused
        self.assertTrue(manager.cancel(task_id)["ok"])
        self.assertEqual(manager.wait(task_id, timeout=5)["state"],
                         "cancelled")

    def test_task_can_poll_is_cancelled(self):
        manager = self.make_manager()
        started = threading.Event()

        def work(is_cancelled):
            started.set()
            deadline = time.monotonic() + 5
            while not is_cancelled() and time.monotonic() < deadline:
                time.sleep(0.005)
            if is_cancelled():
                raise TaskCancelled()
            return "শেষ"

        task_id = manager.submit("খেয়াল রাখা কাজ", work)
        self.assertTrue(started.wait(5))
        manager.cancel(task_id)
        self.assertEqual(manager.wait(task_id, timeout=5)["state"],
                         "cancelled")


class TestStatusTextBn(TaskManagerTestCase):
    def test_empty_manager(self):
        manager = self.make_manager()
        self.assertEqual(manager.status_text_bn(), "এখন কোনো কাজ চলছে না।")

    def test_summary_names_states_and_progress_in_bengali(self):
        manager = self.make_manager(max_workers=2)
        gate = threading.Event()
        reported = threading.Event()

        def slow(report_progress):
            report_progress(50, "মাঝপথে")
            reported.set()
            gate.wait(5)
            return "শেষ"

        manager.submit("রিপোর্ট তৈরি", slow)
        done_id = manager.submit("ছোট কাজ", lambda: 1)
        manager.wait(done_id, timeout=5)
        self.assertTrue(reported.wait(5))
        text = manager.status_text_bn()
        self.assertIn("রিপোর্ট তৈরি", text)
        self.assertIn("চলছে", text)
        self.assertIn("৫০ শতাংশ", text)  # Bengali digits for speech
        self.assertIn("মাঝপথে", text)
        self.assertIn("ছোট কাজ", text)
        self.assertIn("শেষ হয়েছে", text)
        gate.set()


class TestParseTaskCommand(unittest.TestCase):
    def test_status_commands(self):
        for text in ("কাজটা কতদূর", "কাজটা কতদূর?", "কী কী কাজ চলছে",
                     "কি কি কাজ চলছে", "কাজের অবস্থা কী", "কতদূর হলো",
                     "kajta kotodur"):
            parsed = parse_task_command(text)
            self.assertIsNotNone(parsed, text)
            self.assertEqual(parsed["action"], "status", text)

    def test_cancel_commands(self):
        for text in ("কাজটা বাতিল করো", "কাজটা বন্ধ করো",
                     "কাজটা থামিয়ে দাও", "বাতিল করো"):
            parsed = parse_task_command(text)
            self.assertIsNotNone(parsed, text)
            self.assertEqual(parsed["action"], "cancel", text)

    def test_pause_and_resume_commands(self):
        for text in ("কাজটা থামিয়ে রাখো", "থামিয়ে রাখো", "কাজটা পজ করো"):
            self.assertEqual(parse_task_command(text)["action"], "pause",
                             text)
        for text in ("আবার শুরু করো", "কাজটা আবার চালু করো",
                     "চালিয়ে যাও", "abar shuru koro"):
            self.assertEqual(parse_task_command(text)["action"], "resume",
                             text)

    def test_background_commands_extract_description(self):
        parsed = parse_task_command("পেছনে কাজটা করো: রিপোর্ট বানাও")
        self.assertEqual(parsed["action"], "background")
        self.assertEqual(parsed["description_bn"], "রিপোর্ট বানাও")

        parsed = parse_task_command("ব্যাকগ্রাউন্ডে গান ডাউনলোড করো")
        self.assertEqual(parsed["action"], "background")
        self.assertEqual(parsed["description_bn"], "গান ডাউনলোড করো")

        parsed = parse_task_command("পেছনে ছবিটা এডিট করে রাখো")
        self.assertEqual(parsed["action"], "background")
        self.assertEqual(parsed["description_bn"], "ছবিটা এডিট করে রাখো")

    def test_non_task_commands_return_none(self):
        for text in ("আজ আবহাওয়া কেমন", "গান চালাও", "গান বন্ধ করো",
                      "ঢাকা কতদূর", "আবার গান চালাও", "পেছনের গল্পটা বলো",
                      "", "   ", None):
            self.assertIsNone(parse_task_command(text), repr(text))


class TestBargeIn(unittest.TestCase):
    def test_no_interrupt_when_not_speaking(self):
        barge = BargeIn()
        tts = FakeTTS()
        self.assertFalse(barge.is_speaking)
        self.assertFalse(barge.should_interrupt("শোনো, একটা কথা"))
        self.assertFalse(barge.handle_utterance("শোনো", tts))
        self.assertEqual(tts.stop_calls, 0)

    def test_any_utterance_while_speaking_interrupts(self):
        barge = BargeIn()
        tts = FakeTTS()
        barge.note_speech_started()
        self.assertTrue(barge.is_speaking)
        self.assertTrue(barge.should_interrupt("থামো, আগে এটা শোনো"))
        self.assertFalse(barge.should_interrupt(""))
        self.assertFalse(barge.should_interrupt("   "))
        self.assertFalse(barge.should_interrupt(None))

        self.assertTrue(barge.interrupt(tts))
        self.assertEqual(tts.stop_calls, 1)
        self.assertFalse(barge.is_speaking)
        self.assertFalse(barge.should_interrupt("আবার বলছি"))

    def test_handle_utterance_one_liner(self):
        barge = BargeIn()
        tts = FakeTTS()
        barge.note_speech_started()
        self.assertTrue(barge.handle_utterance("একটা প্রশ্ন আছে", tts))
        self.assertEqual(tts.stop_calls, 1)

    def test_interrupt_without_usable_tts_is_safe(self):
        barge = BargeIn()
        barge.note_speech_started()
        self.assertFalse(barge.interrupt(None))
        self.assertFalse(barge.is_speaking)

        barge.note_speech_started()
        self.assertFalse(barge.interrupt(object()))  # no stop()
        self.assertFalse(barge.is_speaking)

        class BrokenTTS:
            def stop(self):
                raise RuntimeError("audio device gone")

        barge.note_speech_started()
        self.assertFalse(barge.interrupt(BrokenTTS()))
        self.assertFalse(barge.is_speaking)

    def test_note_speech_finished_clears_flag(self):
        barge = BargeIn()
        barge.note_speech_started()
        barge.note_speech_finished()
        self.assertFalse(barge.should_interrupt("হ্যালো"))


if __name__ == "__main__":
    unittest.main()
