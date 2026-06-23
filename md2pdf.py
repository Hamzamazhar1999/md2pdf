#!/usr/bin/env python3
"""
md2pdf — convert Markdown (everything an AI chatbot outputs) to a polished PDF.

Handles: GFM tables, task lists, strikethrough, nested/loose lists, blockquotes,
GitHub callouts (> [!NOTE] ...), footnotes, definition lists, ==highlight==,
sub/superscript, inline HTML (kbd/details/sub/sup), fenced code with Pygments
syntax highlighting, LaTeX math ($...$, $$...$$, \\(..\\), \\[..\\]) via KaTeX,
Mermaid diagrams, and draw.io diagrams — in accessible light & dark themes.

Rendering is done by headless Chromium (Playwright) via page.pdf(), the modern
"let the browser print" approach. All assets (KaTeX, Mermaid, the draw.io
viewer, fonts) are vendored for offline, deterministic output.

Usage:
    md2pdf input.md                      # -> input.pdf (light theme)
    md2pdf input.md --theme dark
    md2pdf input.md --theme both         # -> input.light.pdf + input.dark.pdf
    md2pdf input.md --landscape          # landscape page orientation
    md2pdf input.md --html               # also emit input.html
    md2pdf input.md --preview            # also rasterize pages to PNGs
    md2pdf diagram.drawio                # render a draw.io file straight to PDF
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.rules_inline.state_inline import Delimiter, StateInline
from markdown_it.token import Token
from mdit_py_plugins.deflist import deflist_plugin
from mdit_py_plugins.dollarmath import dollarmath_plugin
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.front_matter import front_matter_plugin
from mdit_py_plugins.tasklists import tasklists_plugin
from mdit_py_plugins.subscript import sub_plugin
from mdit_py_plugins.superscript import superscript_plugin
from pygments import highlight as _pyg_highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name, guess_lexer
from pygments.util import ClassNotFound

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
VENDOR = HERE / "vendor"
KATEX = VENDOR / "node_modules" / "katex" / "dist"
MERMAID = VENDOR / "node_modules" / "mermaid" / "dist" / "mermaid.min.js"
DRAWIO = VENDOR / "drawio-viewer.min.js"

LIGHT_STYLE = "xcode"
DARK_STYLE = "github-dark"

# ---------------------------------------------------------------------------
# 1. Pre-parse repair & normalization (handles real-world / truncated AI output)
# ---------------------------------------------------------------------------
_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿"), None)
_FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})")


def _normalize_prose_line(line: str) -> str:
    r"""Normalize a non-code line: \(..\)->$, \[..\]->$$, NBSP->space.

    Inline code spans on the line are protected so we never touch code."""
    parts = re.split(r"(`+[^`]*`+)", line)
    for i in range(0, len(parts), 2):  # even indices are outside code spans
        s = parts[i]
        s = s.replace(" ", " ").replace(" ", " ").replace(" ", " ")
        s = s.replace("\\(", "$").replace("\\)", "$")
        s = s.replace("\\[", "$$").replace("\\]", "$$")
        parts[i] = s
    return "".join(parts)


def preprocess(raw: str) -> tuple[str, list[str]]:
    """Repair common defects and normalize math delimiters. Returns (text, warnings)."""
    warnings: list[str] = []
    raw = raw.translate(_ZERO_WIDTH)
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")

    out: list[str] = []
    in_fence = False
    fence_char = ""
    in_math = False  # inside a `$$` display block on its own line

    for line in raw.split("\n"):
        m = _FENCE_RE.match(line)
        if not in_fence and m:
            in_fence, fence_char = True, m.group(2)[0]
            out.append(line)
            continue
        if in_fence:
            out.append(line)
            if m and m.group(2)[0] == fence_char:
                in_fence = False
            continue
        # outside code fences
        if line.strip() == "$$":
            in_math = not in_math
            out.append(line)
            continue
        out.append(line if in_math else _normalize_prose_line(line))

    if in_fence:
        out.append(fence_char * 3)
        warnings.append("Auto-closed an unterminated code fence at end of input.")
    if in_math:
        out.append("$$")
        warnings.append("Auto-closed an unterminated $$ math block at end of input.")

    return "\n".join(out), warnings


# ---------------------------------------------------------------------------
# 2. ==mark== inline plugin (ported from core strikethrough, marker '=')
# ---------------------------------------------------------------------------
def mark_plugin(md: MarkdownIt) -> None:
    def tokenize(state: StateInline, silent: bool) -> bool:
        if silent:
            return False
        if state.src[state.pos] != "=":
            return False
        scanned = state.scanDelims(state.pos, True)
        length = scanned.length
        if length < 2:
            return False
        if length % 2:
            token = state.push("text", "", 0)
            token.content = "="
            length -= 1
        i = 0
        while i < length:
            token = state.push("text", "", 0)
            token.content = "=="
            state.delimiters.append(
                Delimiter(
                    marker=ord("="),
                    length=0,
                    token=len(state.tokens) - 1,
                    end=-1,
                    open=scanned.can_open,
                    close=scanned.can_close,
                )
            )
            i += 2
        state.pos += scanned.length
        return True

    def _post(state: StateInline, delimiters: list[Delimiter]) -> None:
        lone = []
        for i, start in enumerate(delimiters):
            if start.marker != ord("=") or start.end == -1:
                continue
            end = delimiters[start.end]
            t = state.tokens[start.token]
            t.type, t.tag, t.nesting, t.markup, t.content = "mark_open", "mark", 1, "==", ""
            t = state.tokens[end.token]
            t.type, t.tag, t.nesting, t.markup, t.content = "mark_close", "mark", -1, "==", ""
            if (
                state.tokens[end.token - 1].type == "text"
                and state.tokens[end.token - 1].content == "="
            ):
                lone.append(end.token - 1)
        while lone:
            i = lone.pop()
            j = i + 1
            while j < len(state.tokens) and state.tokens[j].type == "mark_close":
                j += 1
            j -= 1
            if i != j:
                state.tokens[i], state.tokens[j] = state.tokens[j], state.tokens[i]

    def postProcess(state: StateInline) -> None:
        _post(state, state.delimiters)
        for meta in state.tokens_meta:
            if meta and "delimiters" in meta:
                _post(state, meta["delimiters"])

    md.inline.ruler.before("emphasis", "mark", tokenize)
    md.inline.ruler2.after("emphasis", "mark", postProcess)
    md.add_render_rule("mark_open", lambda self, t, i, o, e: "<mark>")
    md.add_render_rule("mark_close", lambda self, t, i, o, e: "</mark>")


# ---------------------------------------------------------------------------
# 3. GitHub callouts:  > [!NOTE] / [!TIP] / [!IMPORTANT] / [!WARNING] / [!CAUTION]
# ---------------------------------------------------------------------------
_CALLOUT_RE = re.compile(r"^\s*\[!(\w+)\]\s*", re.IGNORECASE)
_ICONS = {
    "note": '<svg viewBox="0 0 16 16"><path d="M0 8a8 8 0 1 1 16 0A8 8 0 0 1 0 8Zm8-6.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13ZM6.5 7.75A.75.75 0 0 1 7.25 7h1a.75.75 0 0 1 .75.75v2.75h.25a.75.75 0 0 1 0 1.5h-2a.75.75 0 0 1 0-1.5h.25v-2h-.25a.75.75 0 0 1-.75-.75ZM8 6a1 1 0 1 1 0-2 1 1 0 0 1 0 2Z"/></svg>',
    "tip": '<svg viewBox="0 0 16 16"><path d="M8 1.5c-2.363 0-4 1.69-4 3.75 0 .984.424 1.625.984 2.304l.214.253c.223.264.47.556.673.848.284.411.537.896.621 1.49a.75.75 0 0 1-1.484.211c-.04-.282-.163-.547-.37-.847a8.456 8.456 0 0 0-.542-.68c-.084-.1-.173-.205-.268-.32C3.201 7.75 2.5 6.766 2.5 5.25 2.5 2.31 4.863 0 8 0s5.5 2.31 5.5 5.25c0 1.516-.701 2.5-1.328 3.259-.095.115-.184.22-.268.319-.207.245-.383.453-.541.681-.208.3-.33.565-.37.847a.751.751 0 0 1-1.485-.212c.084-.593.337-1.078.621-1.489.203-.292.45-.584.673-.848.075-.088.147-.173.213-.253.561-.679.985-1.32.985-2.304 0-2.06-1.637-3.75-4-3.75ZM5.75 12h4.5a.75.75 0 0 1 0 1.5h-4.5a.75.75 0 0 1 0-1.5ZM6 15.25a.75.75 0 0 1 .75-.75h2.5a.75.75 0 0 1 0 1.5h-2.5a.75.75 0 0 1-.75-.75Z"/></svg>',
    "important": '<svg viewBox="0 0 16 16"><path d="M0 1.75C0 .784.784 0 1.75 0h12.5C15.216 0 16 .784 16 1.75v9.5A1.75 1.75 0 0 1 14.25 13H8.06l-2.573 2.573A1.458 1.458 0 0 1 3 14.543V13H1.75A1.75 1.75 0 0 1 0 11.25Zm1.75-.25a.25.25 0 0 0-.25.25v9.5c0 .138.112.25.25.25h2a.75.75 0 0 1 .75.75v2.19l2.72-2.72a.749.749 0 0 1 .53-.22h6.5a.25.25 0 0 0 .25-.25v-9.5a.25.25 0 0 0-.25-.25Zm7 2.25v2.5a.75.75 0 0 1-1.5 0v-2.5a.75.75 0 0 1 1.5 0ZM9 9a1 1 0 1 1-2 0 1 1 0 0 1 2 0Z"/></svg>',
    "warning": '<svg viewBox="0 0 16 16"><path d="M6.457 1.047c.659-1.234 2.427-1.234 3.086 0l6.082 11.378A1.75 1.75 0 0 1 14.082 15H1.918a1.75 1.75 0 0 1-1.543-2.575Zm1.763.707a.25.25 0 0 0-.44 0L1.698 13.132a.25.25 0 0 0 .22.368h12.164a.25.25 0 0 0 .22-.368Zm.53 3.996v2.5a.75.75 0 0 1-1.5 0v-2.5a.75.75 0 0 1 1.5 0ZM9 11a1 1 0 1 1-2 0 1 1 0 0 1 2 0Z"/></svg>',
    "caution": '<svg viewBox="0 0 16 16"><path d="M4.47.22A.749.749 0 0 1 5 0h6c.199 0 .39.079.53.22l4.25 4.25c.141.14.22.331.22.53v6a.749.749 0 0 1-.22.53l-4.25 4.25A.749.749 0 0 1 11 16H5a.749.749 0 0 1-.53-.22L.22 11.53A.749.749 0 0 1 0 11V5c0-.199.079-.39.22-.53Zm.84 1.28L1.5 5.31v5.38l3.81 3.81h5.38l3.81-3.81V5.31L10.69 1.5ZM8 4a.75.75 0 0 1 .75.75v3.5a.75.75 0 0 1-1.5 0v-3.5A.75.75 0 0 1 8 4Zm0 8a1 1 0 1 1 0-2 1 1 0 0 1 0 2Z"/></svg>',
}
_LABELS = {"note": "Note", "tip": "Tip", "important": "Important", "warning": "Warning", "caution": "Caution"}


def callout_plugin(md: MarkdownIt) -> None:
    def rule(state) -> None:
        tokens = state.tokens
        i = 0
        while i < len(tokens):
            t = tokens[i]
            if (
                t.type == "blockquote_open"
                and i + 2 < len(tokens)
                and tokens[i + 1].type == "paragraph_open"
                and tokens[i + 2].type == "inline"
            ):
                inline = tokens[i + 2]
                m = _CALLOUT_RE.match(inline.content)
                if m:
                    ctype = m.group(1).lower()
                    if ctype in ("danger", "error"):
                        ctype = "caution"
                    if ctype in _LABELS:
                        t.tag = "div"
                        t.attrSet("class", f"callout callout-{ctype}")
                        depth = 0
                        for j in range(i, len(tokens)):
                            if tokens[j].type == "blockquote_open":
                                depth += 1
                            elif tokens[j].type == "blockquote_close":
                                depth -= 1
                                if depth == 0:
                                    tokens[j].tag = "div"
                                    break
                        inline.content = _CALLOUT_RE.sub("", inline.content, count=1)
                        if inline.children:
                            ch = inline.children
                            if ch and ch[0].type == "text":
                                ch[0].content = _CALLOUT_RE.sub("", ch[0].content, count=1)
                                if not ch[0].content:
                                    ch.pop(0)
                            if ch and ch[0].type == "softbreak":
                                ch.pop(0)
                        title = Token("html_block", "", 0)
                        title.content = (
                            f'<p class="callout-title">{_ICONS[ctype]}'
                            f"<span>{_LABELS[ctype]}</span></p>\n"
                        )
                        tokens.insert(i + 1, title)
            i += 1

    md.core.ruler.push("github_callouts", rule)


# ---------------------------------------------------------------------------
# 4. Fenced code: Pygments highlighting + Mermaid + draw.io + math fences
# ---------------------------------------------------------------------------
_LANG_ALIASES = {
    "js": "javascript", "ts": "typescript", "sh": "bash", "shell": "bash",
    "yml": "yaml", "py": "python", "rb": "ruby", "rs": "rust", "kt": "kotlin",
    "console": "console", "shell-session": "console", "plaintext": "text", "txt": "text",
}
_INFO_TITLE_RE = re.compile(r'title\s*=\s*"([^"]+)"|title\s*=\s*\'([^\']+)\'')


def _parse_info(info: str) -> tuple[str, str | None]:
    """Return (language, optional filename) from a fence info string."""
    info = info.strip()
    if not info:
        return "", None
    first = info.split()[0]
    first = re.sub(r"^\{?\.?", "", first).rstrip("}")  # {.python} / .python -> python
    title = None
    mt = _INFO_TITLE_RE.search(info)
    if mt:
        title = mt.group(1) or mt.group(2)
    elif ":" in first:  # python:app.py
        first, _, title = first.partition(":")
    lang = _LANG_ALIASES.get(first.lower(), first.lower())
    return lang, title


def _highlight(code: str, lang: str) -> str:
    try:
        lexer = get_lexer_by_name(lang) if lang else guess_lexer(code)
    except ClassNotFound:
        try:
            lexer = guess_lexer(code)
        except Exception:
            lexer = get_lexer_by_name("text")
    return _pyg_highlight(code, lexer, HtmlFormatter(nowrap=True))


def render_fence(self, tokens, idx, options, env):  # noqa: N802  (renderer-bound)
    token = tokens[idx]
    lang, title = _parse_info(token.info)
    code = token.content
    if code.endswith("\n"):
        code = code[:-1]

    if lang == "mermaid":
        return (
            '<div class="mermaid-wrap"><div class="mermaid">'
            f"{html.escape(code)}</div></div>\n"
        )
    if lang in ("drawio", "drawioxml"):
        return _drawio_div(code)
    if lang in ("math", "latex", "tex"):
        return f'<div class="math block">{html.escape(code)}</div>\n'

    highlighted = _highlight(code, lang)
    n_lines = code.count("\n") + 1
    long_cls = " long" if n_lines > 24 else ""
    name_html = f'<span class="codeblock-name">{html.escape(title)}</span>' if title else ""
    lang_html = f'<span class="codeblock-lang">{html.escape(lang or "text")}</span>'
    return (
        f'<div class="codeblock{long_cls}">'
        f'<div class="codeblock-head"><span class="codeblock-dots"><i></i><i></i><i></i></span>'
        f"{name_html}{lang_html}</div>"
        f'<pre><code class="hl">{highlighted}</code></pre></div>\n'
    )


def _drawio_div(xml: str) -> str:
    xml = xml.strip()
    if "<mxfile" not in xml and "<mxGraphModel" in xml:
        xml = f"<mxfile><diagram>{xml}</diagram></mxfile>"
    cfg = {"highlight": "#3572b0", "nav": False, "resize": True, "toolbar": None, "xml": xml}
    attr = html.escape(json.dumps(cfg), quote=True)
    return f'<div class="drawio-wrap"><div class="mxgraph" data-mxgraph="{attr}"></div></div>\n'


# ---------------------------------------------------------------------------
# 5. Build the MarkdownIt instance & full HTML document
# ---------------------------------------------------------------------------
def make_md(breaks: bool = False) -> MarkdownIt:
    md = MarkdownIt(
        "commonmark",
        {"html": True, "linkify": True, "typographer": True, "breaks": breaks},
    )
    md.enable(["table", "strikethrough", "linkify"])
    md.use(front_matter_plugin)
    md.use(footnote_plugin)
    md.use(deflist_plugin)
    md.use(tasklists_plugin, enabled=True)
    md.use(sub_plugin)
    md.use(superscript_plugin)
    md.use(dollarmath_plugin, allow_space=False, allow_digits=False, double_inline=True)
    mark_plugin(md)
    callout_plugin(md)
    md.add_render_rule("fence", render_fence)
    return md


def _pygments_css() -> str:
    light = HtmlFormatter(style=LIGHT_STYLE)
    dark = HtmlFormatter(style=DARK_STYLE)
    css = []
    css.append(light.get_style_defs([".theme-light .hl", ".theme-auto .hl"]))
    css.append(dark.get_style_defs(".theme-dark .hl"))
    css.append("@media (prefers-color-scheme: dark){\n" + dark.get_style_defs(".theme-auto .hl") + "\n}")
    css.append(".theme-light .hl,.theme-dark .hl,.theme-auto .hl{background:transparent!important}")
    return "\n".join(css)


_SANITIZE_TAGS = re.compile(r"<\s*(script|style|iframe|object|embed)\b[^>]*>.*?<\s*/\s*\1\s*>", re.I | re.S)
_SANITIZE_VOID = re.compile(r"<\s*(script|style|iframe|object|embed)\b[^>]*/?>", re.I)
_SANITIZE_ON = re.compile(r"\son\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.I)
_SANITIZE_JS = re.compile(r"(href|src)\s*=\s*([\"'])\s*javascript:[^\"']*\2", re.I)


def _sanitize(body: str) -> str:
    body = _SANITIZE_TAGS.sub("", body)
    body = _SANITIZE_VOID.sub("", body)
    body = _SANITIZE_ON.sub("", body)
    body = _SANITIZE_JS.sub(r"\1=\2#\2", body)
    return body


def build_html(md_text: str, title: str, theme: str, breaks: bool = False) -> tuple[str, list[str]]:
    text, warnings = preprocess(md_text)
    md = make_md(breaks=breaks)
    body = _sanitize(md.render(text))

    has_mermaid = 'class="mermaid"' in body
    has_drawio = 'class="mxgraph"' in body
    has_math = 'class="math' in body

    theme_class = {"light": "theme-light", "dark": "theme-dark", "auto": "theme-auto"}[theme]
    mermaid_theme = "dark" if theme == "dark" else "default"

    base_css = (ASSETS / "styles.css").read_text()
    pyg_css = _pygments_css()
    # Diagrams break out of the text column to use (almost) the full page width
    # so wide flowcharts stay legible; the SVG is forced to fill that width.
    extra_css = """
    .drawio-wrap{width:94vw;max-width:94vw;margin-left:calc(50% - 47vw);
      margin-right:calc(50% - 47vw);text-align:center;break-inside:avoid;}
    .drawio-wrap .mxgraph{display:inline-block;width:100%;background:#fff;
      border:1px solid var(--border);border-radius:8px;padding:10px;}
    .drawio-wrap svg{width:100%!important;height:auto!important;}
    .mermaid-wrap.wide{width:94vw;max-width:94vw;margin-left:calc(50% - 47vw);
      margin-right:calc(50% - 47vw);}
    """

    head_links = f'<link rel="stylesheet" href="{(KATEX / "katex.min.css").as_uri()}">' if has_math else ""
    katex_js = f'<script src="{(KATEX / "katex.min.js").as_uri()}"></script>' if has_math else ""
    mermaid_js = f'<script src="{MERMAID.as_uri()}"></script>' if has_mermaid else ""
    drawio_js = f'<script src="{DRAWIO.as_uri()}"></script>' if has_drawio and DRAWIO.exists() else ""

    render_js = _RENDER_JS.replace("__MERMAID_THEME__", mermaid_theme).replace(
        "__HAS_DRAWIO__", "true" if has_drawio else "false"
    ).replace("__HAS_MERMAID__", "true" if has_mermaid else "false").replace(
        "__HAS_MATH__", "true" if has_math else "false"
    )

    doc = f"""<!doctype html>
<html lang="en" dir="auto" class="{theme_class}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
{head_links}
<style>{pyg_css}</style>
<style>{base_css}</style>
<style>{extra_css}</style>
</head>
<body>
<div class="page-bg"></div>
<main class="md">
{body}
</main>
{katex_js}{mermaid_js}{drawio_js}
<script>{render_js}</script>
</body>
</html>"""
    return doc, warnings


_RENDER_JS = r"""
(async () => {
  const HAS_MATH = __HAS_MATH__, HAS_MERMAID = __HAS_MERMAID__, HAS_DRAWIO = __HAS_DRAWIO__;
  // ---- KaTeX ----
  if (HAS_MATH && window.katex) {
    document.querySelectorAll('.math').forEach((el) => {
      const display = el.classList.contains('block');
      try {
        katex.render(el.textContent, el, {displayMode: display, throwOnError: false,
          errorColor: '#cf222e', strict: 'ignore'});
      } catch (e) { el.classList.add('katex-error'); }
    });
  }
  // ---- Mermaid ----
  if (HAS_MERMAID && window.mermaid) {
    try {
      mermaid.initialize({startOnLoad: false, theme: '__MERMAID_THEME__',
        securityLevel: 'loose', deterministicIds: true, flowchart: {useMaxWidth: true},
        sequence: {useMaxWidth: true}, gantt: {useMaxWidth: true}});
    } catch (e) {}
    let n = 0;
    for (const el of document.querySelectorAll('.mermaid')) {
      const src = el.textContent;
      try {
        const out = await Promise.race([
          mermaid.render('mmd-' + (n++), src),
          new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), 6000)),
        ]);
        el.innerHTML = out.svg;
        if (out.bindFunctions) out.bindFunctions(el);
      } catch (e) {
        const pre = document.createElement('pre');
        pre.className = 'mermaid-fallback';
        pre.textContent = src;
        const box = document.createElement('div');
        box.className = 'codeblock';
        box.appendChild(pre);
        el.replaceWith(box);
      }
    }
  }
  // ---- draw.io ----
  if (HAS_DRAWIO && window.GraphViewer) {
    try { GraphViewer.processElements(); } catch (e) {}
    const deadline = Date.now() + 5000;
    while (Date.now() < deadline) {
      const divs = [...document.querySelectorAll('.mxgraph')];
      if (divs.length && divs.every((d) => d.querySelector('svg'))) break;
      await new Promise((r) => setTimeout(r, 120));
    }
  }
  // ---- broken-image fallback (show alt text in a styled placeholder) ----
  document.querySelectorAll('img').forEach((img) => {
    const swap = () => {
      const span = document.createElement('span');
      span.className = 'img-fallback';
      span.textContent = img.getAttribute('alt') || 'image unavailable';
      img.replaceWith(span);
    };
    if (img.complete && img.naturalWidth === 0) swap();
    else img.addEventListener('error', swap);
  });
  // ---- fonts & settle ----
  if (document.fonts && document.fonts.ready) { try { await document.fonts.ready; } catch (e) {} }
  await new Promise((r) => setTimeout(r, HAS_DRAWIO || HAS_MERMAID ? 250 : 30));
  window.__renderComplete = true;
})();
"""


# ---------------------------------------------------------------------------
# 6. Render to PDF via headless Chromium, then stamp chrome with PyMuPDF
# ---------------------------------------------------------------------------
# (bg, muted-text) per theme, as 0..255 RGB
_THEME_BG = {"light": (255, 255, 255), "dark": (13, 17, 23), "auto": (255, 255, 255)}
_THEME_MUTED = {"light": (90, 98, 108), "dark": (145, 152, 161), "auto": (90, 98, 108)}
_DASHES = {ord("—"): "-", ord("–"): "-", ord("…"): "...", ord("“"): '"',
           ord("”"): '"', ord("‘"): "'", ord("’"): "'", ord("·"): "-"}


def _ascii_title(title: str) -> str:
    """Make a title safe for the built-in Helvetica stamp (Latin-1, no CJK tofu)."""
    title = title.translate(_DASHES)
    return title.encode("latin-1", "ignore").decode("latin-1").strip()


def _stamp_chrome(pdf_path: Path, theme: str, title: str, page_numbers: bool) -> None:
    """Full-bleed background + running header/footer, stamped with PyMuPDF.

    For a dark theme we first paint a full-page rectangle BENEATH all content
    (overlay=False) so the page.pdf margin strips — bare white paper otherwise —
    become dark. Then the header title and footer page numbers are drawn ON TOP
    in the theme's muted colour. Doing the chrome here (instead of Chromium's
    header/footer templates) avoids the opaque white template box that Chromium
    forces, which would punch a white hole in a dark page."""
    import fitz

    bg = _THEME_BG.get(theme, (255, 255, 255))
    muted = tuple(c / 255 for c in _THEME_MUTED.get(theme, (90, 98, 108)))
    fill = tuple(c / 255 for c in bg)
    mm = 72 / 25.4

    doc = fitz.open(pdf_path)
    total = doc.page_count
    for i, page in enumerate(doc):
        if bg != (255, 255, 255):
            page.draw_rect(page.rect, color=fill, fill=fill, overlay=False)
        w, h = page.rect.width, page.rect.height
        if title:
            t = _ascii_title(title)
            t = t if len(t) <= 110 else t[:107] + "..."
            if t:
                try:
                    page.insert_text((16 * mm, 11 * mm), t, fontsize=8,
                                     color=muted, fontname="helv")
                except Exception:
                    pass
        if page_numbers:
            label = f"{i + 1} / {total}"
            tw = fitz.get_text_length(label, fontname="helv", fontsize=8)
            page.insert_text(((w - tw) / 2, h - 7 * mm), label, fontsize=8,
                             color=muted, fontname="helv")
    doc.saveIncr()
    doc.close()


def render_pdf(doc_html: str, out_pdf: Path, theme: str, title: str,
               page_numbers: bool = True, page_size: str = "A4",
               landscape: bool = False) -> None:
    from playwright.sync_api import sync_playwright

    out_pdf = out_pdf.resolve()
    tmp_html = out_pdf.with_suffix(".tmp.html")
    tmp_html.write_text(doc_html)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox", "--font-render-hinting=none"])
            page = browser.new_page()
            scheme = "dark" if theme == "dark" else "light"
            page.emulate_media(media="screen", color_scheme=scheme)
            page.goto(tmp_html.as_uri(), wait_until="load")
            try:
                page.wait_for_function("window.__renderComplete === true", timeout=45000)
            except Exception:
                pass  # render whatever we have rather than fail
            page.emulate_media(media="print", color_scheme=scheme)
            page.pdf(
                path=str(out_pdf),
                format=page_size,
                landscape=landscape,
                print_background=True,
                prefer_css_page_size=False,
                margin={"top": "18mm", "bottom": "16mm", "left": "0mm", "right": "0mm"},
            )
            browser.close()
    finally:
        if tmp_html.exists():
            tmp_html.unlink()

    _stamp_chrome(out_pdf, theme, title, page_numbers)


def preview_png(pdf_path: Path, max_pages: int = 6, dpi: int = 110) -> list[Path]:
    import fitz  # PyMuPDF

    out = []
    doc = fitz.open(pdf_path)
    for i, page in enumerate(doc):
        if i >= max_pages:
            break
        pix = page.get_pixmap(dpi=dpi)
        png = pdf_path.with_name(f"{pdf_path.stem}.p{i + 1}.png")
        pix.save(png)
        out.append(png)
    doc.close()
    return out


# ---------------------------------------------------------------------------
# 7. CLI
# ---------------------------------------------------------------------------
def load_input(path: Path) -> tuple[str, str]:
    """Return (markdown_text, default_title)."""
    suffix = path.suffix.lower()
    if suffix in (".drawio", ".dio", ".xml"):
        xml = path.read_text()
        return f"```drawio\n{xml}\n```\n", path.stem
    text = path.read_text()
    m = re.search(r"^#\s+(.+)$", text, re.M)
    return text, (m.group(1).strip() if m else path.stem)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="md2pdf", description="Markdown -> polished PDF.")
    ap.add_argument("input", type=Path, help="input .md / .markdown / .drawio file")
    ap.add_argument("-o", "--output", type=Path, help="output .pdf path")
    ap.add_argument("--theme", choices=["light", "dark", "auto", "both"], default="light")
    ap.add_argument("--title", help="document title (header + metadata)")
    ap.add_argument("--page-size", default="A4", help="A4, Letter, Legal, ...")
    ap.add_argument("--landscape", action="store_true", help="landscape page orientation")
    ap.add_argument("--breaks", action="store_true", help="treat single newlines as <br>")
    ap.add_argument("--no-page-numbers", action="store_true")
    ap.add_argument("--html", action="store_true", help="also write the intermediate .html")
    ap.add_argument("--preview", action="store_true", help="also rasterize pages to PNGs")
    args = ap.parse_args(argv)

    if not args.input.exists():
        print(f"error: input not found: {args.input}", file=sys.stderr)
        return 2

    md_text, default_title = load_input(args.input)
    title = args.title or default_title
    themes = ["light", "dark"] if args.theme == "both" else [args.theme]
    base_out = args.output or args.input.with_suffix(".pdf")

    for theme in themes:
        if args.theme == "both":
            out_pdf = base_out.with_name(f"{base_out.stem}.{theme}.pdf")
        else:
            out_pdf = base_out
        doc_html, warnings = build_html(md_text, title, theme, breaks=args.breaks)
        for w in warnings:
            print(f"warning: {w}", file=sys.stderr)
        if args.html:
            html_out = out_pdf.with_suffix(".html")
            html_out.write_text(doc_html)
            print(f"wrote {html_out}")
        render_pdf(doc_html, out_pdf, theme, title,
                   page_numbers=not args.no_page_numbers, page_size=args.page_size,
                   landscape=args.landscape)
        print(f"wrote {out_pdf}  ({out_pdf.stat().st_size // 1024} KB)")
        if args.preview:
            for png in preview_png(out_pdf):
                print(f"  preview {png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
