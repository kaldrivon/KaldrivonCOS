#!/usr/bin/env python3
"""Build the handbook's single-file HTML and PDF editions from docs/handbook/*.md.

Needs pandoc (HTML) and wkhtmltopdf (PDF). Output: docs/handbook/dist/handbook.html and handbook.pdf.
The HTML works offline: styles and the search script are inline, no external resources. Mermaid diagrams are kept
as their source text (offline rendering would need a browser engine with the Mermaid library).

    python tools/build_handbook.py            # both editions
    python tools/build_handbook.py --html     # HTML only
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs" / "handbook"
DIST = SRC / "dist"
TITLE = "Building a Telecom Observability Platform with Python, Canonical Kubernetes, Juju and COS"

CSS = """
:root{--bg:#fff;--fg:#1b1b1b;--muted:#5a5a5a;--code:#f4f4f4;--line:#ddd;--link:#0b5cad}
@media (prefers-color-scheme:dark){:root{--bg:#121212;--fg:#e6e6e6;--muted:#a8a8a8;--code:#1e1e1e;--line:#333;--link:#7ab7ff}}
html[data-theme=light]{--bg:#fff;--fg:#1b1b1b;--muted:#5a5a5a;--code:#f4f4f4;--line:#ddd;--link:#0b5cad}
html[data-theme=dark]{--bg:#121212;--fg:#e6e6e6;--muted:#a8a8a8;--code:#1e1e1e;--line:#333;--link:#7ab7ff}
body{background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,-apple-system,"Segoe UI",Ubuntu,sans-serif;
 max-width:60rem;margin:0 auto;padding:1rem 1.5rem 4rem}
a{color:var(--link)} h1,h2,h3{line-height:1.25} h1{border-top:2px solid var(--line);padding-top:1.5rem;margin-top:3rem}
pre,code{background:var(--code);font-family:ui-monospace,"Ubuntu Mono",Consolas,monospace;font-size:.88em}
pre{padding:.8rem;overflow-x:auto;border-radius:4px} code{padding:0 .2em}
table{border-collapse:collapse;margin:1rem 0;display:block;overflow-x:auto} th,td{border:1px solid var(--line);padding:.3rem .5rem;vertical-align:top}
#TOC{border:1px solid var(--line);padding:.5rem 1rem;border-radius:4px} #TOC ul{padding-left:1.2rem}
#bar{position:sticky;top:0;background:var(--bg);padding:.5rem 0;border-bottom:1px solid var(--line);display:flex;gap:.5rem;z-index:2}
#q{flex:1;padding:.4rem;background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:4px}
#bar button{background:var(--code);color:var(--fg);border:1px solid var(--line);border-radius:4px;padding:.3rem .7rem}
#hits{font-size:.9em;color:var(--muted)} mark{background:#ffd54a;color:#000}
@media print{#bar{display:none} body{max-width:none;font-size:11pt} h1{page-break-before:always}}
"""

PRINT_CSS = """
body{max-width:none;font-size:11pt;color:#000;background:#fff} h1:not(.title){page-break-before:always;border-top:none}
pre,table{page-break-inside:avoid}
"""

JS = """
(function(){
 var q=document.getElementById('q'),hits=document.getElementById('hits'),t=document.getElementById('theme');
 t.onclick=function(){var h=document.documentElement,c=h.getAttribute('data-theme');
  h.setAttribute('data-theme',c==='dark'?'light':(c==='light'?'':'dark'));t.textContent='Theme: '+(h.getAttribute('data-theme')||'auto')};
 function clear(){document.querySelectorAll('mark').forEach(function(m){m.replaceWith(document.createTextNode(m.textContent))});document.body.normalize()}
 q.addEventListener('keydown',function(e){if(e.key!=='Enter')return;clear();var s=q.value.trim();if(s.length<2){hits.textContent='';return}
  var w=document.createTreeWalker(document.querySelector('main'),NodeFilter.SHOW_TEXT),n,found=[],re=new RegExp(s.replace(/[.*+?^${}()|[\\]\\\\]/g,'\\\\$&'),'gi');
  while(n=w.nextNode()){if(re.test(n.nodeValue))found.push(n);re.lastIndex=0}
  found.forEach(function(n){var sp=document.createElement('span');sp.innerHTML=n.nodeValue.replace(/[&<>]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;'}[c]}).replace(re,function(m){return'<mark>'+m+'</mark>'});n.replaceWith(sp)});
  var m=document.querySelectorAll('mark');hits.textContent=m.length+' match(es)';if(m.length)m[0].scrollIntoView({block:'center'})});
})();
"""


def ordered_sources() -> list[Path]:
    chapters = sorted(SRC.glob("[0-2][0-9]-*.md"))
    return [SRC / "README.md", *chapters, SRC / "walkthroughs.md", SRC / "quick-reference.md", SRC / "glossary.md"]


def combined_markdown() -> str:
    parts = []
    for f in ordered_sources():
        t = f.read_text(encoding="utf-8")
        if f.name == "README.md":
            t = t.split("\n", 1)[1]                      # the title comes from pandoc metadata
        # links between chapter files become in-document anchors to the chapter heading
        t = re.sub(r"\]\((\d\d-[a-z0-9-]+)\.md\)", lambda m: f"](#{_anchor(m.group(1))})", t)
        parts.append(t.strip() + "\n")
    return "\n\n".join(parts)


def _anchor(stem: str) -> str:
    first = (SRC / f"{stem}.md").read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip().lower()
    return re.sub(r"[^a-z0-9 -]", "", first).replace(" ", "-")


def build_html(for_print: bool = False) -> Path:
    if not shutil.which("pandoc"):
        sys.exit("pandoc is not installed")
    DIST.mkdir(exist_ok=True)
    out = DIST / ("handbook-print.html" if for_print else "handbook.html")
    with tempfile.TemporaryDirectory() as tmp:
        md = Path(tmp) / "handbook.md"
        md.write_text(combined_markdown(), encoding="utf-8")
        before = Path(tmp) / "before.html"
        bar = ('<div id="bar"><input id="q" placeholder="Search (Enter)"><span id="hits"></span>'
               '<button id="theme">Theme: auto</button></div>')
        before.write_text(("" if for_print else bar) + "<main>", encoding="utf-8")
        after = Path(tmp) / "after.html"
        after.write_text("</main>" + ("" if for_print else f"<script>{JS}</script>"), encoding="utf-8")
        header = Path(tmp) / "header.html"
        css = CSS + (PRINT_CSS if for_print else "")
        header.write_text(f"<style>{css}</style>", encoding="utf-8")
        subprocess.run(["pandoc", str(md), "-f", "gfm", "-t", "html5", "--standalone", "--toc", "--toc-depth=2",
                        "--metadata", f"title={TITLE}",
                        "--metadata", f"subtitle=A practical engineering guide using the Kaldrivon SMO Observability Connector — Janos Korognai / Kaldrivon — built {date.today().isoformat()}",
                        "--include-in-header", str(header), "--include-before-body", str(before),
                        "--include-after-body", str(after), "-o", str(out)], check=True)
    return out


def build_pdf(html: Path) -> Path:
    if not shutil.which("wkhtmltopdf"):
        sys.exit("wkhtmltopdf is not installed")
    out = DIST / "handbook.pdf"
    subprocess.run(["wkhtmltopdf", "--quiet", "--enable-local-file-access", "--print-media-type",
                    "--page-size", "A4", "--margin-top", "18mm", "--margin-bottom", "18mm",
                    "--margin-left", "16mm", "--margin-right", "16mm",
                    "--footer-center", "[page] / [topage]", "--footer-font-size", "8",
                    str(html), str(out)], check=True)
    _drop_blank_first_page(out)
    return out


def _drop_blank_first_page(pdf: Path) -> None:
    """wkhtmltopdf (unpatched Qt) can emit an empty first page; remove it when it has no text."""
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        return
    r = PdfReader(str(pdf))
    if len(r.pages) > 1 and not (r.pages[0].extract_text() or "").strip():
        w = PdfWriter()
        for pg in r.pages[1:]:
            w.add_page(pg)
        with open(pdf, "wb") as f:
            w.write(f)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--html", action="store_true", help="HTML only")
    a = ap.parse_args()
    html = build_html()
    print(f"wrote {html.relative_to(ROOT)} ({html.stat().st_size // 1024} kB)")
    if not a.html:
        printable = build_html(for_print=True)
        pdf = build_pdf(printable)
        printable.unlink()
        print(f"wrote {pdf.relative_to(ROOT)} ({pdf.stat().st_size // 1024} kB)")


if __name__ == "__main__":
    main()
