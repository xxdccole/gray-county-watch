#!/usr/bin/env python3
"""Render the whole Minutes Book (book/all/) to book/gray-county-minutes-book.pdf.

Uses WeasyPrint if it is installed; otherwise it skips quietly.
The PDF is only re-rendered when the book page changed (hash kept in
book/pdf-source.sha256), so nightly rebuilds don't churn the file.
Site URLs are mapped to this checkout, so the PDF uses local CSS, not the live site's.
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from book import PDF_NAME  # noqa: E402
from common import ROOT, base_url, load_config  # noqa: E402

SRC = ROOT / "book" / "all" / "index.html"
OUT = ROOT / "book" / PDF_NAME
STAMP = ROOT / "book" / "pdf-source.sha256"
PRINT_CSS = """
@page { size: letter; margin: 0.8in 0.75in 0.85in;
  @bottom-center { content: "Gray County Watch · The Minutes Book · " counter(page); font: 8.5pt "Source Sans 3", sans-serif; color: #666; } }
@page :first { @bottom-center { content: none; } }
html { font-size: 10pt; }
.book-toc-all .toc-chapter h3 a::after { content: leader(". ") target-counter(attr(href url), page); font-weight: 400; }
.book-toc-all .toc-meetings a::after { content: " · p. " target-counter(attr(href url), page); font-weight: 400; color: #555; }
.book-toc-all .toc-meetings > li { grid-template-columns: 9.6rem 1fr; }
.book-cover h1 { font-size: 34pt; }
.book-chapter > h1 { font-size: 30pt; margin: 0 0 0.4rem; }
.book-meeting h2 { font-size: 13pt; }
h1, h2, h3, h4 { bookmark-level: none; }
.book-cover h1 { bookmark-level: 1; bookmark-label: "The Minutes Book"; }
.book-toc-all > h2 { bookmark-level: 1; }
.book-chapter > h1 { bookmark-level: 1; bookmark-label: "Chapter " content(); }
.book-meeting h2 { bookmark-level: 2; bookmark-label: content(); }
.book-date { display: block; }
"""


def render_weasyprint(html: str, base: str, out: Path) -> bool:
    try:
        from weasyprint import CSS, HTML
    except Exception:  # noqa: BLE001
        return False
    # Load the stylesheet and images from this checkout rather than the live site.
    local = ROOT.resolve().as_uri() + "/"
    for rel in ("css/", "img/", "js/"):
        html = html.replace(base + rel, local + rel)
    HTML(string=html, base_url=local).write_pdf(str(out), stylesheets=[CSS(string=PRINT_CSS)])
    return True


def main() -> int:
    force = "--force" in sys.argv
    if not SRC.exists():
        print("book/all/index.html missing; run build.py first")
        return 0
    # Drop the cache-busting ?v= queries: the PDF loads assets from this checkout, and
    # only the page text and the stylesheet decide whether it needs re-rendering.
    html = re.sub(r'(\.(?:css|js))\?v=[0-9a-f]+', r'\1', SRC.read_text(encoding="utf-8"))
    css = (ROOT / "css" / "style.css").read_text(encoding="utf-8")
    digest = hashlib.sha256((html + PRINT_CSS + css).encode("utf-8")).hexdigest()
    if not force and OUT.exists() and STAMP.exists() and STAMP.read_text().strip() == digest:
        print("book PDF up to date")
        return 0
    base = base_url(load_config())
    # Links inside the one-page book point at its own anchors.
    html = html.replace(base + "book/all/#", "#")
    tmp = OUT.with_suffix(".pdf.tmp")
    try:
        if not render_weasyprint(html, base, tmp):
            print("WeasyPrint is not installed; book PDF not rendered (pip install weasyprint)")
            return 0
    except Exception as exc:  # noqa: BLE001
        print(f"book PDF not rendered: {exc!r}")
        tmp.unlink(missing_ok=True)
        return 0
    if tmp.stat().st_size < 10_000:
        tmp.unlink(missing_ok=True)
        print("book PDF looked empty; kept the previous one")
        return 0
    tmp.replace(OUT)
    STAMP.write_text(digest + "\n", encoding="utf-8")
    print(f"rendered {OUT.relative_to(ROOT).as_posix()} ({OUT.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
