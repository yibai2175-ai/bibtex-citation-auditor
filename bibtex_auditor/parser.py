"""Zero-dependency parser for BibTeX (.bib) and LaTeX (.tex) citation commands."""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field

_IGNORED_TYPES = frozenset({"comment", "preamble", "string"})

_CITE_CMD_RE = re.compile(
    r"\\(?P<cmd>"
    r"citeauthor|citeyearpar|citeyear|citealp|citealt|citep|citet|cite"
    r"|parencite|textcite|autocite|fullcite|nocite"
    r")\*?(?![a-zA-Z])"
)

_ENTRY_START_RE = re.compile(r"@([a-zA-Z][a-zA-Z0-9_:-]*)")
_FIELD_NAME_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9_:-]*")
_BARE_VALUE_RE = re.compile(r"[^\s,})#]+")


@dataclass(slots=True)
class BibField:
    """A single field inside a BibTeX entry."""

    name: str
    value: str
    raw_value: str
    delimiter: str  # "braces", "quotes", "bare", or "concat"
    line: int
    value_start: int
    value_end: int
    balanced: bool = True


@dataclass(slots=True)
class BibEntry:
    """A parsed BibTeX entry."""

    entry_type: str
    key: str
    fields: dict[str, BibField] = field(default_factory=dict)
    raw_fields: list[BibField] = field(default_factory=list)
    line: int = 1
    end_line: int = 1
    start_offset: int = 0
    end_offset: int = 0
    body_start: int = 0
    balanced: bool = True
    parse_errors: list[str] = field(default_factory=list)

    def get(self, name: str, default: str = "") -> str:
        """Return trimmed value for field name (case-insensitive)."""
        fld = self.fields.get(name.lower())
        return fld.value.strip() if fld is not None else default


@dataclass(slots=True)
class ParsedBib:
    """Result of parsing a BibTeX document."""

    entries: list[BibEntry] = field(default_factory=list)
    strings: dict[str, str] = field(default_factory=dict)
    parse_errors: list[tuple[int, str]] = field(default_factory=list)
    raw_text: str = ""
    file_path: str | None = None


@dataclass(slots=True)
class TexCitation:
    """A single citation key occurrence inside a LaTeX document."""

    key: str
    command: str
    line: int
    file_path: str | None = None


@dataclass(slots=True)
class ParsedTex:
    """Result of extracting citation commands from LaTeX text."""

    citations: list[TexCitation] = field(default_factory=list)
    has_nocite_star: bool = False
    unique_keys: list[str] = field(default_factory=list)


def _line_index(text: str) -> list[int]:
    """Return sorted offsets of line starts (0-indexed offsets)."""
    starts = [0]
    for idx, ch in enumerate(text):
        if ch == "\n":
            starts.append(idx + 1)
    return starts


def _offset_to_line(starts: list[int], offset: int) -> int:
    """Convert a character offset to a 1-indexed line number."""
    return bisect.bisect_right(starts, offset)


def _is_escaped(text: str, index: int) -> bool:
    """Return True if the character at `index` is escaped by an odd number of backslashes."""
    backslashes = 0
    j = index - 1
    while j >= 0 and text[j] == "\\":
        backslashes += 1
        j -= 1
    return (backslashes % 2) == 1


def _skip_ws_and_comments(text: str, pos: int) -> int:
    """Skip whitespace outside entries."""
    n = len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    return pos


def _scan_balanced_braces(text: str, start: int) -> tuple[int, bool]:
    """Scan starting at `{` and return `(end_offset_exclusive, balanced)`.

    Respects backslash-escaped `\\{` and `\\}`.
    """
    n = len(text)
    depth = 0
    i = start
    while i < n:
        ch = text[i]
        if ch == "{" and not _is_escaped(text, i):
            depth += 1
        elif ch == "}" and not _is_escaped(text, i):
            depth -= 1
            if depth == 0:
                return i + 1, True
        i += 1
    return n, False


def _scan_balanced_parens(text: str, start: int) -> tuple[int, bool]:
    """Scan starting at `(` and return `(end_offset_exclusive, balanced)`."""
    n = len(text)
    depth = 0
    brace_depth = 0
    i = start
    while i < n:
        ch = text[i]
        if ch == "{" and not _is_escaped(text, i):
            brace_depth += 1
        elif ch == "}" and not _is_escaped(text, i) and brace_depth > 0:
            brace_depth -= 1
        elif ch == "(" and brace_depth == 0 and not _is_escaped(text, i):
            depth += 1
        elif ch == ")" and brace_depth == 0 and not _is_escaped(text, i):
            depth -= 1
            if depth == 0:
                return i + 1, True
        i += 1
    return n, False


def _scan_quoted_value(text: str, start: int) -> tuple[int, bool]:
    """Scan starting at `"` and return `(end_offset_exclusive, balanced)`.

    Per BibTeX rules, `"` inside `{...}` does not terminate the outer string.
    """
    n = len(text)
    brace_depth = 0
    i = start + 1
    while i < n:
        ch = text[i]
        if ch == "{" and not _is_escaped(text, i):
            brace_depth += 1
        elif ch == "}" and not _is_escaped(text, i):
            if brace_depth > 0:
                brace_depth -= 1
            else:
                return i, False
        elif ch == '"' and brace_depth == 0 and not _is_escaped(text, i):
            return i + 1, True
        i += 1
    return n, False


def _parse_single_atom(
    text: str,
    pos: int,
    strings: dict[str, str],
) -> tuple[str, str, str, int, bool]:
    """Parse one BibTeX value atom (braced, quoted, or bareword).

    Returns `(value, raw_value, delimiter, next_pos, balanced)`.
    """
    n = len(text)
    if pos >= n:
        return "", "", "bare", pos, False

    ch = text[pos]
    if ch == "{":
        end, balanced = _scan_balanced_braces(text, pos)
        raw = text[pos:end]
        inner = raw[1:-1] if balanced and len(raw) >= 2 else raw[1:]
        return inner, raw, "braces", end, balanced

    if ch == '"':
        end, balanced = _scan_quoted_value(text, pos)
        raw = text[pos:end]
        inner = raw[1:-1] if balanced and len(raw) >= 2 else raw[1:]
        return inner, raw, "quotes", end, balanced

    match = _BARE_VALUE_RE.match(text, pos)
    if match:
        raw = match.group(0)
        resolved = strings.get(raw.lower(), raw)
        return resolved, raw, "bare", match.end(), True

    return "", "", "bare", pos, False


def _parse_field_value(
    text: str,
    pos: int,
    strings: dict[str, str],
) -> tuple[str, str, str, int, bool]:
    """Parse a BibTeX field value, including `#` concatenations."""
    val_parts: list[str] = []
    delimiters: list[str] = []
    start = pos
    balanced = True
    n = len(text)

    val, _raw, delim, pos, ok = _parse_single_atom(text, pos, strings)
    val_parts.append(val)
    delimiters.append(delim)
    balanced = balanced and ok
    end = pos

    while True:
        look = _skip_ws_and_comments(text, pos)
        if look < n and text[look] == "#":
            after_hash = _skip_ws_and_comments(text, look + 1)
            v2, _r2, d2, new_pos, ok2 = _parse_single_atom(text, after_hash, strings)
            val_parts.append(v2)
            delimiters.append(d2)
            balanced = balanced and ok2
            pos = new_pos
            end = pos
        else:
            break

    delimiter = delimiters[0] if len(delimiters) == 1 else "concat"
    return "".join(val_parts), text[start:end], delimiter, end, balanced


def _parse_string_macro(text: str, start: int, end: int, strings: dict[str, str]) -> None:
    """Best-effort parse of `@string{name = value}` for concatenation expansion."""
    inner = text[start + 1 : end - 1].strip()
    if "=" not in inner:
        return
    name_part, val_part = inner.split("=", 1)
    name = name_part.strip().lower()
    if not name:
        return
    val_str = val_part.strip()
    if val_str:
        parsed_val, _raw, _delim, _pos, ok = _parse_field_value(val_str, 0, strings)
        if ok:
            strings[name] = parsed_val


def parse_bib(text: str, file_path: str | None = None) -> ParsedBib:
    """Parse a BibTeX string into structured entries and parse diagnostics."""
    result = ParsedBib(raw_text=text, file_path=file_path)
    starts = _line_index(text)
    n = len(text)
    pos = 0

    while pos < n:
        ch = text[pos]
        if ch == "}":
            line = _offset_to_line(starts, pos)
            result.parse_errors.append((line, "Unexpected closing brace '}' outside any entry"))
            pos += 1
            continue

        if ch != "@":
            pos += 1
            continue

        entry_start = pos
        entry_line = _offset_to_line(starts, entry_start)
        type_match = _ENTRY_START_RE.match(text, pos + 0)
        if not type_match:
            pos += 1
            continue

        entry_type = type_match.group(1).lower()
        cursor = _skip_ws_and_comments(text, type_match.end())

        if cursor >= n or text[cursor] not in "{(":
            if entry_type == "comment":
                # Unbraced @comment runs to end of line.
                nl = text.find("\n", type_match.end())
                pos = n if nl == -1 else nl + 1
                continue
            result.parse_errors.append(
                (entry_line, f"Expected '{{' or '(' after @{type_match.group(1)}")
            )
            pos = type_match.end()
            continue

        opener = text[cursor]
        closer = "}" if opener == "{" else ")"
        body_open = cursor

        if entry_type in _IGNORED_TYPES:
            if opener == "{":
                block_end, balanced = _scan_balanced_braces(text, body_open)
            else:
                block_end, balanced = _scan_balanced_parens(text, body_open)
            if not balanced:
                result.parse_errors.append(
                    (entry_line, f"Unbalanced delimiter in @{entry_type}")
                )
            elif entry_type == "string":
                _parse_string_macro(text, body_open, block_end, result.strings)
            pos = block_end
            continue

        # Parse regular citation entry: @type{key, field = value, ...}
        entry = BibEntry(
            entry_type=entry_type,
            key="",
            line=entry_line,
            start_offset=entry_start,
            body_start=body_open + 1,
        )

        cursor = _skip_ws_and_comments(text, body_open + 1)

        # Read citation key up to ',' or closer
        key_end = cursor
        while key_end < n and text[key_end] not in ("," + closer + "\r\n"):
            key_end += 1
        key = text[cursor:key_end].strip()
        if any(c.isspace() for c in key):
            # Likely missing comma after key or malformed header.
            first_token = key.split()[0]
            entry.parse_errors.append(
                f"Unexpected whitespace in citation key '{key}' (missing comma?)"
            )
            entry.key = first_token
        else:
            entry.key = key

        cursor = _skip_ws_and_comments(text, key_end)
        if cursor < n and text[cursor] == ",":
            cursor += 1
        elif cursor < n and text[cursor] == closer:
            entry.end_offset = cursor + 1
            entry.end_line = _offset_to_line(starts, cursor)
            result.entries.append(entry)
            pos = cursor + 1
            continue
        elif cursor >= n:
            entry.balanced = False
            entry.end_offset = n
            entry.end_line = _offset_to_line(starts, max(0, n - 1))
            entry.parse_errors.append("Unclosed entry (reached end of file)")
            result.entries.append(entry)
            break

        # Parse fields until matching closer
        closed = False
        while cursor < n:
            cursor = _skip_ws_and_comments(text, cursor)
            if cursor >= n:
                break

            if text[cursor] == closer:
                closed = True
                entry.end_offset = cursor + 1
                entry.end_line = _offset_to_line(starts, cursor)
                cursor += 1
                break

            if text[cursor] == ",":
                cursor += 1
                continue

            field_match = _FIELD_NAME_RE.match(text, cursor)
            if not field_match:
                bad_line = _offset_to_line(starts, cursor)
                snippet = text[cursor : min(n, cursor + 24)].splitlines()[0]
                entry.parse_errors.append(
                    f"Malformed field syntax near line {bad_line}: {snippet!r}"
                )
                # Advance to next comma, closer, or newline to recover gracefully.
                while cursor < n and text[cursor] not in ("," + closer + "\n"):
                    cursor += 1
                continue

            field_name = field_match.group(0).lower()
            field_line = _offset_to_line(starts, field_match.start())
            cursor = _skip_ws_and_comments(text, field_match.end())

            if cursor >= n or text[cursor] != "=":
                entry.parse_errors.append(
                    f"Expected '=' after field '{field_name}' on line {field_line}"
                )
                while cursor < n and text[cursor] not in ("," + closer + "\n"):
                    cursor += 1
                continue

            val_start = _skip_ws_and_comments(text, cursor + 1)
            val, raw_val, delim, val_end, balanced = _parse_field_value(
                text, val_start, result.strings
            )

            bib_field = BibField(
                name=field_name,
                value=val,
                raw_value=raw_val,
                delimiter=delim,
                line=field_line,
                value_start=val_start,
                value_end=val_end,
                balanced=balanced,
            )
            entry.raw_fields.append(bib_field)
            if field_name not in entry.fields:
                entry.fields[field_name] = bib_field

            if not balanced:
                entry.balanced = False
                entry.parse_errors.append(
                    f"Unbalanced delimiter in field '{field_name}' (line {field_line})"
                )

            cursor = _skip_ws_and_comments(text, val_end)
            if cursor < n and text[cursor] == ",":
                cursor += 1
            elif cursor < n and text[cursor] == closer:
                closed = True
                entry.end_offset = cursor + 1
                entry.end_line = _offset_to_line(starts, cursor)
                cursor += 1
                break
            elif cursor < n and text[cursor] == "}":
                # Extra closing brace mismatches entry delimiter or ends malformed field.
                entry.balanced = False
                entry.parse_errors.append(
                    f"Unexpected '}}' after field '{field_name}' on line {_offset_to_line(starts, cursor)}"
                )
                cursor += 1
            elif cursor >= n:
                break
            else:
                # Missing comma between fields (or stray text after a closing brace like `}}`).
                entry.parse_errors.append(
                    f"Missing comma after field '{field_name}' on line {field_line}"
                )

        if not closed:
            entry.balanced = False
            entry.end_offset = n
            entry.end_line = _offset_to_line(starts, max(0, n - 1))
            if not any("Unclosed" in e or "Unbalanced" in e for e in entry.parse_errors):
                entry.parse_errors.append(
                    f"Unclosed @{entry.entry_type} entry '{entry.key}' (missing '{closer}')"
                )

        result.entries.append(entry)
        pos = cursor

    return result


def strip_tex_comments(text: str) -> str:
    """Remove unescaped `%` LaTeX comments while preserving line count."""
    out_lines: list[str] = []
    for line in text.splitlines(keepends=True):
        cut = len(line)
        for i, ch in enumerate(line):
            if ch == "%" and not _is_escaped(line, i):
                cut = i
                break
        if cut < len(line):
            ending = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
            out_lines.append(line[:cut] + ending)
        else:
            out_lines.append(line)
    return "".join(out_lines)


def _skip_optional_bracket_arg(text: str, pos: int) -> int:
    """If text[pos] starts a `[...]` optional LaTeX argument, return offset after `]`."""
    n = len(text)
    if pos >= n or text[pos] != "[":
        return pos
    depth = 0
    brace_depth = 0
    i = pos
    while i < n:
        ch = text[i]
        if ch == "{" and not _is_escaped(text, i):
            brace_depth += 1
        elif ch == "}" and not _is_escaped(text, i) and brace_depth > 0:
            brace_depth -= 1
        elif ch == "[" and brace_depth == 0 and not _is_escaped(text, i):
            depth += 1
        elif ch == "]" and brace_depth == 0 and not _is_escaped(text, i):
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return pos


def extract_tex_citations(text: str, file_path: str | None = None) -> ParsedTex:
    """Extract citation keys from LaTeX text, ignoring `%` comments."""
    cleaned = strip_tex_comments(text)
    starts = _line_index(cleaned)
    parsed = ParsedTex()
    seen: set[str] = set()
    n = len(cleaned)

    for match in _CITE_CMD_RE.finditer(cleaned):
        cmd = match.group("cmd")
        line = _offset_to_line(starts, match.start())
        pos = _skip_ws_and_comments(cleaned, match.end())

        # Support up to two optional bracket arguments: \citep[see][p. 5]{key}
        for _ in range(2):
            next_pos = _skip_optional_bracket_arg(cleaned, pos)
            if next_pos == pos:
                break
            pos = _skip_ws_and_comments(cleaned, next_pos)

        if pos >= n or cleaned[pos] != "{":
            continue

        end_brace, balanced = _scan_balanced_braces(cleaned, pos)
        if not balanced:
            continue

        raw_keys = cleaned[pos + 1 : end_brace - 1]
        for token in raw_keys.split(","):
            key = token.strip()
            if not key:
                continue
            if cmd == "nocite" and key == "*":
                parsed.has_nocite_star = True
                continue
            parsed.citations.append(
                TexCitation(key=key, command=cmd, line=line, file_path=file_path)
            )
            if key not in seen:
                seen.add(key)
                parsed.unique_keys.append(key)

    return parsed
