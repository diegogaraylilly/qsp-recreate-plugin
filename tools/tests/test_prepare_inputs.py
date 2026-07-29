"""Tests for tools/prepare_inputs.py and unitcheck's --artifact mode.

Both existed to close a silent gap: DOCX was never converted so a third of some
papers was invisible to extraction, and `unitcheck --artifact` did not exist at
all despite the supervisor calling it twice.
"""
import json
import os
import pathlib
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import prepare_inputs as pi  # noqa: E402
import unitcheck as uc  # noqa: E402

PY = sys.executable
_TDA_ROOT = pathlib.Path(os.environ.get("TDA_ROOT",
                                       pathlib.Path(__file__).resolve().parents[3]))
PAPERS = _TDA_ROOT / "papers"

requires_papers = pytest.mark.skipif(
    not PAPERS.exists(),
    reason="papers/ is a sibling of this repo, not part of it")


# --- prepare_inputs ----------------------------------------------------------

def _docx(path, paragraphs=(), table_rows=None):
    docx = pytest.importorskip("docx")
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    if table_rows:
        t = d.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for i, row in enumerate(table_rows):
            for j, cell in enumerate(row):
                t.rows[i].cells[j].text = str(cell)
    d.save(str(path))


def test_docx_table_becomes_the_same_shape_as_an_xlsx_sheet(tmp_path):
    """Extractors already consume `{file, sheet, rows}` for XLSX. Emitting DOCX
    tables in that exact shape means no extractor needs changing."""
    docs = tmp_path / "docs"
    docs.mkdir()
    _docx(docs / "s003.docx", paragraphs=["Table S1. Parameters."],
          table_rows=[["Name", "Value", "Units"], ["k_clear", "0.0036", "1/hr"]])

    m = pi.prepare(str(docs), str(tmp_path / "out"))
    regions = [r for r in m["regions"] if r.endswith(".json")]
    assert len(regions) == 1, m
    d = json.loads(Path(regions[0]).read_text(encoding="utf-8"))
    assert d["file"] == "s003.docx"
    assert d["sheet"] == "table1"
    assert ["k_clear", "0.0036", "1/hr"] in d["rows"]
    assert m["prose"], "narrative paragraphs must also reach the indexer"


def test_docx_prose_is_written_for_the_indexer(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    _docx(docs / "notes.docx", paragraphs=["The model uses a two-compartment PK."])
    m = pi.prepare(str(docs), str(tmp_path / "out"))
    assert len(m["prose"]) == 1
    assert "two-compartment" in Path(m["prose"][0]).read_text(encoding="utf-8")


def test_large_region_is_chunked_at_25_rows(tmp_path):
    """The supervisor's dispatch rule depends on this exact chunking."""
    docs = tmp_path / "docs"
    docs.mkdir()
    _docx(docs / "big.docx", table_rows=[[f"r{i}", i] for i in range(60)])
    m = pi.prepare(str(docs), str(tmp_path / "out"))
    chunks = sorted(r for r in m["regions"] if "__chunk" in r)
    assert len(chunks) == 3            # 60 rows -> 25 + 25 + 10
    first = json.loads(Path(chunks[0]).read_text(encoding="utf-8"))
    assert first["chunk"] == 1 and first["chunk_start_row"] == 0
    assert len(first["rows"]) == pi.CHUNK_SIZE
    assert first["total_rows"] == 60


def test_macos_resource_forks_are_skipped_not_failed(tmp_path):
    """gadkar's supplements ship AppleDouble forks that share the .xlsx suffix
    but are not workbooks. Failing on them would error on every gadkar run."""
    docs = tmp_path / "docs" / "__MACOSX"
    docs.mkdir(parents=True)
    (docs / "._Supplemental model rules.xlsx").write_bytes(b"not a zip")
    (tmp_path / "docs" / "._stray.docx").write_bytes(b"junk")
    m = pi.prepare(str(tmp_path / "docs"), str(tmp_path / "out"))
    assert m["failed"] == []
    assert m["regions"] == [] and m["prose"] == []


def test_office_lock_files_are_skipped(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "~$tables1.docx").write_bytes(b"lock")
    assert pi.prepare(str(docs), str(tmp_path / "out"))["failed"] == []


def test_a_genuinely_broken_document_is_reported_as_failed(tmp_path):
    """An unconvertible file is invisible to extraction -- the exact failure this
    tool exists to prevent -- so it must not pass silently."""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "corrupt.xlsx").write_bytes(b"definitely not a workbook")
    m = pi.prepare(str(docs), str(tmp_path / "out"))
    assert len(m["failed"]) == 1 and "corrupt.xlsx" in m["failed"][0]


def test_nested_supplement_folders_are_walked(tmp_path):
    """gadkar keeps supplements two directories down; the previous os.listdir
    version silently skipped them."""
    nested = tmp_path / "docs" / "appendix" / "inner"
    nested.mkdir(parents=True)
    _docx(nested / "deep.docx", table_rows=[["a", "1"]])
    m = pi.prepare(str(tmp_path / "docs"), str(tmp_path / "out"))
    assert any("deep.docx" in r for r in m["regions"])


def test_cli_exits_1_when_a_document_cannot_be_converted(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "bad.docx").write_bytes(b"junk")
    r = subprocess.run([PY, str(TOOLS / "prepare_inputs.py"),
                        "--docs-path", str(docs), "--output-dir", str(tmp_path / "o")],
                       capture_output=True, text=True)
    assert r.returncode == 1
    assert "FAILED" in r.stdout


@requires_papers
@pytest.mark.parametrize("paper", ["hurez", "park", "volkova", "gadkar"])
def test_every_real_paper_converts_without_failure(paper, tmp_path):
    """Includes the two papers with non-breaking hyphens in their filenames
    (volkova "IFN-Mediated", gadkar "IL-33"), which used to crash the run on a
    cp1252 stdout before a single file was converted."""
    if not (PAPERS / paper).exists():
        pytest.skip(f"papers/{paper} not present")
    m = pi.prepare(str(PAPERS / paper), str(tmp_path))
    assert m["failed"] == [], m["failed"]
    assert m["pdfs"] or m["regions"], "no inputs found at all"


@requires_papers
def test_docx_heavy_papers_now_yield_regions():
    """park and volkova are ~a third DOCX by character count, and it is the
    supplement tables. Before this tool those produced nothing."""
    import tempfile
    for paper in ("park", "volkova"):
        if not (PAPERS / paper).exists():
            pytest.skip(f"papers/{paper} not present")
        with tempfile.TemporaryDirectory() as td:
            m = pi.prepare(str(PAPERS / paper), td)
            docx_regions = [r for r in m["regions"] if ".docx__" in r]
            assert docx_regions, f"{paper}: no DOCX regions produced"


# --- unitcheck --artifact ----------------------------------------------------

def test_artifact_mode_catches_a_real_dimensional_mismatch():
    """ug/h and nmol/h summed in one rhs. Previously the whole rhs went to pint
    as one expression, so this surfaced as an unreadable 'parse error' instead."""
    art = {"states": [{"name": "A", "units": "ug"}],
           "params": [{"name": "k", "units": "1/h"}, {"name": "q", "units": "nmol/h"}],
           "ode": [{"state": "A", "rhs": "k*A - q"}]}
    res = uc.check_artifact_units(art)
    assert res["pass"] is False
    assert res["indeterminate"] == 0


def test_artifact_mode_passes_a_dimensionally_clean_model():
    art = {"states": [{"name": "A", "units": "ug"}],
           "params": [{"name": "k", "units": "1/h"}, {"name": "q", "units": "ug/h"}],
           "ode": [{"state": "A", "rhs": "k*A - q"}]}
    assert uc.check_artifact_units(art)["pass"] is True


def test_unparseable_units_are_indeterminate_not_a_silent_pass():
    """Previously an unparseable unit was coerced to `dimensionless`, a wildcard
    that multiplies cleanly into anything and can manufacture a PASS for an
    expression that was never checked."""
    art = {"states": [{"name": "T", "units": "cells/LNs+Spleen"}],
           "params": [{"name": "k", "units": "1/h"}],
           "ode": [{"state": "T", "rhs": "k*T"}]}
    res = uc.check_artifact_units(art)
    assert res["indeterminate"] == 1
    assert res["pass"] is True          # nothing was disproven...
    assert res["results"][0]["pass"] is None   # ...but nothing was proven either


@pytest.mark.parametrize("expr,expected", [
    ("a - b + c", ["a", "- b", "c"]),
    ("k*(x-y) - d*z", ["k*(x-y)", "- d*z"]),
    ("1/V*(a - b)", ["1/V*(a - b)"]),      # nested: not a top-level sum
    ("-k*X", ["-k*X"]),
    ("a*1e-3 - b", ["a*1e-3", "- b"]),     # exponent sign is not a term break
])
def test_top_level_term_split(expr, expected):
    assert uc._split_top_level_terms(expr) == expected


def test_cli_artifact_mode_exists_and_reports(tmp_path):
    """The supervisor has called `--artifact` since this file was written and it
    died on argparse every time."""
    p = tmp_path / "a.yaml"
    p.write_text(yaml.safe_dump(
        {"states": [{"name": "A", "units": "ug"}],
         "params": [{"name": "k", "units": "1/h"}],
         "ode": [{"state": "A", "rhs": "k*A"}]}), encoding="utf-8")
    r = subprocess.run([PY, str(TOOLS / "unitcheck.py"), "--artifact", str(p)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "CHECKED\t1" in r.stdout
    assert "UNITCHECK_OK" in r.stdout


def test_cli_single_ode_mode_still_works():
    r = subprocess.run([PY, str(TOOLS / "unitcheck.py"),
                        "--state", "A", "--state-units", "ug",
                        "--rhs-term", "CL*C", "--param-units", "CL=L/h", "C=ug/L"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_cli_missing_args_says_how_to_fix_it():
    r = subprocess.run([PY, str(TOOLS / "unitcheck.py"), "--state", "A"],
                       capture_output=True, text=True)
    assert r.returncode == 2
    assert "--artifact" in r.stderr
