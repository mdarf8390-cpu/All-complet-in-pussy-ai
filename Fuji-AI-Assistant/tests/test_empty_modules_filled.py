"""Tests for the formerly-empty areas, now real modules:
api/, utils/, system/, skills/, plugins/plugins/.

Headless: no GUI/mic, no real network (weather/news/OpenAI/Ollama are
mocked or pointed at a dead port), no power actions, no email sent.
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
ROOT = Path(__file__).resolve().parent.parent


class UtilsTests(unittest.TestCase):
    def test_bengali_digits_both_ways(self):
        from utils.helpers import to_bengali_digits, to_english_digits
        self.assertEqual(to_bengali_digits(123), "১২৩")
        self.assertEqual(to_bengali_digits("50%"), "৫০%")
        self.assertEqual(to_english_digits("১২৩"), "123")
        self.assertEqual(to_english_digits(to_bengali_digits("2026")), "2026")

    def test_clamp_and_human_time(self):
        from utils.helpers import clamp, human_time_bn
        self.assertEqual(clamp(150, 0, 100), 100)
        self.assertEqual(clamp(-5, 0, 100), 0)
        self.assertEqual(clamp(50, 100, 0), 50)  # reversed bounds
        self.assertEqual(human_time_bn(45), "৪৫ সেকেন্ড")
        self.assertEqual(human_time_bn(300), "৫ মিনিট")
        self.assertEqual(human_time_bn(5400), "১ ঘণ্টা ৩০ মিনিট")

    def test_constants(self):
        from utils import constants
        self.assertIn("আয়েশা", constants.WAKE_WORDS)
        self.assertIn("happy", constants.EMOTIONS)
        self.assertTrue(str(constants.BASE_DIR).endswith(
            "Bangla_AI_Assistant_fixed"))

    def test_decorators(self):
        from utils.decorators import retry, safe_call, timing
        attempts = {"n": 0}

        @retry(times=3, delay=0)
        def flaky():
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise ValueError("boom")
            return "ok"

        self.assertEqual(flaky(), "ok")
        self.assertEqual(attempts["n"], 3)

        @retry(times=2, delay=0)
        def always_fails():
            raise ValueError("nope")

        with self.assertRaises(ValueError):
            always_fails()

        @safe_call(default=None)
        def broken():
            raise RuntimeError("x")

        self.assertIsNone(broken())

        @timing(log=False)
        def quick():
            return 42

        self.assertEqual(quick(), 42)
        self.assertGreaterEqual(quick.last_duration, 0)

    def test_timers(self):
        from utils.timers import CountdownTimer, Stopwatch, every
        fired = threading.Event()
        timer = CountdownTimer(0.05, on_finish=fired.set).start()
        self.assertTrue(fired.wait(2))
        self.assertTrue(timer.finished)

        cancelled = CountdownTimer(5, on_finish=fired.set).start()
        cancelled.cancel()
        self.assertLessEqual(cancelled.remaining(), 5)

        watch = Stopwatch().start()
        time.sleep(0.02)
        self.assertGreater(watch.elapsed(), 0)
        self.assertGreater(watch.stop(), 0)

        ticks = []
        job = every(0.02, lambda: ticks.append(1))
        time.sleep(0.09)
        job.stop()
        self.assertGreaterEqual(len(ticks), 2)


class CalculatorTests(unittest.TestCase):
    def test_bengali_and_english(self):
        from plugins.plugins.calculator_plugin import (
            CalculatorPlugin, evaluate, parse_command)
        plugin = CalculatorPlugin()
        self.assertIn("৫", plugin.handle("হিসাব করো ২+৩"))
        self.assertIn("৪০", plugin.handle("১০ গুণ ৪"))
        self.assertEqual(evaluate("(2+3)*4"), 20)
        self.assertEqual(evaluate("২**৩"), 8)
        self.assertEqual(parse_command("কেমন আছো"), None)
        self.assertFalse(plugin.can_handle("কেমন আছো"))

    def test_safe_no_eval(self):
        from plugins.plugins.calculator_plugin import evaluate
        with self.assertRaises(Exception):
            evaluate("__import__('os').system('echo hi')")
        with self.assertRaises(ZeroDivisionError):
            evaluate("1/0")


class CalendarTests(unittest.TestCase):
    def test_bengali_date_time(self):
        from plugins.plugins.calendar_plugin import (
            CalendarPlugin, now_bn, today_bn)
        fixed = datetime(2026, 12, 28, 14, 10)  # a Monday
        self.assertEqual(today_bn(fixed), "আজ সোমবার, ২৮ ডিসেম্বর ২০২৬।")
        self.assertEqual(now_bn(fixed), "এখন দুপুর ২:১০টা।")
        plugin = CalendarPlugin()
        self.assertTrue(plugin.can_handle("আজ কত তারিখ?"))
        self.assertTrue(plugin.can_handle("এখন কয়টা বাজে?"))
        self.assertFalse(plugin.can_handle("গান চালাও"))


class OtherPluginTests(unittest.TestCase):
    def test_translator_wordmap_and_clear_failure(self):
        from plugins.plugins.translator_plugin import TranslatorPlugin, translate
        self.assertEqual(translate("ধন্যবাদ")["text"], "thank you")
        self.assertEqual(translate("hello")["text"], "হ্যালো")
        unknown = translate("কোয়ান্টাম পদার্থবিদ্যার জটিল তত্ত্ব ব্যাখ্যা")
        if unknown["ok"]:  # argos-translate installed: real translation
            self.assertTrue(unknown["text"])
        else:
            self.assertIn("argos-translate", unknown["message_bn"])
        self.assertEqual(TranslatorPlugin().handle("অনুবাদ করো ধন্যবাদ"),
                         "thank you")

    def test_weather_offline_graceful(self):
        from plugins.plugins import weather_plugin
        with mock.patch.object(weather_plugin, "_get_json", return_value=None):
            result = weather_plugin.get_weather()
            self.assertFalse(result["ok"])
            self.assertIn("ইন্টারনেট", weather_plugin.weather_bn())

    def test_weather_parses_open_meteo_shape(self):
        from plugins.plugins import weather_plugin
        payload = {"current": {"temperature_2m": 25.4,
                               "relative_humidity_2m": 60,
                               "weather_code": 2, "wind_speed_10m": 8.0}}
        with mock.patch.object(weather_plugin, "_get_json",
                               return_value=payload):
            text = weather_plugin.weather_bn()
        self.assertIn("ঢাকা", text)
        self.assertIn("২৫", text)
        self.assertIn("আংশিক মেঘলা", text)

    def test_news_rss_parse_and_offline(self):
        from plugins.plugins.news_plugin import fetch_news, parse_rss
        xml = ("<rss><channel>"
               "<item><title>প্রথম খবর</title><link>https://x/1</link></item>"
               "<item><title>দ্বিতীয় খবর</title><link>https://x/2</link></item>"
               "</channel></rss>")
        items = parse_rss(xml)
        self.assertEqual([i["title"] for i in items],
                         ["প্রথম খবর", "দ্বিতীয় খবর"])
        self.assertEqual(parse_rss("not xml"), [])
        with mock.patch("urllib.request.urlopen",
                        side_effect=OSError("offline")):
            self.assertFalse(fetch_news()["ok"])

    def test_email_draft_and_send_blocked_without_confirm(self):
        from plugins.plugins.email_plugin import create_draft, send_email
        draft = create_draft("a@b.com", "হ্যালো", "কেমন আছো?")
        self.assertEqual(draft["status"], "draft")
        blocked = send_email(draft=draft)  # no confirm callback
        self.assertFalse(blocked["ok"])
        self.assertTrue(blocked["blocked"])
        declined = send_email(draft=draft,
                              confirm_callback=lambda _d: False)
        self.assertTrue(declined["blocked"])
        # Confirmed but no SMTP env -> still blocked, nothing sent.
        with mock.patch.dict(os.environ, {}, clear=True):
            no_smtp = send_email(draft=draft,
                                 confirm_callback=lambda _d: True)
        self.assertTrue(no_smtp["blocked"])
        self.assertIn("SMTP", no_smtp["message"])

    def test_plugin_router(self):
        from plugins.plugins import PLUGINS, route
        self.assertEqual(len(PLUGINS), 6)
        self.assertIn("৫", route("হিসাব করো ২+৩"))
        self.assertIsNone(route("কেমন আছো"))


class SkillsTests(unittest.TestCase):
    def test_json_catalogue_valid_and_in_sync(self):
        from skills.registry import _BUILTIN, list_skills
        names = set()
        for category in ("apps", "browser", "files", "media", "system"):
            entries = json.loads(
                (ROOT / "skills" / f"{category}.json").read_text(
                    encoding="utf-8"))
            self.assertTrue(entries)
            for entry in entries:
                for field in ("name", "description_bn", "examples", "action"):
                    self.assertIn(field, entry)
                names.add(entry["name"])
        self.assertEqual(names, set(_BUILTIN))
        self.assertEqual(len(list_skills()), len(_BUILTIN))
        self.assertTrue(all(s["category"] == "apps"
                            for s in list_skills("apps")))

    def test_run_skill_delegates_to_engine(self):
        from skills.registry import run_skill
        calls = []

        class FakeEngine:
            def execute(self, command):
                calls.append(command)
                return {"ok": True, "message": "done"}

            def execute_tasks(self, actions, confirm_callback=None):
                calls.extend(actions)
                return [{"ok": True, "message": "done"}]

        result = run_skill("search_youtube", query="লোফি গান",
                           engine=FakeEngine())
        self.assertTrue(result["ok"])
        self.assertEqual(calls[0], {"action": "search", "app": "youtube",
                                    "query": "লোফি গান"})
        self.assertFalse(run_skill("no_such_skill")["ok"])

    def test_run_skill_file_handler_and_delete_blocked(self):
        from skills.registry import run_skill
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "a.txt").write_text("hi", encoding="utf-8")
            listed = run_skill("list_files", folder=tmp)
            self.assertTrue(listed["ok"])
            self.assertEqual(len(listed["result"]), 1)
            blocked = run_skill("delete_file",
                                path=str(Path(tmp, "a.txt")))
            self.assertFalse(blocked["ok"])
            self.assertTrue(Path(tmp, "a.txt").exists())


class ApiTests(unittest.TestCase):
    def test_openai_no_key_bengali_message(self):
        from api.openai_api import OpenAIAPI
        client = OpenAIAPI(api_key="")
        self.assertFalse(client.is_configured)
        result = client.chat("হ্যালো")
        self.assertFalse(result["ok"])
        self.assertIn("OPENAI_API_KEY", result["message_bn"])

    def test_ollama_unreachable_graceful(self):
        from api.ollama_api import OllamaAPI
        client = OllamaAPI(base_url="http://127.0.0.1:9", timeout=1)
        self.assertFalse(client.tags()["ok"])
        self.assertEqual(client.tags()["models"], [])
        chat = client.chat("হ্যালো")
        self.assertFalse(chat["ok"])
        self.assertIn("Ollama", chat["message_bn"])

    def test_local_api_logic_without_port(self):
        from api.local_api import handle_chat, handle_health
        self.assertEqual(handle_health()["ok"], True)

        class FakeAssistant:
            def process(self, text):
                return {"reply": f"শুনলাম: {text}", "intent": "chat",
                        "emotion": "happy", "actions": []}

        status, payload = handle_chat({"text": "হ্যালো"},
                                      assistant=FakeAssistant())
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertIn("হ্যালো", payload["reply"])
        self.assertEqual(handle_chat({}, assistant=FakeAssistant())[0], 400)
        self.assertEqual(handle_chat("nope")[0], 400)

    def test_local_api_ephemeral_port(self):
        from api.local_api import create_server

        class FakeAssistant:
            def process(self, text):
                return {"reply": "ঠিক আছে", "intent": "chat",
                        "emotion": "happy", "actions": []}

        server = create_server(host="127.0.0.1", port=0,
                               assistant=FakeAssistant())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/health", timeout=5) as resp:
                self.assertEqual(json.loads(resp.read())["ok"], True)
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/chat",
                data=json.dumps({"text": "হ্যালো"}).encode("utf-8"),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=5) as resp:
                payload = json.loads(resp.read())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["reply"], "ঠিক আছে")
        finally:
            server.shutdown()
            server.server_close()


class SystemTests(unittest.TestCase):
    def test_modules_import_and_graceful_returns(self):
        from system import activity, brightness, process, volume, wifi
        self.assertIn(volume.get_volume(), [None] + list(range(101)))
        self.assertIn(brightness.get_brightness(), [None] + list(range(101)))
        self.assertTrue(wifi.current_ssid() is None
                        or isinstance(wifi.current_ssid(), str))
        self.assertTrue(activity.idle_seconds() is None
                        or activity.idle_seconds() >= 0)
        processes = process.list_processes()
        self.assertTrue(processes)
        self.assertIn("pid", processes[0])
        self.assertIn("name", processes[0])
        self.assertLessEqual(len(process.top_processes(3)), 3)
        # Bad input must not raise.
        self.assertFalse(volume.set_volume("abc"))
        self.assertFalse(brightness.set_brightness(None))

    def test_pc_control_shutdown_blocked_without_confirm(self):
        from system import pc_control
        for action in (pc_control.shutdown, pc_control.restart,
                       pc_control.sleep):
            result = action()  # no confirm callback
            self.assertFalse(result["ok"])
            self.assertTrue(result["blocked"])
            declined = action(confirm_callback=lambda _d: False)
            self.assertTrue(declined["blocked"])

    def test_startup_toggle_in_temp_dir(self):
        from system import startup
        if not sys.platform.startswith("linux"):
            self.skipTest("desktop-file path is Linux-only")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(startup.is_enabled(autostart_dir=tmp))
            self.assertTrue(startup.enable(autostart_dir=tmp))
            self.assertTrue(startup.is_enabled(autostart_dir=tmp))
            self.assertTrue(startup.disable(autostart_dir=tmp))
            self.assertFalse(startup.is_enabled(autostart_dir=tmp))

    def test_reminder_wrapper_delegates_to_core(self):
        from system import reminder
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "reminders.db")
            rid = reminder.add_in("ওষুধ খাওয়া", 3600, db_path=db)
            self.assertIsInstance(rid, int)
            pending = reminder.list_reminders(db_path=db)
            self.assertEqual(len(pending), 1)
            self.assertIn("ওষুধ", reminder.list_reminders_text(db_path=db))
            self.assertTrue(reminder.cancel_reminder(rid, db_path=db))
            self.assertEqual(reminder.list_reminders(db_path=db), [])


class NoEmptyFilesTests(unittest.TestCase):
    def test_no_zero_byte_files_in_filled_scope(self):
        for folder in ("api", "utils", "system", "skills",
                       "plugins/plugins"):
            for path in (ROOT / folder).rglob("*"):
                if path.is_file() and "__pycache__" not in path.parts:
                    self.assertGreater(path.stat().st_size, 0, str(path))


if __name__ == "__main__":
    unittest.main()
