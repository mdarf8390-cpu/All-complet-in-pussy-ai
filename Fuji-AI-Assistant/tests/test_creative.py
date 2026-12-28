"""Tests for creative/ (photo, video, documents, design, code help).

Headless: outputs go to a temp AYESHA_OUTPUT_DIR, opening files is
disabled, and missing optional tools (rembg, ffmpeg, python-docx,
openpyxl, python-pptx) are simulated to prove graceful Bengali fallbacks.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_TMP = tempfile.mkdtemp(prefix="ayesha_creative_test_")
os.environ["AYESHA_OUTPUT_DIR"] = _TMP
os.environ["AYESHA_NO_OPEN"] = "1"

from PIL import Image, ImageDraw

import creative
from creative import (code_help, design, documents, execute_creative_command,
                      parse_creative_command, photo_edit, video_edit)


def make_sample_image(name="sample.png", size=(400, 300)):
    path = Path(_TMP) / name
    image = Image.new("RGB", size, (70, 130, 200))
    draw = ImageDraw.Draw(image)
    draw.ellipse([120, 60, 280, 240], fill=(240, 200, 90))
    draw.rectangle([0, 240, 400, 300], fill=(40, 160, 90))
    image.save(path)
    return str(path)


class PhotoEditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.photo = make_sample_image()

    def assertOkFile(self, result):
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["message"])
        self.assertTrue(Path(result["output_path"]).is_file(), result)
        self.assertGreater(Path(result["output_path"]).stat().st_size, 0)
        return result["output_path"]

    def test_crop_with_box(self):
        out = self.assertOkFile(
            photo_edit.crop_image(self.photo, box=(50, 40, 250, 190)))
        self.assertEqual(Image.open(out).size, (200, 150))

    def test_crop_center_square_default(self):
        out = self.assertOkFile(photo_edit.crop_image(self.photo))
        self.assertEqual(Image.open(out).size, (300, 300))

    def test_crop_bad_box(self):
        self.assertFalse(
            photo_edit.crop_image(self.photo, box=(999, 999, 1200, 1200))["ok"])

    def test_resize_keeps_aspect(self):
        out = self.assertOkFile(photo_edit.resize_image(self.photo, 200))
        self.assertEqual(Image.open(out).size, (200, 150))

    def test_resize_explicit_height(self):
        out = self.assertOkFile(photo_edit.resize_image(self.photo, 100, 100))
        self.assertEqual(Image.open(out).size, (100, 100))

    def test_all_filters(self):
        for name in photo_edit.FILTERS:
            with self.subTest(filter=name):
                out = self.assertOkFile(photo_edit.apply_filter(self.photo, name))
                self.assertEqual(Image.open(out).size, (400, 300))

    def test_grayscale_pixels_are_gray(self):
        out = self.assertOkFile(photo_edit.apply_filter(self.photo, "grayscale"))
        r, g, b = Image.open(out).convert("RGB").getpixel((200, 150))
        self.assertEqual((r, g), (g, b))

    def test_unknown_filter(self):
        result = photo_edit.apply_filter(self.photo, "sparkle-magic")
        self.assertFalse(result["ok"])
        self.assertIn("grayscale", result["message"])

    def test_add_bangla_text(self):
        for position in ("bottom", "top", "center"):
            with self.subTest(position=position):
                out = self.assertOkFile(photo_edit.add_text(
                    self.photo, "ঈদ মোবারক 🌙", position=position, size=40))
                self.assertEqual(Image.open(out).size, (400, 300))

    def test_blur_background(self):
        self.assertOkFile(photo_edit.blur_background(self.photo))

    def test_missing_photo(self):
        for result in (photo_edit.crop_image("/nope/nothing.png"),
                       photo_edit.apply_filter(None, "blur"),
                       photo_edit.add_text("", "হ্যালো")):
            self.assertFalse(result["ok"])
            self.assertIsNone(result["output_path"])

    def test_remove_background_without_rembg_is_graceful(self):
        with mock.patch.dict(sys.modules, {"rembg": None}):
            result = photo_edit.remove_background(self.photo)
        self.assertFalse(result["ok"])
        self.assertIn("pip install rembg", result["message"])


class DesignTests(unittest.TestCase):
    def assertRender(self, result, size):
        self.assertTrue(result["ok"], result)
        path = Path(result["output_path"])
        self.assertTrue(path.is_file())
        self.assertGreater(path.stat().st_size, 5000)
        self.assertEqual(Image.open(path).size, size)

    def test_poster_all_templates(self):
        for template in design.TEMPLATES:
            with self.subTest(template=template):
                self.assertRender(
                    design.make_poster("ঈদ মোবারক", "সবার জন্য শুভেচ্ছা",
                                       template=template),
                    (1080, 1350))

    def test_poster_long_title_wraps(self):
        self.assertRender(
            design.make_poster("বাংলাদেশের বিজয় দিবস উপলক্ষে বিশেষ অনুষ্ঠান"),
            (1080, 1350))

    def test_banner(self):
        self.assertRender(design.make_banner("স্বাগতম আমাদের পেজে"),
                          (1500, 500))

    def test_thumbnail(self):
        self.assertRender(design.make_thumbnail("আমার নতুন ভিডিও!"),
                          (1280, 720))


class DocumentTests(unittest.TestCase):
    def test_txt_and_md_always_work(self):
        for fmt, ext in (("txt", ".txt"), ("md", ".md")):
            result = documents.write_document("আমার লেখা", "প্রথম লাইন।", fmt=fmt)
            self.assertTrue(result["ok"], result)
            self.assertTrue(result["output_path"].endswith(ext))
            self.assertIn("প্রথম লাইন",
                          Path(result["output_path"]).read_text(encoding="utf-8"))

    def test_docx_missing_falls_back_to_txt(self):
        with mock.patch.dict(sys.modules, {"docx": None}):
            result = documents.write_document("রিপোর্ট", "বিষয়বস্তু", fmt="docx")
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["output_path"].endswith(".txt"))
        self.assertIn("python-docx", result["message"])

    def test_csv_spreadsheet(self):
        result = documents.make_spreadsheet(
            "হিসাব", [["নাম", "টাকা"], ["রহিম", 500], ["করিম", 300]], fmt="csv")
        self.assertTrue(result["ok"], result)
        content = Path(result["output_path"]).read_text(encoding="utf-8-sig")
        self.assertIn("রহিম,500", content)

    def test_xlsx_missing_falls_back_to_csv(self):
        with mock.patch.dict(sys.modules, {"openpyxl": None}):
            result = documents.make_spreadsheet("হিসাব", [["ক", 1]], fmt="xlsx")
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["output_path"].endswith(".csv"))
        self.assertIn("openpyxl", result["message"])

    def test_presentation_missing_pptx_gives_outline(self):
        with mock.patch.dict(sys.modules, {"pptx": None}):
            result = documents.make_presentation(
                "আমার কথা", [("ভূমিকা", ["এক", "দুই"]), ("শেষ", ["ধন্যবাদ"])])
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["output_path"].endswith(".txt"))
        self.assertIn("python-pptx", result["message"])
        outline = Path(result["output_path"]).read_text(encoding="utf-8")
        self.assertIn("ভূমিকা", outline)
        self.assertIn("ধন্যবাদ", outline)

    def test_write_letter(self):
        result = documents.write_letter(
            "প্রধান শিক্ষক, ঢাকা", "ছুটির আবেদন",
            "আমি তিন দিনের ছুটি চাই।", fmt="txt")
        self.assertTrue(result["ok"], result)
        content = Path(result["output_path"]).read_text(encoding="utf-8")
        self.assertIn("প্রধান শিক্ষক", content)
        self.assertIn("বিষয়: ছুটির আবেদন", content)
        self.assertIn("তিন দিনের ছুটি", content)


class VideoCmdBuilderTests(unittest.TestCase):
    def test_trim_cmd(self):
        cmd = video_edit.build_trim_cmd("ffmpeg", "in.mp4", "out.mp4", 5, 15)
        self.assertEqual(cmd[0], "ffmpeg")
        self.assertIn("-ss", cmd)
        self.assertIn("00:00:05.000", cmd)
        self.assertIn("-to", cmd)
        self.assertIn("00:00:15.000", cmd)
        self.assertEqual(cmd[-1], "out.mp4")

    def test_trim_cmd_timestamp_strings(self):
        cmd = video_edit.build_trim_cmd("ffmpeg", "in.mp4", "out.mp4",
                                        "01:30", "02:00")
        self.assertIn("01:30", cmd)
        self.assertIn("02:00", cmd)

    def test_merge_cmd(self):
        cmd = video_edit.build_merge_cmd("ffmpeg", "list.txt", "out.mp4")
        self.assertIn("concat", cmd)
        self.assertIn("list.txt", cmd)

    def test_subtitles_cmd_escapes_windows_path(self):
        cmd = video_edit.build_subtitles_cmd(
            "ffmpeg", "in.mp4", r"C:\Users\Arafat\subs.srt", "out.mp4")
        vf = cmd[cmd.index("-vf") + 1]
        self.assertTrue(vf.startswith("subtitles='"))
        self.assertIn(r"C\:/Users/Arafat/subs.srt", vf)

    def test_extract_audio_cmd(self):
        cmd = video_edit.build_extract_audio_cmd("ffmpeg", "in.mp4", "out.mp3")
        self.assertIn("-vn", cmd)
        self.assertEqual(cmd[-1], "out.mp3")

    def test_info_cmd(self):
        cmd = video_edit.build_info_cmd("ffprobe", "in.mp4")
        self.assertIn("-show_streams", cmd)
        self.assertEqual(cmd[-1], "in.mp4")

    def test_missing_ffmpeg_is_graceful_bengali(self):
        video = Path(_TMP) / "clip.mp4"
        video.write_bytes(b"not a real video")
        with mock.patch.object(video_edit.shutil, "which", return_value=None), \
                mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FFMPEG_PATH", None)
            with mock.patch.object(Path, "is_file",
                                   lambda self: str(self) == str(video)):
                for result in (video_edit.trim_video(str(video), 0, 5),
                               video_edit.extract_audio(str(video)),
                               video_edit.video_info(str(video))):
                    self.assertFalse(result["ok"])
                    self.assertIn("ffmpeg নেই", result["message"])
                    self.assertIn("winget install", result["message"])

    def test_missing_video_file(self):
        self.assertFalse(video_edit.trim_video("/nope/x.mp4", 0, 5)["ok"])
        self.assertFalse(video_edit.merge_videos(["only-one.mp4"])["ok"])


class CodeHelpTests(unittest.TestCase):
    def test_write_code_file(self):
        result = code_help.write_code_file("hello.py", "print('হ্যালো')\n")
        self.assertTrue(result["ok"], result)
        self.assertIn("হ্যালো",
                      Path(result["output_path"]).read_text(encoding="utf-8"))

    def test_write_code_file_cannot_escape_output_dir(self):
        result = code_help.write_code_file("../../evil.py", "x = 1\n")
        self.assertTrue(result["ok"], result)
        self.assertTrue(
            Path(result["output_path"]).resolve().is_relative_to(
                Path(_TMP).resolve()))

    def test_open_in_editor_vscode(self):
        target = code_help.write_code_file("edit_me.py", "x = 2\n")["output_path"]
        with mock.patch.object(code_help.shutil, "which",
                               return_value="/usr/bin/code"), \
                mock.patch.object(code_help.subprocess, "Popen") as popen:
            result = code_help.open_in_editor(target, "vscode")
        self.assertTrue(result["ok"], result)
        popen.assert_called_once()
        self.assertEqual(popen.call_args[0][0][0], "/usr/bin/code")

    def test_open_in_editor_missing_file(self):
        self.assertFalse(
            code_help.open_in_editor("/nope/x.py", "vscode")["ok"])

    def test_python_scaffold(self):
        result = code_help.create_project_scaffold("test_proj", kind="python")
        self.assertTrue(result["ok"], result)
        folder = Path(result["output_path"])
        for name in ("main.py", "README.md", "requirements.txt", ".gitignore"):
            self.assertTrue((folder / name).is_file(), name)
        # Second run must not overwrite.
        (folder / "main.py").write_text("# আমার কোড\n", encoding="utf-8")
        code_help.create_project_scaffold("test_proj", kind="python")
        self.assertIn("আমার কোড",
                      (folder / "main.py").read_text(encoding="utf-8"))

    def test_html_scaffold(self):
        result = code_help.create_project_scaffold("test_site", kind="html")
        self.assertTrue(result["ok"], result)
        folder = Path(result["output_path"])
        for name in ("index.html", "style.css", "script.js"):
            self.assertTrue((folder / name).is_file(), name)
        self.assertIn('lang="bn"',
                      (folder / "index.html").read_text(encoding="utf-8"))


class ParseCommandTests(unittest.TestCase):
    def assertAction(self, text, action):
        cmd = parse_creative_command(text)
        self.assertIsNotNone(cmd, text)
        self.assertEqual(cmd["action"], action, text)
        self.assertIn("params", cmd)
        self.assertTrue(cmd["description_bn"], text)
        self.assertIs(cmd["consequential"], False)
        return cmd

    def test_spec_examples(self):
        self.assertAction("ছবিটা ক্রপ করো", "crop_image")
        cmd = self.assertAction("ছবিতে লেখা বসাও: ঈদ মোবারক", "add_text")
        self.assertEqual(cmd["params"]["text"], "ঈদ মোবারক")
        cmd = self.assertAction("পোস্টার বানাও: শুভ নববর্ষ", "make_poster")
        self.assertEqual(cmd["params"]["title"], "শুভ নববর্ষ")
        self.assertAction("ব্যানার বানাও", "make_banner")
        self.assertAction("চিঠি লেখো", "write_letter")
        self.assertAction("ডকুমেন্ট বানাও", "write_document")
        self.assertAction("এক্সেল বানাও", "make_spreadsheet")
        cmd = self.assertAction("ভিডিও কাটো ১০ থেকে ২০ সেকেন্ড", "trim_video")
        self.assertEqual(cmd["params"]["start"], 10)
        self.assertEqual(cmd["params"]["end"], 20)
        self.assertAction("থাম্বনেইল বানাও: আমার ভ্লগ", "make_thumbnail")

    def test_more_intents(self):
        self.assertAction("ছবির ব্যাকগ্রাউন্ড সরাও", "remove_background")
        self.assertAction("ব্যাকগ্রাউন্ড ব্লার করো", "blur_background")
        cmd = self.assertAction("ছবিটা সাদা-কালো ফিল্টার দাও", "apply_filter")
        self.assertEqual(cmd["params"]["filter_name"], "grayscale")
        cmd = self.assertAction("ছবিটা রিসাইজ করো ৮০০", "resize_image")
        self.assertEqual(cmd["params"]["width"], 800)
        self.assertAction("প্রেজেন্টেশন বানাও: আমার প্রজেক্ট",
                          "make_presentation")
        self.assertAction("ভিডিও থেকে অডিও বের করো", "extract_audio")
        cmd = self.assertAction("উৎসবের পোস্টার বানাও: ঈদ মোবারক", "make_poster")
        self.assertEqual(cmd["params"]["template"], "festive")
        cmd = self.assertAction("পাইথন প্রজেক্ট বানাও: calculator",
                                "create_project_scaffold")
        self.assertEqual(cmd["params"]["kind"], "python")

    def test_unrelated_text_returns_none(self):
        for text in ("", "আজ আবহাওয়া কেমন?", "গান চালাও", "ভলিউম বাড়াও"):
            self.assertIsNone(parse_creative_command(text), text)


class ExecuteCommandTests(unittest.TestCase):
    def test_execute_poster(self):
        cmd = parse_creative_command("পোস্টার বানাও: শুভ জন্মদিন")
        result = execute_creative_command(cmd, open_after=False)
        self.assertTrue(result["ok"], result)
        self.assertTrue(Path(result["output_path"]).is_file())

    def test_execute_crop_with_path(self):
        photo = make_sample_image("exec_sample.png")
        cmd = {"action": "crop_image", "params": {"path": photo},
               "description_bn": "ক্রপ", "consequential": False}
        result = execute_creative_command(cmd, open_after=False)
        self.assertTrue(result["ok"], result)

    def test_execute_letter_and_spreadsheet_defaults(self):
        for text in ("চিঠি লেখো: ছুটির আবেদন", "এক্সেল বানাও: মাসের হিসাব",
                     "ডকুমেন্ট বানাও: আমার রিপোর্ট", "ব্যানার বানাও: স্বাগতম"):
            with self.subTest(text=text):
                result = execute_creative_command(
                    parse_creative_command(text), open_after=False)
                self.assertTrue(result["ok"], result)
                self.assertTrue(Path(result["output_path"]).is_file())

    def test_execute_bad_command_never_crashes(self):
        for cmd in (None, {}, {"action": "fly_to_moon", "params": {}}):
            result = execute_creative_command(cmd, open_after=False)
            self.assertFalse(result["ok"])
            self.assertTrue(result["message"])

    def test_output_dir_override(self):
        self.assertEqual(str(creative.output_dir()), _TMP)


if __name__ == "__main__":
    unittest.main()
