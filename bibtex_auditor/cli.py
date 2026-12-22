"""Command-line interface for bibtex-citation-auditor."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .auditor import DEFAULT_MAX_YEAR, AuditReport, audit_bib, audit_files
from .autofix import autofix_bib_text, build_fix_skeleton
from .parser import extract_tex_citations, parse_bib


def _format_report(report: AuditReport, fmt: str) -> str:
    if fmt == "json":
        return json.dumps(report.to_dict(), indent=2) + "\n"
    if fmt == "markdown":
        return report.to_markdown() + "\n"
    return report.to_text() + "\n"


def _expand_tex_paths(raw_tex_args: list[str] | None) -> list[Path]:
    paths: list[Path] = []
    if not raw_tex_args:
        return paths
    for item in raw_tex_args:
        for part in item.split(","):
            cleaned = part.strip()
            if cleaned:
                paths.append(Path(cleaned))
    return paths


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bibtex-audit",
        description=(
            "Zero-dependency BibTeX & LaTeX citation auditor. "
            "Detects hallucinated DOIs, duplicate keys, missing fields, "
            "broken \\cite{} cross-references, and syntax bugs."
        ),
    )
    parser.add_argument(
        "bib_file",
        help="Path to the .bib file to audit.",
    )
    parser.add_argument(
        "--tex",
        action="append",
        default=[],
        metavar="FILE",
        help="Optional .tex file(s) for \\cite{} cross-reference checks (repeatable or comma-separated).",
    )
    parser.add_argument(
        "--autofix",
        action="store_true",
        help=(
            "Auto-fix unescaped '&'/'%%' in text fields, normalize whitespace, "
            "and collapse accidental double braces. Writes in place unless --output is set."
        ),
    )
    parser.add_argument(
        "--fix-skeleton",
        action="store_true",
        help=(
            "Output a non-mutating cleaned .bib skeleton preview: normalizes DOIs, "
            "renames duplicate keys in preview, and prepends TODO comments for unverified "
            "entries or missing required fields without touching the source file."
        ),
    )
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        metavar="PATH",
        help=(
            "Output destination. With --autofix or --fix-skeleton, writes .bib output to PATH "
            "(or '-' for stdout). Without them, writes the audit report to PATH (or '-' for stdout)."
        ),
    )
    parser.add_argument(
        "--format",
        "-f",
        choices=("text", "json", "markdown"),
        default="text",
        help="Audit report format (default: text).",
    )
    parser.add_argument(
        "--markdown",
        action="store_true",
        help="Output a GitHub PR-comment Markdown audit report (shorthand for --format markdown).",
    )
    parser.add_argument(
        "--fail-on",
        choices=("error", "warn", "none"),
        default="error",
        help="Exit with code 1 when findings meet this threshold (default: error).",
    )
    parser.add_argument(
        "--max-year",
        type=int,
        default=DEFAULT_MAX_YEAR,
        help=f"Maximum allowed publication year before flagging future years (default: {DEFAULT_MAX_YEAR}).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    bib_path = Path(args.bib_file)
    if not bib_path.is_file():
        print(f"error: BibTeX file not found: {bib_path}", file=sys.stderr)
        return 2

    if args.fix_skeleton and args.autofix:
        print("error: --fix-skeleton cannot be combined with --autofix.", file=sys.stderr)
        return 2

    tex_paths = _expand_tex_paths(args.tex)
    for tp in tex_paths:
        if not tp.is_file():
            print(f"error: LaTeX file not found: {tp}", file=sys.stderr)
            return 2

    effective_format = "markdown" if args.markdown else args.format

    if args.fix_skeleton:
        if args.output is not None and args.output != "-":
            out_path = Path(args.output)
            if out_path.resolve() == bib_path.resolve():
                print(
                    "error: --fix-skeleton is non-mutating and cannot overwrite the source file.",
                    file=sys.stderr,
                )
                return 2
        original_text = bib_path.read_text(encoding="utf-8", errors="replace")
        skeleton = build_fix_skeleton(original_text, max_year=args.max_year)
        if args.output is not None and args.output != "-":
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(skeleton.text, encoding="utf-8")
        else:
            sys.stdout.write(skeleton.text)
        return 0

    if args.autofix:
        original_text = bib_path.read_text(encoding="utf-8", errors="replace")
        fix_result = autofix_bib_text(original_text)

        if args.output == "-":
            sys.stdout.write(fix_result.text)
            if fix_result.changes:
                print(
                    f"autofix: applied {fix_result.fixed_count} change(s) to stdout",
                    file=sys.stderr,
                )
        elif args.output is not None:
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(fix_result.text, encoding="utf-8")
            if fix_result.changes:
                print(
                    f"autofix: applied {fix_result.fixed_count} change(s) -> {out_path}",
                    file=sys.stderr,
                )
        else:
            bib_path.write_text(fix_result.text, encoding="utf-8")
            if fix_result.changes:
                print(
                    f"autofix: applied {fix_result.fixed_count} change(s) in place -> {bib_path}",
                    file=sys.stderr,
                )

        parsed_bib = parse_bib(fix_result.text, file_path=str(bib_path))
        parsed_tex_list = [
            extract_tex_citations(tp.read_text(encoding="utf-8", errors="replace"), file_path=str(tp))
            for tp in tex_paths
        ]
        report = audit_bib(
            parsed_bib,
            parsed_tex_list if parsed_tex_list else None,
            max_year=args.max_year,
            tex_files=[str(tp) for tp in tex_paths],
        )

        if args.output != "-":
            sys.stdout.write(_format_report(report, effective_format))

        return 1 if report.should_fail(args.fail_on) else 0

    report = audit_files(bib_path, tex_paths=tex_paths, max_year=args.max_year)
    rendered = _format_report(report, effective_format)

    if args.output is not None and args.output != "-":
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)

    return 1 if report.should_fail(args.fail_on) else 0


if __name__ == "__main__":
    raise SystemExit(main())
