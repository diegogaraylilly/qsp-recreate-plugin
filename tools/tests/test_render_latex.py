"""Tests for render_latex.py — LaTeX to PNG via matplotlib mathtext."""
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
from PIL import Image

from tools.render_latex import render_latex


class TestRenderLatex:
    """Unit tests for render_latex function."""

    def test_produces_png_file(self, tmp_path):
        out = tmp_path / "eq.png"
        render_latex(r"\frac{CL}{V_c} \cdot A_c", str(out))
        assert out.exists()
        img = Image.open(out)
        assert img.format == "PNG"
        assert img.width > 0 and img.height > 0

    def test_simple_expression(self, tmp_path):
        out = tmp_path / "simple.png"
        render_latex(r"k_a \cdot A_{depot}", str(out))
        assert out.exists()
        img = Image.open(out)
        # Should produce a reasonably-sized image
        assert img.width >= 20
        assert img.height >= 10

    def test_empty_latex_raises(self):
        with pytest.raises(ValueError):
            render_latex("", "/tmp/never.png")

    def test_whitespace_latex_raises(self):
        with pytest.raises(ValueError):
            render_latex("   ", "/tmp/never.png")

    def test_dpi_parameter(self, tmp_path):
        out_lo = tmp_path / "lo.png"
        out_hi = tmp_path / "hi.png"
        render_latex(r"x^2", str(out_lo), dpi=72)
        render_latex(r"x^2", str(out_hi), dpi=300)
        img_lo = Image.open(out_lo)
        img_hi = Image.open(out_hi)
        assert img_hi.width > img_lo.width


class TestCLI:
    """CLI interface tests."""

    def test_cli_renders_png(self, tmp_path):
        out = tmp_path / "cli_eq.png"
        result = subprocess.run(
            [
                sys.executable, "-m", "tools.render_latex",
                "--latex", r"\frac{dA}{dt} = -k \cdot A",
                "--output", str(out),
            ],
            capture_output=True,
            text=True,
            cwd=PLUGIN_ROOT,
        )
        assert result.returncode == 0, result.stderr
        assert out.exists()
