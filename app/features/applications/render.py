"""Write the CV and the letter as Word and PDF files."""

import os
import shutil
import subprocess
import tempfile
import threading
from html import escape
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from app.core.config import get_settings
from app.features.applications.tailor import Cv, Entry, paragraphs

DARK, BLUE, GREY = "222222", "1F3A5F", "595959"
GREETING, CLOSING = "Dear Hiring Team,", "Kind regards,"
CHROME = (
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
)
NAMES = ("chromium", "chromium-browser", "google-chrome")
_turns = threading.Semaphore(2)  # each Chrome needs a lot of memory


class PdfFailed(Exception):
    pass


# ---------- Word ----------


def _new_document():
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = Mm(20)
    section.top_margin = section.bottom_margin = Mm(17)
    # name: size, bold, colour, space before, space after
    for name, (size, bold, color, before, after) in {
        "Normal": (10, False, DARK, 0, 3),
        "Title": (24, True, BLUE, 0, 0),
        "Heading 1": (12.5, True, BLUE, 11, 4),
        "Heading 2": (11.5, True, DARK, 8, 0),
        "Heading 3": (10, True, BLUE, 5, 1),
        "List Bullet": (10, False, DARK, 0, 1.5),
    }.items():
        style = doc.styles[name]
        style.font.name, style.font.size, style.font.bold = "Calibri", Pt(size), bold
        style.font.color.rgb = RGBColor.from_string(color)
        fonts = style.element.rPr.find(qn("w:rFonts"))
        for attribute in [a for a in fonts.attrib if a.endswith("Theme")]:
            del fonts.attrib[attribute]  # the template's theme font would win over Calibri
        style.paragraph_format.space_before, style.paragraph_format.space_after = Pt(before), Pt(after)
        style.paragraph_format.line_spacing = 1.05
        border = style.element.pPr.find(qn("w:pBdr")) if style.element.pPr is not None else None
        if border is not None:
            style.element.pPr.remove(border)
    return doc


def _line(doc, text: str, style: str = "Normal", *, color: str = "", bold: bool = False, size: float = 0):
    paragraph = doc.add_paragraph(style=style)
    run = paragraph.add_run(text)
    if bold:
        run.bold = True
    if size:
        run.font.size = Pt(size)
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    return paragraph


def _entry(doc, entry: Entry, style: str) -> None:
    title = _line(doc, entry.title, style)
    if entry.dates:
        title.paragraph_format.tab_stops.add_tab_stop(Mm(170), WD_TAB_ALIGNMENT.RIGHT)
        dates = title.add_run("\t" + entry.dates)
        dates.bold = False
        dates.font.color.rgb = RGBColor.from_string(GREY)
    if entry.organization:
        _line(doc, entry.organization, color=GREY).paragraph_format.keep_with_next = True
    for bullet in entry.bullets:
        _line(doc, bullet, "List Bullet")
    for technologies in entry.technologies:
        _line(doc, "Technologies: ", bold=True).add_run(technologies)
    for project in entry.projects:
        _entry(doc, project, "Heading 3")


def _header_docx(doc, cv: Cv) -> None:
    _line(doc, cv.name, "Title")
    for i, headline in enumerate(cv.headlines):
        _line(doc, headline, bold=i == 0, size=13 if i == 0 else 0, color="" if i == 0 else GREY)
    for line in (cv.contacts, cv.links):
        if line:
            _line(doc, " · ".join(line))


def _bytes(doc) -> bytes:
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def cv_docx(cv: Cv) -> bytes:
    doc = _new_document()
    doc.core_properties.author, doc.core_properties.title = cv.name, f"{cv.name} CV"
    doc.core_properties.comments = ""
    _header_docx(doc, cv)
    if cv.summary:
        _line(doc, "PROFILE", "Heading 1")
        for text in cv.summary:
            _line(doc, text)
    for heading, entries in (("EXPERIENCE", cv.experience), ("SELECTED PROJECTS", cv.projects)):
        if entries:
            _line(doc, heading, "Heading 1")
            for entry in entries:
                _entry(doc, entry, "Heading 2")
    if cv.skills:
        _line(doc, "SKILLS", "Heading 1")
        for label, text in cv.skills:
            _line(doc, f"{label}: " if label else "", bold=True).add_run(text)
    if cv.education:
        _line(doc, "EDUCATION", "Heading 1")
        for entry in cv.education:
            _entry(doc, entry, "Normal")
    for label, texts in cv.other.items():
        _line(doc, label or "OTHER", "Heading 1")
        for text in texts:
            _line(doc, text)
    return _bytes(doc)


def letter_docx(cv: Cv, letter: str) -> bytes:
    doc = _new_document()
    doc.core_properties.author, doc.core_properties.title = cv.name, f"{cv.name} cover letter"
    doc.core_properties.comments = ""
    _header_docx(doc, cv)
    for i, text in enumerate([GREETING, *paragraphs(letter), CLOSING, cv.name]):
        paragraph = _line(doc, text, size=11)
        paragraph.paragraph_format.space_before = Pt(24 if i == 0 else 0)
        paragraph.paragraph_format.space_after = Pt(0 if text == CLOSING else 9)
    return _bytes(doc)


# ---------- PDF ----------

CSS = f"""
@page {{ size: A4; margin: 17mm 20mm; }}
body {{ font: 10pt/1.25 Calibri, Carlito, Arial, sans-serif; color: #{DARK}; margin: 0; }}
p, ul, h1, h2, h3, h4 {{ margin: 0; }}
p {{ margin-bottom: 3pt; }}
h1 {{ font-size: 24pt; color: #{BLUE}; line-height: 1.15; }}
h2 {{ font-size: 12.5pt; color: #{BLUE}; margin: 11pt 0 4pt; }}
h3 {{ font-size: 11.5pt; margin-top: 8pt; }}
h4 {{ font-size: 10pt; color: #{BLUE}; margin: 5pt 0 1pt; }}
h2, h3, h4, .org {{ break-after: avoid; }}
li {{ margin-bottom: 1.5pt; break-inside: avoid; }}
ul {{ padding-left: 14pt; }}
.dated {{ display: flex; justify-content: space-between; gap: 12pt; }}
.dates {{ font-weight: normal; white-space: nowrap; color: #{GREY}; }}
.org, .tag {{ color: #{GREY}; }}
.title {{ font-size: 13pt; font-weight: bold; }}
.letter {{ font-size: 11pt; margin-top: 24pt; }}
.letter p {{ margin-bottom: 9pt; }}
"""


def _p(text: str, css: str = "") -> str:
    return f'<p class="{css}">{escape(text)}</p>'


def _entry_html(entry: Entry, tag: str) -> str:
    # Not a float: a PDF stores floats first, and CV readers would lose which dates belong to which job.
    dates = f'<span class="dates">{escape(entry.dates)}</span>' if entry.dates else ""
    parts = [f'<{tag} class="dated"><span>{escape(entry.title)}</span>{dates}</{tag}>']
    if entry.organization:
        parts.append(_p(entry.organization, "org"))
    if entry.bullets:
        parts.append("<ul>" + "".join(f"<li>{escape(b)}</li>" for b in entry.bullets) + "</ul>")
    parts += [f"<p><b>Technologies:</b> {escape(t)}</p>" for t in entry.technologies]
    return "".join(parts + [_entry_html(p, "h4") for p in entry.projects])


def _header_html(cv: Cv) -> str:
    lines = [_p(h, "tag" if i else "title") for i, h in enumerate(cv.headlines)]
    lines += [_p(" · ".join(line)) for line in (cv.contacts, cv.links) if line]
    return f"<h1>{escape(cv.name)}</h1>" + "".join(lines)


def _page(title: str, body: str) -> str:
    # Nothing in the page may load or run anything.
    policy = "default-src 'none'; style-src 'unsafe-inline'"
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{escape(title)}</title>'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}"><style>{CSS}</style></head>'
        f"<body>{body}</body></html>"
    )


def cv_html(cv: Cv) -> str:
    parts = [_header_html(cv)]
    if cv.summary:
        parts += ["<h2>PROFILE</h2>", *map(_p, cv.summary)]
    for heading, entries in (("EXPERIENCE", cv.experience), ("SELECTED PROJECTS", cv.projects)):
        if entries:
            parts += [f"<h2>{heading}</h2>", *(_entry_html(e, "h3") for e in entries)]
    if cv.skills:
        parts += [
            "<h2>SKILLS</h2>",
            *(f"<p>{f'<b>{escape(k)}:</b> ' if k else ''}{escape(v)}</p>" for k, v in cv.skills),
        ]
    if cv.education:
        parts += ["<h2>EDUCATION</h2>", *(_entry_html(e, "p") for e in cv.education)]
    for label, texts in cv.other.items():
        parts += [f"<h2>{escape(label or 'OTHER')}</h2>", *map(_p, texts)]
    return _page(f"{cv.name} CV", "".join(parts))


def letter_html(cv: Cv, letter: str) -> str:
    body = "".join(map(_p, [GREETING, *paragraphs(letter)]))
    closing = f"<p>{CLOSING}<br>{escape(cv.name)}</p>"
    return _page(f"{cv.name} cover letter", f'{_header_html(cv)}<div class="letter">{body}{closing}</div>')


def find_chrome() -> str | None:
    found = [get_settings().chrome_path, *CHROME, *(shutil.which(n) or "" for n in NAMES)]
    return next((c for c in found if c and Path(c).exists()), None)


def html_to_pdf(html: str) -> bytes:
    """Print with Chrome in a throwaway browser profile, without network access or our secrets."""
    chrome = find_chrome()
    if chrome is None:
        raise PdfFailed("Chrome was not found")
    folder = Path(tempfile.mkdtemp(prefix="job-agent-web-"))
    try:
        page, pdf = folder / "page.html", folder / "page.pdf"
        page.write_text(html, "utf8")
        with _turns:
            subprocess.run(
                [
                    chrome,
                    "--headless=new",
                    "--disable-gpu",
                    "--no-first-run",
                    "--disable-extensions",
                    "--disable-background-networking",
                    "--host-resolver-rules=MAP * ~NOTFOUND",
                    f"--user-data-dir={folder / 'profile'}",
                    "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}",
                    page.as_uri(),
                ],
                capture_output=True,
                timeout=60,
                env={k: v for k, v in os.environ.items() if not k.startswith(("JOBWEB_", "ANTHROPIC_"))},
            )
        if not pdf.exists():
            raise PdfFailed("Chrome wrote no PDF")
        return pdf.read_bytes()
    except (OSError, subprocess.TimeoutExpired) as e:
        raise PdfFailed(type(e).__name__) from e
    finally:
        shutil.rmtree(folder, ignore_errors=True)  # Chrome may hold a file a moment longer
