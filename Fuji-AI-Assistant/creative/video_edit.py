"""Video editing via ffmpeg (optional external tool).

Command construction lives in pure ``build_*_cmd`` functions so it can be
unit-tested without ffmpeg installed. When ffmpeg is missing every
function returns ``{ok: False, message: <Bengali install help>,
output_path: None}`` instead of crashing.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import sanitize_filename, unique_output_path

__all__ = [
    "find_ffmpeg",
    "build_trim_cmd",
    "build_merge_cmd",
    "build_subtitles_cmd",
    "build_extract_audio_cmd",
    "build_info_cmd",
    "trim_video",
    "merge_videos",
    "add_subtitles",
    "extract_audio",
    "video_info",
]

_MISSING_FFMPEG_BN = (
    "ffmpeg নেই 😔 ভিডিও এডিট করতে ffmpeg লাগবে। "
    "Windows-এ PowerShell-এ চালাও: winget install Gyan.FFmpeg "
    "(বা choco install ffmpeg), তারপর Ayesha restart করো। "
    "Linux-এ: sudo apt install ffmpeg। "
    "ইনস্টল হয়ে গেলে আবার বলো, আমি করে দেবো 🎬"
)


def find_ffmpeg():
    """Path to the ffmpeg binary, or None."""
    env_path = os.environ.get("FFMPEG_PATH")
    if env_path and Path(env_path).is_file():
        return env_path
    found = shutil.which("ffmpeg")
    if found:
        return found
    for candidate in (r"C:\ffmpeg\bin\ffmpeg.exe",
                      r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
                      "/usr/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
        if Path(candidate).is_file():
            return candidate
    return None


def _find_ffprobe(ffmpeg=None):
    found = shutil.which("ffprobe")
    if found:
        return found
    if ffmpeg:
        sibling = Path(ffmpeg).with_name(
            "ffprobe.exe" if str(ffmpeg).lower().endswith(".exe") else "ffprobe")
        if sibling.is_file():
            return str(sibling)
    return None


def _fmt_time(value):
    """Seconds (float) or 'MM:SS'/'HH:MM:SS' -> ffmpeg timestamp string."""
    if isinstance(value, (int, float)):
        total = max(0.0, float(value))
        hours, rem = divmod(total, 3600)
        minutes, seconds = divmod(rem, 60)
        return f"{int(hours):02d}:{int(minutes):02d}:{seconds:06.3f}"
    return str(value)


# ---------------------------------------------------------------------------
# Pure command builders (testable without ffmpeg)
# ---------------------------------------------------------------------------

def build_trim_cmd(ffmpeg, src, dst, start, end):
    """Cut src[start:end] into dst (re-encoded, frame-accurate)."""
    return [ffmpeg, "-y", "-i", str(src),
            "-ss", _fmt_time(start), "-to", _fmt_time(end),
            "-c:v", "libx264", "-preset", "veryfast",
            "-c:a", "aac", str(dst)]


def build_merge_cmd(ffmpeg, list_file, dst):
    """Join the videos listed in a concat-demuxer list file."""
    return [ffmpeg, "-y", "-f", "concat", "-safe", "0",
            "-i", str(list_file), "-c", "copy", str(dst)]


def _escape_subtitle_path(srt_path):
    # ffmpeg filter syntax: forward slashes, escape drive colon and quotes.
    escaped = str(srt_path).replace("\\", "/")
    escaped = escaped.replace(":", r"\:").replace("'", r"\'")
    return escaped


def build_subtitles_cmd(ffmpeg, src, srt_path, dst):
    """Burn .srt subtitles into the video picture."""
    return [ffmpeg, "-y", "-i", str(src),
            "-vf", f"subtitles='{_escape_subtitle_path(srt_path)}'",
            "-c:v", "libx264", "-preset", "veryfast",
            "-c:a", "copy", str(dst)]


def build_extract_audio_cmd(ffmpeg, src, dst):
    """Extract the audio track as MP3."""
    return [ffmpeg, "-y", "-i", str(src), "-vn",
            "-c:a", "libmp3lame", "-q:a", "2", str(dst)]


def build_info_cmd(ffprobe, src):
    """ffprobe JSON dump of format + streams."""
    return [ffprobe, "-v", "quiet", "-print_format", "json",
            "-show_format", "-show_streams", str(src)]


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _fail(message):
    return {"ok": False, "message": message, "output_path": None}


def _run(cmd, dst, success_bn):
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    except Exception as exc:
        return _fail(f"ভিডিওর কাজটা চালাতে পারলাম না ({exc}) 😔")
    if proc.returncode != 0 or not Path(dst).is_file():
        tail = (proc.stderr or "").strip().splitlines()[-3:]
        detail = " ".join(tail)[:300]
        return _fail(f"ffmpeg কাজটা শেষ করতে পারলো না 😔 {detail}")
    return {"ok": True,
            "message": f"{success_bn} সেভ করেছি: {dst}",
            "output_path": str(dst)}


def _check_source(path, kind_bn="ভিডিওটা"):
    if not path or not Path(str(path)).expanduser().is_file():
        return _fail(f"{kind_bn} খুঁজে পেলাম না: {path} 😅 পাথটা ঠিক আছে তো?")
    return None


def trim_video(path, start, end):
    """Cut the video from ``start`` to ``end`` seconds (or timestamps)."""
    error = _check_source(path)
    if error:
        return error
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return _fail(_MISSING_FFMPEG_BN)
    dst = unique_output_path(
        f"{sanitize_filename(Path(str(path)).stem, 'video')}_trimmed", ".mp4")
    return _run(build_trim_cmd(ffmpeg, path, dst, start, end), dst,
                "ভিডিওটা কেটে দিয়েছি ✂️🎬")


def merge_videos(paths):
    """Join two or more videos (same codec/size works best) into one."""
    paths = [str(p) for p in (paths or []) if p]
    if len(paths) < 2:
        return _fail("জোড়া দিতে অন্তত দুটো ভিডিও লাগবে 🎬")
    for path in paths:
        error = _check_source(path)
        if error:
            return error
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return _fail(_MISSING_FFMPEG_BN)
    dst = unique_output_path("merged_video", ".mp4")
    list_file = None
    try:
        with tempfile.NamedTemporaryFile(
                "w", suffix=".txt", delete=False, encoding="utf-8") as handle:
            for path in paths:
                escaped = str(Path(path).expanduser().resolve()).replace("'", r"'\''")
                handle.write(f"file '{escaped}'\n")
            list_file = handle.name
        return _run(build_merge_cmd(ffmpeg, list_file, dst), dst,
                    f"{len(paths)}টা ভিডিও জোড়া দিয়ে দিয়েছি 🎬")
    finally:
        if list_file:
            try:
                os.unlink(list_file)
            except OSError:
                pass


def add_subtitles(path, srt_path):
    """Burn subtitles from an .srt file into the video."""
    error = _check_source(path) or _check_source(srt_path, "সাবটাইটেল ফাইলটা")
    if error:
        return error
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return _fail(_MISSING_FFMPEG_BN)
    dst = unique_output_path(
        f"{sanitize_filename(Path(str(path)).stem, 'video')}_subtitled", ".mp4")
    return _run(build_subtitles_cmd(ffmpeg, path, srt_path, dst), dst,
                "ভিডিওতে সাবটাইটেল বসিয়ে দিয়েছি 🎬")


def extract_audio(path):
    """Save the video's audio track as an MP3."""
    error = _check_source(path)
    if error:
        return error
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return _fail(_MISSING_FFMPEG_BN)
    dst = unique_output_path(
        f"{sanitize_filename(Path(str(path)).stem, 'audio')}_audio", ".mp3")
    return _run(build_extract_audio_cmd(ffmpeg, path, dst), dst,
                "ভিডিও থেকে অডিও বের করে দিয়েছি 🎵")


def video_info(path):
    """Duration/resolution/codec info. Extra key: ``info`` dict."""
    error = _check_source(path)
    if error:
        error["info"] = {}
        return error
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        result = _fail(_MISSING_FFMPEG_BN)
        result["info"] = {}
        return result
    info = {}
    ffprobe = _find_ffprobe(ffmpeg)
    try:
        if ffprobe:
            proc = subprocess.run(build_info_cmd(ffprobe, path),
                                  capture_output=True, text=True, timeout=60)
            data = json.loads(proc.stdout or "{}")
            fmt = data.get("format") or {}
            if fmt.get("duration"):
                info["duration_sec"] = round(float(fmt["duration"]), 2)
            for stream in data.get("streams") or []:
                if stream.get("codec_type") == "video":
                    info["width"] = stream.get("width")
                    info["height"] = stream.get("height")
                    info["video_codec"] = stream.get("codec_name")
                    rate = stream.get("avg_frame_rate") or "0/1"
                    try:
                        num, den = rate.split("/")
                        if float(den):
                            info["fps"] = round(float(num) / float(den), 2)
                    except ValueError:
                        pass
                elif stream.get("codec_type") == "audio":
                    info["audio_codec"] = stream.get("codec_name")
        else:  # fall back to parsing `ffmpeg -i` stderr
            proc = subprocess.run([ffmpeg, "-i", str(path)],
                                  capture_output=True, text=True, timeout=60)
            text = proc.stderr or ""
            match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
            if match:
                h, m, s = match.groups()
                info["duration_sec"] = int(h) * 3600 + int(m) * 60 + float(s)
            match = re.search(r"Video: (\w+).*?(\d{2,5})x(\d{2,5})", text)
            if match:
                info["video_codec"] = match.group(1)
                info["width"], info["height"] = int(match.group(2)), int(match.group(3))
    except Exception as exc:
        result = _fail(f"ভিডিওর তথ্য পড়তে পারলাম না ({exc}) 😔")
        result["info"] = {}
        return result
    if not info:
        result = _fail("ভিডিওর তথ্য বের করতে পারলাম না 😔 ফাইলটা ঠিক আছে তো?")
        result["info"] = {}
        return result
    parts = []
    if info.get("duration_sec") is not None:
        parts.append(f"দৈর্ঘ্য {info['duration_sec']} সেকেন্ড")
    if info.get("width"):
        parts.append(f"রেজোলিউশন {info['width']}×{info['height']}")
    if info.get("video_codec"):
        parts.append(f"কোডেক {info['video_codec']}")
    return {"ok": True,
            "message": "ভিডিওর তথ্য 🎬 " + ", ".join(parts),
            "output_path": None,
            "info": info}
