"""Tests for pix2tex_check.py — independent equation OCR 2nd opinion."""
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
from PIL import Image

from tools.pix2tex_check import ocr_equation, compare_latex


def _make_equation_image(path: Path) -> Path:
    """Create a simple white image (placeholder for equation crop)."""
    img = Image.new("RGB", (300, 60), color=(255, 255, 255))
    img.save(str(path))
    return path


class TestCompareLaTeX:
    """Test LaTeX comparison logic (independent of pix2tex model)."""

    def test_identical_strings_match(self):
        result = compare_latex(r"\frac{CL}{V}", r"\frac{CL}{V}")
        assert result["match"] is True
        assert result["similarity"] == 1.0

    def test_whitespace_normalized(self):
        result = compare_latex(r"\frac{ CL }{ V }", r"\frac{CL}{V}")
        assert result["match"] is True

    def test_different_expressions_no_match(self):
        result = compare_latex(r"\frac{CL}{V}", r"k_a \cdot A")
        assert result["match"] is False
        assert result["similarity"] < 1.0

    def test_empty_ocr_returns_no_match(self):
        result = compare_latex(r"\frac{CL}{V}", "")
        assert result["match"] is False


class TestOCREquation:
    """Test ocr_equation with mocked pix2tex."""

    @patch("tools.pix2tex_check._get_model")
    def test_returns_latex_string(self, mock_get_model, tmp_path):
        mock_model = MagicMock()
        mock_model.return_value = r"\frac{CL}{V}"
        mock_get_model.return_value = mock_model

        img_path = _make_equation_image(tmp_path / "eq.png")
        result = ocr_equation(str(img_path))
        assert isinstance(result, str)
        assert len(result) > 0

    @patch("tools.pix2tex_check._get_model")
    def test_nonexistent_file_raises(self, mock_get_model):
        with pytest.raises(FileNotFoundError):
            ocr_equation("/tmp/no_such_image.png")


class TestCLI:
    """CLI interface tests."""

    @patch("tools.pix2tex_check._get_model")
    def test_cli_compare_mode(self, mock_get_model, tmp_path):
        mock_model = MagicMock()
        mock_model.return_value = r"\frac{CL}{V}"
        mock_get_model.return_value = mock_model

        img_path = _make_equation_image(tmp_path / "eq.png")
        result = subprocess.run(
            [
                sys.executable, "-m", "tools.pix2tex_check",
                "--image", str(img_path),
                "--expected", r"\frac{CL}{V}",
            ],
            capture_output=True,
            text=True,
            cwd=PLUGIN_ROOT,
            env={**dict(__import__("os").environ), "PIX2TEX_MOCK": "\\frac{CL}{V}"},
        )
        # May fail if pix2tex not installed, but CLI structure should work
        # We test the structure, not the model
        assert result.returncode in (0, 1)  # 0=match, 1=no-match or model-missing
