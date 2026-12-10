---
name: ieice-paper-docx
description: Turn a Markdown manuscript into an IEICE technical report (信学技報, 電子情報通信学会 研究会) two-column Word file and PDF, report the page count, and fit the paper to the page limit by scaling or moving figures. Use when someone writes a paper for an IEICE technical meeting (研究会, 技報, 原稿) in Markdown and needs the .docx/.pdf in the IEICE layout, or asks why the IEICE PDF is over the page limit.
---

# IEICE technical report from Markdown

`make_ieice.py` rebuilds the layout of the IEICE Japanese Word template for technical reports with python-docx: A4, the IEICE header and copyright footer on page 1, a single-column title block, a two-column body, and references in IEICE style. Word (through COM, on Windows) exports the PDF and reports the page count; LibreOffice is the fallback.

The script is not an official IEICE tool. Check the current 執筆要項 and template on the IEICE kenkyukai page before submitting; the layout numbers are listed in the script's docstring so they are easy to compare.

## Requirements

- Python 3.9+ with `python-docx`
- For `--pdf`: Microsoft Word on Windows (the reference renderer), or LibreOffice (`soffice` on PATH). Page counts can differ between the two because of fonts; trust Word.

## Manuscript format

Everything before the first `## ` heading is the title block, Japanese first, then English. Each part has a title (`# `), an authors line with `†`, an affiliation line that starts with `†`, an `E-mail:` line (written once), and bold-labelled abstract and keywords:

```markdown
# 衛星テレメトリの異常検知手法
山田 太郎†　鈴木 花子†
† 架空大学 情報学研究科, 〒000-0000 架空市 1-2-3
E-mail: †author@example.com
**あらまし** 本稿では……
**キーワード** 異常検知，……
# An Anomaly Detection Method for Satellite Telemetry
Taro YAMADA†, and Hanako SUZUKI†
† Graduate School of Informatics, Example University, 1-2-3 Example City, 000-0000 Japan
**Abstract** This paper……
**Key words** anomaly detection, ……

---

## 1. Introduction

Body paragraphs. **bold**, *italic*, `code`, [1].

![Fig. 1](figs/fig1.png)

**Fig. 1.** Caption right after the figure.

**Table 1.** Caption right before the table.

| a | b | c |
|---|---|---|
| 1 | 2 | 3 |

## References

[1] J. Doe, "Title," IEICE Trans., vol. 35, no. 4, pp. 37–46, 2020. doi:10.xxxx/xxxx
```

English-only papers just leave out the Japanese part. `-`, `1.` and `(i)` lines become list items; `###` is a sub-heading.

## Run

```bash
python make_ieice.py paper.md --pdf --year 2027
# -> paper_IEICE.docx, paper_IEICE.pdf, "paper_IEICE.pdf: 6 pages"
python make_ieice.py --selftest
```

Automatic decisions:
- Figures are full width in a single-column section, so the text inside them stays close to 9 pt. `--in-column NAME` keeps a figure inside a column. Use it only for figures whose labels are already large, because text in a column-width figure shrinks to about 4 pt.
- Tables with 5 or more columns get a single-column section; narrower tables stay in the column.
- Reference lines become `vol.35, no.4, pp.37–46` and `DOI:`. They are left-aligned with a hanging indent.

## Fitting the page limit

Technical reports usually have a page limit (often 6 pages, check the meeting). Loop:

1. `--pdf` and read the page count.
2. Look at the bottom of each page in the PDF. If a wide figure did not fit where it was, Word moves it to the next page and leaves white space. `--defer NAME=N` moves the figure N non-empty lines later, so text fills that space.
3. If the paper is still over, shrink figures with `--fig-scale NAME=0.8` (stop around 0.7: figure text gets too small).
4. A title that wraps badly at 16 pt: `--title-break "words"` breaks the line after those words.
5. Re-run after every text change; the right `--defer` value moves with the text.

## Things learned the hard way

- Do not follow the template's 14.3 pt line grid. The guidelines allow adjusting line spacing, and on the grid a 6-page paper ran over. The body uses an exact 10 pt line spacing for 9 pt text instead.
- Justified text in a narrow column needs automatic hyphenation, or word gaps open up. Headings turn it off so their words never break.
- The default `Header` style has a centre tab stop that pulls 信学技報 to the middle of the page. The header paragraph uses `Normal` plus an explicit tab stop.
- python-docx's blank document starts with one empty paragraph, which pushes the title down a line. The script clears it.
- The page-1 header and footer must appear only on page 1: every later section turns off "different first page".
- Set `eastAsia` fonts on the `Normal` style as well as on runs, or empty paragraphs fall back to the default CJK font and change line heights.
- Word page counts are the ones that matter. LibreOffice can be one page off because of font substitution.
