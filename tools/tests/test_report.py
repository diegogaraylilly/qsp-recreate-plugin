"""Tests for report.py — shared HTML writer."""
import json
import re
from pathlib import Path

import pytest

from tools.report import update_section, render, load_review_data


@pytest.fixture
def tmp_output(tmp_path):
    return str(tmp_path)


def test_update_section_creates_sidecar(tmp_output):
    update_section(tmp_output, "phase1", "odes", [{"state": "A", "rhs": "-k*A"}])
    sidecar = Path(tmp_output) / "_review_data.json"
    assert sidecar.exists()
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    assert data["phase1"]["odes"][0]["state"] == "A"


def test_update_section_upserts(tmp_output):
    update_section(tmp_output, "phase1", "odes", [{"state": "A"}])
    update_section(tmp_output, "phase1", "parameters", [{"name": "CL"}])
    data = load_review_data(tmp_output)
    assert "odes" in data["phase1"]
    assert "parameters" in data["phase1"]


def test_update_section_overwrites_key(tmp_output):
    update_section(tmp_output, "phase1", "odes", [{"state": "A"}])
    update_section(tmp_output, "phase1", "odes", [{"state": "B"}])
    data = load_review_data(tmp_output)
    assert data["phase1"]["odes"][0]["state"] == "B"


def test_render_creates_html(tmp_output):
    update_section(tmp_output, "meta", "info", {"paper_title": "Test Paper", "doi": "10.1/test"})
    render(tmp_output)
    html_path = Path(tmp_output) / "review.html"
    assert html_path.exists()


def test_render_is_self_contained(tmp_output):
    update_section(tmp_output, "meta", "info", {"paper_title": "Test", "doi": "x"})
    render(tmp_output)
    html = (Path(tmp_output) / "review.html").read_text(encoding="utf-8")
    assert '<script src=' not in html
    assert '<link rel="stylesheet" href=' not in html


def test_render_embeds_json(tmp_output):
    update_section(tmp_output, "phase1", "gaps", [{"field": "ka", "reason": "missing"}])
    render(tmp_output)
    html = (Path(tmp_output) / "review.html").read_text(encoding="utf-8")
    assert "ka" in html


def test_render_output_path_override(tmp_output):
    update_section(tmp_output, "meta", "info", {"paper_title": "T", "doi": "x"})
    out = str(Path(tmp_output) / "custom_name.html")
    render(tmp_output, output_path=out)
    assert Path(out).exists()


def test_load_review_data_missing_returns_empty(tmp_output):
    data = load_review_data(tmp_output)
    assert data == {}
