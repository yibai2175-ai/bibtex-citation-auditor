# bibtex-citation-auditor

[![CI](https://github.com/yibai2175-ai/bibtex-citation-auditor/actions/workflows/ci.yml/badge.svg)](https://github.com/yibai2175-ai/bibtex-citation-auditor/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero%20(stdlib)-brightgreen.svg)](pyproject.toml)

Zero-dependency **Python 3.10+ stdlib** CLI, library, and GitHub Action to catch LLM-hallucinated DOIs, broken `\cite{}` cross-references, duplicate keys, missing fields, unescaped LaTeX specials, and BibTeX syntax bugs before journal or arXiv submission.

---

## Visual Preview & Case Study

![9 Deterministic LaTeX Checks + SymPy Lindblad & Euler Proofs in GitHub Actions](https://yibai2175-ai.github.io/assets/devto/fig_5333160.png)

> **See this verification & visual pipeline in production:** [SymPy-Verified STEM Physics Explainer Reel Case Study](https://yibai2175-ai.github.io/case-studies/stem-physics-explainer-reel/)

---

## Try It in Your Browser or Go Deeper

- **Browser Tool (instant, no install):** [BibTeX Citation Auditor Web App](https://yibai2175-ai.github.io/tools/bibtex-citation-auditor/)
- **Pack 02 v3.0 (Physics & Academic LaTeX Workflow Pack):** [Get Pack 02 v3.0 on Gumroad](https://yibai4.gumroad.com/l/lekie)
- **Bundle v5.0 (Complete AI + STEM Research Suite):** [Get Bundle v5.0 on Gumroad](https://yibai4.gumroad.com/l/hrtmnw)

---

## Features

- **Zero-dependency BibTeX parser**: handles multi-line braced and quoted values, nested braces, `#` string concatenation, `@article`/`@inproceedings`/`@book`/`@misc` and parenthesized entries, while ignoring `@comment`, `@preamble`, and `@string` entries (expanding `@string` macros in concatenations).
- **LaTeX cross-reference checker (`--tex`)**: extracts `\cite`, `\citep`, `\citet`, `\citeauthor`, `\nocite` (plus `natbib`/`biblatex` variants) and optional `[pre][post]` arguments, ignoring `%` comments while respecting `\%`. Handles `\nocite{*}`.
- **Scoring (`0–100`) & verdicts (`PASS` / `WARN` / `FAIL`)** across 9 rule categories:

| Code | Severity | Check |
| :--- | :---: | :--- |
| `BIB001` | `ERROR` | Unbalanced braces, unclosed entries, stray `}`, or malformed field syntax |
| `BIB002` | `CRITICAL` | Duplicate citation keys (case-insensitive) |
| `BIB003` | `ERROR` / `WARN` | Missing required fields per entry type (`author`/`title`/`year`, plus venue recommendation) |
| `BIB004` | `INFO` | Missing verifiable identifier (`doi`, `eprint`, or `url`) |
| `BIB005` | `CRITICAL` / `ERROR` | Malformed DOI format or LLM-hallucinated placeholders (`10.1234/...`, `10.0000/...`, `10.9999/...`, `xxx`, `example`, repeated dummy digits) |
| `BIB006` | `ERROR` / `WARN` | Future publication years (`> 2026`), implausible years (`< 1600`), or placeholder years (`XXXX`) |
| `BIB007` | `WARN` | Unescaped `&`, `%`, `_` outside math (`$...$`, `\(...\)`, `\[...\]`) and URL/code commands |
| `BIB008` | `WARN` | Suspicious author separators (3+ commas with no `and`, trailing/leading `and`, `and and`, `et al.`, `;`) |
| `BIB009` | `ERROR` | Empty citation key |
| `TEX001` | `CRITICAL` | Undefined `\cite{}` key referenced in `.tex` (with case-mismatch hints) |
| `TEX002` | `INFO` | Uncited `.bib` entry (suppressed when `\nocite{*}` is present) |

- **Safe `--autofix`**: escapes unescaped `&` and `%` in text fields (skipping math mode and `\url{}`/`\href{}`), normalizes wrapped whitespace (preserving paragraph breaks in `abstract`), and collapses accidental double/triple outer braces while respecting mixed-case title capitalization protection.

---

## Installation

```bash
pip install git+https://github.com/yibai2175-ai/bibtex-citation-auditor.git
```

Or run directly from a clone with zero installs:

```bash
git clone https://github.com/yibai2175-ai/bibtex-citation-auditor.git
cd bibtex-citation-auditor
python3 -m bibtex_auditor examples/clean.bib --tex examples/sample.tex
```

---

## CLI Usage

```bash
# Audit a .bib file against a .tex manuscript
bibtex-audit refs.bib --tex paper.tex

# Multiple .tex files and JSON output
bibtex-audit refs.bib --tex intro.tex --tex appendix.tex --format json --output report.json

# Markdown report for PR comments / GitHub step summary
bibtex-audit refs.bib --tex paper.tex --format markdown

# Strict CI mode (fail on WARN or higher)
bibtex-audit refs.bib --fail-on warn

# Always exit 0 (report-only)
bibtex-audit refs.bib --fail-on none

# Auto-fix in place
bibtex-audit refs.bib --autofix

# Auto-fix to stdout or a separate file
bibtex-audit refs.bib --autofix --output - > refs.fixed.bib
bibtex-audit refs.bib --autofix --output refs.fixed.bib
```

### Example Output (`examples/clean.bib` + `examples/sample.tex`)

```text
BibTeX Citation Audit: examples/clean.bib
Verdict: PASS | Score: 100/100 | Entries: 4 | Citations: 5
Counts: 0 critical, 0 error, 0 warn, 0 info
No issues detected.
```

---

## Python Library API

```python
from bibtex_auditor import audit_files, autofix_bib_text

report = audit_files("examples/hallucinated.bib", ["examples/sample.tex"])
print(report.verdict, report.score)
print(report.to_markdown())

with open("examples/hallucinated.bib", encoding="utf-8") as fh:
    fixed = autofix_bib_text(fh.read())
print(f"Applied {fixed.fixed_count} fix(es)")
```

---

## GitHub Action

Add this step to your paper repository's `.github/workflows/bibtex.yml`:

```yaml
name: Audit Bibliography
on: [push, pull_request]

jobs:
  bibtex:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: yibai2175-ai/bibtex-citation-auditor@v1.0.0
        with:
          bib-file: references.bib
          tex-files: main.tex
          format: markdown
          fail-on: error
          autofix: "false"
```

### Action Inputs & Outputs

| Input | Default | Description |
| :--- | :--- | :--- |
| `bib-file` | *(required)* | Path to the `.bib` file to audit |
| `tex-files` | `""` | Optional comma-separated `.tex` file(s) for cross-ref checks |
| `format` | `markdown` | `text`, `json`, or `markdown` |
| `autofix` | `"false"` | Auto-fix `&`/`%`, whitespace, and redundant braces in place |
| `fail-on` | `error` | `error`, `warn`, or `none` |
| `max-year` | `"2026"` | Maximum allowed publication year |
| `report-path` | `bibtex-report.json` | JSON report output path |
| `python-version` | `"3.12"` | Python version (`3.10+`) |

Outputs: `status` (`pass`/`warn`/`fail`), `score` (`0–100`), `report-json`.

---

## Development & Tests

```bash
python3 -W error::RuntimeWarning -m unittest -v
```

---

## More Tools from Yibai Studio

- [BibTeX Citation Auditor (Browser Tool)](https://yibai2175-ai.github.io/tools/bibtex-citation-auditor/)
- [Pack 02 v3.0 — Physics & Academic LaTeX Workflows](https://yibai4.gumroad.com/l/lekie)
- [Bundle v5.0 — All Yibai Studio Packs](https://yibai4.gumroad.com/l/hrtmnw)

---

## Live 24-Model Interactive Physics Lab & STEM Kits

Explore 24 deterministic, browser-native 60fps physics and math simulations (zero install, dark cinema & lecture paper themes, `1920x1080` PNG & WebM export) alongside our production STEM kits:

| Resource | Link |
| :--- | :--- |
| **Live 24-Model Interactive Physics Lab (`/lab`)** | [actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab) |
| **Live 1080p Showcase (`/showcase`)** | [actionbridge-mcp-hf3mflzhvq-de.a.run.app/showcase](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/showcase) |
| **All-Access STEM & MCP Mega-Bundle (Packs 01-06)** | [yibai4.gumroad.com/l/hrtmnw](https://yibai4.gumroad.com/l/hrtmnw) |

---

## License

MIT License — Copyright (c) 2026 Yibai Studio.
