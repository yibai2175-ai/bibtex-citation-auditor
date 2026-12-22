"""Zero-dependency BibTeX & LaTeX citation auditor."""

from .auditor import AuditReport, Finding, audit_bib, audit_files
from .autofix import FixResult, SkeletonResult, autofix_bib_text, build_fix_skeleton
from .parser import (
    BibEntry,
    BibField,
    ParsedBib,
    ParsedTex,
    TexCitation,
    extract_tex_citations,
    parse_bib,
)

__version__ = "1.0.0"

__all__ = [
    "AuditReport",
    "BibEntry",
    "BibField",
    "Finding",
    "FixResult",
    "ParsedBib",
    "ParsedTex",
    "SkeletonResult",
    "TexCitation",
    "__version__",
    "audit_bib",
    "audit_files",
    "autofix_bib_text",
    "build_fix_skeleton",
    "extract_tex_citations",
    "parse_bib",
]
