"""Tests for pdf_crop.py — PDF bbox rasterizer."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pdf_crop import extract_region


def _make_minimal_pdf(tmp_path: Path) -> Path:
    """Create a single-page PDF with a text block using pymupdf."""
    import fitz
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 100), "dA/dt = -k * A", fontsize=12)
    out = tmp_path / "test.pdf"
    doc.save(str(out))
    doc.close()
    return out


def test_extract_region_produces_png(tmp_path):
    """extract_region writes a PNG and returns the path."""
    pdf_path = _make_minimal_pdf(tmp_path)
    out_png = str(tmp_path / "crop.png")

    result_path = extract_region(
        pdf_path=str(pdf_path),
        page_num=0,
        bbox=[50, 80, 300, 130],
        output_png=out_png,
        dpi=72,
    )
    assert result_path == out_png
    assert Path(out_png).exists()
    assert Path(out_png).stat().st_size > 100  # non-empty image


def test_extract_region_wrong_page_raises(tmp_path):
    """Page out of range raises ValueError."""
    pdf_path = _make_minimal_pdf(tmp_path)
    with pytest.raises(ValueError, match="page"):
        extract_region(str(pdf_path), page_num=99, bbox=[0, 0, 100, 100],
                       output_png=str(tmp_path / "out.png"))


def test_extract_region_missing_pdf():
    """Non-existent PDF raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        extract_region("/nonexistent/file.pdf", page_num=0,
                       bbox=[0, 0, 100, 100], output_png="/tmp/out.png")


def test_cli_produces_json(tmp_path):
    """CLI writes PNG and prints JSON status."""
    pdf_path = _make_minimal_pdf(tmp_path)
    out_png = str(tmp_path / "cli_crop.png")

    result = subprocess.run(
        [sys.executable, "pdf_crop.py",
         "--pdf", str(pdf_path),
         "--page", "0",
         "--bbox", "50,80,300,130",
         "--output", out_png,
         "--dpi", "72"],
        capture_output=True, text=True,
        cwd=str(Path(__file__).resolve().parent.parent),
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["status"] == "ok"
    assert Path(data["path"]).exists()


def test_cli_bad_pdf_returns_error_json(tmp_path):
    """CLI with bad PDF path returns error JSON, exit 1."""
    out_png = str(tmp_path / "out.png")
    result = subprocess.run(
        [sys.executable, "pdf_crop.py",
         "--pdf", "/nonexistent/file.pdf",
         "--page", "0",
         "--bbox", "0,0,100,100",
         "--output", out_png],
        capture_output=True, text=True,
        cwd=str(Path(__file__).resolve().parent.parent),
    )
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "error"


def test_full_page_render_when_bbox_none(tmp_path):
    """A full-page render (bbox=None) produces a larger PNG than a small clip."""
    import fitz
    pdf = tmp_path / "t.pdf"
    doc = fitz.open()
    page = doc.new_page()  # default US-letter, 612x792 pt
    page.insert_text((72, 72), "PAGE 0 with a dose-ranging figure legend")
    doc.save(str(pdf))
    doc.close()

    full = tmp_path / "full.png"
    extract_region(str(pdf), 0, bbox=None, output_png=str(full), dpi=72)
    clip = tmp_path / "clip.png"
    extract_region(str(pdf), 0, bbox=[0, 0, 100, 100], output_png=str(clip), dpi=72)

    assert full.is_file() and clip.is_file()
    assert full.stat().st_size > clip.stat().st_size > 0   # full page > 100x100 clip


def test_missing_output_raises(tmp_path):
    """Missing output_png raises ValueError."""
    import fitz
    pdf = tmp_path / "t.pdf"
    doc = fitz.open()
    doc.new_page()
    doc.save(str(pdf))
    doc.close()
    with pytest.raises(ValueError):
        extract_region(str(pdf), 0, bbox=None, output_png=None)
