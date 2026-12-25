"""Makes the PDF font from the font of the pages: one file for normal and one for bold text, with all its letters.

    uv run --with fonttools --with brotli python -m scripts.pdf_font

Only needed when the pages get another font. The licence keeps the name "Source" for the original, so ours has another.
"""

from tempfile import TemporaryDirectory

from fontTools.merge import Merger, Options
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

from app.core.config import ROOT

SOURCE = ROOT / "web" / "node_modules" / "@fontsource-variable" / "source-sans-3"
TARGET = ROOT / "app" / "features" / "applications" / "fonts"
KEPT = {"GlyphOrder", "cmap", "glyf", "head", "hhea", "hmtx", "loca", "maxp", "name", "OS/2", "post"}


def make(name: str, weight: int) -> None:
    with TemporaryDirectory() as folder:
        parts = []
        # Latin first, because the first part decides the font's measures.
        for file in sorted(SOURCE.glob("files/*-normal.woff2"), key=lambda p: "3-latin-wght" not in p.name):
            font = instantiateVariableFont(TTFont(file), {"wght": weight})
            font.flavor = None
            for table in set(font.keys()) - KEPT:
                del font[table]
            parts.append(f"{folder}/{file.stem}.ttf")
            font.save(parts[-1])
        merged = Merger(Options(drop_tables=[])).merge(parts)
    names = merged["name"]
    names.names = [n for n in names.names if n.nameID in (0, 13, 14)]  # copyright and licence
    for number, text in ((1, "Job Agent Sans"), (2, name), (4, f"Job Agent Sans {name}"), (6, f"JobAgentSans-{name}")):
        names.setName(text, number, 3, 1, 0x409)
    TARGET.mkdir(exist_ok=True)
    merged.save(TARGET / f"{name}.ttf")


if __name__ == "__main__":
    make("Regular", 400)
    make("Bold", 700)
    (TARGET / "LICENSE.txt").write_bytes((SOURCE / "LICENSE").read_bytes())
