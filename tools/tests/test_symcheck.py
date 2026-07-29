"""Tests for symcheck.py — SymPy free-symbol audit."""
import subprocess
import sys
from pathlib import Path

import pytest

import pathlib
# Repo root derived from this file. Was a hardcoded Linux path from a
# different machine, so every CLI test raised NotADirectoryError and had
# never run on this host -- which is how `unitcheck --artifact` stayed
# broken for months with a green-looking suite.
PLUGIN_ROOT = str(pathlib.Path(__file__).resolve().parents[2])

from tools.symcheck import check_free_symbols


class TestCheckFreeSymbols:
    """Unit tests for check_free_symbols."""

    def test_all_symbols_resolved(self):
        result = check_free_symbols(
            rhs="-CL/V_central * A_central + ka*A_depot",
            known_states=["A_central", "A_depot"],
            known_params=["CL", "V_central", "ka"],
        )
        assert result["pass"] is True
        assert result["unresolved"] == []

    def test_unresolved_symbol_detected(self):
        result = check_free_symbols(
            rhs="-CL/V_central * A_central + ka*A_depot + k_deg*R",
            known_states=["A_central", "A_depot"],
            known_params=["CL", "V_central", "ka"],
        )
        assert result["pass"] is False
        assert "k_deg" in result["unresolved"]
        assert "R" in result["unresolved"]

    def test_numeric_constants_not_flagged(self):
        result = check_free_symbols(
            rhs="-2*CL/V * A",
            known_states=["A"],
            known_params=["CL", "V"],
        )
        assert result["pass"] is True

    def test_empty_rhs_raises(self):
        with pytest.raises(ValueError):
            check_free_symbols(
                rhs="",
                known_states=["A"],
                known_params=["CL"],
            )

    def test_python_math_functions_not_flagged(self):
        """Common math functions (exp, log, sin) should not be flagged."""
        result = check_free_symbols(
            rhs="k * exp(-k_el * t)",
            known_states=[],
            known_params=["k", "k_el", "t"],
        )
        assert result["pass"] is True

    def test_returns_all_free_symbols(self):
        result = check_free_symbols(
            rhs="A + B + C",
            known_states=["A"],
            known_params=["B"],
        )
        assert result["pass"] is False
        assert "C" in result["unresolved"]
        assert "all_symbols" in result
        assert set(result["all_symbols"]) == {"A", "B", "C"}


class TestCLI:
    """CLI interface tests."""

    def test_cli_pass(self):
        result = subprocess.run(
            [
                sys.executable, "-m", "tools.symcheck",
                "--rhs", "-CL/V * A",
                "--states", "A",
                "--params", "CL", "V",
            ],
            capture_output=True,
            text=True,
            cwd=PLUGIN_ROOT,
        )
        assert result.returncode == 0
        assert "PASS" in result.stdout

    def test_cli_fail(self):
        result = subprocess.run(
            [
                sys.executable, "-m", "tools.symcheck",
                "--rhs", "-CL/V * A + mystery",
                "--states", "A",
                "--params", "CL", "V",
            ],
            capture_output=True,
            text=True,
            cwd=PLUGIN_ROOT,
        )
        assert result.returncode == 1
        assert "mystery" in result.stdout or "mystery" in result.stderr
