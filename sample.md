---
title: "md2pdf — Feature Showcase"
author: AI Assistant
date: 2026-06-15
tags: [markdown, pdf, katex, mermaid]
---

# md2pdf — Feature Showcase

This document exercises **everything** an AI chatbot typically emits: rich text,
tables, code with syntax highlighting, callouts, LaTeX math, Mermaid and draw.io
diagrams, footnotes, and more. It is meant to be rendered to a PDF in both a
**light** and a **dark** theme, each meeting WCAG-AA contrast.

> A quick note: this whole file was designed as a *torture test* for the renderer.
> If any block below looks broken, the converter has a bug to fix.

## 1. Inline formatting

You can write **bold**, *italic*, ***bold italic***, ~~strikethrough~~, `inline code`,
==highlighted text==, H~2~O subscripts and E = mc^2^ superscripts, and press
<kbd>Ctrl</kbd>+<kbd>C</kbd> to copy. Links are [underlined](https://example.com)
so they never rely on color alone. A combined run: ==**bold highlight**== works too.

Smart typography — "curly quotes", an em — dash, and an ellipsis… are handled.
A bare long URL must wrap inside the margin and not clip:
https://api.example.com/v1/resource/with/a/very/long/unbroken/path?token=abcdefghijklmnopqrstuvwxyz0123456789abcdefghijklmnopqrstuvwxyz

## 2. Lists

**Tight, ordered, nested, and task lists:**

1. First step — set up the environment
2. Second step, which contains a nested list:
   - sub-bullet A
   - sub-bullet B
     1. deeply nested ordered
     2. and another
3. Third step

- [x] Wire format frozen
- [x] Parser implemented
- [ ] Calibration UI
  - [ ] Histogram view
  - [ ] Per-channel toggle
- regular bullet mixed in with task items

A definition list:

Throughput
:   How many tokens we process per second.

Latency
:   Time to first byte.
:   Also: time to *last* byte.

## 3. GitHub callouts

> [!NOTE]
> Useful information that users should know, even across multiple sentences.

> [!TIP]
> Pin `bits=4` for ~2× throughput on supported GPUs.

> [!IMPORTANT]
> Calibration data must match the production distribution.

> [!WARNING]
> Negative consequences may occur if you skip validation.

> [!CAUTION]
> Disabling `clamp` can emit NaNs that corrupt the whole batch.

## 4. Tables

| Mode | Bits | Throughput | Flag    | Notes                         |
| :--- | ---: | :--------: | :------ | :---------------------------- |
| int8 |    8 |   1.00×    | `--q8`  | baseline, one \| two          |
| int4 |    4 |   1.91×    | `--q4`  | best speed, see [docs](https://e.x) |
| fp16 |   16 |   0.74×    | `--fp16`| highest quality               |

HTML table with `colspan`/`rowspan` (cannot be expressed as a pipe table):

<table>
  <caption>Regional results by quarter</caption>
  <thead>
    <tr><th rowspan="2">Region</th><th colspan="2">2025</th></tr>
    <tr><th>Q1</th><th>Q2</th></tr>
  </thead>
  <tbody>
    <tr><td>US<br>(east)</td><td>10</td><td>12</td></tr>
    <tr><td>EU<br>(west)</td><td>7</td><td>9</td></tr>
  </tbody>
</table>

## 5. Code blocks

Inline first: call `vec.normalize(eps=1e-8)` before `quantize()`.

```python
def quantize(x: "Tensor", *, bits: int = 8, symmetric: bool = True) -> "Tensor":
	# tab-indented; this comment is intentionally long to test wrapping behaviour inside the code block container
	scale = x.abs().max() / (2 ** (bits - 1) - 1)
	return (x / scale).round().clamp(-128, 127)
```

A very long single line that **must wrap** in print (no horizontal scroll on paper):

```bash
docker run --rm -it --name app --network host -e DATABASE_URL=postgres://user:password@db.internal.example.com:5432/production?sslmode=require -v /var/lib/app/data:/data registry.example.com/team/app:v2.13.7-rc4 --some-extremely-long-flag-name=this-is-a-deliberately-unbroken-value-to-test-wrapping
```

A unified diff (color **and** +/- glyph survive grayscale):

```diff
--- a/src/config.py
+++ b/src/config.py
@@ -10,7 +10,8 @@ def load_config(path):
     with open(path) as f:
-        data = json.load(f)
+        data = yaml.safe_load(f)
+        data.setdefault("timeout", 30)
     return Config(**data)
```

An interactive shell session and an unknown-language block:

```console
$ git status
On branch main
nothing to commit, working tree clean
```

```
PLZ HAI
  I CAN HAS STDIO?
KTHXBYE
```

## 6. Math (LaTeX via KaTeX)

Euler's identity $e^{i\pi}+1=0$ is elegant; the Pythagorean theorem \(a^2+b^2=c^2\)
is classic. This sentence costs $5 and then $10, which must stay literal text.
Complexity is $O(n^2)$ with $n$ layers.

A display block written with `$$`:

$$
\begin{aligned}
\nabla \cdot \mathbf{E} &= \frac{\rho}{\varepsilon_0} \\
\nabla \times \mathbf{B} &= \mu_0 \mathbf{J} + \mu_0\varepsilon_0 \frac{\partial \mathbf{E}}{\partial t}
\end{aligned}
$$

A bracket-delimited display equation and a matrix:

\[ \int_{-\infty}^{\infty} e^{-x^2}\,dx = \sqrt{\pi} \]

$$
R(\theta) = \begin{pmatrix} \cos\theta & -\sin\theta \\ \sin\theta & \cos\theta \end{pmatrix}
\begin{bmatrix} x \\ y \end{bmatrix}
$$

## 7. Mermaid diagrams

```mermaid
flowchart TD
    A[Markdown] --> B{Has math?}
    B -- yes --> C[Render with KaTeX]
    B -- no --> D[Skip]
    C --> E[page.pdf]
    D --> E
```

```mermaid
sequenceDiagram
    participant U as User
    participant M as md2pdf
    participant C as Chromium
    U->>M: markdown
    M->>C: HTML + assets
    C-->>U: polished PDF
```

## 8. draw.io diagram

```drawio
<mxGraphModel dx="640" dy="480" grid="0" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="640" pageHeight="220" math="0" shadow="0">
  <root>
    <mxCell id="0"/>
    <mxCell id="1" parent="0"/>
    <mxCell id="2" value="Source .md" style="rounded=1;whiteSpace=wrap;html=1;fillColor=#dae8fc;strokeColor=#6c8ebf;" vertex="1" parent="1"><mxGeometry x="40" y="80" width="120" height="50" as="geometry"/></mxCell>
    <mxCell id="3" value="md2pdf" style="rounded=1;whiteSpace=wrap;html=1;fillColor=#d5e8d4;strokeColor=#82b366;" vertex="1" parent="1"><mxGeometry x="260" y="80" width="120" height="50" as="geometry"/></mxCell>
    <mxCell id="4" value="PDF" style="rounded=1;whiteSpace=wrap;html=1;fillColor=#ffe6cc;strokeColor=#d79b00;" vertex="1" parent="1"><mxGeometry x="480" y="80" width="120" height="50" as="geometry"/></mxCell>
    <mxCell id="5" style="edgeStyle=orthogonalEdgeStyle;html=1;" edge="1" parent="1" source="2" target="3"><mxGeometry relative="1" as="geometry"/></mxCell>
    <mxCell id="6" style="edgeStyle=orthogonalEdgeStyle;html=1;" edge="1" parent="1" source="3" target="4"><mxGeometry relative="1" as="geometry"/></mxCell>
  </root>
</mxGraphModel>
```

## 9. Images

An inline SVG (rendered directly):

<svg width="220" height="60" viewBox="0 0 220 60" xmlns="http://www.w3.org/2000/svg">
  <rect x="1" y="1" width="218" height="58" rx="8" fill="#0969da"/>
  <text x="110" y="38" font-family="sans-serif" font-size="22" fill="#fff" text-anchor="middle">SVG works ✓</text>
</svg>

A broken image link should degrade to a labelled placeholder:

![architecture diagram (this file is intentionally missing)](./does-not-exist.png)

## 10. Emoji, CJK & mixed scripts

Great work! 🎉 Ship it 🚀 — status: ✅ done, ⚠️ careful, ❌ failed.

量子化パイプライン (ja) / 量化管线 (zh) / 양자화 (ko) — `naïve` café, and a mix of
Latin with عربي and עברית inline.

## 11. Footnotes

Here is a claim that needs a citation.[^1] And a second reference reusing it.[^1]
A different note has more detail.[^math]

[^1]: The first footnote, reused twice.
[^math]: Per-channel scales cost 4 bytes/channel and use the formula $s = \max(|x|)/127$.

---

*End of showcase. If every section above renders cleanly in both themes, md2pdf is working.*
