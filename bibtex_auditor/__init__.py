"""Zero-dependency BibTeX & LaTeX citation auditor."""

from .auditor import AuditReport, Finding, audit_bib, audit_files
from .autofix import FixResult, autofix_bib_text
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
    "TexCitation",
    "__version__",
    "audit_bib",
    "audit_files",
    "autofix_bib_text",
    "extract_tex_citations",
    "parse_bib",
]
