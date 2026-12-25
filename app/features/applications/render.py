"""Write the CV and the letter as Word and PDF files."""

import threading
import unicodedata
from functools import cache
from html import escape
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import BaseDocTemplate, Flowable, Frame, PageTemplate, Paragraph, Table

from app.features.applications.tailor import Cv, Entry, paragraphs

DARK, BLUE, GREY = "222222", "1F3A5F", "595959"
GREETING, CLOSING = "Dear Hiring Team,", "Kind regards,"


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

FONTS = Path(__file__).with_name("fonts")
NORMAL, BOLD = "JobAgentSans", "JobAgentSans-Bold"
WIDTH = A4[0] - 40 * mm
# The font lacks these, and each has a plain way to write it.
PLAIN = str.maketrans({"→": "->", "≥": ">=", "≤": "<=", "≈": "~", "\u2010": "-", "\u2011": "-", "₼": "AZN"})
_one_at_a_time = threading.Lock()  # ReportLab's fonts are shared; a page takes milliseconds


@cache
def _letters() -> frozenset[int]:
    """Load the font once. The letters it has."""
    for name, file in ((NORMAL, "Regular.ttf"), (BOLD, "Bold.ttf")):
        pdfmetrics.registerFont(TTFont(name, FONTS / file))
    pdfmetrics.registerFontFamily(NORMAL, normal=NORMAL, bold=BOLD, italic=NORMAL, boldItalic=BOLD)
    return frozenset(pdfmetrics.getFont(NORMAL).face.charToGlyph)


def _shown(text: str) -> str:
    """The text in letters the font has. Icons are left out; a missing letter must never become an empty box."""
    letters, out = _letters(), []
    for letter in unicodedata.normalize("NFC", text).translate(PLAIN):
        if ord(letter) in letters:
            out.append(letter)
            continue
        simple = unicodedata.normalize("NFKC", letter)  # such as a wide letter, or two letters joined into one
        if all(ord(c) in letters for c in simple):
            out.append(simple)
        elif unicodedata.category(letter) not in ("So", "Sk", "Cf", "Mn") or unicodedata.combining(letter):
            raise PdfFailed("The font lacks a letter")
    return "".join(out)


def _style(
    size: float, *, bold: bool = False, color: str = DARK, before: float = 0, after: float = 3, keep: int = 0, **more
):
    font = BOLD if bold else NORMAL
    return ParagraphStyle(
        "", fontName=font, fontSize=size, leading=size * 1.25, textColor=HexColor(f"#{color}"),
        spaceBefore=before, spaceAfter=after, keepWithNext=keep, **more,
    )  # fmt: skip


TEXT = _style(10)
NAME = _style(24, bold=True, color=BLUE, after=2)
HEADLINE, TAG = _style(13, bold=True), _style(10, color=GREY)
HEADING = _style(12.5, bold=True, color=BLUE, before=11, after=4, keep=1)
ENTRY = _style(11.5, bold=True, before=8, after=1, keep=1)
PROJECT = _style(10, bold=True, color=BLUE, before=5, after=1, keep=1)
ORGANIZATION = _style(10, color=GREY, keep=1)
BULLET = _style(10, after=1.5, leftIndent=14, bulletIndent=4, bulletFontName=NORMAL, bulletFontSize=10)
LETTER, FIRST = _style(11, after=9), _style(11, before=24, after=9)
SIGNED = _style(11, after=0)


def _p(text: str, style: ParagraphStyle = TEXT, *, label: str = "", bullet: bool = False) -> Paragraph:
    # Escaped, because ReportLab reads tags in a paragraph.
    bold = f"<b>{escape(_shown(label))}:</b> " if label else ""
    return Paragraph(bold + escape(_shown(text)), style, bulletText="•" if bullet else None)


def _dated(entry: Entry, style: ParagraphStyle) -> Flowable:
    """The title with its dates at the right. Stored in this order, because CV readers go by it."""
    if not entry.dates:
        return _p(entry.title, style)
    right = ParagraphStyle(
        "", TEXT, alignment=TA_RIGHT, textColor=HexColor(f"#{GREY}"), leading=style.leading, spaceAfter=0
    )
    dates = _p(entry.dates, right)
    width = min(pdfmetrics.stringWidth(_shown(entry.dates), NORMAL, right.fontSize) + 1, WIDTH / 2)
    row = Table([[_p(entry.title, style), dates]], [WIDTH - width - 12, width + 12])
    row.setStyle(
        [(f"{side}PADDING", (0, 0), (-1, -1), 0) for side in ("LEFT", "RIGHT", "TOP", "BOTTOM")]
        + [("VALIGN", (0, 0), (-1, -1), "TOP")]
    )
    row.spaceBefore, row.spaceAfter, row.keepWithNext = style.spaceBefore, style.spaceAfter, style.keepWithNext
    return row


def _entry_pdf(entry: Entry, style: ParagraphStyle) -> list[Flowable]:
    parts = [_dated(entry, style)]
    if entry.organization:
        parts.append(_p(entry.organization, ORGANIZATION))
    parts += [_p(bullet, BULLET, bullet=True) for bullet in entry.bullets]
    parts += [_p(technologies, label="Technologies") for technologies in entry.technologies]
    for project in entry.projects:
        parts += _entry_pdf(project, PROJECT)
    return parts


def _header_pdf(cv: Cv) -> list[Flowable]:
    lines = [_p(headline, TAG if i else HEADLINE) for i, headline in enumerate(cv.headlines)]
    return [_p(cv.name, NAME), *lines, *(_p(" · ".join(line)) for line in (cv.contacts, cv.links) if line)]


def _pdf(cv: Cv, title: str, parts: list[Flowable]) -> bytes:
    out = BytesIO()
    margins = {"leftMargin": 20 * mm, "rightMargin": 20 * mm, "topMargin": 17 * mm, "bottomMargin": 17 * mm}
    page = BaseDocTemplate(out, pagesize=A4, title=f"{cv.name} {title}", author=cv.name, lang="en", **margins)
    no_padding = dict.fromkeys(("leftPadding", "rightPadding", "topPadding", "bottomPadding"), 0)
    frame = Frame(page.leftMargin, page.bottomMargin, page.width, page.height, **no_padding)
    page.addPageTemplates(PageTemplate(frames=[frame]))
    page.build(parts)
    return out.getvalue()


def cv_pdf(cv: Cv) -> bytes:
    with _one_at_a_time:
        parts = _header_pdf(cv)
        if cv.summary:
            parts += [_p("PROFILE", HEADING), *map(_p, cv.summary)]
        for heading, entries in (("EXPERIENCE", cv.experience), ("SELECTED PROJECTS", cv.projects)):
            if entries:
                parts += [_p(heading, HEADING), *(part for e in entries for part in _entry_pdf(e, ENTRY))]
        if cv.skills:
            parts += [_p("SKILLS", HEADING), *(_p(text, label=label) for label, text in cv.skills)]
        if cv.education:
            parts += [_p("EDUCATION", HEADING), *(part for e in cv.education for part in _entry_pdf(e, TEXT))]
        for label, texts in cv.other.items():
            parts += [_p(label or "OTHER", HEADING), *map(_p, texts)]
        return _pdf(cv, "CV", parts)


def letter_pdf(cv: Cv, letter: str) -> bytes:
    with _one_at_a_time:
        parts = [*_header_pdf(cv), _p(GREETING, FIRST), *(_p(text, LETTER) for text in paragraphs(letter))]
        return _pdf(cv, "cover letter", [*parts, _p(CLOSING, SIGNED), _p(cv.name, SIGNED)])
