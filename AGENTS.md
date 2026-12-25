# AGENTS.md — bibtex-citation-auditor

## 1. Architecture & Key Paths
- `bibtex_auditor/parser.py`, `bibtex_auditor/auditor.py`: stdlib BibTeX parser, `\cite{}` cross-ref checker, and 9 rule categories (`BIB001`–`TEX002`).
- `bibtex_auditor/autofix.py`: deterministic `--autofix` escaping and whitespace/brace normalization.
- `bibtex_auditor/cli.py`, `bibtex_auditor/__main__.py`: CLI entry points (`bibtex-audit`, `python3 -m bibtex_auditor`).
- `tests/test_auditor.py`, `examples/` (`clean.bib`, `hallucinated.bib`, `sample.tex`): `unittest` suite and fixtures.
- `action.yml`, `pyproject.toml`, `.github/workflows/ci.yml`: composite GitHub Action, packaging (`>=3.10`), and CI matrix.

## 2. Verification Commands
```bash
python3 -W error::RuntimeWarning -m unittest -v
python3 -m bibtex_auditor examples/clean.bib --tex examples/sample.tex --format text --fail-on warn
python3 -m bibtex_auditor examples/hallucinated.bib --tex examples/sample.tex --fail-on none
python3 -m pip install --no-deps . && bibtex-audit --version
```

## 3. Non-Negotiable Invariants
- **Zero runtime dependencies**: Python `>=3.10` standard library only (`dependencies = []` in `pyproject.toml`).
- **Deterministic auditing & safe autofix**: Keep parser, scoring, and `--autofix` deterministic, offline, safe around math/URLs, and zero-`RuntimeWarning`.
- **Interface stability**: Preserve `bibtex-audit` CLI flags, rule codes, exit codes, and `action.yml` contracts.
- **No retired subscription copy**: Never introduce retired monthly subscription wording in docs, metadata, or CLI output.
- **Public OPSEC hygiene**: Never commit internal Drive IDs, private emails/drafts, local paths, secrets, or personal identifying info.
