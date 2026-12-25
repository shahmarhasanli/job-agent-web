"""Get the text out of an uploaded CV.

Files come from strangers, so `read_file` parses them in a separate process that is stopped when it takes too long.
"""

import json
import os
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

MAX_FILE = 5_000_000
MAX_PAGES = 10
MAX_TEXT = 40_000
MIN_TEXT = 100  # less than this can't be a CV, so a PDF is probably a scan or a photo, which can't be read
SECONDS = 20
_turns = threading.Semaphore(4)  # files read at once, so many uploads can't use up the server
PARSER = Path(__file__).with_name("parse_file.py")


@dataclass
class CvText:
    text: str
    kind: str  # pdf, docx or text


class Unreadable(Exception):
    """`code` is file_type, file_too_big, file_unreadable, too_long, scan or no_text."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def clean(text: str) -> str:
    text = "".join(c for c in text if c in "\n\t" or c.isprintable())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in text.splitlines())).strip()


def read_file(data: bytes) -> CvText:
    if len(data) > MAX_FILE:
        raise Unreadable("file_too_big")
    # The content decides, not the file's name.
    kind = "pdf" if b"%PDF-" in data[:1024] else "docx" if data.startswith(b"PK\x03\x04") else ""
    if not kind:
        raise Unreadable("file_type")
    try:
        with _turns:
            done = subprocess.run(
                [sys.executable, "-I", str(PARSER), kind, str(MAX_PAGES)],
                input=data,
                capture_output=True,
                timeout=SECONDS,
                env={k: v for k, v in os.environ.items() if k == "SYSTEMROOT"},  # Windows needs this one
            )
        if done.returncode:
            raise Unreadable("file_unreadable")
        text, pages = json.loads(done.stdout)
    except (subprocess.TimeoutExpired, ValueError) as e:
        raise Unreadable("file_unreadable") from e
    if pages > MAX_PAGES:
        raise Unreadable("too_long")
    return _checked(CvText(clean(text), kind))


def read_text(text: str) -> CvText:
    return _checked(CvText(clean(text), "text"))


def _checked(cv: CvText) -> CvText:
    if len(cv.text) > MAX_TEXT:
        raise Unreadable("too_long")
    if len(cv.text) < MIN_TEXT:
        raise Unreadable("scan" if cv.kind == "pdf" else "no_text")
    return cv
