"""Documents, spreadsheets, presentations and letters.

txt/md/csv always work (stdlib). docx/xlsx/pptx use the optional
python-docx / openpyxl / python-pptx packages when installed; when one
is missing the same content is saved in the always-available format and
the Bengali message says so honestly, with the pip install command.
Every function returns ``{ok, message, output_path}`` and never raises.
"""
import csv
import io
from datetime import date
from pathlib import Path

from . import sanitize_filename, unique_output_path

__all__ = [
    "write_document",
    "make_spreadsheet",
    "make_presentation",
    "write_letter",
]


def _fail(message):
    return {"ok": False, "message": message, "output_path": None}


def _save_text(title, content, ext, message):
    try:
        target = unique_output_path(sanitize_filename(title, "document"), ext)
        target.write_text(content, encoding="utf-8")
        return {"ok": True, "message": f"{message} সেভ করেছি: {target}",
                "output_path": str(target)}
    except Exception as exc:
        return _fail(f"ফাইলটা সেভ করতে পারলাম না ({exc}) 😔")


def write_document(title, body, fmt="docx"):
    """Write a document. fmt: 'docx' (optional pkg), 'txt' or 'md' (always)."""
    title = str(title or "আমার ডকুমেন্ট").strip()
    body = str(body or "")
    fmt = str(fmt or "txt").lower().lstrip(".")
    if fmt == "md":
        content = f"# {title}\n\n{body}\n"
        return _save_text(title, content, ".md", "ডকুমেন্ট বানিয়ে দিয়েছি 📄")
    if fmt == "docx":
        try:
            import docx
        except Exception:
            content = f"{title}\n{'=' * max(3, len(title))}\n\n{body}\n"
            return _save_text(
                title, content, ".txt",
                "Word ফাইল (.docx) বানাতে ‘python-docx’ লাগবে, যেটা ইনস্টল নেই — "
                "তাই আপাতত .txt হিসেবে বানিয়ে দিলাম 📄 "
                "(ইনস্টল: pip install python-docx)")
        try:
            document = docx.Document()
            document.add_heading(title, level=1)
            for paragraph in body.split("\n\n"):
                if paragraph.strip():
                    document.add_paragraph(paragraph.strip())
            target = unique_output_path(sanitize_filename(title, "document"), ".docx")
            document.save(str(target))
            return {"ok": True,
                    "message": f"Word ডকুমেন্ট বানিয়ে দিয়েছি 📄 সেভ করেছি: {target}",
                    "output_path": str(target)}
        except Exception as exc:
            return _fail(f"ডকুমেন্ট বানাতে গিয়ে সমস্যা হলো ({exc}) 😔")
    # txt (and any unknown format falls back to txt)
    content = f"{title}\n{'=' * max(3, len(title))}\n\n{body}\n"
    return _save_text(title, content, ".txt", "ডকুমেন্ট বানিয়ে দিয়েছি 📄")


def make_spreadsheet(title, rows, fmt="xlsx"):
    """Make a spreadsheet from ``rows`` (list of lists).

    fmt 'xlsx' needs optional openpyxl; 'csv' always works.
    """
    title = str(title or "আমার শিট").strip()
    try:
        rows = [list(row) if isinstance(row, (list, tuple)) else [row]
                for row in (rows or [])]
    except TypeError:
        return _fail("শিটের তথ্য বুঝতে পারিনি 😅 rows হতে হবে লিস্টের লিস্ট।")
    if not rows:
        rows = [["নাম", "পরিমাণ"], ["উদাহরণ", 1]]
    fmt = str(fmt or "csv").lower().lstrip(".")

    def as_csv(message):
        buffer = io.StringIO()
        csv.writer(buffer).writerows(rows)
        try:
            target = unique_output_path(sanitize_filename(title, "sheet"), ".csv")
            # utf-8-sig so Excel shows Bangla correctly.
            target.write_text(buffer.getvalue(), encoding="utf-8-sig")
            return {"ok": True, "message": f"{message} সেভ করেছি: {target}",
                    "output_path": str(target)}
        except Exception as exc:
            return _fail(f"শিটটা সেভ করতে পারলাম না ({exc}) 😔")

    if fmt == "xlsx":
        try:
            import openpyxl
        except Exception:
            return as_csv(
                "Excel ফাইল (.xlsx) বানাতে ‘openpyxl’ লাগবে, যেটা ইনস্টল নেই — "
                "তাই .csv হিসেবে বানিয়ে দিলাম (Excel-এ খুলবে) 📊 "
                "(ইনস্টল: pip install openpyxl)")
        try:
            workbook = openpyxl.Workbook()
            sheet = workbook.active
            sheet.title = sanitize_filename(title, "Sheet")[:31]
            for row in rows:
                sheet.append(row)
            target = unique_output_path(sanitize_filename(title, "sheet"), ".xlsx")
            workbook.save(str(target))
            return {"ok": True,
                    "message": f"এক্সেল শিট বানিয়ে দিয়েছি 📊 সেভ করেছি: {target}",
                    "output_path": str(target)}
        except Exception as exc:
            return _fail(f"শিট বানাতে গিয়ে সমস্যা হলো ({exc}) 😔")
    return as_csv("স্প্রেডশিট (.csv) বানিয়ে দিয়েছি 📊")


def _normalize_slides(slides):
    """Accept [(title, [bullets])], [{'title':..,'bullets':[..]}] or [str]."""
    normalized = []
    for slide in slides or []:
        if isinstance(slide, dict):
            title = str(slide.get("title") or "")
            bullets = slide.get("bullets") or slide.get("body") or []
            if isinstance(bullets, str):
                bullets = [b for b in bullets.split("\n") if b.strip()]
        elif isinstance(slide, (list, tuple)) and slide:
            title = str(slide[0])
            bullets = slide[1] if len(slide) > 1 else []
            if isinstance(bullets, str):
                bullets = [b for b in bullets.split("\n") if b.strip()]
        else:
            title, bullets = str(slide), []
        normalized.append((title, [str(b) for b in bullets]))
    return normalized


def make_presentation(title, slides):
    """Make a .pptx presentation (optional python-pptx).

    Without python-pptx, saves a readable .txt outline of the slides and
    says so honestly.
    """
    title = str(title or "আমার প্রেজেন্টেশন").strip()
    normalized = _normalize_slides(slides)
    if not normalized:
        normalized = [(title, ["স্বাগতম 🌸"])]
    try:
        from pptx import Presentation
    except Exception:
        lines = [title, "=" * max(3, len(title)), ""]
        for index, (slide_title, bullets) in enumerate(normalized, 1):
            lines.append(f"স্লাইড {index}: {slide_title}")
            lines.extend(f"  • {bullet}" for bullet in bullets)
            lines.append("")
        return _save_text(
            title, "\n".join(lines), ".txt",
            "PowerPoint ফাইল (.pptx) বানাতে ‘python-pptx’ লাগবে, যেটা ইনস্টল নেই — "
            "তাই স্লাইডগুলোর লেখা আউটলাইন (.txt) বানিয়ে দিলাম 📽️ "
            "(ইনস্টল: pip install python-pptx)")
    try:
        deck = Presentation()
        title_layout = deck.slide_layouts[0]
        bullet_layout = deck.slide_layouts[1]
        first = deck.slides.add_slide(title_layout)
        first.shapes.title.text = title
        if len(first.placeholders) > 1:
            first.placeholders[1].text = "Ayesha দিয়ে বানানো 🌸"
        for slide_title, bullets in normalized:
            if slide_title == title and not bullets:
                continue
            slide = deck.slides.add_slide(bullet_layout)
            slide.shapes.title.text = slide_title
            body = slide.placeholders[1].text_frame
            body.clear()
            for index, bullet in enumerate(bullets or [""]):
                paragraph = body.paragraphs[0] if index == 0 else body.add_paragraph()
                paragraph.text = bullet
        target = unique_output_path(sanitize_filename(title, "presentation"), ".pptx")
        deck.save(str(target))
        return {"ok": True,
                "message": f"প্রেজেন্টেশন বানিয়ে দিয়েছি 📽️ সেভ করেছি: {target}",
                "output_path": str(target)}
    except Exception as exc:
        return _fail(f"প্রেজেন্টেশন বানাতে গিয়ে সমস্যা হলো ({exc}) 😔")


def write_letter(to, subject, body_bn, fmt="docx"):
    """Write a ready-to-edit Bengali letter (docx if available, else txt)."""
    to = str(to or "[প্রাপকের নাম/ঠিকানা]").strip()
    subject = str(subject or "আবেদনপত্র").strip()
    body = str(body_bn or "").strip()
    today = date.today().strftime("%d/%m/%Y")
    letter = (
        f"তারিখ: {today}\n\n"
        f"বরাবর,\n{to}\n\n"
        f"বিষয়: {subject}\n\n"
        f"জনাব/মহোদয়,\n\n{body}\n\n"
        f"বিনীত নিবেদক,\nআরাফাত\n"
    )
    result = write_document(f"চিঠি_{subject}", letter, fmt=fmt)
    if result["ok"]:
        result["message"] = result["message"].replace(
            "ডকুমেন্ট", "চিঠি").replace("Word চিঠি", "Word-এ চিঠি")
        if "চিঠি" not in result["message"]:
            result["message"] = "চিঠি লিখে দিয়েছি 💌 " + result["message"]
    return result
