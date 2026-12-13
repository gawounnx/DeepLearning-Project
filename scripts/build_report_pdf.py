"""Render docs/report/project-report.md to an A4 PDF with a headless Chrome/Edge.

Usage:
    python scripts/build_report_pdf.py --overwrite
    python scripts/build_report_pdf.py --browser "<path to chrome.exe or msedge.exe>"
    python scripts/build_report_pdf.py --with-abstract --overwrite   # keep the 요약 on page 2

An existing PDF is never replaced without ``--overwrite``.
The Markdown is turned into HTML with markdown-it-py (the ``ml`` extra), styled for print,
and printed by the browser so that Korean text, tables and the report figures keep their layout.
The page count is printed so the length of the report can be checked.
Page 1 is a cover (title block + ``figures/cover_layer_weights.png``); the Markdown abstract
("요약") is left out of the PDF unless ``--with-abstract`` is given.
"""

from __future__ import annotations

import argparse
import html
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = REPO / "docs" / "report" / "project-report.md"
BROWSER_CANDIDATES = (
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
    "google-chrome",
    "chromium",
    "msedge",
)

ACCENT = "#1f3a5f"

CSS = """
/* Readability first: page count is allowed to grow (the professor allowed more than 6 pages). */
@page {
  size: A4; margin: 22mm 19mm 20mm 19mm;
  @top-right { content: "ModernBERT-base 층 결합 분류 연구"; font: 7.5pt "Noto Sans KR", sans-serif;
               color: #8a8f98; vertical-align: bottom; padding-bottom: 4mm; }
  @bottom-center { content: counter(page) " / " counter(pages);
                   font: 8pt "Noto Sans KR", sans-serif;
                   color: #8a8f98; vertical-align: top; padding-top: 4mm; }
}
@page :first { @top-right { content: none; } @bottom-center { content: none; } }
:root { --accent: ACCENT_COLOR; --rule: #c9ced6; --soft: #f3f5f8; --muted: #5b6270; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body {
  font-family: "Noto Sans KR", "Malgun Gothic", "NanumGothic", sans-serif;
  font-size: 10pt; line-height: 1.68; color: #1d2128; background: #fff; margin: 0;
  word-break: keep-all; overflow-wrap: break-word; font-variant-numeric: tabular-nums;
  orphans: 3; widows: 3;
}
strong { font-weight: 700; color: #11161d; }

/* ---- cover ---- */
/* The page content box is 255mm tall; 250mm leaves slack so the cover never spills to page 2.
   Title block sits high, the figure is pinned to the bottom edge of the page. */
.cover { break-after: page; height: 250mm; box-sizing: border-box; padding-top: 32mm;
         display: flex; flex-direction: column; }
.cover .kicker { font-size: 9.5pt; letter-spacing: 0.04em; color: var(--accent); font-weight: 700;
                 margin: 0 0 12pt; }
.cover h1 { font-size: 29pt; line-height: 1.28; margin: 0 0 12pt; color: #0f1724; font-weight: 800;
            letter-spacing: -0.015em; }
.cover .subtitle { font-size: 14.5pt; font-weight: 500; color: var(--muted); margin: 0 0 24pt;
                   border: 0; padding: 0; }
.cover .rule { height: 3pt; width: 46mm; background: var(--accent); margin: 0 0 18pt; }
.cover .authors { font-size: 10.5pt; line-height: 1.6; color: #2b313b; margin: 2pt 0; }
.cover-art { margin: auto 0 0; padding-top: 7mm; border-top: 0.5pt solid var(--rule);
             text-align: center; }
.cover-art img { width: 100%; max-width: 100%; display: block; }
.abstract { background: var(--soft); border-top: 2pt solid var(--accent); padding: 12pt 16pt 10pt;
            margin: 0 0 6pt; break-inside: avoid; }
.abstract h3 { margin: 0 0 6pt; font-size: 11pt; color: var(--accent); letter-spacing: 0.08em; }
.abstract p, .abstract li { font-size: 9.6pt; line-height: 1.65; }
.abstract ul { margin-bottom: 2pt; }

/* ---- headings ---- */
h2 { font-size: 15pt; margin: 22pt 0 10pt; padding: 0 0 5pt; color: #0f1724; font-weight: 800;
     border-bottom: 1.4pt solid var(--accent); break-after: avoid; }
h2 .num { color: var(--accent); margin-right: 6pt; }
h3 { font-size: 11.6pt; margin: 16pt 0 6pt; color: var(--accent); font-weight: 700;
     break-after: avoid; }
h2 + h3 { margin-top: 8pt; }
hr { display: none; }

/* ---- text ---- */
p { margin: 5pt 0; text-align: left; }
li { margin: 3pt 0; text-align: left; }
ul, ol { margin: 5pt 0; padding-left: 16pt; }
li::marker { color: var(--accent); }
li > ul { margin: 2pt 0 3pt; }
code { font-family: Consolas, "D2Coding", monospace; font-size: 8.6pt; background: var(--soft);
       border: 0.5pt solid #e1e5ea; padding: 0 2.5pt; border-radius: 2pt; overflow-wrap: anywhere;
       word-break: normal; }
blockquote { margin: 8pt 0 10pt; padding: 8pt 14pt; background: var(--soft);
             border-left: 3pt solid var(--accent); }
blockquote p { margin: 0; font-weight: 500; color: #1b2433; }

/* ---- tables (booktabs style) ---- */
table { border-collapse: collapse; width: 100%; margin: 2pt 0 14pt; font-size: 8.4pt;
        line-height: 1.45; }
caption { caption-side: top; text-align: left; font-size: 9pt; color: var(--muted);
          padding: 0 0 4pt; break-after: avoid; }
caption strong { color: var(--accent); }
thead { display: table-header-group; }
thead tr { border-top: 1.2pt solid #1d2128; border-bottom: 0.7pt solid #1d2128; }
tbody tr:last-child { border-bottom: 1.2pt solid #1d2128; }
tbody tr { border-top: 0.4pt solid #e3e6eb; break-inside: avoid; }
/* Keep the header with at least the first two rows when a long table splits. */
tbody tr:nth-child(-n+2) { break-before: avoid; }
tbody tr:nth-child(even) { background: #f8f9fb; }
th { text-align: left; font-weight: 700; padding: 4pt 6pt; background: #eef1f5;
     vertical-align: bottom; }
td { padding: 3.6pt 6pt; vertical-align: top; }
td:first-child { white-space: nowrap; font-weight: 500; }
td.verdict-yes strong, td.verdict-no strong {
  display: inline-block; padding: 0.5pt 6pt; border-radius: 8pt;
  font-size: 7.8pt; white-space: nowrap; }
td.verdict-yes strong { background: #e3efe6; color: #1e5b32; }
td.verdict-no strong { background: #f6e6e3; color: #8a2f22; }
table.small { break-inside: avoid; }

/* ---- figures ---- */
figure { margin: 10pt 0 14pt; break-inside: avoid; text-align: center; }
figure img { display: block; margin: 0 auto 6pt; max-width: 88%; max-height: 118mm; }
figure img[src$="fig0_architecture.png"] { max-width: 100%; }
figure img[src$="fig4_layer_weights.png"] { max-width: 72%; }
figcaption { text-align: left; font-size: 8.8pt; line-height: 1.55; color: var(--muted);
             border-top: 0.5pt solid var(--rule); padding-top: 5pt; margin: 0 4%; }
figcaption strong { color: var(--accent); }

/* ---- references / appendix ---- */
.refs li { font-size: 9pt; line-height: 1.5; padding-left: 14pt; text-indent: -14pt;
           list-style: none; }
.refs ul { padding-left: 0; }
""".replace("ACCENT_COLOR", ACCENT)


def find_browser(explicit: str | None) -> str:
    for candidate in ([explicit] if explicit else []) + list(BROWSER_CANDIDATES):
        if candidate and (Path(candidate).is_file() or shutil.which(candidate)):
            return candidate
    raise SystemExit("no Chrome/Edge found; pass --browser <path>")


def _figures(body: str) -> str:
    """Turn an image paragraph (and the bold "그림 N." paragraph after it) into <figure>."""

    def repl(m: re.Match[str]) -> str:
        src, alt, caption = m.group(1), m.group(2), m.group(3)
        cap = caption if caption is not None else html.escape(alt)
        return f'<figure><img src="{src}" alt="{alt}"><figcaption>{cap}</figcaption></figure>'

    return re.sub(
        r'<p><img src="([^"]+)" alt="([^"]*)" ?/?></p>\s*'
        r'(?:<p>(<strong>그림 \d+\..*?)</p>)?',
        repl,
        body,
        flags=re.S,
    )


def _table_captions(body: str) -> str:
    """Move a bold "표 N." paragraph directly above a table into the table's <caption>."""
    body = re.sub(
        r"<p>(<strong>표 [A-Z]?\d+\..*?)</p>\s*<table>",
        r"<table><caption>\1</caption>",
        body,
        flags=re.S,
    )
    # Short tables stay on one page; long ones may split between rows (header repeats).
    def mark(m: re.Match[str]) -> str:
        rows = m.group(0).count("<tr>")
        if rows > 9:
            return m.group(0)
        return m.group(0).replace("<table>", '<table class="small">', 1)

    return re.sub(r"<table>.*?</table>", mark, body, flags=re.S)


def _verdicts(body: str) -> str:
    """Show the verdict cells of the judgment table as coloured badges."""
    for pattern, cls in ((r"지지[^<]*", "verdict-yes"), (r"효과 없음", "verdict-no")):
        body = re.sub(
            rf"<td><strong>({pattern})</strong>", rf'<td class="{cls}"><strong>\1</strong>', body
        )
    return body


COVER_ART = "figures/cover_layer_weights.png"  # made by scripts/make_cover_figure.py


def _cover(body: str, base_dir: Path, with_abstract: bool) -> str:
    """Put the title block (and the cover graphic, if made) on page 1.

    The Markdown abstract ("요약") is left out of the PDF unless ``with_abstract``; then it opens
    page 2. The Markdown and the Word file keep it either way.
    """
    m = re.search(r"<h2>\d+\.", body)
    if not m or not body.startswith("<h1>"):
        return body
    head, rest = body[: m.start()], body[m.start() :]
    split = head.find("<h3>")
    top, abstract = (head, "") if split < 0 else (head[:split], head[split:])
    top = re.sub(r"<h2>(.*?)</h2>", r'<p class="subtitle">\1</p>', top, count=1)
    paras = re.findall(r"<p>(.*?)</p>", top)
    kicker = paras[0] if paras else ""
    authors = "".join(f'<p class="authors">{p}</p>' for p in paras[1:])
    title = re.search(r"<h1>.*?</h1>", top)
    subtitle = re.search(r'<p class="subtitle">.*?</p>', top)
    art = (
        f'<div class="cover-art"><img src="{COVER_ART}" alt=""></div>'
        if (base_dir / COVER_ART).is_file()
        else ""
    )
    cover = (
        f'<section class="cover"><p class="kicker">{kicker}</p>'
        f"{title.group(0) if title else ''}{subtitle.group(0) if subtitle else ''}"
        f'<div class="rule"></div>{authors}{art}</section>'
    )
    if not (with_abstract and abstract):
        return cover + rest
    return cover + f'<div class="abstract">{abstract}</div>' + rest


def markdown_to_html(text: str, base_dir: Path, title: str, with_abstract: bool = False) -> str:
    try:
        from markdown_it import MarkdownIt
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise SystemExit("markdown-it-py is required (pip install markdown-it-py)") from exc
    body = MarkdownIt("commonmark", {"html": False}).enable("table").render(text)
    # Keep "mean ± SD" together so table cells wrap only between values.
    body = body.replace(" ± ", " ± ")
    # "&nbsp;" spacer paragraphs and horizontal rules only add gaps in print.
    body = re.sub(r"<p>[\s\u00a0]*</p>\n?", "", body)
    body = re.sub(r"<hr ?/?>\n?", "", body)
    body = _figures(body)
    body = _table_captions(body)
    body = _verdicts(body)
    body = _cover(body, base_dir, with_abstract)
    body = re.sub(r"<h2>(\d+)\. ", r'<h2><span class="num">\1.</span>', body)
    refs = r"(<h2>참고문헌</h2>\s*)(<ul>.*?</ul>)"
    body = re.sub(refs, r'\1<div class="refs">\2</div>', body, flags=re.S)
    return (
        "<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
        f"<base href='{base_dir.as_uri()}/'><title>{html.escape(title)}</title>"
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )


def count_pages(pdf: Path) -> int:
    data = pdf.read_bytes()
    counts = [int(n) for n in re.findall(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)", data)]
    if counts:
        return max(counts)
    return len(re.findall(rb"/Type\s*/Page\b(?!s)", data))


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=None, help="default: <source>.pdf")
    parser.add_argument("--browser", default=None)
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace the PDF if it already exists (default: refuse)",
    )
    parser.add_argument(
        "--with-abstract",
        action="store_true",
        help="keep the Markdown abstract (요약) on page 2 (default: leave it out of the PDF)",
    )
    args = parser.parse_args(argv)

    source = args.source.resolve()
    output = (args.output or source.with_suffix(".pdf")).resolve()
    if output.exists() and not args.overwrite:
        raise SystemExit(f"refusing to overwrite {output}; pass --overwrite to replace it")
    text = source.read_text(encoding="utf-8")
    title = next((ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")), source.stem)
    browser = find_browser(args.browser)

    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "report.html"
        html_text = markdown_to_html(text, source.parent, title, args.with_abstract)
        page.write_text(html_text, encoding="utf-8")
        output.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                "--allow-file-access-from-files",
                f"--user-data-dir={Path(tmp) / 'profile'}",
                f"--print-to-pdf={output}",
                page.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
    if not output.is_file():
        raise SystemExit(f"the browser did not write {output}")
    print(f"[report-pdf] wrote {output} ({count_pages(output)} pages)")


if __name__ == "__main__":
    main(sys.argv[1:])
