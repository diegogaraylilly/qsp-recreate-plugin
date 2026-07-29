"""Tests for xlsx_verify.py — post-extraction XLSX provenance validator."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import os
import pathlib

import pathlib
# Repo root derived from this file. Was a hardcoded Linux path from a
# different machine, so every CLI test raised NotADirectoryError and had
# never run on this host -- which is how `unitcheck --artifact` stayed
# broken for months with a green-looking suite.
PLUGIN_ROOT = str(pathlib.Path(__file__).resolve().parents[2])

PY = sys.executable
TOOL = str(Path(__file__).resolve().parents[2] / "tools" / "xlsx_verify.py")


@pytest.fixture
def sample_xlsx(tmp_path):
    """Create a minimal XLSX for provenance testing."""
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Parameters"
    # Row 1: header
    ws.append(["Parameter", "Value", "Units"])
    # Row 2
    ws.append(["S95021_k21", "0.014133005", "1/hr"])
    # Row 3
    ws.append(["S95021_central_clearance_rate", "0.009705033", "1/hr"])
    # Row 4: intentionally empty (simulates gap)
    ws.append([None, None, None])
    # Row 5
    ws.append(["S95021_bioavailability", "0.5362", "dimensionless"])
    path = tmp_path / "supplement.xlsx"
    wb.save(path)
    return path


def _run(args: list[str], cwd: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "tools/xlsx_verify.py"] + args,
        capture_output=True,
        text=True,
        cwd=cwd,
    )


PLUGIN_DIR = PLUGIN_ROOT


class TestXlsxVerify:
    def test_pass_value_at_correct_row(self, sample_xlsx):
        result = _run(
            ["--file", str(sample_xlsx), "--claim", "2,0.014133005"],
            cwd=PLUGIN_DIR,
        )
        assert result.returncode == 0, result.stderr
        assert "PASS" in result.stdout
        assert "2" in result.stdout

    def test_fail_value_not_in_row(self, sample_xlsx):
        """Row 2 exists but does not contain '0.5362' (that is row 5)."""
        result = _run(
            ["--file", str(sample_xlsx), "--claim", "2,0.5362"],
            cwd=PLUGIN_DIR,
        )
        assert result.returncode == 1
        assert "FAIL" in result.stdout

    def test_row_missing_beyond_bounds(self, sample_xlsx):
        result = _run(
            ["--file", str(sample_xlsx), "--claim", "999,anything"],
            cwd=PLUGIN_DIR,
        )
        assert result.returncode == 1
        assert "ROW_MISSING" in result.stdout

    def test_multiple_claims_all_pass(self, sample_xlsx):
        result = _run(
            [
                "--file", str(sample_xlsx),
                "--claim", "2,S95021_k21",
                "--claim", "5,0.5362",
                "--claim", "1,Parameter",
            ],
            cwd=PLUGIN_DIR,
        )
        assert result.returncode == 0, result.stderr
        lines = [l for l in result.stdout.splitlines() if l.strip()]
        assert len(lines) == 3
        assert all(l.startswith("PASS") for l in lines)

    def test_mixed_pass_fail(self, sample_xlsx):
        """One correct claim + one wrong row → exit 1, one PASS one FAIL."""
        result = _run(
            [
                "--file", str(sample_xlsx),
                "--claim", "5,0.5362",       # correct
                "--claim", "5,0.014133005",  # wrong: 0.014 is row 2
            ],
            cwd=PLUGIN_DIR,
        )
        assert result.returncode == 1
        lines = [l for l in result.stdout.splitlines() if l.strip()]
        assert len(lines) == 2
        assert lines[0].startswith("PASS")
        assert lines[1].startswith("FAIL")

    def test_value_substring_match(self, sample_xlsx):
        """Value matching is substring-based — partial value string should PASS."""
        result = _run(
            ["--file", str(sample_xlsx), "--claim", "3,0.009705"],
            cwd=PLUGIN_DIR,
        )
        assert result.returncode == 0
        assert "PASS" in result.stdout

    def test_missing_file_exits_nonzero(self, tmp_path):
        result = _run(
            ["--file", str(tmp_path / "nonexistent.xlsx"), "--claim", "1,x"],
            cwd=PLUGIN_DIR,
        )
        assert result.returncode != 0


def test_sheet_arg_targets_named_sheet(tmp_path):
    """--sheet targets a non-active sheet; without it, the active sheet is used (unchanged default)."""
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook(); wb.active.title = "first"; wb.active.append(["a", "1"])
    ws2 = wb.create_sheet("second"); ws2.append(["k1", "0.5"])
    p = tmp_path / "m.xlsx"; wb.save(p)
    ok = subprocess.run([PY, TOOL, "--file", str(p), "--sheet", "second", "--claim", "1,0.5"], capture_output=True, text=True)
    assert ok.returncode == 0 and "PASS" in ok.stdout
    bad = subprocess.run([PY, TOOL, "--file", str(p), "--claim", "1,0.5"], capture_output=True, text=True)
    assert bad.returncode == 1  # active sheet 'first' row 1 has no 0.5
