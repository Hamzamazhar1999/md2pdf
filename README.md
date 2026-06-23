# md2pdf

Convert Markdown — **everything an AI chatbot emits** — into a polished,
accessible PDF, in a **light** or **dark** theme.

Rendering is done by **headless Chromium** (via Playwright `page.pdf()`), the
modern "let the browser print" approach. All assets (KaTeX, Mermaid, the draw.io
viewer, fonts) are vendored, so output is offline and deterministic.

```bash
./md2pdf sample.md                 # -> sample.pdf  (light theme)
./md2pdf sample.md --theme dark    # -> sample.pdf  (dark, full-bleed)
./md2pdf sample.md --theme both    # -> sample.light.pdf + sample.dark.pdf
./md2pdf notes.md --landscape      # landscape orientation (good for wide diagrams)
./md2pdf notes.md --preview        # also rasterize pages to PNGs for a quick look
./md2pdf diagram.drawio            # render a draw.io file straight to PDF
```

## Features

- **Text** — bold, italic, strikethrough, `inline code`, `==highlight==`,
  H~2~O / x^2^ sub/superscript, `<kbd>` keys, smart quotes/dashes, hard breaks.
- **Lists** — ordered/unordered, nested, tight & loose, task lists (`- [x]`),
  definition lists.
- **Tables** — GFM pipe tables (column alignment, inline formatting, zebra
  striping) **and** raw HTML tables with `colspan`/`rowspan`/`<caption>`.
- **GitHub callouts** — `> [!NOTE] / [!TIP] / [!IMPORTANT] / [!WARNING] / [!CAUTION]`
  with icons and accent colors.
- **Code** — fenced blocks with **Pygments** syntax highlighting, a header bar
  with the language/filename, long-line wrapping (no clipping in print), tab
  handling, diffs (color **+** sign glyph), shell sessions, unknown languages.
- **Math** — LaTeX via **KaTeX**: inline `$…$` and `\(…\)`, display `$$…$$` and
  `\[…\]`, `aligned`, matrices. Currency like `$5`/`$50` stays literal.
- **Diagrams** — **Mermaid** (` ```mermaid `, themed per light/dark, falls back
  to source on error) and **draw.io** (` ```drawio ` with mxGraph XML, or a
  standalone `.drawio` file).
- **Images** — local / remote / SVG / data-URI; broken images degrade to a
  labelled placeholder showing the alt text.
- **Also** — footnotes, headings with anchors, horizontal rules, inline HTML
  (`<details>`, `<sub>`, …), color emoji, CJK and RTL scripts.
- **Robustness** — a pre-parse repair stage strips zero-width chars, auto-closes
  unterminated code fences / `$$` blocks (with a warning), and normalizes
  `\(\)`/`\[\]` math delimiters.

## Accessibility & theming

Both themes use a WCAG-AA verified palette (GitHub Primer derived): ≥4.5:1 for
body text and inline code, links are always underlined (color vs body text alone
is < 3:1), callouts carry an icon + label (not color only), and diff lines pair a
background tint with a `+`/`-` glyph for grayscale / color-blind safety. The dark
theme is **full-bleed** (no white margins): the page background and running
header/footer are painted by a PyMuPDF post-pass, because Chromium forces an
opaque white box for its own header/footer templates.

## Install

```bash
# Python deps
python3 -m pip install -r requirements.txt
python3 -m playwright install chromium

# System fonts for color emoji + CJK (Debian/Ubuntu)
sudo apt-get install -y fonts-noto-color-emoji fonts-noto-cjk fonts-noto-core

# Vendored JS assets (KaTeX, Mermaid, draw.io viewer) — gitignored, fetch once:
npm --prefix vendor install katex mermaid
curl -fsSL -o vendor/drawio-viewer.min.js https://viewer.diagrams.net/js/viewer-static.min.js
```

`./md2pdf` is a thin launcher around `md2pdf.py`; you can also run
`python3 md2pdf.py …` directly.

## Options

| Flag | Meaning |
|------|---------|
| `-o, --output PATH` | output PDF path (default: input with `.pdf`) |
| `--theme light\|dark\|auto\|both` | theme; `both` writes two files; `auto` is for `--html` preview |
| `--title TEXT` | document title (running header + metadata); defaults to first `# H1` |
| `--page-size A4\|Letter\|Legal` | paper size (default A4) |
| `--landscape` | landscape page orientation |
| `--breaks` | treat single newlines as line breaks (chat-style) |
| `--no-page-numbers` | omit the footer page numbers |
| `--html` | also emit the intermediate standalone HTML |
| `--preview` | also rasterize the first pages to `*.pN.png` |

## How it works

```
markdown ─▶ pre-parse repair ─▶ markdown-it-py (+plugins, Pygments) ─▶ HTML
        ─▶ headless Chromium (KaTeX + Mermaid + draw.io, then page.pdf)
        ─▶ PyMuPDF post-pass (full-bleed bg + header/footer) ─▶ PDF
```

## Layout

```
md2pdf.py            # the converter + CLI
md2pdf               # launcher (uses the project venv)
assets/styles.css    # light + dark themes (WCAG-AA palette)
sample.md            # feature-showcase / torture-test document
requirements.txt
vendor/              # gitignored: KaTeX, Mermaid, draw.io viewer (npm + curl)
```

## Notes / limitations

- Chromium emits an **untagged** PDF (no screen-reader structure tree); the
  accessibility work here is visual (contrast, semantics in the HTML).
- An unterminated code fence with prose after it is closed at end-of-input
  (content is preserved as code, with a warning) — genuine truncation, the common
  case, is handled correctly.
- The running-header title is stamped in Helvetica (Latin-1); non-Latin titles
  fall back gracefully.

## License

MIT — see [LICENSE](LICENSE).
