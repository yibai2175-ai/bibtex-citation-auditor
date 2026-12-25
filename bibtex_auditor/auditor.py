"""BibTeX citation quality & hallucination auditor."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .parser import BibEntry, ParsedBib, ParsedTex, _is_escaped, extract_tex_citations, parse_bib

DEFAULT_MAX_YEAR = 2026
MIN_PLAUSIBLE_YEAR = 1600

SEVERITY_PENALTIES = {
    "CRITICAL": 25,
    "ERROR": 15,
    "WARN": 6,
    "INFO": 1,
}

# Required fields per BibTeX entry type.
# Tuples represent alternatives (e.g. ("author", "editor")).
CORE_REQUIRED_FIELDS: dict[str, tuple[str | tuple[str, ...], ...]] = {
    "article": ("author", "title", "year"),
    "inproceedings": ("author", "title", "year"),
    "conference": ("author", "title", "year"),
    "book": (("author", "editor"), "title", "year"),
    "incollection": ("author", "title", "year"),
    "inbook": (("author", "editor"), "title", "year"),
    "proceedings": (("editor", "organization"), "title", "year"),
    "phdthesis": ("author", "title", "year"),
    "mastersthesis": ("author", "title", "year"),
    "techreport": ("author", "title", "year"),
    "misc": ("author", "title", "year"),
    "online": ("author", "title", "year"),
    "dataset": ("author", "title", "year"),
}

VENUE_REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "article": ("journal",),
    "inproceedings": ("booktitle",),
    "conference": ("booktitle",),
    "book": ("publisher",),
    "incollection": ("booktitle", "publisher"),
    "phdthesis": ("school",),
    "mastersthesis": ("school",),
    "techreport": ("institution",),
}

TEXT_CHECK_FIELDS = (
    "title",
    "shorttitle",
    "abstract",
    "journal",
    "booktitle",
    "series",
    "publisher",
    "institution",
    "organization",
    "address",
    "note",
)

# Commands whose braced argument(s) should be ignored when checking unescaped &, %, _.
_SKIP_TEXT_COMMANDS = frozenset(
    {"url", "path", "doi", "texttt", "cite", "citep", "citet", "ref", "eqref", "label", "verb"}
)

_DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE)
_DOI_FORMAT_RE = re.compile(r"^10\.\d{4,9}/\S+$")
_FAKE_DOI_REGISTRANTS = frozenset(
    {
        "10.0000",
        "10.1234",
        "10.4321",
        "10.5678",
        "10.9876",
        "10.9999",
        "10.00000",
        "10.11111",
        "10.99999",
    }
)
_FAKE_DOI_SUFFIX_WORD_RE = re.compile(
    r"(?:^|[/._-])(?:xxx+|example|placeholder|dummy|fake|tbd|todo|sample|insert|test|your[-_]?doi)(?:$|[/._-])",
    re.IGNORECASE,
)
_FAKE_DOI_DIGITS_RE = re.compile(
    r"(?:000000+|111111+|222222+|333333+|444444+|555555+|666666+|777777+|888888+|999999+|123456+|012345+|987654+)"
)
_YEAR_EXACT_RE = re.compile(r"^\d{4}$")
_YEAR_PLACEHOLDER_RE = re.compile(r"^(?:x{4}|y{4}|tbd|todo|\?+)$", re.IGNORECASE)
_AUTHOR_ET_AL_RE = re.compile(r"\bet\s+al\.?(?:\b|$)", re.IGNORECASE)
_AUTHOR_AND_RE = re.compile(r"\band\b", re.IGNORECASE)
_AUTHOR_DOUBLE_AND_RE = re.compile(r"\band\s+and\b", re.IGNORECASE)
_AUTHOR_EDGE_AND_RE = re.compile(r"^(?:and\b)|\band$", re.IGNORECASE)

_ARXIV_PREFIX_RE = re.compile(r"^arXiv:\s*", re.IGNORECASE)
_ARXIV_URL_RE = re.compile(
    r"^https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/([^?#\s]+?)(?:\.pdf)?/?$",
    re.IGNORECASE,
)
_ARXIV_MODERN_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})\.(?P<num>\d{4,5})(?:v(?P<ver>[1-9]\d*))?$")
_ARXIV_LEGACY_RE = re.compile(
    r"^[a-zA-Z-]+(?:\.[a-zA-Z]{2})?/(?P<yy>\d{2})(?P<mm>\d{2})(?P<num>\d{3})(?:v(?P<ver>[1-9]\d*))?$"
)
_ARXIV_FIELD_TYPES = frozenset({"", "arxiv"})

_UNSAFE_LEAK_FIELDS = ("url", "howpublished", "note")
_UNSAFE_LEAK_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("169.254.169.254", "CRITICAL", re.compile(r"(?<![0-9.])169\.254\.169\.254(?![0-9.])")),
    (
        "metadata.google.internal",
        "CRITICAL",
        re.compile(r"(?<![a-zA-Z0-9-])metadata\.google\.internal(?::\d+)?(?:/|\b)", re.IGNORECASE),
    ),
    ("file://", "ERROR", re.compile(r"file://", re.IGNORECASE)),
    (
        "localhost",
        "ERROR",
        re.compile(r"(?<![a-zA-Z0-9-])localhost(?::\d+)?(?:/|\b)", re.IGNORECASE),
    ),
    ("127.0.0.1", "ERROR", re.compile(r"(?<![0-9.])127\.0\.0\.1(?![0-9.])")),
    ("/Users/", "ERROR", re.compile(r"(?<![a-zA-Z0-9._-])/Users/")),
    ("/home/", "ERROR", re.compile(r"(?<![a-zA-Z0-9._-])/home/")),
    (
        "C:\\",
        "ERROR",
        re.compile(
            r"(?<![a-zA-Z0-9])[Cc]:\\(?!(?:ref|eqref|cite|citet|citep|textbf|textit|emph|url|href|path)\b)"
        ),
    ),
)

# `doi` and `year` are intentionally excluded here because BIB005 and BIB006
# already flag placeholder DOIs (including `10.0000/`, `xxxx`) and years (`XXXX`, `TBD`, `TODO`).
_PLACEHOLDER_CHECK_FIELDS = (
    "title",
    "shorttitle",
    "author",
    "editor",
    "journal",
    "booktitle",
    "publisher",
    "school",
    "institution",
    "url",
    "howpublished",
    "note",
    "eprint",
    "arxiv",
)
_PLACEHOLDER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("TODO", re.compile(r"\bTODO\b|(?i:\[todo\]|^\s*todo\s*$|\btodo\s*:)")),
    ("TBD", re.compile(r"\bTBD\b", re.IGNORECASE)),
    ("XXXX", re.compile(r"(?<![a-zA-Z0-9])x{4,}(?![a-zA-Z0-9])", re.IGNORECASE)),
    (
        "example.com",
        re.compile(r"(?<![a-zA-Z0-9-])(?:[a-z0-9-]+\.)?example\.com(?::\d+)?(?:/|\b)", re.IGNORECASE),
    ),
    ("10.0000/", re.compile(r"(?<![0-9.])10\.0000/", re.IGNORECASE)),
)



@dataclass(slots=True)
class Finding:
    """A single audit diagnostic."""

    code: str
    severity: str  # CRITICAL, ERROR, WARN, INFO
    message: str
    key: str | None = None
    field: str | None = None
    line: int | None = None
    suggestion: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "key": self.key,
            "field": self.field,
            "line": self.line,
            "suggestion": self.suggestion,
        }


@dataclass(slots=True)
class AuditReport:
    """Structured result of auditing a BibTeX file and optional LaTeX files."""

    score: int
    verdict: str  # PASS, WARN, FAIL
    bib_file: str | None
    tex_files: list[str]
    entry_count: int
    citation_count: int
    findings: list[Finding] = field(default_factory=list)
    summary: dict[str, int] = field(default_factory=dict)

    def should_fail(self, fail_on: str = "error") -> bool:
        """Return True if exit code should be non-zero under `fail_on` policy."""
        mode = fail_on.lower()
        if mode == "none":
            return False
        if mode == "warn":
            return (
                self.summary.get("critical", 0) > 0
                or self.summary.get("error", 0) > 0
                or self.summary.get("warn", 0) > 0
            )
        # default: "error"
        return (
            self.summary.get("critical", 0) > 0
            or self.summary.get("error", 0) > 0
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "verdict": self.verdict,
            "score": self.score,
            "bib_file": self.bib_file,
            "tex_files": self.tex_files,
            "entry_count": self.entry_count,
            "citation_count": self.citation_count,
            "summary": self.summary,
            "findings": [f.to_dict() for f in self.findings],
        }

    def to_text(self) -> str:
        lines: list[str] = []
        target = self.bib_file or "<memory>"
        lines.append(f"BibTeX Citation Audit: {target}")
        lines.append(
            f"Verdict: {self.verdict} | Score: {self.score}/100 | "
            f"Entries: {self.entry_count} | Citations: {self.citation_count}"
        )
        lines.append(
            "Counts: "
            f"{self.summary.get('critical', 0)} critical, "
            f"{self.summary.get('error', 0)} error, "
            f"{self.summary.get('warn', 0)} warn, "
            f"{self.summary.get('info', 0)} info"
        )
        if not self.findings:
            lines.append("No issues detected.")
            return "\n".join(lines)

        lines.append("")
        for f in self.findings:
            loc_parts: list[str] = []
            if f.line is not None:
                loc_parts.append(f"L{f.line}")
            if f.key:
                loc_parts.append(f.key)
            if f.field:
                loc_parts.append(f.field)
            loc = f" [{' '.join(loc_parts)}]" if loc_parts else ""
            lines.append(f"[{f.severity}] {f.code}{loc}: {f.message}")
            if f.suggestion:
                lines.append(f"    Hint: {f.suggestion}")
        return "\n".join(lines)

    def to_markdown(self) -> str:
        lines: list[str] = []
        target = self.bib_file or "<memory>"
        badge_color = {
            "PASS": "brightgreen",
            "WARN": "yellow",
            "FAIL": "red",
        }.get(self.verdict, "lightgrey")
        badge_url = (
            f"https://img.shields.io/badge/"
            f"BibTeX_Audit-{self.verdict}_{self.score}%2F100-{badge_color}"
        )
        lines.append(f"## BibTeX Citation Audit — `{target}`")
        lines.append("")
        lines.append(f"![BibTeX Audit {self.verdict}]({badge_url})")
        lines.append("")
        lines.append(
            f"**Verdict:** `{self.verdict}` | **Score:** `{self.score}/100` | "
            f"**Entries:** `{self.entry_count}` | **Citations:** `{self.citation_count}`"
        )
        lines.append("")
        lines.append(
            f"| Critical | Error | Warn | Info | Total |\n"
            f"| :---: | :---: | :---: | :---: | :---: |\n"
            f"| {self.summary.get('critical', 0)} "
            f"| {self.summary.get('error', 0)} "
            f"| {self.summary.get('warn', 0)} "
            f"| {self.summary.get('info', 0)} "
            f"| {self.summary.get('total', 0)} |"
        )
        lines.append("")
        if not self.findings:
            lines.append("No issues detected.")
            return "\n".join(lines)

        lines.append("| Severity | Code | Line | Key / Field | Issue | Hint |")
        lines.append("| :--- | :--- | :---: | :--- | :--- | :--- |")
        for f in self.findings:
            line_str = str(f.line) if f.line is not None else "-"
            kf_parts = [p for p in (f.key, f.field) if p]
            kf = " / ".join(kf_parts) if kf_parts else "-"
            msg = f.message.replace("|", "\\|").replace("\n", " ")
            hint = f.suggestion.replace("|", "\\|").replace("\n", " ") if f.suggestion else "-"
            lines.append(f"| `{f.severity}` | `{f.code}` | {line_str} | `{kf}` | {msg} | {hint} |")
        return "\n".join(lines)


def _consume_braced_group(text: str, pos: int) -> int:
    """Starting at `{`, return offset right after its matching `}` (or len(text))."""
    n = len(text)
    depth = 0
    i = pos
    while i < n:
        ch = text[i]
        if ch == "{" and not _is_escaped(text, i):
            depth += 1
        elif ch == "}" and not _is_escaped(text, i):
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def scan_unescaped_specials(
    text: str,
    chars: tuple[str, ...] = ("&", "%", "_"),
) -> list[tuple[int, str]]:
    """Return `(index, char)` for unescaped LaTeX special chars outside math and URLs.

    Skips:
    - Inline math `$...$` and display math `$$...$$`
    - Delimited math `\\(...\\)` and `\\[...\\]`
    - Commands like `\\url{...}`, `\\path{...}`, `\\doi{...}`, `\\texttt{...}`,
      `\\cite{...}`, `\\ref{...}`, `\\label{...}`
    - First argument of `\\href{url}{text}` (while still scanning `text`)
    - Already-escaped characters (odd number of preceding backslashes)
    """
    hits: list[tuple[int, str]] = []
    target_set = set(chars)
    n = len(text)
    i = 0
    in_dollar = False
    in_double_dollar = False
    in_paren_math = False
    in_bracket_math = False

    while i < n:
        ch = text[i]

        # Handle backslash commands and math delimiters
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt == "(":
                in_paren_math = True
                i += 2
                continue
            if nxt == ")":
                in_paren_math = False
                i += 2
                continue
            if nxt == "[":
                in_bracket_math = True
                i += 2
                continue
            if nxt == "]":
                in_bracket_math = False
                i += 2
                continue
            if nxt in ("\\", "&", "%", "_", "$", "{", "}", "#"):
                i += 2
                continue

            if nxt.isalpha():
                cmd_end = i + 1
                while cmd_end < n and text[cmd_end].isalpha():
                    cmd_end += 1
                cmd = text[i + 1 : cmd_end]
                if cmd in _SKIP_TEXT_COMMANDS or cmd == "href":
                    j = cmd_end
                    while j < n and text[j].isspace():
                        j += 1
                    if cmd == "href" and j < n and text[j] == "{":
                        # Skip only the URL argument; continue scanning the display text.
                        i = _consume_braced_group(text, j)
                        continue
                    if j < n and text[j] == "{":
                        i = _consume_braced_group(text, j)
                        continue
                i = cmd_end
                continue

        # Handle $ / $$ math toggles (only when not escaped)
        if ch == "$" and not _is_escaped(text, i):
            if not in_dollar and i + 1 < n and text[i + 1] == "$":
                in_double_dollar = not in_double_dollar
                i += 2
                continue
            if not in_double_dollar:
                in_dollar = not in_dollar
                i += 1
                continue

        if not (in_dollar or in_double_dollar or in_paren_math or in_bracket_math):
            if ch in target_set and not _is_escaped(text, i):
                hits.append((i, ch))

        i += 1

    return hits


def _strip_outer_doi_prefix(raw_doi: str) -> tuple[str, bool]:
    """Strip optional URL/`doi:` prefix and return `(core_doi, had_prefix)`."""
    trimmed = raw_doi.strip()
    m = _DOI_PREFIX_RE.match(trimmed)
    if m:
        return trimmed[m.end() :].strip(), True
    return trimmed, False


def _audit_doi(entry: BibEntry, findings: list[Finding]) -> None:
    doi_field = entry.fields.get("doi")
    if doi_field is None:
        return
    raw = doi_field.value.strip()
    if not raw:
        return

    core, had_prefix = _strip_outer_doi_prefix(raw)
    if had_prefix:
        findings.append(
            Finding(
                code="BIB005_PREFIX",
                severity="INFO",
                message=f"DOI includes URL or 'doi:' prefix ('{raw}'). Prefer bare DOI '{core}'.",
                key=entry.key,
                field="doi",
                line=doi_field.line,
                suggestion=f"Use doi = {{{core}}}.",
            )
        )

    if not _DOI_FORMAT_RE.match(core):
        findings.append(
            Finding(
                code="BIB005",
                severity="ERROR",
                message=f"Malformed DOI '{raw}' (expected pattern ^10.\\d{{4,9}}/\\S+$).",
                key=entry.key,
                field="doi",
                line=doi_field.line,
                suggestion="Verify the exact DOI from Crossref, the publisher page, or arXiv.",
            )
        )
        return

    prefix, suffix = core.split("/", 1)
    if prefix in _FAKE_DOI_REGISTRANTS:
        findings.append(
            Finding(
                code="BIB005",
                severity="CRITICAL",
                message=f"Suspicious placeholder/hallucinated DOI prefix '{prefix}' in '{core}'.",
                key=entry.key,
                field="doi",
                line=doi_field.line,
                suggestion="Verify this citation exists; LLM-generated drafts often invent 10.1234/10.0000/10.9999 DOIs.",
            )
        )
        return

    if prefix == "10.5555" and (
        suffix == "12345678" or _FAKE_DOI_SUFFIX_WORD_RE.search(suffix)
    ):
        findings.append(
            Finding(
                code="BIB005",
                severity="CRITICAL",
                message=f"Suspicious documentation/placeholder DOI '{core}'.",
                key=entry.key,
                field="doi",
                line=doi_field.line,
                suggestion="Replace with the paper's real Crossref DOI.",
            )
        )
        return

    if _FAKE_DOI_SUFFIX_WORD_RE.search(suffix):
        findings.append(
            Finding(
                code="BIB005",
                severity="CRITICAL",
                message=f"Suspicious placeholder text in DOI suffix '{core}'.",
                key=entry.key,
                field="doi",
                line=doi_field.line,
                suggestion="Verify this citation manually before submission.",
            )
        )
        return

    if _FAKE_DOI_DIGITS_RE.search(suffix):
        findings.append(
            Finding(
                code="BIB005",
                severity="CRITICAL",
                message=f"Suspicious repeated/sequential dummy digits in DOI '{core}'.",
                key=entry.key,
                field="doi",
                line=doi_field.line,
                suggestion="Confirm the DOI resolves to the cited paper via https://doi.org/.",
            )
        )


def _audit_year(entry: BibEntry, max_year: int, findings: list[Finding]) -> None:
    year_field = entry.fields.get("year")
    if year_field is None:
        return
    raw = year_field.value.strip()
    if not raw:
        return

    if _YEAR_PLACEHOLDER_RE.match(raw):
        findings.append(
            Finding(
                code="BIB006",
                severity="ERROR",
                message=f"Placeholder publication year '{raw}'.",
                key=entry.key,
                field="year",
                line=year_field.line,
                suggestion="Replace with the actual 4-digit publication year.",
            )
        )
        return

    if not _YEAR_EXACT_RE.match(raw):
        findings.append(
            Finding(
                code="BIB006",
                severity="WARN",
                message=f"Non-numeric or malformed publication year '{raw}'.",
                key=entry.key,
                field="year",
                line=year_field.line,
                suggestion="Use a 4-digit year (e.g., 2024).",
            )
        )
        return

    year = int(raw)
    if year > max_year:
        findings.append(
            Finding(
                code="BIB006",
                severity="ERROR",
                message=f"Future publication year {year} (max allowed {max_year}).",
                key=entry.key,
                field="year",
                line=year_field.line,
                suggestion="Check for a typo or hallucinated publication year.",
            )
        )
    elif year < MIN_PLAUSIBLE_YEAR:
        findings.append(
            Finding(
                code="BIB006",
                severity="ERROR",
                message=f"Implausible publication year {year} (< {MIN_PLAUSIBLE_YEAR}).",
                key=entry.key,
                field="year",
                line=year_field.line,
                suggestion="Verify the publication year.",
            )
        )


def _audit_authors(entry: BibEntry, findings: list[Finding]) -> None:
    author_field = entry.fields.get("author")
    if author_field is None:
        return
    raw = " ".join(author_field.value.split())
    if not raw:
        return

    if _AUTHOR_ET_AL_RE.search(raw):
        findings.append(
            Finding(
                code="BIB008",
                severity="WARN",
                message=f"Author list contains 'et al.' ('{raw}').",
                key=entry.key,
                field="author",
                line=author_field.line,
                suggestion="List full authors separated by 'and', or use BibTeX 'and others'.",
            )
        )

    if _AUTHOR_EDGE_AND_RE.search(raw):
        findings.append(
            Finding(
                code="BIB008",
                severity="WARN",
                message=f"Leading or trailing 'and' in author field ('{raw}').",
                key=entry.key,
                field="author",
                line=author_field.line,
                suggestion="Remove stray leading/trailing 'and'.",
            )
        )

    if _AUTHOR_DOUBLE_AND_RE.search(raw):
        findings.append(
            Finding(
                code="BIB008",
                severity="WARN",
                message=f"Consecutive 'and and' separator in author field ('{raw}').",
                key=entry.key,
                field="author",
                line=author_field.line,
                suggestion="Collapse duplicate 'and' separators.",
            )
        )

    has_and = bool(_AUTHOR_AND_RE.search(raw))
    comma_count = raw.count(",")
    if comma_count >= 3 and not has_and:
        findings.append(
            Finding(
                code="BIB008",
                severity="WARN",
                message=(
                    f"Suspicious author separator: {comma_count} commas with no 'and' "
                    f"in '{raw}'."
                ),
                key=entry.key,
                field="author",
                line=author_field.line,
                suggestion="Separate multiple authors with 'and' (e.g., 'Smith, J. and Jones, A.').",
            )
        )

    if ";" in raw and not has_and:
        findings.append(
            Finding(
                code="BIB008",
                severity="WARN",
                message=f"Semicolon-separated authors without 'and' in '{raw}'.",
                key=entry.key,
                field="author",
                line=author_field.line,
                suggestion="Replace ';' separators with ' and '.",
            )
        )


def _audit_required_fields(entry: BibEntry, findings: list[Finding]) -> None:
    reqs = CORE_REQUIRED_FIELDS.get(entry.entry_type, ("author", "title", "year"))
    for req in reqs:
        if isinstance(req, tuple):
            if not any(entry.get(alt) for alt in req):
                label = " or ".join(req)
                findings.append(
                    Finding(
                        code="BIB003",
                        severity="ERROR",
                        message=f"Missing required field ({label}) for @{entry.entry_type}.",
                        key=entry.key,
                        field=req[0],
                        line=entry.line,
                        suggestion=f"Add {label} to this @{entry.entry_type} entry.",
                    )
                )
        else:
            if not entry.get(req):
                findings.append(
                    Finding(
                        code="BIB003",
                        severity="ERROR",
                        message=f"Missing required field '{req}' for @{entry.entry_type}.",
                        key=entry.key,
                        field=req,
                        line=entry.line,
                        suggestion=f"Add '{req}' to this @{entry.entry_type} entry.",
                    )
                )

    for venue in VENUE_REQUIRED_FIELDS.get(entry.entry_type, ()):
        if not entry.get(venue):
            findings.append(
                Finding(
                    code="BIB003_VENUE",
                    severity="WARN",
                    message=f"Missing recommended venue field '{venue}' for @{entry.entry_type}.",
                    key=entry.key,
                    field=venue,
                    line=entry.line,
                    suggestion=f"Add '{venue}' for complete bibliography formatting.",
                )
            )

    if not any(entry.get(idf) for idf in ("doi", "eprint", "url")):
        findings.append(
            Finding(
                code="BIB004",
                severity="INFO",
                message="Entry lacks a verifiable identifier (doi, eprint, or url).",
                key=entry.key,
                field="doi",
                line=entry.line,
                suggestion="Add a 'doi', arXiv 'eprint', or 'url' for easier verification.",
            )
        )


def _audit_unescaped_text(entry: BibEntry, findings: list[Finding]) -> None:
    for fname in TEXT_CHECK_FIELDS:
        fld = entry.fields.get(fname)
        if fld is None or not fld.value:
            continue
        hits = scan_unescaped_specials(fld.value)
        if not hits:
            continue
        unique_chars = "".join(dict.fromkeys(ch for _, ch in hits))
        shown = " ".join(f"\\{ch}" for ch in unique_chars)
        findings.append(
            Finding(
                code="BIB007",
                severity="WARN",
                message=(
                    f"Unescaped LaTeX special character(s) '{unique_chars}' "
                    f"in field '{fname}' (outside math/URL)."
                ),
                key=entry.key,
                field=fname,
                line=fld.line,
                suggestion=f"Escape as {shown} (or run with --autofix for '&' and '%').",
            )
        )


def _is_arxiv_entry(entry: BibEntry) -> bool:
    """Return True if the entry's eprint field represents arXiv (default when unspecified)."""
    prefix = entry.get("archiveprefix").strip().lower()
    etype = entry.get("eprinttype").strip().lower()
    return prefix in _ARXIV_FIELD_TYPES and etype in _ARXIV_FIELD_TYPES


def _strip_arxiv_prefix(raw: str) -> str:
    """Strip an optional leading `arXiv:` prefix and surrounding whitespace."""
    return _ARXIV_PREFIX_RE.sub("", raw.strip()).strip()


def _matches_placeholder_token(value: str) -> bool:
    return any(pattern.search(value) for _, pattern in _PLACEHOLDER_PATTERNS)


def _canonical_arxiv_id(raw: str) -> str | None:
    """Return lowercased versionless arXiv ID if `raw` is a valid arXiv identifier, else None."""
    core = _strip_arxiv_prefix(raw)
    if not core:
        return None
    m = _ARXIV_MODERN_RE.match(core)
    if m:
        mm = int(m.group("mm"))
        num = int(m.group("num"))
        if 1 <= mm <= 12 and num >= 1:
            return f"{m.group('yy')}{m.group('mm')}.{m.group('num')}"
        return None
    m = _ARXIV_LEGACY_RE.match(core)
    if m:
        mm = int(m.group("mm"))
        num = int(m.group("num"))
        if 1 <= mm <= 12 and num >= 1:
            ver_cut = core.rfind("v")
            base = core[:ver_cut] if m.group("ver") and ver_cut != -1 else core
            return base.lower()
        return None
    return None


def _audit_arxiv(entry: BibEntry, findings: list[Finding]) -> None:
    """Validate arXiv ID syntax in `eprint` (when arXiv) and `arxiv` fields."""
    fields_to_check: list[tuple[str, str, int]] = []
    eprint_fld = entry.fields.get("eprint")
    if eprint_fld is not None and eprint_fld.value.strip() and _is_arxiv_entry(entry):
        fields_to_check.append(("eprint", eprint_fld.value.strip(), eprint_fld.line))
    arxiv_fld = entry.fields.get("arxiv")
    if arxiv_fld is not None and arxiv_fld.value.strip():
        fields_to_check.append(("arxiv", arxiv_fld.value.strip(), arxiv_fld.line))

    for fname, raw, line in fields_to_check:
        if _matches_placeholder_token(raw):
            # Reported cleanly as BIB013 by _audit_placeholders.
            continue
        if _canonical_arxiv_id(raw) is None:
            findings.append(
                Finding(
                    code="BIB012",
                    severity="ERROR",
                    message=(
                        f"Malformed arXiv ID '{raw}' in field '{fname}' "
                        "(expected YYMM.NNNN(N)[vN] or archive/YYMMNNN[vN] with month 01-12)."
                    ),
                    key=entry.key,
                    field=fname,
                    line=line,
                    suggestion="Use a bare valid arXiv identifier (e.g., 1706.03762 or hep-th/9901001).",
                )
            )


def _audit_unsafe_leaks(entry: BibEntry, findings: list[Finding]) -> None:
    """Detect unsafe URLs, local filesystem paths, and SSRF metadata endpoints."""
    for fname in _UNSAFE_LEAK_FIELDS:
        fld = entry.fields.get(fname)
        if fld is None or not fld.value.strip():
            continue
        matched_labels: list[str] = []
        severity = "ERROR"
        for label, pat_sev, pattern in _UNSAFE_LEAK_PATTERNS:
            if pattern.search(fld.value):
                matched_labels.append(label)
                if pat_sev == "CRITICAL":
                    severity = "CRITICAL"
        if matched_labels:
            shown = ", ".join(matched_labels)
            findings.append(
                Finding(
                    code="BIB011",
                    severity=severity,
                    message=(
                        f"Unsafe URL, local path, or SSRF endpoint ({shown}) "
                        f"detected in field '{fname}'."
                    ),
                    key=entry.key,
                    field=fname,
                    line=fld.line,
                    suggestion=(
                        "Replace local paths, loopback hosts, and metadata endpoints "
                        "with a public HTTPS citation URL or DOI."
                    ),
                )
            )


def _audit_placeholders(entry: BibEntry, findings: list[Finding]) -> None:
    """Detect placeholder or stub citation markers (TODO, TBD, XXXX, example.com, 10.0000/)."""
    for fname in _PLACEHOLDER_CHECK_FIELDS:
        fld = entry.fields.get(fname)
        if fld is None or not fld.value.strip():
            continue
        matched_labels: list[str] = [
            label for label, pattern in _PLACEHOLDER_PATTERNS if pattern.search(fld.value)
        ]
        if matched_labels:
            shown = ", ".join(matched_labels)
            findings.append(
                Finding(
                    code="BIB013",
                    severity="ERROR",
                    message=(
                        f"Placeholder/stub citation marker ({shown}) "
                        f"found in field '{fname}'."
                    ),
                    key=entry.key,
                    field=fname,
                    line=fld.line,
                    suggestion="Replace stub/placeholder text with verified bibliographic metadata.",
                )
            )


def _entry_canonical_dois(entry: BibEntry) -> list[tuple[str, str, int]]:
    """Return unique `(canonical_doi, field_name, line)` tuples for valid DOIs in an entry."""
    found: list[tuple[str, str, int]] = []
    seen: set[str] = set()
    doi_fld = entry.fields.get("doi")
    if doi_fld is not None and doi_fld.value.strip():
        core, _ = _strip_outer_doi_prefix(doi_fld.value)
        if _DOI_FORMAT_RE.match(core):
            canon = core.lower()
            seen.add(canon)
            found.append((canon, "doi", doi_fld.line))
    url_fld = entry.fields.get("url")
    if url_fld is not None and url_fld.value.strip():
        raw_url = url_fld.value.strip()
        if _DOI_PREFIX_RE.match(raw_url):
            core, had_prefix = _strip_outer_doi_prefix(raw_url)
            if had_prefix and _DOI_FORMAT_RE.match(core):
                canon = core.lower()
                if canon not in seen:
                    seen.add(canon)
                    found.append((canon, "url", url_fld.line))
    return found


def _entry_canonical_arxiv_ids(entry: BibEntry) -> list[tuple[str, str, int]]:
    """Return unique `(canonical_arxiv, field_name, line)` tuples for valid arXiv IDs in an entry."""
    found: list[tuple[str, str, int]] = []
    seen: set[str] = set()
    candidates: list[tuple[str, str, int]] = []
    eprint_fld = entry.fields.get("eprint")
    if eprint_fld is not None and eprint_fld.value.strip() and _is_arxiv_entry(entry):
        candidates.append((eprint_fld.value.strip(), "eprint", eprint_fld.line))
    arxiv_fld = entry.fields.get("arxiv")
    if arxiv_fld is not None and arxiv_fld.value.strip():
        candidates.append((arxiv_fld.value.strip(), "arxiv", arxiv_fld.line))
    url_fld = entry.fields.get("url")
    if url_fld is not None and url_fld.value.strip():
        m = _ARXIV_URL_RE.match(url_fld.value.strip())
        if m:
            candidates.append((m.group(1), "url", url_fld.line))

    for raw, fname, line in candidates:
        canon = _canonical_arxiv_id(raw)
        if canon is not None and canon not in seen:
            seen.add(canon)
            found.append((canon, fname, line))
    return found


def _compute_score_and_verdict(findings: list[Finding]) -> tuple[int, str, dict[str, int]]:
    counts = {"critical": 0, "error": 0, "warn": 0, "info": 0, "total": 0}
    penalty = 0
    for f in findings:
        sev = f.severity.lower()
        if sev in counts:
            counts[sev] += 1
        counts["total"] += 1
        penalty += SEVERITY_PENALTIES.get(f.severity, 0)

    score = max(0, min(100, 100 - penalty))
    if counts["critical"] > 0 or counts["error"] > 0 or score < 60:
        verdict = "FAIL"
    elif counts["warn"] > 0:
        verdict = "WARN"
    else:
        verdict = "PASS"
    return score, verdict, counts


def audit_bib(
    parsed_bib: ParsedBib,
    parsed_tex_list: Iterable[ParsedTex] | None = None,
    *,
    max_year: int = DEFAULT_MAX_YEAR,
    tex_files: list[str] | None = None,
) -> AuditReport:
    """Audit a parsed BibTeX object against quality, hallucination, and cross-ref checks."""
    findings: list[Finding] = []

    for err_line, err_msg in parsed_bib.parse_errors:
        findings.append(
            Finding(
                code="BIB001",
                severity="ERROR",
                message=err_msg,
                line=err_line,
                suggestion="Check for missing or extra braces around entries and fields.",
            )
        )

    seen_keys: dict[str, int] = {}
    seen_dois: dict[str, tuple[str, int]] = {}
    seen_arxiv: dict[str, tuple[str, int]] = {}
    defined_keys: set[str] = set()
    defined_keys_lower: dict[str, str] = {}

    for entry in parsed_bib.entries:
        if not entry.key:
            findings.append(
                Finding(
                    code="BIB009",
                    severity="ERROR",
                    message=f"Empty citation key in @{entry.entry_type} entry.",
                    line=entry.line,
                    suggestion="Provide a unique citation key after the opening brace.",
                )
            )
        else:
            key_lower = entry.key.lower()
            if key_lower in seen_keys:
                findings.append(
                    Finding(
                        code="BIB002",
                        severity="CRITICAL",
                        message=(
                            f"Duplicate citation key '{entry.key}' "
                            f"(first defined on line {seen_keys[key_lower]})."
                        ),
                        key=entry.key,
                        line=entry.line,
                        suggestion="Rename or remove the duplicate BibTeX entry.",
                    )
                )
            else:
                seen_keys[key_lower] = entry.line
            defined_keys.add(entry.key)
            defined_keys_lower.setdefault(key_lower, entry.key)

        if not entry.balanced or entry.parse_errors:
            for perr in entry.parse_errors:
                findings.append(
                    Finding(
                        code="BIB001",
                        severity="ERROR",
                        message=perr,
                        key=entry.key or None,
                        line=entry.line,
                        suggestion="Balance braces and verify commas between fields.",
                    )
                )
            if not entry.parse_errors and not entry.balanced:
                findings.append(
                    Finding(
                        code="BIB001",
                        severity="ERROR",
                        message=f"Unbalanced braces in @{entry.entry_type} entry '{entry.key}'.",
                        key=entry.key or None,
                        line=entry.line,
                        suggestion="Match every '{' with a closing '}'.",
                    )
                )

        if entry.key:
            key_lower = entry.key.lower()
            for canon_doi, doi_field_name, doi_line in _entry_canonical_dois(entry):
                prev = seen_dois.get(canon_doi)
                if prev is None:
                    seen_dois[canon_doi] = (entry.key, doi_line)
                elif prev[0].lower() != key_lower:
                    findings.append(
                        Finding(
                            code="BIB010",
                            severity="ERROR",
                            message=(
                                f"Duplicate DOI '{canon_doi}' across distinct citation keys "
                                f"'{prev[0]}' (line {prev[1]}) and '{entry.key}'."
                            ),
                            key=entry.key,
                            field=doi_field_name,
                            line=doi_line,
                            suggestion="Merge duplicate entries and keep a single canonical citation key.",
                        )
                    )
            for canon_arxiv, arxiv_field_name, arxiv_line in _entry_canonical_arxiv_ids(entry):
                prev = seen_arxiv.get(canon_arxiv)
                if prev is None:
                    seen_arxiv[canon_arxiv] = (entry.key, arxiv_line)
                elif prev[0].lower() != key_lower:
                    findings.append(
                        Finding(
                            code="BIB010",
                            severity="ERROR",
                            message=(
                                f"Duplicate arXiv ID '{canon_arxiv}' across distinct citation keys "
                                f"'{prev[0]}' (line {prev[1]}) and '{entry.key}'."
                            ),
                            key=entry.key,
                            field=arxiv_field_name,
                            line=arxiv_line,
                            suggestion="Merge duplicate entries and keep a single canonical citation key.",
                        )
                    )

        _audit_required_fields(entry, findings)
        _audit_doi(entry, findings)
        _audit_arxiv(entry, findings)
        _audit_year(entry, max_year, findings)
        _audit_authors(entry, findings)
        _audit_unescaped_text(entry, findings)
        _audit_unsafe_leaks(entry, findings)
        _audit_placeholders(entry, findings)

    total_citations = 0
    tex_list = list(parsed_tex_list) if parsed_tex_list is not None else []
    if tex_list:
        cited_keys: set[str] = set()
        has_nocite_star = False
        undefined_reported: set[str] = set()

        for parsed_tex in tex_list:
            if parsed_tex.has_nocite_star:
                has_nocite_star = True
            for cit in parsed_tex.citations:
                total_citations += 1
                cited_keys.add(cit.key)
                if cit.key not in defined_keys and cit.key not in undefined_reported:
                    undefined_reported.add(cit.key)
                    case_match = defined_keys_lower.get(cit.key.lower())
                    hint = (
                        f"Case mismatch? BibTeX defines '{case_match}'."
                        if case_match
                        else "Add the missing entry to the .bib file or fix the citation key."
                    )
                    src = f" in {cit.file_path}" if cit.file_path else ""
                    findings.append(
                        Finding(
                            code="TEX001",
                            severity="CRITICAL",
                            message=(
                                f"Undefined citation key '{cit.key}' "
                                f"in \\{cit.command}{{}}{src}."
                            ),
                            key=cit.key,
                            line=cit.line,
                            suggestion=hint,
                        )
                    )

        if not has_nocite_star:
            for entry in parsed_bib.entries:
                if entry.key and entry.key not in cited_keys:
                    findings.append(
                        Finding(
                            code="TEX002",
                            severity="INFO",
                            message=f"Uncited BibTeX entry '{entry.key}' (not referenced in provided .tex files).",
                            key=entry.key,
                            line=entry.line,
                            suggestion="Remove unused entries or cite them with \\cite{}.",
                        )
                    )

    score, verdict, summary = _compute_score_and_verdict(findings)
    return AuditReport(
        score=score,
        verdict=verdict,
        bib_file=parsed_bib.file_path,
        tex_files=tex_files or [],
        entry_count=len(parsed_bib.entries),
        citation_count=total_citations,
        findings=findings,
        summary=summary,
    )


def audit_files(
    bib_path: str | Path,
    tex_paths: Iterable[str | Path] | None = None,
    *,
    max_year: int = DEFAULT_MAX_YEAR,
) -> AuditReport:
    """Read a `.bib` file and optional `.tex` files from disk and return an AuditReport."""
    bib_p = Path(bib_path)
    bib_text = bib_p.read_text(encoding="utf-8", errors="replace")
    parsed_bib = parse_bib(bib_text, file_path=str(bib_p))

    parsed_tex_list: list[ParsedTex] = []
    tex_labels: list[str] = []
    if tex_paths:
        for tp in tex_paths:
            tex_p = Path(tp)
            tex_text = tex_p.read_text(encoding="utf-8", errors="replace")
            parsed_tex_list.append(extract_tex_citations(tex_text, file_path=str(tex_p)))
            tex_labels.append(str(tex_p))

    return audit_bib(
        parsed_bib,
        parsed_tex_list if parsed_tex_list else None,
        max_year=max_year,
        tex_files=tex_labels,
    )
