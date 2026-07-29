"""Tests for pdf_index.py — PDF parsing to index.json."""
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

import pathlib
# Repo root derived from this file. Was a hardcoded Linux path from a
# different machine, so every CLI test raised NotADirectoryError and had
# never run on this host -- which is how `unitcheck --artifact` stayed
# broken for months with a green-looking suite.
PLUGIN_ROOT = str(pathlib.Path(__file__).resolve().parents[2])

from tools.pdf_index import index_pdf, build_index, _extract_tables_from_page


@pytest.fixture
def sample_pdf(tmp_path):
    """Create a minimal one-page PDF via pymupdf."""
    import fitz  # pymupdf

    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 100), "Title: A PK Model", fontsize=14)
    page.insert_text((72, 140), "The clearance CL = 1.2 L/h was measured.")
    page.insert_text((72, 180), "dA/dt = -CL/V * A")
    pdf_path = tmp_path / "test_paper.pdf"
    doc.save(str(pdf_path))
    doc.close()
    return pdf_path


@pytest.fixture
def mager_table_pdf_with_lines(tmp_path):
    """Mager 2005 Table I reproduction — drawn rule lines (structured table)."""
    import fitz

    doc = fitz.open()
    page = doc.new_page(width=612, height=792)

    # Draw table rule lines: 4 horizontal, 5 vertical
    y_rows = [90, 105, 120, 135]
    x_cols = [72, 200, 280, 340, 410]
    for y in y_rows:
        page.draw_line((x_cols[0], y), (x_cols[-1], y))
    for x in x_cols:
        page.draw_line((x, y_rows[0]), (x, y_rows[-1]))

    # Header row
    page.insert_text((74, 102), "Parameter", fontsize=8)
    page.insert_text((202, 102), "Value", fontsize=8)
    page.insert_text((282, 102), "Units", fontsize=8)
    page.insert_text((342, 102), "CV%", fontsize=8)
    # Row 1: Rtotss1
    page.insert_text((74, 117), "Rtotss1", fontsize=8)
    page.insert_text((202, 117), "8.19", fontsize=8)
    page.insert_text((282, 117), "nM", fontsize=8)
    page.insert_text((342, 117), "20.0", fontsize=8)
    # Row 2: Rtotss2
    page.insert_text((74, 132), "Rtotss2", fontsize=8)
    page.insert_text((202, 132), "1.42", fontsize=8)
    page.insert_text((282, 132), "nM", fontsize=8)
    page.insert_text((342, 132), "26.5", fontsize=8)

    pdf_path = tmp_path / "mager_lines.pdf"
    doc.save(str(pdf_path))
    doc.close()
    return pdf_path


@pytest.fixture
def mager_table_pdf_no_lines(tmp_path):
    """Mager 2005 Table I reproduction — NO rule lines (flat-text fallback scenario).

    Each cell is a separate text span at a distinct x position, matching how
    a real typeset PDF table looks when rule lines are absent.
    """
    import fitz

    doc = fitz.open()
    page = doc.new_page(width=612, height=792)

    # No drawn lines — simulates the Mager 2005 failure case where pdf_index
    # found 0 structured tables.  Individual tokens at different x positions
    # (as they appear in a typeset table even without rule lines).
    # Row 1: Rtotss1
    page.insert_text((74, 105), "Rtotss1", fontsize=8)
    page.insert_text((200, 105), "8.19", fontsize=8)
    page.insert_text((280, 105), "nM", fontsize=8)
    page.insert_text((340, 105), "20.0", fontsize=8)
    # Row 2: Rtotss2
    page.insert_text((74, 120), "Rtotss2", fontsize=8)
    page.insert_text((200, 120), "1.42", fontsize=8)
    page.insert_text((280, 120), "nM", fontsize=8)
    page.insert_text((340, 120), "26.5", fontsize=8)

    pdf_path = tmp_path / "mager_nolines.pdf"
    doc.save(str(pdf_path))
    doc.close()
    return pdf_path


class TestIndexPdf:
    """Unit tests for index_pdf (pymupdf fallback path)."""

    def test_returns_page_entries(self, sample_pdf):
        result = index_pdf(str(sample_pdf), use_marker=False)
        assert isinstance(result, list)
        assert len(result) >= 1
        assert "page" in result[0]
        assert "text" in result[0]
        assert "A PK Model" in result[0]["text"]

    def test_pages_are_numbered_from_1(self, sample_pdf):
        result = index_pdf(str(sample_pdf), use_marker=False)
        assert result[0]["page"] == 1


class TestBuildIndex:
    """Integration test: build_index writes index.json."""

    def test_writes_index_json(self, sample_pdf, tmp_path):
        out = tmp_path / "index.json"
        build_index(
            pdf_paths=[str(sample_pdf)],
            output_path=str(out),
            use_marker=False,
        )
        assert out.exists()
        data = json.loads(out.read_text())
        assert "test_paper.pdf" in data
        assert len(data["test_paper.pdf"]) >= 1


class TestCLI:
    """CLI interface tests."""

    def test_cli_produces_index(self, sample_pdf, tmp_path):
        out = tmp_path / "index.json"
        result = subprocess.run(
            [
                sys.executable, "-m", "tools.pdf_index",
                "--pdfs", str(sample_pdf),
                "--output", str(out),
                "--no-marker",
            ],
            capture_output=True,
            text=True,
            cwd=PLUGIN_ROOT,
        )
        assert result.returncode == 0, result.stderr
        assert out.exists()
        data = json.loads(out.read_text())
        assert len(data) == 1


class TestMager2005TableExtraction:
    """Prove Fix 1 against the exact Mager 2005 failure cases.

    Failure: pdf_index found 0 structured tables on the page containing
    Table I.  The flat-text fallback collapsed Rtotss1 (8.19 nM, CV 20.0%)
    and Rtotss2 (1.42 nM, CV 26.5%) — assigning Rtotss2's token to both rows.
    """

    def _find_row(self, rows, name_prefix):
        """Return the first row whose first cell starts with name_prefix."""
        for row in rows:
            if row and row[0] and str(row[0]).startswith(name_prefix):
                return row
        return None

    def test_structured_table_detected_with_rule_lines(self, mager_table_pdf_with_lines):
        """PDF with drawn rule lines → find_tables() returns >= 1 structured table."""
        import fitz
        doc = fitz.open(str(mager_table_pdf_with_lines))
        page = doc.pages().__next__()
        tables = _extract_tables_from_page(page)
        doc.close()
        assert len(tables) >= 1, "Expected at least one structured table on this page"
        assert tables[0]["source"] == "lines", "Should use find_tables (rule-line path)"

    def test_rtotss1_correct_with_rule_lines(self, mager_table_pdf_with_lines):
        """Rtotss1 row → 8.19 nM, CV 20.0% (not Rtotss2's values)."""
        import fitz
        doc = fitz.open(str(mager_table_pdf_with_lines))
        page = doc.pages().__next__()
        tables = _extract_tables_from_page(page)
        doc.close()
        all_rows = [row for t in tables for row in t["rows"]]
        row1 = self._find_row(all_rows, "Rtotss1")
        assert row1 is not None, "Rtotss1 row not found"
        assert "8.19" in str(row1), f"Rtotss1 value should be 8.19, got row: {row1}"
        assert "20.0" in str(row1), f"Rtotss1 CV should be 20.0, got row: {row1}"

    def test_rtotss2_correct_with_rule_lines(self, mager_table_pdf_with_lines):
        """Rtotss2 row → 1.42 nM, CV 26.5% (distinct from Rtotss1)."""
        import fitz
        doc = fitz.open(str(mager_table_pdf_with_lines))
        page = doc.pages().__next__()
        tables = _extract_tables_from_page(page)
        doc.close()
        all_rows = [row for t in tables for row in t["rows"]]
        row2 = self._find_row(all_rows, "Rtotss2")
        assert row2 is not None, "Rtotss2 row not found"
        assert "1.42" in str(row2), f"Rtotss2 value should be 1.42, got row: {row2}"
        assert "26.5" in str(row2), f"Rtotss2 CV should be 26.5, got row: {row2}"

    def test_rows_are_distinct_not_collapsed(self, mager_table_pdf_with_lines):
        """Rtotss1 and Rtotss2 must be different rows — not collapsed into one."""
        import fitz
        doc = fitz.open(str(mager_table_pdf_with_lines))
        page = doc.pages().__next__()
        tables = _extract_tables_from_page(page)
        doc.close()
        all_rows = [row for t in tables for row in t["rows"]]
        row1 = self._find_row(all_rows, "Rtotss1")
        row2 = self._find_row(all_rows, "Rtotss2")
        assert row1 is not None and row2 is not None
        assert row1 != row2, "Rows were collapsed — Rtotss1 and Rtotss2 should be distinct"
        # Critical: Rtotss1 must NOT contain Rtotss2's value
        assert "1.42" not in str(row1), (
            f"Rtotss1 row contains Rtotss2's value (1.42) — collapse bug still present: {row1}"
        )

    def test_y_cluster_fallback_recovers_distinct_rows(self, mager_table_pdf_no_lines):
        """No-lines PDF → y-cluster fallback still produces two separate rows."""
        import fitz
        doc = fitz.open(str(mager_table_pdf_no_lines))
        page = doc.pages().__next__()
        tables = _extract_tables_from_page(page)
        doc.close()
        assert len(tables) >= 1, "y-cluster fallback should detect table-like content"
        assert tables[0]["source"] == "y_cluster", "Should fall back to y_cluster path"
        all_rows = [row for t in tables for row in t["rows"]]
        # Both Rtotss1 and Rtotss2 must appear in different rows
        row1 = self._find_row(all_rows, "Rtotss1")
        row2 = self._find_row(all_rows, "Rtotss2")
        assert row1 is not None, "Rtotss1 not found in y-cluster fallback rows"
        assert row2 is not None, "Rtotss2 not found in y-cluster fallback rows"
        assert row1 != row2, "y-cluster fallback collapsed two rows — bug"
        assert "8.19" in str(row1), f"Rtotss1 should have value 8.19, got: {row1}"
        assert "1.42" in str(row2), f"Rtotss2 should have value 1.42, got: {row2}"


class TestXLSXReader:
    """XLSX files are indexed when openpyxl is available; skipped gracefully otherwise."""

    def _make_xlsx(self, tmp_path):
        """Create a minimal XLSX with two sheets for testing."""
        openpyxl = pytest.importorskip("openpyxl")
        wb = openpyxl.Workbook()
        ws1 = wb.active
        ws1.title = "Parameters"
        ws1.append(["Parameter", "Value", "Units"])
        ws1.append(["CL", "1.2", "L/h"])
        ws1.append(["V", "10", "L"])
        ws2 = wb.create_sheet("Equations")
        ws2.append(["dA/dt = -(CL/V)*A"])
        path = tmp_path / "supplement.xlsx"
        wb.save(path)
        return path

    def test_xlsx_file_produces_index_entries(self, tmp_path):
        from tools.pdf_index import build_index
        self._make_xlsx(tmp_path)
        result = build_index(
            pdf_paths=[str(tmp_path / "supplement.xlsx")],
            output_path=str(tmp_path / "index.json"),
        )
        assert "entries" in result
        xlsx_entries = [e for e in result["entries"] if e.get("file") == "supplement.xlsx"]
        assert len(xlsx_entries) >= 1, f"Expected XLSX entries; got {result['entries']}"

    def test_xlsx_sheet_text_contains_values(self, tmp_path):
        from tools.pdf_index import build_index
        self._make_xlsx(tmp_path)
        result = build_index(
            pdf_paths=[str(tmp_path / "supplement.xlsx")],
            output_path=str(tmp_path / "index.json"),
        )
        param_entries = [e for e in result["entries"]
                         if e.get("file") == "supplement.xlsx"
                         and e.get("sheet") == "Parameters"]
        assert len(param_entries) == 1
        text = param_entries[0]["text"]
        assert "CL" in text
        assert "1.2" in text

    def test_non_xlsx_files_unaffected(self, tmp_path):
        """Empty directory — should return empty entries, no crash."""
        from tools.pdf_index import build_index
        result = build_index(
            pdf_paths=[],
            output_path=str(tmp_path / "index.json"),
        )
        assert "entries" in result or isinstance(result, dict)

    def test_xlsx_row_numbers_prepended(self, tmp_path):
        """Each non-empty line must begin with its 1-based Excel row number."""
        openpyxl = pytest.importorskip("openpyxl")
        from tools.pdf_index import _read_xlsx

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Params"
        ws.append(["Parameter", "Value", "Units"])   # row 1
        ws.append(["CL", "1.2", "L/h"])              # row 2
        ws.append(["V", "10", "L"])                  # row 3
        path = tmp_path / "test_rows.xlsx"
        wb.save(path)

        entries = _read_xlsx(path)
        assert len(entries) == 1
        lines = entries[0]["text"].splitlines()
        # Each line must start with its Excel row number
        assert lines[0].startswith("1\t"), f"Row 1 expected, got: {lines[0]}"
        assert lines[1].startswith("2\t"), f"Row 2 expected, got: {lines[1]}"
        assert lines[2].startswith("3\t"), f"Row 3 expected, got: {lines[2]}"

    def test_xlsx_empty_rows_skipped_but_indices_preserved(self, tmp_path):
        """Empty rows are skipped; the next non-empty row carries its real index."""
        openpyxl = pytest.importorskip("openpyxl")
        from tools.pdf_index import _read_xlsx

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Params"
        ws.append(["Header"])          # row 1
        ws.append([None, None, None])  # row 2 — empty, skipped
        ws.append(["CL", "1.2"])       # row 3
        path = tmp_path / "test_gap.xlsx"
        wb.save(path)

        entries = _read_xlsx(path)
        lines = entries[0]["text"].splitlines()
        # Only rows 1 and 3 should appear (row 2 empty → skipped)
        assert len(lines) == 2
        assert lines[0].startswith("1\t")
        assert lines[1].startswith("3\t"), f"Expected row index 3, got: {lines[1]}"

    def test_xlsx_row_number_tab_separated_from_content(self, tmp_path):
        """Row number and first cell must be tab-separated, not concatenated."""
        openpyxl = pytest.importorskip("openpyxl")
        from tools.pdf_index import _read_xlsx

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["S95021_bioavailability", "0.5362", "dimensionless"])  # row 1
        path = tmp_path / "test_sep.xlsx"
        wb.save(path)

        entries = _read_xlsx(path)
        first_line = entries[0]["text"].splitlines()[0]
        parts = first_line.split("\t")
        assert parts[0] == "1", f"First field should be row number '1', got '{parts[0]}'"
        assert parts[1] == "S95021_bioavailability", f"Second field should be param name, got '{parts[1]}'"

