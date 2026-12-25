"""Prints the text and page count of a PDF or Word file. `extract.read_file` runs it as a program of its own.

It loads nothing from the app, so a harmful file has no settings or keys around it.
"""

import json
import sys
import zipfile
from io import BytesIO

UNPACKED = 50_000_000
MEMORY = 1_000_000_000


def pdf(data: bytes, max_pages: int) -> tuple[str, int]:
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("password")
    if len(reader.pages) > max_pages:
        return "", len(reader.pages)
    return "\n\n".join(page.extract_text() or "" for page in reader.pages), len(reader.pages)


def docx(data: bytes, _: int) -> tuple[str, int]:
    from docx import Document
    from docx.table import Table

    with zipfile.ZipFile(BytesIO(data)) as z:
        if sum(f.file_size for f in z.infolist()) > UNPACKED:
            raise ValueError("too big when unpacked")
    document, lines = Document(BytesIO(data)), []
    headers = [p.text for section in document.sections for p in section.header.paragraphs]
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                lines.append("\n".join(dict.fromkeys(c.text.strip() for c in row.cells if c.text.strip())))
        else:
            lines.append(block.text)
    return "\n".join([*dict.fromkeys(headers), *lines]), 0


if __name__ == "__main__":
    if sys.platform != "win32":  # Windows has no such limit; there the time limit has to do
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    result = {"pdf": pdf, "docx": docx}[sys.argv[1]](sys.stdin.buffer.read(), int(sys.argv[2]))
    sys.stdout.write(json.dumps(result))  # ASCII only, so no encoding can go wrong
