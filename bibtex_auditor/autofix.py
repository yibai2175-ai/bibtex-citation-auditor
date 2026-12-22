"""Deterministic safe auto-fixer for BibTeX files."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .auditor import (
    DEFAULT_MAX_YEAR,
    TEXT_CHECK_FIELDS,
    Finding,
    _audit_authors,
    _audit_doi,
    _audit_required_fields,
    _audit_year,
    _strip_outer_doi_prefix,
    scan_unescaped_specials,
)
from .parser import _is_escaped, _skip_ws_and_comments, parse_bib

_NON_CASE_PROTECTED_FIELDS = frozenset(
    {
        "year",
        "month",
        "volume",
        "number",
        "pages",
        "doi",
        "eprint",
        "url",
        "isbn",
        "issn",
        "publisher",
        "journal",
        "booktitle",
        "author",
        "editor",
        "school",
        "institution",
        "organization",
        "address",
        "series",
    }
)

_ID_FIELDS = frozenset({"doi", "eprint", "url", "isbn", "issn", "year", "volume", "number", "pages"})
_TITLE_CASE_FIELDS = frozenset({"title", "shorttitle", "abstract"})
_MULTISPACE_RE = re.compile(r"[ \t]+")
_PARAGRAPH_SPLIT_RE = re.compile(r"\n[ \t]*\n+")


@dataclass(slots=True)
class FixResult:
    """Output of `autofix_bib_text`."""

    text: str
    changes: list[str] = field(default_factory=list)

    @property
    def fixed_count(self) -> int:
        return len(self.changes)


def _is_fully_wrapped_in_braces(inner: str) -> bool:
    """Return True if `inner` starts with `{`, ends with `}`, and that single pair spans all of `inner`."""
    if len(inner) < 2 or not inner.startswith("{") or not inner.endswith("}"):
        return False
    depth = 0
    for i, ch in enumerate(inner):
        if ch == "{" and not _is_escaped(inner, i):
            depth += 1
        elif ch == "}" and not _is_escaped(inner, i):
            depth -= 1
            if depth == 0 and i < len(inner) - 1:
                return False
    return depth == 0


def _collapse_outer_braces(field_name: str, inner: str) -> tuple[str, int]:
    """Collapse redundant outer braces while respecting BibTeX title capitalization protection."""
    collapsed = 0
    current = inner

    # Always collapse triple+ redundant outer layers (e.g. {{{X}}} -> {{X}} or {X}).
    while _is_fully_wrapped_in_braces(current):
        stripped = current[1:-1]
        if field_name in _NON_CASE_PROTECTED_FIELDS:
            current = stripped
            collapsed += 1
            continue

        if field_name in _TITLE_CASE_FIELDS:
            # If still double-wrapped inside (i.e. >= 3 total layers), peel one layer.
            if _is_fully_wrapped_in_braces(stripped):
                current = stripped
                collapsed += 1
                continue
            # Peel a single extra outer layer only if capitalization protection isn't needed.
            body = stripped.strip()
            has_inner_caps = any(c.isupper() for c in body[1:]) if len(body) > 1 else False
            if not has_inner_caps and "\\" not in body:
                current = stripped
                collapsed += 1
                continue
            break

        # Unknown/other text fields: peel redundant wrappers cautiously.
        if _is_fully_wrapped_in_braces(stripped):
            current = stripped
            collapsed += 1
        else:
            break

    return current, collapsed


def _normalize_whitespace(field_name: str, value: str) -> str:
    """Normalize internal whitespace inside a field value."""
    if field_name in _ID_FIELDS:
        return value.strip()

    if field_name == "abstract":
        paragraphs = _PARAGRAPH_SPLIT_RE.split(value.strip())
        normed = []
        for para in paragraphs:
            flat = " ".join(para.replace("\r\n", "\n").replace("\n", " ").split())
            if flat:
                normed.append(flat)
        return "\n\n".join(normed)

    return _MULTISPACE_RE.sub(" ", value.replace("\r\n", "\n").replace("\n", " ")).strip()


def _escape_amp_percent(value: str) -> tuple[str, int]:
    """Escape unescaped `&` and `%` outside math and URL commands."""
    hits = scan_unescaped_specials(value, chars=("&", "%"))
    if not hits:
        return value, 0

    chars = list(value)
    for idx, ch in reversed(hits):
        chars[idx] = "\\" + ch
    return "".join(chars), len(hits)


def autofix_bib_text(text: str) -> FixResult:
    """Apply safe deterministic fixes to BibTeX text and return the updated text + change log."""
    parsed = parse_bib(text)
    edits: list[tuple[int, int, str]] = []
    changes: list[str] = []

    text_field_set = frozenset(TEXT_CHECK_FIELDS)

    for entry in parsed.entries:
        if not entry.balanced:
            continue

        for fld in entry.raw_fields:
            if not fld.balanced or fld.delimiter not in ("braces", "quotes"):
                continue

            original_inner = fld.value
            updated = original_inner
            field_notes: list[str] = []

            if fld.delimiter == "braces":
                # First strip outer whitespace only so brace-wrap detection handles `{\n{foo}\n}`.
                trimmed = updated.strip()
                collapsed_val, count = _collapse_outer_braces(fld.name, trimmed)
                if count > 0:
                    updated = collapsed_val
                    field_notes.append(f"collapsed {count} redundant brace layer(s)")

            normed = _normalize_whitespace(fld.name, updated)
            if normed != updated and not (fld.delimiter == "braces" and normed == original_inner):
                updated = normed
                if "normalized whitespace" not in field_notes:
                    field_notes.append("normalized whitespace")

            if fld.name in text_field_set:
                escaped_val, esc_count = _escape_amp_percent(updated)
                if esc_count > 0:
                    updated = escaped_val
                    field_notes.append(f"escaped {esc_count} '&'/'%' char(s)")

            if updated != original_inner:
                open_d, close_d = ("{", "}") if fld.delimiter == "braces" else ('"', '"')
                new_raw = f"{open_d}{updated}{close_d}"
                if new_raw != fld.raw_value:
                    edits.append((fld.value_start, fld.value_end, new_raw))
                    reason = ", ".join(field_notes) if field_notes else "normalized value"
                    changes.append(
                        f"{entry.key or '<entry>'}.{fld.name} (L{fld.line}): {reason}"
                    )

    if not edits:
        return FixResult(text=text, changes=[])

    # Apply edits in reverse offset order to preserve earlier character positions.
    edits.sort(key=lambda item: item[0], reverse=True)
    buf = text
    for start, end, replacement in edits:
        buf = buf[:start] + replacement + buf[end:]

    return FixResult(text=buf, changes=changes)


@dataclass(slots=True)
class SkeletonResult:
    """Output of `build_fix_skeleton`."""

    text: str
    autofix_changes: list[str] = field(default_factory=list)
    doi_normalizations: list[str] = field(default_factory=list)
    renamed_keys: list[str] = field(default_factory=list)
    todo_notes: list[str] = field(default_factory=list)


def _find_entry_key_span(text: str, body_start: int, key: str) -> tuple[int, int] | None:
    """Locate the exact `(start, end)` character span of an entry's citation key."""
    if not key:
        return None
    cursor = _skip_ws_and_comments(text, body_start)
    if text.startswith(key, cursor):
        return cursor, cursor + len(key)
    return None


def build_fix_skeleton(
    text: str,
    *,
    max_year: int = DEFAULT_MAX_YEAR,
) -> SkeletonResult:
    """Build a non-mutating cleaned `.bib` skeleton preview with TODO markers.

    Applies deterministic safe auto-fixes (`&`/`%` escaping, whitespace
    normalization, redundant brace collapsing), strips `https://doi.org/` /
    `doi:` prefixes to bare DOIs, assigns unique preview suffixes to duplicate
    citation keys, and prepends `% TODO [CODE]: ...` comments above entries
    that need manual verification (missing required fields, placeholder or
    malformed DOIs, implausible/future years, author separator warnings, etc.).
    """
    base_fix = autofix_bib_text(text)
    work = base_fix.text
    parsed = parse_bib(work)

    used_keys_lower: set[str] = {
        entry.key.lower() for entry in parsed.entries if entry.key
    }
    seen_keys_lower: dict[str, int] = {}

    edits: list[tuple[int, int, str]] = []
    doi_normalizations: list[str] = []
    renamed_keys: list[str] = []
    todo_notes: list[str] = []

    for entry in parsed.entries:
        entry_todos: list[str] = []

        # 1. Empty / duplicate citation keys
        if not entry.key:
            msg = "TODO [BIB009]: Missing citation key -- assign a unique key before compiling."
            entry_todos.append(msg)
        else:
            key_lower = entry.key.lower()
            if key_lower in seen_keys_lower:
                first_line = seen_keys_lower[key_lower]
                suffix_n = 2
                candidate = f"{entry.key}_dup{suffix_n}"
                while candidate.lower() in used_keys_lower:
                    suffix_n += 1
                    candidate = f"{entry.key}_dup{suffix_n}"
                used_keys_lower.add(candidate.lower())

                key_span = _find_entry_key_span(work, entry.body_start, entry.key)
                if key_span is not None:
                    edits.append((key_span[0], key_span[1], candidate))
                renamed_keys.append(f"{entry.key} (L{entry.line}) -> {candidate}")
                entry_todos.append(
                    f"TODO [BIB002]: Duplicate citation key '{entry.key}' "
                    f"(first defined on line {first_line}); renamed to '{candidate}' in preview."
                )
            else:
                seen_keys_lower[key_lower] = entry.line

        # 2. Unbalanced / malformed syntax
        if not entry.balanced or entry.parse_errors:
            detail = entry.parse_errors[0] if entry.parse_errors else "Unbalanced braces."
            entry_todos.append(f"TODO [BIB001]: Syntax error -- {detail}")

        # 3. Normalize DOI prefix (https://doi.org/, http://dx.doi.org/, doi:) to bare DOI
        doi_field = entry.fields.get("doi")
        if doi_field is not None and doi_field.balanced and doi_field.delimiter in ("braces", "quotes"):
            core, had_prefix = _strip_outer_doi_prefix(doi_field.value)
            if had_prefix and core:
                open_d, close_d = ("{", "}") if doi_field.delimiter == "braces" else ('"', '"')
                new_raw = f"{open_d}{core}{close_d}"
                if new_raw != doi_field.raw_value:
                    edits.append((doi_field.value_start, doi_field.value_end, new_raw))
                    doi_normalizations.append(
                        f"{entry.key or '<entry>'}.doi (L{doi_field.line}): '{doi_field.value.strip()}' -> '{core}'"
                    )

        # 4. Run per-entry audit checks for remaining unverified / missing items
        entry_findings: list[Finding] = []
        _audit_required_fields(entry, entry_findings)
        _audit_doi(entry, entry_findings)
        _audit_year(entry, max_year, entry_findings)
        _audit_authors(entry, entry_findings)

        missing_req: list[str] = []
        missing_venue: list[str] = []
        for f in entry_findings:
            if f.code == "BIB005_PREFIX":
                # Handled deterministically by DOI normalization above.
                continue
            if f.code == "BIB003" and f.field:
                missing_req.append(f.field)
                continue
            if f.code == "BIB003_VENUE" and f.field:
                missing_venue.append(f.field)
                continue
            entry_todos.append(f"TODO [{f.code}]: {f.message}")

        if missing_req:
            fields_csv = ", ".join(missing_req)
            entry_todos.insert(
                0,
                f"TODO [BIB003]: Missing required field(s) for @{entry.entry_type}: {fields_csv}.",
            )
        if missing_venue:
            venue_csv = ", ".join(missing_venue)
            entry_todos.append(
                f"TODO [BIB003_VENUE]: Missing recommended venue field(s): {venue_csv}."
            )

        if entry_todos:
            todo_block = "".join(f"% {note}\n" for note in entry_todos)
            edits.append((entry.start_offset, entry.start_offset, todo_block))
            for note in entry_todos:
                todo_notes.append(f"{entry.key or '<entry>'}: {note}")

    if edits:
        # Apply reverse offset edits; when offsets tie (insertion vs replacement at same offset),
        # apply replacements before insertions so TODO comments stay directly above the entry.
        edits.sort(key=lambda item: (item[0], item[1]), reverse=True)
        buf = work
        for start, end, replacement in edits:
            buf = buf[:start] + replacement + buf[end:]
        work = buf

    header = (
        "% Cleaned BibTeX skeleton preview (non-mutating; source file untouched)\n"
        f"% Summary: {len(base_fix.changes)} safe auto-fix(es), "
        f"{len(doi_normalizations)} DOI normalization(s), "
        f"{len(renamed_keys)} duplicate key rename(s), "
        f"{len(todo_notes)} TODO marker(s)\n\n"
    )
    return SkeletonResult(
        text=header + work,
        autofix_changes=base_fix.changes,
        doi_normalizations=doi_normalizations,
        renamed_keys=renamed_keys,
        todo_notes=todo_notes,
    )
