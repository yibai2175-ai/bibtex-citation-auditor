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

- **Browser Tools (`30/30` EN/JP, `60` localized pages, `135` sitemap routes, `60/60` reciprocal `hreflang`):** [BibTeX Citation Auditor Web App](https://yibai2175-ai.github.io/tools/bibtex-citation-auditor/) · [All EN Tools (`/tools/`)](https://yibai2175-ai.github.io/tools/) · [All JP Tools (`/jp/tools/`)](https://yibai2175-ai.github.io/jp/tools/)
- **JP CI & BibTeX Guide:** [MCP Schema Diff & BibTeX CI Guide (JP)](https://yibai2175-ai.github.io/jp/guides/mcp-schema-diff-bibtex-ci/)
- **Live MCP Playground (`actionbridge-mcp` `v2.2.0` — `22` live read-only `/mcp` tools, `44` presets, `5,883` tok / `95/100 PASS`, `BURIED_NORMATIVE_CONSTRAINT`, `HTTPS_DOWNGRADE_REDIRECT`, `BROWSER_ORIGIN_BLOCKED`):**
  - Live Cloud Run revision: `actionbridge-mcp-00077-zzk` (`ec59d9c`, `608/608`, `53` suites) — [Dogfood Audit (`?tool=audit_mcp_token_budget&preset=dogfood`)](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/playground?tool=audit_mcp_token_budget&preset=dogfood) · [Glama MCP Connector (`TDQS 4.2/5.0`)](https://glama.ai/mcp/connectors/io.github.yibai2175-ai/actionbridge-mcp)
  - GitHub `main`: [`624a175`](https://github.com/yibai2175-ai/actionbridge-mcp/commit/624a175) (`632/632`, `55` suites, CI [`51841799372`](https://github.com/yibai2175-ai/actionbridge-mcp/actions/runs/51841799372))
- **Companion Open-Source Academic LaTeX & Physics Tools:** [`arxiv-latex-preflight@70ae8d2`](https://github.com/yibai2175-ai/arxiv-latex-preflight) · [`latex-si-units-auditor@03cf000`](https://github.com/yibai2175-ai/latex-si-units-auditor) · [`physics-latex-referee@2c7a730`](https://github.com/yibai2175-ai/physics-latex-referee) · [`sympy-physics-verifier@c08d273`](https://github.com/yibai2175-ai/sympy-physics-verifier)
- **Pack 02 `v3.0` (Physics & Academic LaTeX Workflow Pack):** [Get Pack 02 `v3.0` on Gumroad](https://yibai4.gumroad.com/l/lekie)
- **Pack 04 `v2.0` (AP/IB/Olympiad Math & Physics Kit — `CALC14`):** [Get Pack 04 `v2.0` on Gumroad](https://yibai4.gumroad.com/l/evgdqu)
- **All-Access Bundle `v6.5` (Packs 01–06, `$135 → $45 w/ BUNDLE45`, `67% OFF`, reg. `$59`; promo codes: `BUNDLE45`, `MCP19`, `EARLY19`, `ALGO14`, `CALC14`, `DECK9`):** [Get All-Access Bundle `v6.5` on Gumroad](https://yibai4.gumroad.com/l/hrtmnw)

---

## Features

- **Zero-dependency BibTeX parser**: handles multi-line braced and quoted values, nested braces, `#` string concatenation, `@article`/`@inproceedings`/`@book`/`@misc` and parenthesized entries, while ignoring `@comment`, `@preamble`, and `@string` entries (expanding `@string` macros in concatenations).
- **LaTeX cross-reference checker (`--tex`)**: extracts `\cite`, `\citep`, `\citet`, `\citeauthor`, `\nocite` (plus `natbib`/`biblatex` variants) and optional `[pre][post]` arguments, ignoring `%` comments while respecting `\%`. Handles `\nocite{*}`.
- **Scoring (`0–100`) & verdicts (`PASS` / `WARN` / `FAIL`)** across 13 rule categories:

| Code | Severity | Check |
| :--- | :---: | :--- |
| `BIB001` | `ERROR` | Unbalanced braces, unclosed entries, stray `}`, or malformed field syntax |
| `BIB002` | `CRITICAL` | Duplicate citation keys (case-insensitive) |
| `BIB003` | `ERROR` / `WARN` | Missing required fields per entry type (`author`/`title`/`year`, plus venue recommendation) |
| `BIB004` | `INFO` | Missing verifiable identifier (`doi`, `eprint`, or `url`) |
| `BIB005` | `CRITICAL` / `ERROR` | Malformed DOI format or LLM-hallucinated placeholders (`10.1234/...`, `10.0000/...`, `10.9999/...`, `xxx`, `example`, repeated dummy digits) |
| `BIB006` | `ERROR` / `WARN` | Future publication years (`> 2026`), implausible years (`< 1600`), or placeholder years (`XXXX`) |
| `BIB007` | `WARN` | Unescaped `&`, `%`, `_` outside math (`$...$`, `\(...\)`, `\[...\]`) and URL/code commands (including bare `%`/`&` in titles) |
| `BIB008` | `WARN` | Suspicious author separators (3+ commas with no `and`, trailing/leading `and`, `and and`, `et al.`, `;`) |
| `BIB009` | `ERROR` | Empty citation key |
| `BIB010` | `ERROR` | Duplicate DOI or arXiv ID across distinct citation keys (case-insensitive, prefix- & version-normalized, incl. `doi.org`/`arxiv.org` URLs) |
| `BIB011` | `CRITICAL` / `ERROR` | Unsafe URL, local path, or SSRF endpoint (`169.254.169.254`, `metadata.google.internal` as `CRITICAL`; `file://`, `localhost`, `127.0.0.1`, `/Users/`, `/home/`, `C:\` as `ERROR`) in `url`, `howpublished`, or `note` |
| `BIB012` | `ERROR` | Malformed arXiv ID format in `eprint` (when arXiv) or `arxiv` fields (`YYMM.NNNN(N)[vN]` or legacy `archive/YYMMNNN[vN]`, month `01–12`) |
| `BIB013` | `ERROR` | Placeholder / stub citation markers (`TODO`, `TBD`, `XXXX`, `example.com`, `10.0000/`) |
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

# Markdown report for PR comments / GitHub step summary (with shields.io badge)
bibtex-audit refs.bib --tex paper.tex --markdown

# Non-mutating cleaned .bib skeleton preview (normalizes DOIs, renames duplicate keys, adds TODOs)
bibtex-audit refs.bib --fix-skeleton
bibtex-audit refs.bib --fix-skeleton --output refs.skeleton.bib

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

### Verbatim `--markdown` Output (`python3 -m bibtex_auditor examples/clean.bib --tex examples/sample.tex --markdown`)

````markdown
## BibTeX Citation Audit — `examples/clean.bib`

![BibTeX Audit PASS](https://img.shields.io/badge/BibTeX_Audit-PASS_100%2F100-brightgreen)

**Verdict:** `PASS` | **Score:** `100/100` | **Entries:** `4` | **Citations:** `5`

| Critical | Error | Warn | Info | Total |
| :---: | :---: | :---: | :---: | :---: |
| 0 | 0 | 0 | 0 | 0 |

No issues detected.
````

### Verbatim `--fix-skeleton` Output (`python3 -m bibtex_auditor examples/hallucinated.bib --fix-skeleton`)

```bibtex
% Cleaned BibTeX skeleton preview (non-mutating; source file untouched)
% Summary: 2 safe auto-fix(es), 0 DOI normalization(s), 1 duplicate key rename(s), 13 TODO marker(s)

% Deliberately flawed BibTeX file demonstrating checks caught by bibtex-audit.

% TODO [BIB005]: Suspicious placeholder/hallucinated DOI prefix '10.1234' in '10.1234/quantum.example.2025'.
% TODO [BIB008]: Suspicious author separator: 7 commas with no 'and' in 'Smith, J., Jones, A., Brown, K., Lee, M.'.
@article{llm_fake_doi2025,
  author  = {Smith, J., Jones, A., Brown, K., Lee, M.},
  title   = {{Quantum Computing \& Noise: 50\% Reduction in error_rate}},
  journal = {Journal of AI \& Physics},
  year    = {2025},
  doi     = {10.1234/quantum.example.2025},
}

% TODO [BIB005]: Suspicious repeated/sequential dummy digits in DOI '10.1103/PhysRevLett.999.000000'.
% TODO [BIB006]: Future publication year 2029 (max allowed 2026).
% TODO [BIB008]: Leading or trailing 'and' in author field ('Doe, Jane and').
@article{llm_future2029,
  author  = {Doe, Jane and},
  title   = {Superluminal Transformers in Curved Spacetime},
  journal = {Physical Review Letters},
  year    = {2029},
  doi     = {10.1103/PhysRevLett.999.000000},
}

% TODO [BIB002]: Duplicate citation key 'llm_fake_doi2025' (first defined on line 3); renamed to 'llm_fake_doi2025_dup2' in preview.
% TODO [BIB005]: Malformed DOI 'not-a-valid-doi' (expected pattern ^10.\d{4,9}/\S+$).
@article{llm_fake_doi2025_dup2,
  author  = {Smith, John and others},
  title   = {Duplicate Entry Test},
  journal = {Nature Physics},
  year    = {2024},
  doi     = {not-a-valid-doi},
}

% TODO [BIB003]: Missing required field(s) for @inproceedings: author, year.
% TODO [BIB004]: Entry lacks a verifiable identifier (doi, eprint, or url).
% TODO [BIB003_VENUE]: Missing recommended venue field(s): booktitle.
@inproceedings{missing_fields2022,
  title = {Neural Fields Without Author Or Year},
}

% TODO [BIB005]: Suspicious placeholder/hallucinated DOI prefix '10.9999' in '10.9999/xxxx.123456'.
% TODO [BIB006]: Implausible publication year 1492 (< 1600).
% TODO [BIB008]: Author list contains 'et al.' ('Vega, Alex et al.').
@misc{ancient_ref1492,
  author = {Vega, Alex et al.},
  title  = {Early Gravity Notes},
  year   = {1492},
  doi    = {10.9999/xxxx.123456},
}

@misc{uncited_note2021,
  author = {Patel, Priya},
  title  = {An unused reference entry},
  year   = {2021},
  url    = {https://example.org/note},
}
```

---

## Python Library API

```python
from bibtex_auditor import audit_files, autofix_bib_text, build_fix_skeleton

report = audit_files("examples/hallucinated.bib", ["examples/sample.tex"])
print(report.verdict, report.score)
print(report.to_markdown())

with open("examples/hallucinated.bib", encoding="utf-8") as fh:
    raw = fh.read()
    fixed = autofix_bib_text(raw)
    skeleton = build_fix_skeleton(raw)
print(f"Applied {fixed.fixed_count} fix(es); renamed {len(skeleton.renamed_keys)} duplicate key(s)")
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

- [BibTeX Citation Auditor (Browser Tool)](https://yibai2175-ai.github.io/tools/bibtex-citation-auditor/) · [All `30/30` EN/JP Browser Tools (`60` localized pages, `135` sitemap routes, `60/60` reciprocal `hreflang`)](https://yibai2175-ai.github.io/tools/) · [JP `/jp/tools/`](https://yibai2175-ai.github.io/jp/tools/)
- Companion OSS LaTeX & Physics Validators: [`arxiv-latex-preflight@70ae8d2`](https://github.com/yibai2175-ai/arxiv-latex-preflight) · [`latex-si-units-auditor@03cf000`](https://github.com/yibai2175-ai/latex-si-units-auditor) · [`physics-latex-referee@2c7a730`](https://github.com/yibai2175-ai/physics-latex-referee) · [`sympy-physics-verifier@c08d273`](https://github.com/yibai2175-ai/sympy-physics-verifier)
- [Live MCP Playground (`actionbridge-mcp` `v2.2.0` — live `actionbridge-mcp-00077-zzk` at `ec59d9c`, `608/608`, `53` suites; `22` live read-only `/mcp` tools, `44` presets, `5,883` tok / `95/100 PASS`)](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/playground?tool=audit_mcp_token_budget&preset=dogfood) · GitHub `main` [`624a175`](https://github.com/yibai2175-ai/actionbridge-mcp/commit/624a175) (`632/632`, `55` suites, CI [`51841799372`](https://github.com/yibai2175-ai/actionbridge-mcp/actions/runs/51841799372)) · [Glama MCP Connector (`TDQS 4.2/5.0`)](https://glama.ai/mcp/connectors/io.github.yibai2175-ai/actionbridge-mcp)
- [Pack 02 `v3.0` — Physics & Academic LaTeX Workflows](https://yibai4.gumroad.com/l/lekie)
- [Pack 04 `v2.0` — AP/IB/Olympiad Math & Physics Kit (`CALC14`)](https://yibai4.gumroad.com/l/evgdqu)
- [All-Access Bundle `v6.5` (Packs 01–06) — `$135 → $45 w/ BUNDLE45`, `67% OFF`, reg. `$59`](https://yibai4.gumroad.com/l/hrtmnw)

---

## Live 24-Model Interactive Physics Lab & STEM Kits

Explore 24 deterministic, browser-native 60fps physics and math simulations (zero install, dark cinema & lecture paper themes, `#lab-featured-strip` & `?model=` permalinks, `1920x1080` PNG & WebM export) alongside our production STEM kits:

| Resource | Link |
| :--- | :--- |
| **Live 24-Model Interactive Physics Lab (`/lab v6.5`, `actionbridge-mcp-00077-zzk`)** | [actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab#lab-featured-strip](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab#lab-featured-strip) |
| **Live 1080p Showcase (`/showcase`)** | [actionbridge-mcp-hf3mflzhvq-de.a.run.app/showcase](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/showcase) |
| **Live MCP Playground (`actionbridge-mcp-00077-zzk`, `ec59d9c`, `608/608`, `53` suites)** | [Dogfood Audit (`?tool=audit_mcp_token_budget&preset=dogfood`)](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/playground?tool=audit_mcp_token_budget&preset=dogfood) |
| **`actionbridge-mcp` GitHub `main` (`624a175`, `632/632`, `55` suites)** | [CI `51841799372`](https://github.com/yibai2175-ai/actionbridge-mcp/actions/runs/51841799372) |
| **Glama MCP Connector (`TDQS 4.2/5.0`)** | [glama.ai/mcp/connectors/io.github.yibai2175-ai/actionbridge-mcp](https://glama.ai/mcp/connectors/io.github.yibai2175-ai/actionbridge-mcp) |
| **All-Access Bundle `v6.5` (Packs 01–06, `$135 → $45 w/ BUNDLE45`, `67% OFF`, reg. `$59`)** | [yibai4.gumroad.com/l/hrtmnw](https://yibai4.gumroad.com/l/hrtmnw) |

---

## License

MIT License — Copyright (c) 2026 Yibai Studio.
