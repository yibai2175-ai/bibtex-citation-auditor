"""Deterministic safe auto-fixer for BibTeX files."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .auditor import TEXT_CHECK_FIELDS, scan_unescaped_specials
from .parser import _is_escaped, parse_bib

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
