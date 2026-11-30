#!/usr/bin/env python
"""make_pdf.py -- typeset this repository's paper (Markdown) as paper.pdf, a print PDF with a real text layer.

Page 1 carries the title (large), the author line "Moki & Julio", the date and version and the concept DOI (both from
CITATION.cff), and the abstract (the paper's own "Abstract" section if it has one, else the bold claim under the README
title). The body is the paper text as written: GitHub-style maths ($`...`$, $...$ and ```math blocks) is typeset with
KaTeX, local SVG/PNG figures are embedded, relative links point to the files on GitHub. PDF metadata: Title, Author,
Subject (the claim), Keywords (.zenodo.json / CITATION.cff).

Route: Markdown -> HTML (markdown-it-py) -> maths by KaTeX under Node.js -> print to PDF by headless Chrome or Edge ->
page numbers and metadata by PyMuPDF. Everything runs locally; nothing is fetched from the network.

Needs: Python 3.9+ with markdown-it-py, PyYAML and PyMuPDF; Node.js; KaTeX 0.16 (`npm install katex@0.16.11` in any
folder, then pass --katex <that folder>/node_modules/katex or set MAKE_PDF_KATEX); Chrome or Edge.

    python tools/make_pdf.py                     # writes paper.pdf next to the paper
    python tools/make_pdf.py --paper NOTE.md --katex D:/somewhere/node_modules/katex
    python tools/make_pdf.py --html out.html     # also keep the intermediate HTML
"""
import argparse
import base64
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import yaml
from markdown_it import MarkdownIt

OWNER = "Hashirama1337s"
AUTHOR = "Moki & Julio"
PAPER_NAMES = ("paper.md", "PAPER.md", "NOTE.md", "TECHNICAL.md")
BROWSERS = (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/microsoft-edge",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

TEMPLATE = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{{TITLE_TEXT}}</title>
<meta name="author" content="Moki &amp; Julio">
<style>
{{KATEX_CSS}}
</style>
<style>
@page { size: A4; margin: 20mm 19mm 22mm 19mm; }
html { background: #ffffff; }
body { margin: 0; background: #ffffff; color: #111111; font-family: "STIX Two Text", Cambria, Georgia, "Times New Roman", serif;
       font-size: 10.4pt; line-height: 1.42; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
a { color: #1a4b8c; text-decoration: none; }
p { margin: 0 0 0.62em 0; text-align: left; orphans: 3; widows: 3; }

/* page 1: title, authors, date and version, DOI, abstract (Google Scholar inclusion layout) */
header.front { margin: 0 0 1.1em 0; }
h1.title { font-size: 21pt; line-height: 1.22; font-weight: 700; margin: 0 0 0.55em 0; letter-spacing: -0.005em; }
p.authors { font-size: 13pt; margin: 0 0 0.35em 0; }
p.dateline, p.doiline, p.repoline { font-size: 10pt; color: #333333; margin: 0 0 0.15em 0; }
section.abstract { margin: 1.1em 0 0 0; padding: 0.75em 1.1em 0.4em 1.1em; border-top: 0.6pt solid #888888;
                   border-bottom: 0.6pt solid #888888; font-size: 10pt; }
section.abstract h2.abstract-head { font-size: 11pt; margin: 0 0 0.4em 0; border: none; padding: 0; }
hr.front-end { display: none; }

/* body */
h1, h2, h3, h4, h5, h6 { font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif; color: #111111;
                         line-height: 1.25; page-break-after: avoid; break-after: avoid; }
main h1 { font-size: 15pt; margin: 1.3em 0 0.5em 0; }
main h2 { font-size: 13.5pt; margin: 1.35em 0 0.5em 0; padding-bottom: 0.15em; border-bottom: 0.5pt solid #bbbbbb; }
main h3 { font-size: 11.5pt; margin: 1.1em 0 0.4em 0; }
main h4, main h5, main h6 { font-size: 10.5pt; margin: 1em 0 0.35em 0; }
ul, ol { margin: 0 0 0.62em 0; padding-left: 1.6em; }
li { margin: 0.12em 0; }
li > p { margin: 0 0 0.3em 0; }
blockquote { margin: 0.6em 0 0.8em 0; padding: 0.35em 0.9em; border-left: 2.5pt solid #9aa7b8; background: #f4f6f9; }
blockquote p:last-child { margin-bottom: 0.1em; }
hr { border: none; border-top: 0.5pt solid #aaaaaa; margin: 1em 0; }
code { font-family: Consolas, "DejaVu Sans Mono", "Courier New", monospace; font-size: 0.88em; background: #f3f3f3;
       padding: 0 0.18em; border-radius: 2px; overflow-wrap: anywhere; }
pre { font-family: Consolas, "DejaVu Sans Mono", "Courier New", monospace; font-size: 8.4pt; line-height: 1.32;
      background: #f5f5f5; border: 0.5pt solid #dddddd; padding: 0.55em 0.75em; white-space: pre-wrap;
      overflow-wrap: anywhere; margin: 0.4em 0 0.9em 0; }
pre code { background: none; padding: 0; font-size: 1em; }
table { border-collapse: collapse; margin: 0.5em 0 1em 0; font-size: 8.6pt; line-height: 1.3; max-width: 100%; }
th, td { border: 0.5pt solid #9a9a9a; padding: 2.5pt 4pt; vertical-align: top; text-align: left; }
th { background: #eef0f3; font-weight: 600; }
tr { page-break-inside: avoid; break-inside: avoid; }
table.squeeze td, table.squeeze th { overflow-wrap: anywhere; }
td img, th img { height: 1.15em; vertical-align: middle; }
img { max-width: 100%; max-height: 225mm; }
p.figure { text-align: center; margin: 0.6em 0 0.4em 0; page-break-inside: avoid; break-inside: avoid; }
p.figure img { display: block; margin: 0 auto; }
.katex { font-size: 1.07em; }
.katex-display { margin: 0.55em 0 0.75em 0; overflow: visible; }
div.math-display { page-break-inside: avoid; break-inside: avoid; }
.katex-error { color: #b00020; }
p.colophon { margin-top: 2em; font-size: 8.5pt; color: #555555; border-top: 0.5pt solid #bbbbbb; padding-top: 0.4em; }
</style>
</head>
<body>
<header class="front">
<h1 class="title">{{TITLE_HTML}}</h1>
<p class="authors">Moki &amp; Julio</p>
<p class="dateline">{{DATELINE}}</p>
<p class="doiline">DOI: <a href="https://doi.org/{{DOI}}">{{DOI}}</a></p>
<p class="repoline">{{REPOLINE}}</p>
<section class="abstract">
<h2 class="abstract-head">Abstract</h2>
{{ABSTRACT_HTML}}
</section>
</header>
<main>
{{BODY_HTML}}
<p class="colophon">{{COLOPHON}}</p>
</main>
<script>
(function () {
  function fit() {
    // shrink display equations and tables that are wider than the text block; never clip
    var W = document.querySelector('main').clientWidth;
    document.querySelectorAll('.katex-display').forEach(function (d) {
      var k = d.querySelector('.katex');
      if (!k) return;
      var fs = 1.0;
      while (k.scrollWidth > W && fs > 0.55) { fs -= 0.05; k.style.fontSize = (1.07 * fs) + 'em'; }
    });
    document.querySelectorAll('main table').forEach(function (t) {
      var fs = 8.6;
      while (t.scrollWidth > W && fs > 6.4) { fs -= 0.3; t.style.fontSize = fs + 'pt'; }
      if (t.scrollWidth > W) t.classList.add('squeeze');
    });
  }
  fit();
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);
})();
</script>
</body>
</html>
'''

NODE_KATEX = r'''
const katex = require(process.argv[2]);
let data = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', c => data += c);
process.stdin.on('end', () => {
  const items = JSON.parse(data);
  const out = items.map(it => {
    const opt = {displayMode: it.d, throwOnError: true, strict: 'ignore', output: 'html', trust: false};
    try { return {h: katex.renderToString(it.t, opt), e: null}; }
    catch (err) {
      opt.throwOnError = false;
      return {h: katex.renderToString(it.t, opt), e: String(err.message)};
    }
  });
  process.stdout.write(JSON.stringify(out));
});
'''


# ---------------------------------------------------------------- inputs

def exact_file(d, names):
    have = set(os.listdir(d))
    for n in names:
        if n in have:
            return n
    return None


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n")


def readme_claim(readme):
    m = re.search(r"^# .+?\n\s*\n\*\*(.+?)\*\*\s*\n", readme, re.S)
    return " ".join(m.group(1).split()) if m else None


def plain(md):
    """Markdown/TeX-light inline text -> plain text for PDF metadata."""
    s = re.sub(r"\$`(.+?)`\$", r"\1", md)
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"[*_`]", "", s)
    return " ".join(s.split())


# ---------------------------------------------------------------- maths extraction (GitHub conventions)

class Maths:
    def __init__(self):
        self.items = []

    def add(self, tex, display):
        self.items.append({"t": tex, "d": display})
        return "MJXMATH%s%dZ" % ("D" if display else "I", len(self.items) - 1)


FENCE = re.compile(r"^([ \t]*)(`{3,}|~{3,})[ \t]*([\w+-]*)[^\n]*\n(.*?)^[ \t]*\2[ \t]*$", re.M | re.S)


def protect(md, maths):
    """Replace maths by placeholders before Markdown parsing. Code fences and code spans are left alone."""
    out, pos, codes = [], 0, []
    for m in FENCE.finditer(md):
        out.append(inline_pass(md[pos:m.start()], maths, codes))
        indent, lang, content = m.group(1), m.group(3).lower(), m.group(4)
        if lang == "math":
            lines = [ln[len(indent):] if ln.startswith(indent) else ln for ln in content.split("\n")]
            out.append(indent + maths.add("\n".join(lines).strip("\n"), True) + "\n")
        else:
            out.append(m.group(0))
        pos = m.end()
    out.append(inline_pass(md[pos:], maths, codes))
    return "".join(out)


CODESPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
DOLLAR = re.compile(r"(?<![\\$\w])\$(?![\s$`])((?:\\.|[^$\\\n])+?)(?<![\s\\])\$(?![\w$])")


def inline_pass(text, maths, codes):
    def table_fix(tex, line_start):
        return tex.replace("\\|", "|") if line_start.lstrip().startswith("|") else tex

    def line_of(s, i):
        return s[s.rfind("\n", 0, i) + 1:i + 1]

    # 1. $`...`$ (GitHub's code-span maths)
    def rep_tick(m):
        return maths.add(table_fix(m.group(1), line_of(text, m.start())), False)
    text = re.sub(r"\$`(.+?)`\$", rep_tick, text)

    # 2. protect code spans
    def rep_code(m):
        codes.append(m.group(0))
        return "MJXCODE%dZ" % (len(codes) - 1)
    text = CODESPAN.sub(rep_code, text)

    # 3. $...$ (GitHub's dollar maths)
    def rep_dollar(m):
        return maths.add(table_fix(m.group(1), line_of(text, m.start())), False)
    text = DOLLAR.sub(rep_dollar, text)

    # 4. restore code spans
    return re.sub(r"MJXCODE(\d+)Z", lambda m: codes[int(m.group(1))], text)


def render_maths(items, katex_dir, tmp):
    if not items:
        return [], []
    js = os.path.join(tmp, "katex_render.js")
    with open(js, "w", encoding="utf-8") as f:
        f.write(NODE_KATEX)
    r = subprocess.run(["node", js, katex_dir], input=json.dumps(items), capture_output=True, text=True,
                       encoding="utf-8", timeout=600)
    if r.returncode != 0:
        sys.exit("KaTeX (node) failed: " + r.stderr[-2000:])
    res = json.loads(r.stdout)
    errors = [(items[i]["t"], x["e"]) for i, x in enumerate(res) if x["e"]]
    # output 'html' only (no hidden MathML copy); un-hide it so the typeset maths is real text in the PDF, not an artifact
    return [x["h"].replace(' aria-hidden="true"', "") for x in res], errors


def katex_css(katex_dir):
    dist = os.path.join(katex_dir, "dist")
    css = read(os.path.join(dist, "katex.min.css"))

    def src(m):
        w = re.search(r"url\((fonts/[^)]+\.woff2)\)", m.group(0))
        if not w:
            return m.group(0)
        with open(os.path.join(dist, w.group(1)), "rb") as f:
            b = base64.b64encode(f.read()).decode()
        return 'src:url(data:font/woff2;base64,%s) format("woff2")' % b
    return re.sub(r"src:[^;}]+", src, css)


# ---------------------------------------------------------------- Markdown -> HTML

def slug(text):
    s = re.sub(r"<[^>]+>", "", text).strip().lower()
    s = re.sub(r"[^\w\- ]", "", s, flags=re.U)
    return s.replace(" ", "-")


def to_html(md_text):
    mdi = MarkdownIt("commonmark", {"html": True, "typographer": False}).enable("table").enable("strikethrough")
    return mdi.render(md_text)


def mime(path):
    ext = os.path.splitext(path)[1].lower()
    return {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".gif": "image/gif", ".webp": "image/webp"}.get(ext)


def finish_html(html, repo_dir, paper_dir, repo, branch, rendered, items):
    # maths inside attributes (alt text) goes back to its TeX source; elsewhere it is typeset
    def attr(m):
        return re.sub(r"MJXMATH[DI](\d+)Z", lambda k: items[int(k.group(1))]["t"].replace('"', "&quot;"), m.group(0))
    html = re.sub(r'(?:alt|title)="[^"]*"', attr, html)
    def rep_display_p(m):
        return '<div class="math-display">%s</div>' % rendered[int(m.group(1))]
    html = re.sub(r"<p>\s*MJXMATHD(\d+)Z\s*</p>", rep_display_p, html)
    html = re.sub(r"MJXMATH[DI](\d+)Z", lambda m: rendered[int(m.group(1))], html)

    # heading ids (GitHub-style slugs) so #anchors work inside the PDF
    seen = {}

    def rep_h(m):
        s = slug(m.group(2))
        n = seen.get(s, 0)
        seen[s] = n + 1
        sid = s if n == 0 else "%s-%d" % (s, n)
        return '<h%s id="%s">%s</h%s>' % (m.group(1), sid, m.group(2), m.group(1))
    html = re.sub(r"<h([1-6])>(.*?)</h\1>", rep_h, html, flags=re.S)

    gh = "https://github.com/%s/%s" % (OWNER, repo)

    def rewrite_href(m):
        url = m.group(1)
        if re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I) or url.startswith("#"):
            return m.group(0)
        path, _, frag = url.partition("#")
        target = os.path.normpath(os.path.join(paper_dir, path.replace("%20", " ")))
        rel = os.path.relpath(target, repo_dir).replace("\\", "/")
        if rel.startswith(".."):
            return m.group(0)
        kind = "tree" if os.path.isdir(target) else "blob"
        new = "%s/%s/%s/%s" % (gh, kind, branch, rel) if rel != "." else gh
        return 'href="%s%s"' % (new, ("#" + frag) if frag else "")
    html = re.sub(r'href="([^"]*)"', rewrite_href, html)

    missing = []

    def rewrite_img(m):
        tag = m.group(0)
        src = re.search(r'src="([^"]*)"', tag).group(1)
        alt_m = re.search(r'alt="([^"]*)"', tag)
        alt = alt_m.group(1) if alt_m else ""
        if re.match(r"^[a-z][a-z0-9+.-]*:", src, re.I):
            return '<span class="remote-img">%s</span>' % alt   # no network fetches: show the alt text
        p = os.path.normpath(os.path.join(paper_dir, src.replace("%20", " ")))
        mt = mime(p)
        if not mt or not os.path.isfile(p):
            missing.append(src)
            return '<span class="remote-img">[%s]</span>' % alt
        with open(p, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        return tag.replace('src="%s"' % src, 'src="data:%s;base64,%s"' % (mt, data))
    html = re.sub(r"<img\b[^>]*>", rewrite_img, html)
    # a paragraph made only of remote badges (DOI badge and the like) carries no text: leave it out of print
    html = re.sub(r'<p>(?:\s*(?:<a [^>]*>)?\s*<span class="remote-img">[^<]*</span>\s*(?:</a>)?)+\s*</p>\n?', "", html)
    # a paragraph holding only an image is a figure
    html = re.sub(r'<p>(\s*(?:<a [^>]*>)?\s*<img\b[^>]*>\s*(?:</a>)?\s*)</p>', r'<p class="figure">\1</p>', html)
    return html, missing


# ---------------------------------------------------------------- front matter

def split_front(md):
    """Return (title_md, body_md, abstract_md or None)."""
    lines = md.split("\n")
    i = next(k for k, ln in enumerate(lines) if ln.startswith("# "))
    title = lines[i][2:].strip()
    rest = lines[i + 1:]
    # drop a bare author line directly under the title (it is repeated on page 1); keep any line with more in it
    k = 0
    while k < len(rest) and not rest[k].strip():
        k += 1
    if k < len(rest) and re.fullmatch(r"\s*(\*\*)?Moki & Julio(\*\*)?\s*", rest[k]):
        rest = rest[k + 1:]
    body = "\n".join(rest)
    # the paper's own abstract moves to page 1, word for word
    abstract = None
    m = re.search(r"^## Abstract[ \t]*\n(.*?)(?=^#{1,2} |\Z)", body, re.M | re.S)
    if m:
        abstract = re.sub(r"\n\s*(---|\*\*\*|___)\s*\n*\Z", "\n", m.group(1).rstrip() + "\n").strip()
        body = body[:m.start()] + body[m.end():]
    return title, body, abstract


# ---------------------------------------------------------------- PDF

def find_browser(arg):
    for b in ([arg] if arg else []) + [os.environ.get("MAKE_PDF_BROWSER", "")] + list(BROWSERS):
        if b and os.path.isfile(b):
            return b
    for n in ("msedge", "chrome", "google-chrome", "chromium"):
        w = shutil.which(n)
        if w:
            return w
    sys.exit("no Chrome or Edge found; pass --browser")


def print_pdf(browser, html_path, pdf_path, tmp):
    prof = os.path.join(tmp, "profile")
    url = "file:///" + os.path.abspath(html_path).replace("\\", "/").lstrip("/")
    cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
           "--disable-extensions", "--user-data-dir=" + prof, "--no-pdf-header-footer",
           "--generate-pdf-document-outline", "--virtual-time-budget=20000", "--run-all-compositor-stages-before-draw",
           "--print-to-pdf=" + os.path.abspath(pdf_path), url]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if not os.path.isfile(pdf_path) or os.path.getsize(pdf_path) < 1000:
        sys.exit("browser did not write a PDF: " + (r.stderr or "")[-2000:])


def finish_pdf(raw_pdf, out_pdf, meta, footer_left):
    import pymupdf as fitz
    doc = fitz.open(raw_pdf)
    n = doc.page_count
    for i, page in enumerate(doc):
        r = page.rect
        y = r.height - 30
        page.insert_text((54, y), footer_left, fontsize=7.5, fontname="helv", color=(0.35, 0.35, 0.35))
        label = "%d / %d" % (i + 1, n)
        w = fitz.get_text_length(label, fontname="helv", fontsize=7.5)
        page.insert_text((r.width - 54 - w, y), label, fontsize=7.5, fontname="helv", color=(0.35, 0.35, 0.35))
    doc.del_xml_metadata()
    doc.set_metadata(meta)
    doc.save(out_pdf, garbage=3, deflate=True, clean=False)
    doc.close()
    return n


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    here = os.path.dirname(os.path.abspath(__file__))
    ap.add_argument("--repo", default=os.path.dirname(here) if os.path.basename(here) == "tools" else os.getcwd())
    ap.add_argument("--paper", help="the Markdown paper (default: paper.md, PAPER.md, NOTE.md or TECHNICAL.md)")
    ap.add_argument("--out", default="paper.pdf", help="output, relative to the repository (default paper.pdf)")
    ap.add_argument("--katex", default=os.environ.get("MAKE_PDF_KATEX"), help="path to the katex npm package")
    ap.add_argument("--browser")
    ap.add_argument("--template", help="HTML template (default: the one built into this script)")
    ap.add_argument("--html", help="also write the intermediate HTML here")
    ap.add_argument("--repo-name", help="GitHub repository name (default: the folder name)")
    a = ap.parse_args()

    repo_dir = os.path.abspath(a.repo)
    repo = a.repo_name or os.path.basename(repo_dir.rstrip("/\\"))
    paper = a.paper or exact_file(repo_dir, PAPER_NAMES)
    if not paper:
        sys.exit("no paper found (looked for %s)" % ", ".join(PAPER_NAMES))
    paper_path = os.path.join(repo_dir, paper)
    paper_dir = os.path.dirname(paper_path)

    katex_dir = a.katex
    if not katex_dir:
        for c in (os.path.join(repo_dir, "node_modules", "katex"), os.path.join(os.getcwd(), "node_modules", "katex"),
                  os.path.join(here, "node_modules", "katex")):
            if os.path.isdir(c):
                katex_dir = c
                break
    if not katex_dir or not os.path.isfile(os.path.join(katex_dir, "dist", "katex.min.css")):
        sys.exit("KaTeX not found: run `npm install katex@0.16.11` and pass --katex <dir>/node_modules/katex")

    cff = yaml.safe_load(read(os.path.join(repo_dir, "CITATION.cff")))
    zen_p = os.path.join(repo_dir, ".zenodo.json")
    zen = json.loads(read(zen_p)) if os.path.exists(zen_p) else {}
    readme_p = os.path.join(repo_dir, "README.md")
    claim = readme_claim(read(readme_p)) if os.path.exists(readme_p) else None

    title_md, body_md, abstract_md = split_front(read(paper_path))
    abstract_from = "paper"
    if not abstract_md:
        abstract_md, abstract_from = (claim or plain(str(cff.get("abstract", "")))), "README claim"

    version = str(cff.get("version") or zen.get("version") or "")
    date = str(cff.get("date-released") or "")
    doi = str(cff.get("doi") or "")
    if not doi:
        sys.exit("CITATION.cff has no doi")
    kws = []
    for k in list(zen.get("keywords") or []) + list(cff.get("keywords") or []):
        if k.lower() not in {x.lower() for x in kws}:
            kws.append(k)
    branch = "main"

    maths = Maths()
    title_p, body_p, abstract_p = protect(title_md, maths), protect(body_md, maths), protect(abstract_md, maths)
    tmp = tempfile.mkdtemp(prefix="make_pdf_")
    try:
        rendered, errors = render_maths(maths.items, katex_dir, tmp)
        title_html, _ = finish_html(to_html(title_p).strip(), repo_dir, paper_dir, repo, branch, rendered, maths.items)
        title_html = re.sub(r"^<p>|</p>$", "", title_html.strip())
        abstract_html, miss_a = finish_html(to_html(abstract_p), repo_dir, paper_dir, repo, branch, rendered, maths.items)
        body_html, miss_b = finish_html(to_html(body_p), repo_dir, paper_dir, repo, branch, rendered, maths.items)

        dateline = " · ".join(x for x in ("Version " + version if version else "",
                                           "released " + date if date else "") if x)
        gh = "https://github.com/%s/%s" % (OWNER, repo)
        repoline = 'Repository: <a href="%s">github.com/%s/%s</a>' % (gh, OWNER, repo)
        colophon = ("Typeset from %s in %s by tools/make_pdf.py. The Markdown file in the repository is the "
                    "reference text." % (paper, repo))
        tpl = read(a.template) if a.template else TEMPLATE
        esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
        title_text = plain(title_md)
        html = (tpl.replace("{{KATEX_CSS}}", katex_css(katex_dir))
                .replace("{{TITLE_TEXT}}", esc(title_text)).replace("{{TITLE_HTML}}", title_html)
                .replace("{{DATELINE}}", esc(dateline)).replace("{{DOI}}", esc(doi)).replace("{{REPOLINE}}", repoline)
                .replace("{{ABSTRACT_HTML}}", abstract_html).replace("{{COLOPHON}}", esc(colophon))
                .replace("{{BODY_HTML}}", body_html))
        html_path = os.path.join(tmp, "paper.html")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html)
        if a.html:
            shutil.copyfile(html_path, a.html)
        raw = os.path.join(tmp, "raw.pdf")
        print_pdf(find_browser(a.browser), html_path, raw, tmp)
        day = (date or datetime.date.today().isoformat()).replace("-", "")
        meta = {"title": title_text, "author": AUTHOR, "subject": claim or plain(abstract_md)[:500],
                "keywords": "; ".join(kws), "creator": "tools/make_pdf.py (Markdown, KaTeX, print to PDF)",
                "producer": "tools/make_pdf.py", "creationDate": "D:%s000000Z" % day, "modDate": "D:%s000000Z" % day}
        out = os.path.join(repo_dir, a.out)
        pages = finish_pdf(raw, out, meta, "%s · %s · doi:%s" % (AUTHOR, repo, doi))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("make_pdf: %s -> %s, %d pages, %d formulas, abstract from %s" % (paper, a.out, pages, len(maths.items),
                                                                           abstract_from))
    for tex, e in errors:
        print("  MATH ERROR: %s | %s" % (tex[:120].replace("\n", " "), e[:200]))
    for s in miss_a + miss_b:
        print("  MISSING IMAGE: %s" % s)
    return 1 if errors or miss_a or miss_b else 0


if __name__ == "__main__":
    sys.exit(main())
