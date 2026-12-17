"""Bangun bookmarklet dari collector.js.

    python bookmarklet/build.py

Hasil: bookmarklet/bookmarklet.txt (isi kolom URL bookmark).
"""
from pathlib import Path
from urllib.parse import quote

here = Path(__file__).resolve().parent
src = (here / "collector.js").read_text(encoding="utf-8")
src = src[src.index("(async () =>"):]
code = "\n".join(line.strip() for line in src.splitlines() if line.strip() and not line.strip().startswith("//"))
out = "javascript:" + quote(code, safe="")
(here / "bookmarklet.txt").write_text(out, encoding="utf-8")
print(f"{len(out):,} karakter -> {here / 'bookmarklet.txt'}")
