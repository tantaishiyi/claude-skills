"""Markdown -> IEICE technical report (信学技報) two-column .docx, optionally PDF + page count.

Layout numbers follow the IEICE Japanese Word template for technical reports (2024-12-23 version,
"執筆要項" on the IEICE kenkyukai page): A4; margins top 2.8 cm, bottom 2.4 cm, left/right 1.5 cm;
header 0.7 cm from top, footer 1.0 cm from bottom; IEICE header and copyright footer on page 1 only;
title 16 pt, authors 12 pt, affiliation and e-mail 10.5 pt, abstract 10 pt, single column;
body two columns (gap 425 twip = 0.75 cm), 9 pt, justified; headings 10.5 pt bold;
references 9 pt with exact 10 pt line spacing; Times New Roman / MS Mincho.
Line spacing does not follow the template's 14.3 pt grid: the guidelines allow adjusting it,
and on the grid a 6-page paper runs over.

Usage:
  python make_ieice.py paper.md [--pdf] [--year 2027]
         [--fig-scale fig1.png=0.8] [--in-column fig3.png] [--defer fig2.png=2] [--title-break "Detection Method"]
  python make_ieice.py --selftest

ponytail: the template .docx is read only for its numbers; the document is rebuilt with python-docx.
"""
import argparse
import datetime
import os
import re
import shutil
import subprocess
import sys

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

LAT, CJK = "Times New Roman", "MS Mincho"
INLINE = re.compile(r"(\*\*.+?\*\*|(?<![*\w])\*(?![\s*])[^*\n]+?(?<![\s*])\*(?![*\w])|`[^`]+`|\[[^\]]+\]\([^)]+\))")
UNESCAPE = re.compile(r"\\([*_|#<>\[\]`~])")
FIG = re.compile(r"^!\[[^\]]*\]\(([^)]+)\)$")


def add_inline(p, text, size, bold=None):
    """**bold**, *italic*, `code`, [link](url) -> runs. Fonts are set for the whole document later."""
    for tok in INLINE.split(text):
        if not tok:
            continue
        b, it = bold, None
        if tok.startswith("**") and tok.endswith("**"):
            tok, b = tok[2:-2], True
        elif len(tok) > 2 and tok[0] == tok[-1] == "*":
            tok, it = tok[1:-1], True
        elif len(tok) > 1 and tok[0] == tok[-1] == "`":
            tok = tok[1:-1]
        elif tok.startswith("[") and "](" in tok:
            tok = tok[1:tok.index("](")]
        r = p.add_run(UNESCAPE.sub(r"\1", tok))
        r.font.size, r.bold, r.italic = Pt(size), b, it


def split_row(line):
    """'| a | b \\| c |' -> ['a', 'b | c']"""
    line = line.strip().removeprefix("|").removesuffix("|")
    parts, cur, esc = [], "", False
    for ch in line:
        if esc:
            cur += "|" if ch == "|" else "\\" + ch
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == "|":
            parts.append(cur.strip()); cur = ""
        else:
            cur += ch
    return parts + [cur.strip()]


def cols(section, n):
    sp = section._sectPr
    c = sp.find(qn("w:cols"))
    if c is None:
        c = OxmlElement("w:cols"); sp.append(c)
    c.set(qn("w:num"), str(n)); c.set(qn("w:space"), "425")


def new_section(doc, n):
    s = doc.add_section(WD_SECTION.CONTINUOUS)
    s.different_first_page_header_footer = False  # IEICE header/footer only on page 1
    cols(s, n)
    return s


def head_par(container, text, size, align=WD_ALIGN_PARAGRAPH.CENTER, line=None, before=0, after=0, label=None, par=None):
    """Title-block / header / footer paragraph: † becomes superscript, \\n a line break, label is a bold lead-in."""
    p = par or container.add_paragraph()
    pf = p.paragraph_format
    pf.space_before, pf.space_after = Pt(before), Pt(after)
    pf.line_spacing = Pt(line) if line else 1.0  # points = exact line spacing
    p.alignment = align
    if label:
        r = p.add_run(label); r.bold = True; r.font.size = Pt(size)
        text = "  " + text
    for part in re.split(r"(†+|\n)", text):
        if part == "\n":
            p.add_run().add_break()
        elif part:
            r = p.add_run(part); r.font.size = Pt(size)
            r.font.superscript = part.startswith("†") or None
    return p


def first_page_marks(sec, year):
    """Page-1 IEICE header and copyright footer, text and position as in the template (left as is; IEICE edits them)."""
    sec.different_first_page_header_footer = True
    sec.header_distance, sec.footer_distance = Cm(0.7), Cm(1.0)
    h, f = sec.first_page_header, sec.first_page_footer
    L = WD_ALIGN_PARAGRAPH.LEFT
    p = head_par(h, "一般社団法人 電子情報通信学会\t　信学技報", 8, L, before=18.4, after=1.2, par=h.paragraphs[0])
    p.style = "Normal"  # the default Header style has a centre tab stop that pulls 信学技報 to the middle
    p.paragraph_format.first_line_indent = Pt(8)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(15.125))
    p = head_par(h, "THE INSTITUTE OF ELECTRONICS," + "　" * 21 + " " + "　" * 6 + " IEICE Technical Report　", 8, L)
    p.paragraph_format.left_indent = Pt(7)
    head_par(h, "INFORMATION AND COMMUNICATION ENGINEERS", 8, L).paragraph_format.left_indent = Pt(7)
    head_par(f, "This article is a technical report without peer review, and its polished and/or extended version may be published elsewhere.", 9, L, line=10)
    head_par(f, f"Copyright ©{year}　by　IEICE", 9, L, line=10).paragraph_format.first_line_indent = Cm(13.65)


def para(doc, text, size, bold=None, align=None, after=0, before=0, indent=None):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_after, pf.space_before = Pt(after), Pt(before)
    pf.line_spacing = Pt(10) if size <= 9 else 1.0  # 9 pt text: exact 10 pt (the template's reference style)
    if indent is not None:
        pf.first_line_indent = Pt(indent)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY if align is None else align  # LEFT is 0, so no `or`
    add_inline(p, text, size, bold)
    return p


def table(doc, rows, size):
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    t = doc.add_table(rows=len(rows), cols=ncol)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, row in enumerate(rows):
        t.rows[i]._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))  # no row split across pages
        for j, txt in enumerate(row):
            p = t.cell(i, j).paragraphs[0]
            p.paragraph_format.space_after = p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.line_spacing = 1.0
            add_inline(p, txt, size, True if i == 0 else None)
            p.paragraph_format.keep_with_next = i < len(rows) - 1  # keep the table on one page
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def ieice_ref(s):
    """Reference line in IEICE style: vol.35, no.4, pp.37–46; DOI in capitals."""
    return re.sub(r"\b(vol|no|pp)\. (?=\S)", r"\1.", s).replace(" doi:", " DOI:")


def fonts(doc):
    for r in doc.element.body.iter(qn("w:r")):
        rpr = r.find(qn("w:rPr"))
        if rpr is None:
            rpr = OxmlElement("w:rPr"); r.insert(0, rpr)
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts"); rpr.insert(0, rf)
        for k in ("w:ascii", "w:hAnsi", "w:cs"):
            rf.set(qn(k), LAT)
        rf.set(qn("w:eastAsia"), CJK)
        col = rpr.find(qn("w:color"))
        if col is not None:
            rpr.remove(col)


def defer_figs(lines, defer):
    """Move a figure (and its caption) n non-empty lines later.
    ponytail: Word pushes a wide figure that does not fit to the next page and leaves white space at the
    page bottom; moving it later by hand fills the gap. Recheck after every text change; automate from the
    exported PDF if figures multiply."""
    for name, n in defer.items():
        i = next((k for k, l in enumerate(lines) if l.strip().startswith("![") and name in l), None)
        if i is None:
            continue
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1  # caption line
        block = lines[i:j + 1]
        del lines[i:j + 1]
        k = i
        while n and k < len(lines):
            n -= bool(lines[k].strip())
            k += 1
        lines[k:k] = [""] + block + [""]
    return lines


def build(md, cfg):
    in_col, scale = cfg["in_column"], cfg["fig_scale"]
    lines = defer_figs(open(md, encoding="utf-8").read().split("\n"), cfg["defer"])
    doc = Document()
    st = doc.styles["Normal"]
    st.font.size, st.font.name = Pt(9), LAT
    st.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), CJK)  # empty paragraphs too
    s0 = doc.sections[0]
    s0.page_width, s0.page_height = Cm(21.0), Cm(29.7)
    s0.top_margin, s0.bottom_margin = Cm(2.8), Cm(2.4)
    s0.left_margin = s0.right_margin = Cm(1.5)
    cols(s0, 1)
    first_page_marks(s0, cfg["year"])
    tab = doc.settings.element.find(qn("w:defaultTabStop"))
    if tab is not None:  # justified narrow columns need hyphenation or word gaps open up; schema order: after defaultTabStop
        tab.addnext(OxmlElement("w:autoHyphenation"))
    doc._body.clear_content()  # python-docx's blank document has one empty paragraph that pushes the title down
    full_w = s0.page_width - s0.left_margin - s0.right_margin
    col_w = int((full_w - Cm(0.75)) / 2)

    body_start = next(k for k, l in enumerate(lines) if l.startswith("## "))
    head = [l.strip() for l in lines[:body_start] if l.strip() and not re.match(r"^-{3,}$", l.strip())]
    email = next((l for l in head if l.startswith("E-mail")), "E-mail: (missing)").replace("E-mail: ", "E-mail:  ")
    titles = 0
    for l in head:
        if l.startswith("# "):
            titles += 1
            t = l[2:]
            for k in cfg["title_break"]:  # a 16 pt title wraps badly; break after these words
                t = t.replace(k, k + "\n", 1)
            head_par(doc, t.replace("\n ", "\n"), 16, line=22, before=3.6 if titles == 1 else 14)
        elif l.startswith("E-mail"):
            continue
        elif l.startswith("†"):  # affiliation: † touches the name, two spaces before the address, then the e-mail line
            t = re.sub(r", (?=\d)", "  ", l.replace("† ", "†").replace("　", " "), count=1)
            head_par(doc, t, 10.5, line=14, before=5.4)
            head_par(doc, email, 10.5, line=14, before=1.8, after=9)
        elif "†" in l:  # authors: three spaces between names; English "and" before the last, no comma
            t = l.replace("　", "   ").replace("†, and ", "†  and  ").replace("†, ", "†   ")
            head_par(doc, t, 12, line=18, before=5.4)
        else:
            m = re.match(r"^\*\*(.+?)\*\*\s*(.*)$", l)
            lab, txt = (m.group(1), m.group(2)) if m else (None, l)
            lab = {"Key words": "Keywords"}.get(lab, lab)
            head_par(doc, txt, 10, WD_ALIGN_PARAGRAPH.JUSTIFY, line=14, label=lab).paragraph_format.first_line_indent = Pt(10.05)
    doc.paragraphs[-1].paragraph_format.space_after = Pt(10)  # one blank line before the body
    new_section(doc, 2)
    mode = 2

    i = body_start
    while i < len(lines):
        l = lines[i].strip()
        if not l or re.match(r"^-{3,}$", l):
            i += 1; continue
        m = FIG.match(l)
        if m:
            src = os.path.join(os.path.dirname(os.path.abspath(md)), m.group(1))
            name = os.path.basename(src)
            wide = name not in in_col
            if wide and mode == 2:
                new_section(doc, 1); mode = 1
            doc.add_picture(src, width=int((full_w if wide else col_w) * scale.get(name, 1)))  # full text width keeps figure text near 9 pt
            doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            doc.paragraphs[-1].paragraph_format.keep_with_next = True
            i += 1
            while i < len(lines) and not lines[i].strip():
                i += 1
            if i < len(lines) and lines[i].strip().startswith("**Fig."):
                para(doc, lines[i].strip(), 9, after=6); i += 1
            nxt = next((x.strip() for x in lines[i:] if x.strip()), "")
            nxt_wide = bool(FIG.match(nxt)) and os.path.basename(FIG.match(nxt).group(1)) not in in_col
            if mode == 1 and not nxt_wide:  # two wide figures in a row share one single-column section
                new_section(doc, 2); mode = 2
            continue
        if l.startswith("**Table") and i + 2 < len(lines):
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            rows = [split_row(lines[j])]
            k = j + 2  # skip the |---| separator
            while k < len(lines) and lines[k].strip().startswith("|"):
                rows.append(split_row(lines[k])); k += 1
            wide = max(len(r) for r in rows) >= 5  # 5+ columns do not fit a 9 cm column
            if wide:
                new_section(doc, 1)
            para(doc, l, 9, after=2).paragraph_format.keep_with_next = True
            table(doc, rows, 9)
            if wide:
                new_section(doc, 2)
            i = k; continue
        m = re.match(r"^(#{2,3})\s+(.*)$", l)
        if m:
            h = para(doc, m.group(2), 10.5, True, WD_ALIGN_PARAGRAPH.LEFT, after=2, before=6 if len(m.group(1)) == 2 else 3)
            h.paragraph_format.keep_with_next = True  # no heading alone at a page bottom
            h._p.pPr.find(qn("w:spacing")).addprevious(OxmlElement("w:suppressAutoHyphens"))
            i += 1; continue
        m = re.match(r"^([-*]|\d+\.|\([ivx]+\))\s+(.*)$", l)
        if m:
            lab = m.group(1)
            p = para(doc, ("• " if lab in "-*" else lab + " ") + m.group(2), 9, after=1)
            p.paragraph_format.left_indent = Cm(0.4); p.paragraph_format.first_line_indent = Cm(-0.4)
            i += 1; continue
        if re.match(r"^\[\d+\]", l):
            p = para(doc, ieice_ref(l), 9, align=WD_ALIGN_PARAGRAPH.LEFT, after=1)  # justified references open wide gaps
            p.paragraph_format.left_indent = Cm(0.5); p.paragraph_format.first_line_indent = Cm(-0.5)
            i += 1; continue
        para(doc, l, 9, after=2, indent=9)
        i += 1
    fonts(doc)
    out = os.path.splitext(md)[0] + "_IEICE.docx"
    doc.save(out)
    return os.path.abspath(out)


def to_pdf(docx):
    """Word (Windows, COM) is the reference renderer; LibreOffice is the fallback. Returns (pdf, pages)."""
    pdf = docx[:-5] + ".pdf"
    if os.name == "nt" and shutil.which("powershell.exe"):
        q = lambda s: s.replace("'", "''")
        ps = (f"$w=New-Object -ComObject Word.Application;$w.Visible=$false;"
              f"$d=$w.Documents.Open('{q(docx)}');$d.ExportAsFixedFormat('{q(pdf)}',17);"
              f"$n=$d.ComputeStatistics(2);$d.Close(0);$w.Quit();$n")
        r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps], capture_output=True, text=True)
        if r.stdout.strip().isdigit():
            return pdf, int(r.stdout.strip())
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        sys.exit("PDF export needs Microsoft Word (Windows) or LibreOffice (soffice on PATH)")
    subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", os.path.dirname(docx), docx],
                   check=True, capture_output=True)
    # ponytail: counts /Type /Page objects; right for LibreOffice output (no object streams). Use pypdf if this says 0.
    return pdf, len(re.findall(rb"/Type\s*/Page(?![a-z])", open(pdf, "rb").read()))


SAMPLE = """# 衛星テレメトリの異常検知手法
山田 太郎†　鈴木 花子†
† 架空大学 情報学研究科, 〒000-0000 架空市 1-2-3
E-mail: †author@example.com
**あらまし** 本稿はテスト用の短い原稿である．
**キーワード** 異常検知，テスト
# An Anomaly Detection Method for Satellite Telemetry
Taro YAMADA†, and Hanako SUZUKI†
† Graduate School of Informatics, Example University, 1-2-3 Example City, 000-0000 Japan
**Abstract** A short test manuscript.
**Key words** anomaly detection, test

---

## 1. Introduction

Body text with **bold**, *italic* and `code` [1].

- a bullet

![Fig. 1](fig.png)

**Fig. 1.** A wide figure.

**Table 1.** A wide table.

| a | b | c | d | e |
|---|---|---|---|---|
| 1 | 2 | 3 | 4 | 5 |

## References

[1] J. Doe, "A paper," IEICE Trans., vol. 35, no. 4, pp. 37–46, 2020. doi:10.0000/x
"""


def selftest():
    import struct, tempfile, zlib
    assert ieice_ref("x, vol. 35, no. 4, pp. 37–46, 2020. doi:1/x") == "x, vol.35, no.4, pp.37–46, 2020. DOI:1/x"
    assert split_row(r"| a | b \| c |") == ["a", "b | c"]
    moved = defer_figs(["![](a.png)", "", "**Fig. 1.** cap", "", "p1", "", "p2", "", "p3"], {"a.png": 2})
    assert moved.index("p2") < moved.index("![](a.png)") < moved.index("p3"), moved

    d = tempfile.mkdtemp()
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * 40 for _ in range(20))
    chunk = lambda t, b: struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b))
    with open(os.path.join(d, "fig.png"), "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 40, 20, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    md = os.path.join(d, "paper.md")
    open(md, "w", encoding="utf-8").write(SAMPLE)
    doc = Document(build(md, {"year": 2027, "fig_scale": {}, "in_column": set(), "defer": {}, "title_break": []}))

    ncols = [s._sectPr.find(qn("w:cols")).get(qn("w:num")) for s in doc.sections]
    assert ncols == ["1", "2", "1", "2", "1", "2"], ncols  # title | body | wide fig | body | wide table | body
    s0 = doc.sections[0]
    assert abs(s0.top_margin.cm - 2.8) < 0.01 and s0.different_first_page_header_footer  # saved in twips, so not exact
    assert "信学技報" in s0.first_page_header.paragraphs[0].text
    assert "©2027" in s0.first_page_footer.paragraphs[-1].text
    refs = [p.text for p in doc.paragraphs if p.text.startswith("[1]")]
    assert refs and "vol.35, no.4, pp.37–46" in refs[0] and "DOI:" in refs[0], refs
    fonts_ea = {rf.get(qn("w:eastAsia")) for rf in doc.element.body.iter(qn("w:rFonts"))}
    assert fonts_ea == {CJK}, fonts_ea
    assert doc.paragraphs[0].text.startswith("衛星テレメトリ")  # no empty paragraph above the title
    print("selftest ok:", len(doc.sections), "sections,", len(doc.paragraphs), "paragraphs")


def pairs(items, cast):
    out = {}
    for s in items or []:
        k, _, v = s.rpartition("=")
        out[k] = cast(v)
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest(); sys.exit()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("md", nargs="+")
    ap.add_argument("--pdf", action="store_true", help="also export PDF and print the page count")
    ap.add_argument("--year", type=int, default=datetime.date.today().year, help="year in the copyright footer")
    ap.add_argument("--fig-scale", action="append", metavar="NAME=F", help="shrink one figure, e.g. fig2.png=0.72")
    ap.add_argument("--in-column", action="append", metavar="NAME", help="figure placed in a column, not full width")
    ap.add_argument("--defer", action="append", metavar="NAME=N", help="move a figure N non-empty lines later")
    ap.add_argument("--title-break", action="append", metavar="TEXT", help="line break after TEXT in a title")
    a = ap.parse_args()
    cfg = {"year": a.year, "fig_scale": pairs(a.fig_scale, float), "in_column": set(a.in_column or []),
           "defer": pairs(a.defer, int), "title_break": a.title_break or []}
    for md in a.md:
        out = build(md, cfg)
        if a.pdf:
            pdf, n = to_pdf(out)
            print(f"{os.path.basename(pdf)}: {n} pages")
        else:
            print(out)
