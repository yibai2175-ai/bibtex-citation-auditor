"""Unit tests for bibtex-citation-auditor (zero external dependencies)."""

from __future__ import annotations

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from bibtex_auditor import (
    audit_bib,
    audit_files,
    autofix_bib_text,
    build_fix_skeleton,
    extract_tex_citations,
    parse_bib,
)
from bibtex_auditor.cli import main as cli_main

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = REPO_ROOT / "examples"


class TestBibParser(unittest.TestCase):
    def test_multiline_braced_and_nested_values(self) -> None:
        bib = """
@article{key2024,
  author = {Doe, Jane and
            Smith, {John {A.}}},
  title  = {A {Multi-Line}
            Title with {Braces}},
  journal = {Journal of Testing},
  year   = {2024},
  doi    = {10.1038/s41586-024-07932-w},
}
"""
        parsed = parse_bib(bib)
        self.assertEqual(len(parsed.entries), 1)
        self.assertEqual(parsed.parse_errors, [])
        entry = parsed.entries[0]
        self.assertEqual(entry.entry_type, "article")
        self.assertEqual(entry.key, "key2024")
        self.assertTrue(entry.balanced)
        self.assertIn("Multi-Line", entry.get("title"))
        self.assertIn("{John {A.}}", entry.get("author"))

    def test_multiline_quoted_values_with_nested_braces(self) -> None:
        bib = """
@book{quote2022,
  author    = "Alice, A.",
  title     = "Quotes {"Inside"} Braces
               Across Lines",
  publisher = "Academic Press",
  year      = "2022",
}
"""
        parsed = parse_bib(bib)
        self.assertEqual(len(parsed.entries), 1)
        self.assertEqual(parsed.parse_errors, [])
        self.assertIn('{"Inside"}', parsed.entries[0].get("title"))

    def test_ignores_comment_preamble_string_and_expands_concat(self) -> None:
        bib = """
@comment{This should be ignored completely}
@preamble{"\\newcommand{\\foo}{bar}"}
@string{jname = "Physical Review A"}

@article{atom2023,
  author  = {Lee, Sam},
  title   = {Cold Atoms},
  journal = jname # " Letters",
  year    = 2023,
}
"""
        parsed = parse_bib(bib)
        self.assertEqual(len(parsed.entries), 1)
        self.assertEqual(parsed.parse_errors, [])
        entry = parsed.entries[0]
        self.assertEqual(entry.get("journal"), "Physical Review A Letters")
        self.assertEqual(entry.get("year"), "2023")

    def test_parenthesized_entry_and_various_types(self) -> None:
        bib = """
@inproceedings(conf2020,
  author = {Kim, Min},
  title = {Fast Parsing},
  booktitle = {Proc. Conf.},
  year = {2020},
)
@misc{web2021,
  author = {Org, Open},
  title = {Dataset},
  year = {2021},
  url = {https://example.org/data},
}
"""
        parsed = parse_bib(bib)
        self.assertEqual([e.entry_type for e in parsed.entries], ["inproceedings", "misc"])
        self.assertEqual(parsed.parse_errors, [])

    def test_detects_unclosed_entry_and_unbalanced_braces(self) -> None:
        bib = """
@article{broken2024,
  author = {Smith, Alice},
  title  = {Missing closing {brace here},
  year   = {2024},
}
"""
        parsed = parse_bib(bib)
        self.assertEqual(len(parsed.entries), 1)
        self.assertFalse(parsed.entries[0].balanced)
        report = audit_bib(parsed)
        self.assertTrue(any(f.code == "BIB001" for f in report.findings))
        self.assertEqual(report.verdict, "FAIL")

    def test_detects_extra_closing_brace(self) -> None:
        bib = """
@article{extra2024,
  author = {Smith, Alice},
  title  = {Extra brace}},
  year   = {2024},
}
"""
        parsed = parse_bib(bib)
        self.assertTrue(len(parsed.parse_errors) >= 1)
        report = audit_bib(parsed)
        self.assertTrue(any(f.code == "BIB001" for f in report.findings))


class TestTexParser(unittest.TestCase):
    def test_extracts_all_standard_cite_commands(self) -> None:
        tex = r"""
Intro \cite{a2020, b2021} and \citep[see][p.~4]{c2022}.
Narrative \citet{d2023}, author \citeauthor{e2024},
and hidden \nocite{f2025}.
"""
        parsed = extract_tex_citations(tex)
        self.assertEqual(
            parsed.unique_keys,
            ["a2020", "b2021", "c2022", "d2023", "e2024", "f2025"],
        )
        self.assertFalse(parsed.has_nocite_star)

    def test_ignores_comments_but_respects_escaped_percent(self) -> None:
        tex = r"""
50\% speedup~\cite{real2024} % \cite{fake_commented}
\\ % \citep{also_commented}
\\% \citet{commented_after_linebreak}
100\% done~\citet{after_escaped_pct}
"""
        parsed = extract_tex_citations(tex)
        self.assertEqual(parsed.unique_keys, ["real2024", "after_escaped_pct"])

    def test_detects_nocite_star(self) -> None:
        parsed = extract_tex_citations(r"\nocite{*} \cite{one2020}")
        self.assertTrue(parsed.has_nocite_star)
        self.assertEqual(parsed.unique_keys, ["one2020"])


class TestAuditorChecks(unittest.TestCase):
    def test_duplicate_keys_case_insensitive_critical(self) -> None:
        bib = """
@article{Smith2024,
  author = {Smith, J.},
  title = {One},
  journal = {J},
  year = {2024},
  doi = {10.1038/s41586-024-07932-w},
}
@article{smith2024,
  author = {Smith, J.},
  title = {Two},
  journal = {J},
  year = {2024},
  doi = {10.1038/s41586-024-07933-x},
}
"""
        report = audit_bib(parse_bib(bib))
        dups = [f for f in report.findings if f.code == "BIB002"]
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0].severity, "CRITICAL")
        self.assertEqual(report.verdict, "FAIL")

    def test_missing_required_fields_and_venue(self) -> None:
        bib = """
@inproceedings{inc2023,
  title = {Only Title},
  url = {https://example.org/p},
}
"""
        report = audit_bib(parse_bib(bib))
        missing = {f.field for f in report.findings if f.code == "BIB003"}
        self.assertEqual(missing, {"author", "year"})
        venue = [f for f in report.findings if f.code == "BIB003_VENUE"]
        self.assertEqual(len(venue), 1)
        self.assertEqual(venue[0].field, "booktitle")

    def test_book_accepts_editor_for_author(self) -> None:
        bib = """
@book{ed2020,
  editor    = {Doe, Jane},
  title     = {Handbook of Optics},
  publisher = {MIT Press},
  year      = {2020},
  doi       = {10.7551/mitpress/12345.001.0001},
}
"""
        report = audit_bib(parse_bib(bib))
        self.assertEqual(report.findings, [])
        self.assertEqual(report.score, 100)
        self.assertEqual(report.verdict, "PASS")

    def test_missing_identifier_is_info_only(self) -> None:
        bib = """
@article{noid2020,
  author  = {Doe, Jane},
  title   = {No Identifier Paper},
  journal = {Some Journal},
  year    = {2020},
}
"""
        report = audit_bib(parse_bib(bib))
        self.assertEqual(len(report.findings), 1)
        self.assertEqual(report.findings[0].code, "BIB004")
        self.assertEqual(report.findings[0].severity, "INFO")
        self.assertEqual(report.verdict, "PASS")
        self.assertEqual(report.score, 99)

    def test_valid_real_dois_including_10_1000_and_wiley_10_1111(self) -> None:
        bib = """
@article{doi1,
  author = {A}, title = {T1}, journal = {J}, year = {2020},
  doi = {10.1000/182},
}
@article{doi2,
  author = {B}, title = {T2}, journal = {J}, year = {2021},
  doi = {10.1111/j.1467-985X.2012.01040.x},
}
"""
        report = audit_bib(parse_bib(bib))
        self.assertEqual([f for f in report.findings if f.code.startswith("BIB005")], [])

    def test_malformed_doi_flagged_error(self) -> None:
        for bad_doi in ("not-a-doi", "10.12/short", "10.123456", "https://example.org/foo"):
            with self.subTest(bad_doi=bad_doi):
                bib = f"""
@article{{m1,
  author = {{A}}, title = {{T}}, journal = {{J}}, year = {{2022}},
  doi = {{{bad_doi}}},
}}
"""
                report = audit_bib(parse_bib(bib))
                hits = [f for f in report.findings if f.code == "BIB005"]
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0].severity, "ERROR")

    def test_hallucinated_placeholder_dois_flagged_critical(self) -> None:
        samples = [
            "10.1234/abc.2024",
            "10.0000/journal.paper",
            "10.9999/physrev.99",
            "10.1038/xxx.2024",
            "10.1038/example.paper",
            "10.1103/PhysRev.000000",
            "10.1016/j.phys.123456",
            "10.5555/12345678",
        ]
        for doi in samples:
            with self.subTest(doi=doi):
                bib = f"""
@article{{h1,
  author = {{A}}, title = {{T}}, journal = {{J}}, year = {{2024}},
  doi = {{{doi}}},
}}
"""
                report = audit_bib(parse_bib(bib))
                hits = [f for f in report.findings if f.code == "BIB005"]
                self.assertEqual(len(hits), 1, f"expected BIB005 for {doi}")
                self.assertEqual(hits[0].severity, "CRITICAL")

    def test_doi_url_prefix_emits_info_and_still_audits_core(self) -> None:
        bib = """
@article{p1,
  author = {A}, title = {T}, journal = {J}, year = {2024},
  doi = {https://doi.org/10.1234/fake.paper},
}
"""
        report = audit_bib(parse_bib(bib))
        codes = {f.code for f in report.findings}
        self.assertIn("BIB005_PREFIX", codes)
        self.assertIn("BIB005", codes)

    def test_year_validation_future_implausible_and_placeholder(self) -> None:
        for year, expected_sev in (("2027", "ERROR"), ("1599", "ERROR"), ("XXXX", "ERROR"), ("forthcoming", "WARN")):
            with self.subTest(year=year):
                bib = f"""
@misc{{y1,
  author = {{A}}, title = {{T}}, year = {{{year}}},
  url = {{https://example.org/y}},
}}
"""
                report = audit_bib(parse_bib(bib), max_year=2026)
                hits = [f for f in report.findings if f.code == "BIB006"]
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0].severity, expected_sev)

    def test_unescaped_special_chars_detected_outside_math_and_urls(self) -> None:
        bib = """
@article{u1,
  author   = {Doe, Jane},
  title    = {R&D yields 10% gain in var_name},
  abstract = {Safe math $x_i + 5\\%$, \\(a_b\\), \\url{https://example.org/a_b?x=1&y=2}, and \\href{https://a.org/u_v}{clean link}.},
  journal  = {Proc. \\& Letters},
  year     = {2023},
  eprint   = {2301.00001},
}
"""
        report = audit_bib(parse_bib(bib))
        hits = [f for f in report.findings if f.code == "BIB007"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].field, "title")
        self.assertIn("&", hits[0].message)
        self.assertIn("%", hits[0].message)
        self.assertIn("_", hits[0].message)

    def test_suspicious_author_separators(self) -> None:
        cases = [
            "Smith, J., Jones, A.",
            "Doe, Jane and",
            "and Doe, Jane",
            "Doe, Jane and and Smith, Bob",
            "Smith, John et al.",
            "Smith, J.; Jones, A.",
        ]
        for author in cases:
            with self.subTest(author=author):
                bib = f"""
@misc{{a1,
  author = {{{author}}}, title = {{T}}, year = {{2022}},
  url = {{https://example.org/a}},
}}
"""
                report = audit_bib(parse_bib(bib))
                self.assertTrue(
                    any(f.code == "BIB008" for f in report.findings),
                    f"expected BIB008 for author={author!r}",
                )

    def test_crossref_undefined_critical_and_uncited_info(self) -> None:
        bib = """
@misc{UsedKey,
  author = {A}, title = {T1}, year = {2022}, url = {https://example.org/1},
}
@misc{UnusedKey,
  author = {B}, title = {T2}, year = {2022}, url = {https://example.org/2},
}
"""
        tex = r"\cite{UsedKey} \citep{usedkey} \citet{MissingKey}"
        report = audit_bib(parse_bib(bib), [extract_tex_citations(tex)])
        undef = [f for f in report.findings if f.code == "TEX001"]
        uncited = [f for f in report.findings if f.code == "TEX002"]
        self.assertEqual(len(undef), 2)
        self.assertTrue(all(f.severity == "CRITICAL" for f in undef))
        case_hint = [f for f in undef if f.key == "usedkey"][0].suggestion or ""
        self.assertIn("UsedKey", case_hint)
        self.assertEqual(len(uncited), 1)
        self.assertEqual(uncited[0].key, "UnusedKey")
        self.assertEqual(uncited[0].severity, "INFO")

    def test_nocite_star_suppresses_uncited_info(self) -> None:
        bib = """
@misc{UnusedKey,
  author = {B}, title = {T2}, year = {2022}, url = {https://example.org/2},
}
"""
        tex = r"\nocite{*}"
        report = audit_bib(parse_bib(bib), [extract_tex_citations(tex)])
        self.assertEqual([f for f in report.findings if f.code == "TEX002"], [])

    def test_empty_citation_key_error(self) -> None:
        bib = """
@misc{,
  author = {A}, title = {T}, year = {2022}, url = {https://example.org/1},
}
"""
        report = audit_bib(parse_bib(bib))
        self.assertTrue(any(f.code == "BIB009" and f.severity == "ERROR" for f in report.findings))


class TestAutofix(unittest.TestCase):
    def test_escapes_amp_and_percent_preserves_math_and_url(self) -> None:
        bib = """
% Header comment must stay untouched
@article{fix1,
  author   = {Doe,   Jane},
  title    = {R&D delivers 25% speedup with $a & b$ and \\url{https://x.org?a=1&b=2}},
  journal  = {AI & Physics},
  year     = {{2024}},
  url      = {https://example.org/path%20name?a=1&b=2},
  abstract = {First   line
              wrapped line.

              Second   paragraph.},
}
"""
        result = autofix_bib_text(bib)
        self.assertIn("% Header comment must stay untouched", result.text)
        self.assertIn(r"R\&D delivers 25\% speedup", result.text)
        self.assertIn(r"$a & b$", result.text)
        self.assertIn(r"\url{https://x.org?a=1&b=2}", result.text)
        self.assertIn(r"journal  = {AI \& Physics}", result.text)
        self.assertIn("year     = {2024}", result.text)
        self.assertIn("author   = {Doe, Jane}", result.text)
        self.assertIn("url      = {https://example.org/path%20name?a=1&b=2}", result.text)
        self.assertIn("First line wrapped line.\n\nSecond paragraph.", result.text)
        self.assertGreaterEqual(result.fixed_count, 5)

    def test_collapses_double_and_triple_braces_appropriately(self) -> None:
        bib = """
@article{br1,
  author  = {{Doe, Jane}},
  title   = {{a simple lowercase title}},
  journal = {{Journal of Light}},
  year    = {{2023}},
  doi     = {10.1038/s41586-023-06000-1},
}
@article{br2,
  author  = {Smith, Bob},
  title   = {{{Quantum Monte Carlo}}},
  journal = {PRB},
  year    = {2022},
  doi     = {10.1103/PhysRevB.105.014401},
}
"""
        result = autofix_bib_text(bib)
        self.assertIn("author  = {Doe, Jane}", result.text)
        self.assertIn("title   = {a simple lowercase title}", result.text)
        self.assertIn("journal = {Journal of Light}", result.text)
        self.assertIn("year    = {2023}", result.text)
        # Mixed-case title keeps one inner brace pair for BibTeX capitalization protection.
        self.assertIn("title   = {{Quantum Monte Carlo}}", result.text)

    def test_autofix_is_idempotent(self) -> None:
        bib = """
@article{idemp1,
  author  = {Doe,  Jane},
  title   = {A  study &   20% gain},
  journal = {AI & ML},
  year    = {{2024}},
  doi     = {10.1038/s41586-024-07932-w},
}
"""
        once = autofix_bib_text(bib)
        twice = autofix_bib_text(once.text)
        self.assertEqual(once.text, twice.text)
        self.assertEqual(twice.fixed_count, 0)


class TestCLIAndExamples(unittest.TestCase):
    def test_clean_example_with_sample_tex_scores_100(self) -> None:
        report = audit_files(EXAMPLES / "clean.bib", [EXAMPLES / "sample.tex"])
        self.assertEqual(report.verdict, "PASS")
        self.assertEqual(report.score, 100)
        self.assertEqual(report.findings, [])

    def test_hallucinated_example_fails_and_flags_all_categories(self) -> None:
        report = audit_files(EXAMPLES / "hallucinated.bib", [EXAMPLES / "sample.tex"])
        self.assertEqual(report.verdict, "FAIL")
        codes = {f.code for f in report.findings}
        for expected in ("BIB002", "BIB003", "BIB005", "BIB006", "BIB007", "BIB008", "TEX001", "TEX002"):
            self.assertIn(expected, codes, f"missing {expected} in {codes}")

    def test_cli_formats_text_json_markdown(self) -> None:
        for fmt in ("text", "json", "markdown"):
            with self.subTest(fmt=fmt):
                out = io.StringIO()
                with redirect_stdout(out):
                    rc = cli_main(
                        [
                            str(EXAMPLES / "clean.bib"),
                            "--tex",
                            str(EXAMPLES / "sample.tex"),
                            "--format",
                            fmt,
                        ]
                    )
                self.assertEqual(rc, 0)
                rendered = out.getvalue()
                if fmt == "json":
                    data = json.loads(rendered)
                    self.assertEqual(data["verdict"], "PASS")
                    self.assertEqual(data["score"], 100)
                elif fmt == "markdown":
                    self.assertIn("## BibTeX Citation Audit", rendered)
                else:
                    self.assertIn("Verdict: PASS", rendered)

    def test_cli_fail_on_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            warn_bib = Path(tmp) / "warn.bib"
            warn_bib.write_text(
                "@article{w1,\n"
                "  author = {Doe, Jane et al.},\n"
                "  title = {A & B},\n"
                "  journal = {J},\n"
                "  year = {2024},\n"
                "  doi = {10.1038/s41586-024-07932-w},\n"
                "}\n",
                encoding="utf-8",
            )
            out = io.StringIO()
            with redirect_stdout(out):
                rc_err = cli_main([str(warn_bib), "--fail-on", "error"])
            self.assertEqual(rc_err, 0)

            out2 = io.StringIO()
            with redirect_stdout(out2):
                rc_warn = cli_main([str(warn_bib), "--fail-on", "warn"])
            self.assertEqual(rc_warn, 1)

        out3 = io.StringIO()
        with redirect_stdout(out3):
            rc_none = cli_main([str(EXAMPLES / "hallucinated.bib"), "--fail-on", "none"])
        self.assertEqual(rc_none, 0)

    def test_cli_autofix_stdout_and_inplace(self) -> None:
        raw = (
            "@article{cf1,\n"
            "  author = {Doe, Jane},\n"
            "  title = {R&D   10%},\n"
            "  journal = {AI & Code},\n"
            "  year = {{2024}},\n"
            "  doi = {10.1038/s41586-024-07932-w},\n"
            "}\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "refs.bib"
            p.write_text(raw, encoding="utf-8")

            stdout_buf, stderr_buf = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
                rc = cli_main([str(p), "--autofix", "--output", "-"])
            self.assertEqual(rc, 0)
            self.assertIn(r"R\&D 10\%", stdout_buf.getvalue())
            # Original untouched when writing to stdout
            self.assertEqual(p.read_text(encoding="utf-8"), raw)

            stdout_buf2, stderr_buf2 = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout_buf2), redirect_stderr(stderr_buf2):
                rc2 = cli_main([str(p), "--autofix"])
            self.assertEqual(rc2, 0)
            fixed_text = p.read_text(encoding="utf-8")
            self.assertIn(r"R\&D 10\%", fixed_text)
            self.assertIn("year = {2024}", fixed_text)
            self.assertIn("Verdict: PASS", stdout_buf2.getvalue())

    def test_cli_missing_file_returns_exit_2(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            rc = cli_main(["/nonexistent/path/missing.bib"])
        self.assertEqual(rc, 2)

    def test_cli_markdown_flag_badge_summary_and_issues(self) -> None:
        out_clean = io.StringIO()
        with redirect_stdout(out_clean):
            rc_clean = cli_main(
                [str(EXAMPLES / "clean.bib"), "--tex", str(EXAMPLES / "sample.tex"), "--markdown"]
            )
        self.assertEqual(rc_clean, 0)
        md_clean = out_clean.getvalue()
        self.assertIn(
            "https://img.shields.io/badge/BibTeX_Audit-PASS_100%2F100-brightgreen",
            md_clean,
        )
        self.assertIn("| Critical | Error | Warn | Info | Total |", md_clean)
        self.assertIn("No issues detected.", md_clean)

        out_fail = io.StringIO()
        with redirect_stdout(out_fail):
            rc_fail = cli_main(
                [
                    str(EXAMPLES / "hallucinated.bib"),
                    "--tex",
                    str(EXAMPLES / "sample.tex"),
                    "--markdown",
                ]
            )
        self.assertEqual(rc_fail, 1)
        md_fail = out_fail.getvalue()
        self.assertIn("https://img.shields.io/badge/BibTeX_Audit-FAIL_", md_fail)
        self.assertIn("-red)", md_fail)
        self.assertIn("| Critical | Error | Warn | Info | Total |", md_fail)
        self.assertIn("| Severity | Code | Line | Key / Field | Issue | Hint |", md_fail)
        self.assertIn("`BIB002`", md_fail)
        self.assertIn("`BIB005`", md_fail)

    def test_cli_markdown_warn_badge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            warn_bib = Path(tmp) / "warn.bib"
            warn_bib.write_text(
                "@article{w1,\n"
                "  author = {Doe, Jane et al.},\n"
                "  title = {Valid Title},\n"
                "  journal = {Nature},\n"
                "  year = {2024},\n"
                "  doi = {10.1038/s41586-024-07932-w},\n"
                "}\n",
                encoding="utf-8",
            )
            out = io.StringIO()
            with redirect_stdout(out):
                rc = cli_main([str(warn_bib), "--markdown"])
            self.assertEqual(rc, 0)
            md = out.getvalue()
            self.assertIn("https://img.shields.io/badge/BibTeX_Audit-WARN_94%2F100-yellow", md)

    def test_fix_skeleton_normalizes_doi_duplicates_and_flags_todos(self) -> None:
        bib = """@article{dupKey,
  author  = {Doe, Jane},
  title   = {AI & Physics 50% Gain},
  journal = {PRL},
  year    = {{2024}},
  doi     = {https://doi.org/10.1103/PhysRevLett.132.010001},
}

@article{dupKey_dup2,
  author  = {Kim, Min},
  title   = {Collision Test},
  journal = {PRB},
  year    = {2023},
  doi     = {doi: 10.1103/PhysRevB.108.014402},
}

@article{dupKey,
  author  = {Lee, Sam et al.},
  title   = {Duplicate Entry},
  journal = {Nature},
  year    = {2029},
  doi     = {10.1234/placeholder.paper},
}

@inproceedings{missingReq,
  title = {Missing Author And Year},
}
"""
        skel = build_fix_skeleton(bib, max_year=2026)
        self.assertIn("doi     = {10.1103/PhysRevLett.132.010001}", skel.text)
        self.assertIn("doi     = {10.1103/PhysRevB.108.014402}", skel.text)
        self.assertNotIn("https://doi.org/", skel.text)
        self.assertNotIn("doi: 10.1103", skel.text)
        self.assertIn(r"AI \& Physics 50\% Gain", skel.text)
        self.assertIn("year    = {2024}", skel.text)
        # Existing dupKey_dup2 is preserved; duplicate becomes dupKey_dup3.
        self.assertIn("@article{dupKey_dup3,", skel.text)
        self.assertIn("TODO [BIB002]", skel.text)
        self.assertIn("TODO [BIB005]", skel.text)
        self.assertIn("TODO [BIB006]", skel.text)
        self.assertIn("TODO [BIB008]", skel.text)
        self.assertIn("TODO [BIB003]: Missing required field(s) for @inproceedings: author, year.", skel.text)
        self.assertIn("TODO [BIB003_VENUE]: Missing recommended venue field(s): booktitle.", skel.text)
        self.assertEqual(len(skel.doi_normalizations), 2)
        self.assertEqual(len(skel.renamed_keys), 1)
        # Ensure preview skeleton has zero duplicate keys when re-parsed.
        reparsed = parse_bib(skel.text)
        keys_lower = [e.key.lower() for e in reparsed.entries]
        self.assertEqual(len(keys_lower), len(set(keys_lower)))

    def test_cli_fix_skeleton_non_mutating_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "hallucinated.bib"
            src.write_bytes((EXAMPLES / "hallucinated.bib").read_bytes())
            sha_before = hashlib.sha256(src.read_bytes()).hexdigest()

            out = io.StringIO()
            with redirect_stdout(out):
                rc = cli_main([str(src), "--fix-skeleton"])
            self.assertEqual(rc, 0)

            sha_after = hashlib.sha256(src.read_bytes()).hexdigest()
            self.assertEqual(sha_before, sha_after)

            skeleton_text = out.getvalue()
            self.assertIn("% Cleaned BibTeX skeleton preview (non-mutating; source file untouched)", skeleton_text)
            self.assertIn("@article{llm_fake_doi2025_dup2,", skeleton_text)
            self.assertIn("% TODO [BIB002]:", skeleton_text)
            self.assertIn("% TODO [BIB003]:", skeleton_text)
            self.assertIn("% TODO [BIB005]:", skeleton_text)
            self.assertIn("% TODO [BIB006]:", skeleton_text)
            self.assertIn(r"Quantum Computing \& Noise: 50\% Reduction", skeleton_text)

            # Writing skeleton to a separate --output path also leaves source untouched.
            dest = Path(tmp) / "skeleton.bib"
            out2 = io.StringIO()
            with redirect_stdout(out2):
                rc2 = cli_main([str(src), "--fix-skeleton", "--output", str(dest)])
            self.assertEqual(rc2, 0)
            self.assertEqual(out2.getvalue(), "")
            self.assertTrue(dest.is_file())
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), sha_before)

    def test_cli_fix_skeleton_guards_invalid_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "refs.bib"
            src.write_text((EXAMPLES / "clean.bib").read_text(encoding="utf-8"), encoding="utf-8")
            sha_before = hashlib.sha256(src.read_bytes()).hexdigest()

            err1 = io.StringIO()
            with redirect_stderr(err1):
                rc1 = cli_main([str(src), "--fix-skeleton", "--autofix"])
            self.assertEqual(rc1, 2)

            err2 = io.StringIO()
            with redirect_stderr(err2):
                rc2 = cli_main([str(src), "--fix-skeleton", "--output", str(src)])
            self.assertEqual(rc2, 2)
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), sha_before)

    def test_fix_skeleton_flags_empty_key(self) -> None:
        bib = """@misc{,
  author = {Doe, Jane},
  title = {Untitled},
  year = {2024},
}
"""
        skel = build_fix_skeleton(bib)
        self.assertIn("TODO [BIB009]:", skel.text)
        self.assertIn("TODO [BIB004]:", skel.text)


class TestAcademicHygieneChecks(unittest.TestCase):
    def test_duplicate_doi_across_distinct_keys_flagged_error(self) -> None:
        bib = """
@article{first2024,
  author = {Doe, Jane},
  title = {Paper One},
  journal = {Nature},
  year = {2024},
  doi = {10.1038/s41586-024-07932-w},
}
@article{second2024,
  author = {Doe, Jane},
  title = {Paper One Duplicate},
  journal = {Nature},
  year = {2024},
  doi = {https://doi.org/10.1038/S41586-024-07932-W},
}
"""
        report = audit_bib(parse_bib(bib))
        dups = [f for f in report.findings if f.code == "BIB010"]
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0].severity, "ERROR")
        self.assertEqual(dups[0].key, "second2024")
        self.assertEqual(dups[0].field, "doi")
        self.assertIn("first2024", dups[0].message)

    def test_duplicate_doi_cross_field_url_vs_doi(self) -> None:
        bib = """
@article{canon2023,
  author = {Lee, Sam},
  title = {Canonical},
  journal = {PRL},
  year = {2023},
  doi = {10.1103/PhysRevLett.130.010001},
}
@misc{mirror2023,
  author = {Lee, Sam},
  title = {Mirror URL},
  year = {2023},
  url = {https://dx.doi.org/10.1103/PhysRevLett.130.010001},
}
"""
        report = audit_bib(parse_bib(bib))
        dups = [f for f in report.findings if f.code == "BIB010"]
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0].field, "url")

    def test_duplicate_doi_same_entry_doi_and_url_not_flagged(self) -> None:
        bib = """
@article{single2023,
  author = {Lee, Sam},
  title = {Single Entry},
  journal = {PRL},
  year = {2023},
  doi = {10.1103/PhysRevLett.130.010001},
  url = {https://doi.org/10.1103/PhysRevLett.130.010001},
}
"""
        report = audit_bib(parse_bib(bib))
        self.assertEqual([f for f in report.findings if f.code == "BIB010"], [])

    def test_duplicate_doi_same_key_uses_bib002_not_bib010(self) -> None:
        bib = """
@article{dupKey,
  author = {A}, title = {T1}, journal = {J}, year = {2024},
  doi = {10.1038/s41586-024-07932-w},
}
@article{dupkey,
  author = {A}, title = {T1}, journal = {J}, year = {2024},
  doi = {10.1038/s41586-024-07932-w},
}
"""
        report = audit_bib(parse_bib(bib))
        self.assertTrue(any(f.code == "BIB002" for f in report.findings))
        self.assertEqual([f for f in report.findings if f.code == "BIB010"], [])

    def test_duplicate_arxiv_id_modern_versionless(self) -> None:
        bib = """
@misc{vaswaniA,
  author = {Vaswani, Ashish},
  title = {Attention A},
  year = {2017},
  eprint = {1706.03762},
}
@misc{vaswaniB,
  author = {Vaswani, Ashish},
  title = {Attention B},
  year = {2023},
  eprint = {arXiv:1706.03762v7},
}
"""
        report = audit_bib(parse_bib(bib))
        dups = [f for f in report.findings if f.code == "BIB010"]
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0].key, "vaswaniB")
        self.assertEqual(dups[0].field, "eprint")
        self.assertIn("1706.03762", dups[0].message)

    def test_duplicate_arxiv_id_legacy_case_insensitive_and_url(self) -> None:
        bib = """
@article{legacyA,
  author = {Witten, Edward},
  title = {String Theory},
  journal = {JHEP},
  year = {1999},
  eprint = {HEP-TH/9901001v2},
}
@misc{legacyB,
  author = {Witten, Edward},
  title = {String Theory Copy},
  year = {1999},
  url = {https://arxiv.org/pdf/hep-th/9901001.pdf},
}
"""
        report = audit_bib(parse_bib(bib))
        dups = [f for f in report.findings if f.code == "BIB010"]
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0].key, "legacyB")
        self.assertEqual(dups[0].field, "url")

    def test_same_entry_eprint_and_arxiv_url_not_flagged(self) -> None:
        bib = """
@misc{ok_arxiv,
  author = {Doe, Jane},
  title = {Clean Preprint},
  year = {2024},
  eprint = {2403.12345v1},
  url = {https://arxiv.org/abs/2403.12345v2},
}
"""
        report = audit_bib(parse_bib(bib))
        self.assertEqual(report.findings, [])
        self.assertEqual(report.score, 100)

    def test_unsafe_url_file_scheme_flagged_error(self) -> None:
        bib = """
@misc{localfile,
  author = {Doe, Jane},
  title = {Draft Paper},
  year = {2024},
  url = {file:///tmp/secret_draft.pdf},
}
"""
        report = audit_bib(parse_bib(bib))
        hits = [f for f in report.findings if f.code == "BIB011"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].severity, "ERROR")
        self.assertIn("file://", hits[0].message)

    def test_unsafe_url_loopback_hosts_flagged_error(self) -> None:
        for bad_url in (
            "http://localhost:8080/paper.pdf",
            "https://localhost/preview",
            "http://127.0.0.1:5000/data",
        ):
            with self.subTest(bad_url=bad_url):
                bib = f"""
@misc{{loop1,
  author = {{A}}, title = {{T}}, year = {{2024}},
  url = {{{bad_url}}},
}}
"""
                report = audit_bib(parse_bib(bib))
                hits = [f for f in report.findings if f.code == "BIB011"]
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0].severity, "ERROR")

    def test_unsafe_url_ssrf_metadata_endpoints_flagged_critical(self) -> None:
        for bad_url in (
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/computeMetadata/v1/",
        ):
            with self.subTest(bad_url=bad_url):
                bib = f"""
@misc{{ssrf1,
  author = {{A}}, title = {{T}}, year = {{2024}},
  url = {{{bad_url}}},
}}
"""
                report = audit_bib(parse_bib(bib))
                hits = [f for f in report.findings if f.code == "BIB011"]
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0].severity, "CRITICAL")
                self.assertEqual(report.verdict, "FAIL")

    def test_unsafe_local_paths_in_howpublished_and_note(self) -> None:
        cases = [
            ("howpublished", r"\url{/Users/alice/papers/draft.pdf}", "/Users/"),
            ("note", "Stored locally in /home/bob/thesis/main.pdf", "/home/"),
            ("note", r"Backup on C:\Users\alice\refs.bib", "C:\\"),
        ]
        for field_name, val, expected_token in cases:
            with self.subTest(field_name=field_name, expected_token=expected_token):
                bib = f"""
@misc{{lp1,
  author = {{A}}, title = {{T}}, year = {{2024}},
  url = {{https://example.org/pub}},
  {field_name} = {{{val}}},
}}
"""
                report = audit_bib(parse_bib(bib))
                hits = [f for f in report.findings if f.code == "BIB011"]
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0].field, field_name)
                self.assertIn(expected_token, hits[0].message)

    def test_benign_url_paths_and_latex_commands_not_flagged_bib011(self) -> None:
        bib = r"""
@misc{benign1,
  author = {Doe, Jane},
  title = {Clean Reference},
  year = {2024},
  url = {https://example.org/home/users/guide},
  note = {See appendix C:\ref{app:proof} for details},
}
"""
        report = audit_bib(parse_bib(bib))
        self.assertEqual([f for f in report.findings if f.code == "BIB011"], [])

    def test_valid_arxiv_formats_modern_and_legacy_pass(self) -> None:
        for eprint in (
            "1706.03762",
            "2401.12345v2",
            "0704.0001",
            "arXiv:2312.00042v1",
            "hep-th/9901001",
            "math.AG/0601001v3",
        ):
            with self.subTest(eprint=eprint):
                bib = f"""
@misc{{arx_ok,
  author = {{Doe, Jane}}, title = {{Valid}}, year = {{2024}},
  eprint = {{{eprint}}},
}}
"""
                report = audit_bib(parse_bib(bib))
                self.assertEqual([f for f in report.findings if f.code == "BIB012"], [])

    def test_malformed_arxiv_formats_flagged_error(self) -> None:
        for bad_eprint in (
            "2413.12345",
            "2400.12345",
            "2401.123",
            "2401.123456",
            "2401.00000",
            "2401.1234v0",
            "hep-th/9913001",
            "not-an-arxiv-id",
            "https://arxiv.org/abs/2401.12345",
        ):
            with self.subTest(bad_eprint=bad_eprint):
                bib = f"""
@misc{{arx_bad,
  author = {{Doe, Jane}}, title = {{Bad}}, year = {{2024}},
  eprint = {{{bad_eprint}}},
}}
"""
                report = audit_bib(parse_bib(bib))
                hits = [f for f in report.findings if f.code == "BIB012"]
                self.assertEqual(len(hits), 1, f"expected BIB012 for {bad_eprint!r}")
                self.assertEqual(hits[0].severity, "ERROR")

    def test_non_arxiv_eprinttype_skipped_by_arxiv_format_check(self) -> None:
        bib = """
@article{pm1,
  author = {Doe, Jane},
  title = {Biomedical Study},
  journal = {Med J},
  year = {2023},
  eprint = {38123456},
  eprinttype = {pubmed},
}
"""
        report = audit_bib(parse_bib(bib))
        self.assertEqual([f for f in report.findings if f.code == "BIB012"], [])

    def test_bare_unescaped_percent_and_amp_in_title_flagged(self) -> None:
        for title, expected_char in (
            ("50% Faster Solvers", "%"),
            ("Quantum & Classical Bounds", "&"),
            (r"Double backslash \\% comment", "%"),
        ):
            with self.subTest(title=title):
                bib = f"""
@article{{t1,
  author = {{Doe, Jane}},
  title = {{{title}}},
  journal = {{Journal}},
  year = {{2024}},
  doi = {{10.1038/s41586-024-07932-w}},
}}
"""
                report = audit_bib(parse_bib(bib))
                hits = [f for f in report.findings if f.code == "BIB007" and f.field == "title"]
                self.assertEqual(len(hits), 1)
                self.assertIn(expected_char, hits[0].message)

    def test_placeholder_markers_todo_tbd_xxxx_flagged(self) -> None:
        cases = [
            ("title", "TODO: add final paper title", "TODO"),
            ("note", "Page numbers TBD", "TBD"),
            ("journal", "Journal of XXXX Studies", "XXXX"),
            ("author", "[todo]", "TODO"),
        ]
        for fname, value, marker in cases:
            with self.subTest(fname=fname, marker=marker):
                fields = {
                    "author": "Doe, Jane",
                    "title": "Real Title",
                    "journal": "Real Journal",
                    "year": "2024",
                    "doi": "10.1038/s41586-024-07932-w",
                }
                fields[fname] = value
                body = "\n".join(f"  {k} = {{{v}}}," for k, v in fields.items())
                bib = f"@article{{ph1,\n{body}\n}}\n"
                report = audit_bib(parse_bib(bib))
                hits = [f for f in report.findings if f.code == "BIB013"]
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0].severity, "ERROR")
                self.assertEqual(hits[0].field, fname)
                self.assertIn(marker, hits[0].message)

    def test_placeholder_example_com_and_10_0000_flagged(self) -> None:
        bib = """
@misc{stub_url,
  author = {Doe, Jane},
  title = {Stub Entry},
  year = {2024},
  url = {https://example.com/paper.pdf},
  note = {Placeholder DOI 10.0000/stub},
}
"""
        report = audit_bib(parse_bib(bib))
        hits = {f.field: f for f in report.findings if f.code == "BIB013"}
        self.assertIn("url", hits)
        self.assertIn("example.com", hits["url"].message)
        self.assertIn("note", hits)
        self.assertIn("10.0000/", hits["note"].message)

    def test_placeholder_eprint_emits_bib013_without_double_bib012(self) -> None:
        bib = """
@misc{stub_eprint,
  author = {Doe, Jane},
  title = {Preprint Stub},
  year = {2024},
  eprint = {XXXX},
}
"""
        report = audit_bib(parse_bib(bib))
        self.assertTrue(any(f.code == "BIB013" and f.field == "eprint" for f in report.findings))
        self.assertEqual([f for f in report.findings if f.code == "BIB012"], [])

    def test_spanish_lowercase_todo_in_title_not_flagged(self) -> None:
        bib = """
@article{es1,
  author = {Almodovar, Pedro},
  title = {Todo sobre la luz cuantica},
  journal = {Revista Fisica},
  year = {2022},
  doi = {10.1038/s41586-022-05000-1},
}
"""
        report = audit_bib(parse_bib(bib))
        self.assertEqual([f for f in report.findings if f.code == "BIB013"], [])


if __name__ == "__main__":
    unittest.main()
