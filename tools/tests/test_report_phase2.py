"""Tests for Phase 2 report.py additions.

Covers:
- update_phase2_model_code: stores .cpp content in review data
- update_phase2_gate_result: stores gate result and encodes overlay PNGs
- update_phase2_digitized_summary: summarises digitized CSVs
- render: does not crash when phase2 data is present
"""

import json
from pathlib import Path

import pytest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from tools.report import (
    load_review_data,
    render,
    update_phase2_digitized_summary,
    update_phase2_gate_result,
    update_phase2_model_code,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def output_dir(tmp_path):
    """Output directory with an empty sidecar file."""
    (tmp_path / "_review_data.json").write_text("{}")
    return str(tmp_path)


@pytest.fixture()
def sample_cpp(tmp_path):
    """A minimal mrgsolve .cpp file."""
    cpp = tmp_path / "model.cpp"
    cpp.write_text("$PROB\nTest model\n\n$PARAM\nCL = 1.0\nV = 20.0\n")
    return str(cpp)


@pytest.fixture()
def overlay_dir(tmp_path):
    """Directory containing a tiny (non-valid) PNG for encoding tests."""
    od = tmp_path / "overlays"
    od.mkdir()
    # Minimal PNG header bytes — enough to test base64 encoding path
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"  # PNG signature
        + b"\x00" * 100        # placeholder data
    )
    (od / "test_overlay.png").write_bytes(png_bytes)
    return str(od)


@pytest.fixture()
def sample_gate_result(overlay_dir):
    """Gate result dict referencing one overlay PNG."""
    return {
        "gate": "PK",
        "status": "PASS",
        "tests": [
            {
                "name": "figure_overlay_anf_300mg",
                "status": "PASS",
                "metrics": {"aafe": 1.12, "threshold": 1.5},
                "figure_path": str(Path(overlay_dir) / "test_overlay.png"),
            }
        ],
        "summary": "1/1 PASS",
    }


@pytest.fixture()
def digitized_dir(tmp_path):
    """Directory with two curve labels across three data rows."""
    dd = tmp_path / "digitized_data"
    dd.mkdir()
    (dd / "fig2b_pk.csv").write_text(
        "curve_label,x,y\n"
        "anf_300mg,0,0\n"
        "anf_300mg,168,25.5\n"
        "anf_1000mg,0,0\n"
    )
    return str(dd)


# ---------------------------------------------------------------------------
# update_phase2_model_code
# ---------------------------------------------------------------------------

class TestPhase2ModelCode:
    def test_adds_cpp_to_review_data(self, output_dir, sample_cpp):
        update_phase2_model_code(output_dir, sample_cpp)
        data = load_review_data(output_dir)
        assert "phase2" in data
        assert "model_code" in data["phase2"]

    def test_cpp_content_stored(self, output_dir, sample_cpp):
        update_phase2_model_code(output_dir, sample_cpp)
        data = load_review_data(output_dir)
        assert "$PARAM" in data["phase2"]["model_code"]["cpp_content"]
        assert "CL = 1.0" in data["phase2"]["model_code"]["cpp_content"]

    def test_cpp_path_stored(self, output_dir, sample_cpp):
        update_phase2_model_code(output_dir, sample_cpp)
        data = load_review_data(output_dir)
        assert data["phase2"]["model_code"]["cpp_path"] == sample_cpp

    def test_overwrites_on_second_call(self, output_dir, tmp_path):
        cpp1 = tmp_path / "v1.cpp"
        cpp1.write_text("// version 1")
        cpp2 = tmp_path / "v2.cpp"
        cpp2.write_text("// version 2")
        update_phase2_model_code(output_dir, str(cpp1))
        update_phase2_model_code(output_dir, str(cpp2))
        data = load_review_data(output_dir)
        assert "version 2" in data["phase2"]["model_code"]["cpp_content"]


# ---------------------------------------------------------------------------
# update_phase2_gate_result
# ---------------------------------------------------------------------------

class TestPhase2GateResult:
    def test_adds_gate_to_review_data(self, output_dir, sample_gate_result, overlay_dir):
        update_phase2_gate_result(output_dir, sample_gate_result, overlay_dir)
        data = load_review_data(output_dir)
        assert "gate_PK" in data["phase2"]

    def test_gate_status_preserved(self, output_dir, sample_gate_result, overlay_dir):
        update_phase2_gate_result(output_dir, sample_gate_result, overlay_dir)
        data = load_review_data(output_dir)
        assert data["phase2"]["gate_PK"]["status"] == "PASS"

    def test_gate_summary_preserved(self, output_dir, sample_gate_result, overlay_dir):
        update_phase2_gate_result(output_dir, sample_gate_result, overlay_dir)
        data = load_review_data(output_dir)
        assert data["phase2"]["gate_PK"]["summary"] == "1/1 PASS"

    def test_encodes_overlay_png_as_data_uri(self, output_dir, sample_gate_result, overlay_dir):
        update_phase2_gate_result(output_dir, sample_gate_result, overlay_dir)
        data = load_review_data(output_dir)
        test = data["phase2"]["gate_PK"]["tests"][0]
        assert "figure_base64" in test
        assert test["figure_base64"].startswith("data:image/png;base64,")

    def test_missing_figure_path_skipped(self, output_dir):
        gate = {
            "gate": "PD",
            "status": "FAIL",
            "tests": [{"name": "t1", "status": "FAIL", "metrics": {}}],
            "summary": "0/1 PASS",
        }
        # Should not raise even though figure_path is absent
        update_phase2_gate_result(output_dir, gate, "")
        data = load_review_data(output_dir)
        assert data["phase2"]["gate_PD"]["status"] == "FAIL"
        assert "figure_base64" not in data["phase2"]["gate_PD"]["tests"][0]

    def test_nonexistent_figure_path_skipped(self, output_dir):
        gate = {
            "gate": "PK2",
            "status": "PASS",
            "tests": [{"name": "t1", "status": "PASS", "figure_path": "/nonexistent/path.png"}],
            "summary": "1/1 PASS",
        }
        update_phase2_gate_result(output_dir, gate, "")
        data = load_review_data(output_dir)
        assert "figure_base64" not in data["phase2"]["gate_PK2"]["tests"][0]

    def test_does_not_mutate_input_dict(self, output_dir, sample_gate_result, overlay_dir):
        original_tests = [dict(t) for t in sample_gate_result["tests"]]
        update_phase2_gate_result(output_dir, sample_gate_result, overlay_dir)
        # Caller's dict should be unchanged
        for orig, after in zip(original_tests, sample_gate_result["tests"]):
            assert set(orig.keys()) == set(after.keys())

    def test_multiple_gates_stored_independently(self, output_dir, overlay_dir):
        gate_pk = {"gate": "PK", "status": "PASS", "tests": [], "summary": "0/0 PASS"}
        gate_pd = {"gate": "PD", "status": "FAIL", "tests": [], "summary": "0/1 PASS"}
        update_phase2_gate_result(output_dir, gate_pk, overlay_dir)
        update_phase2_gate_result(output_dir, gate_pd, overlay_dir)
        data = load_review_data(output_dir)
        assert "gate_PK" in data["phase2"]
        assert "gate_PD" in data["phase2"]
        assert data["phase2"]["gate_PK"]["status"] == "PASS"
        assert data["phase2"]["gate_PD"]["status"] == "FAIL"


# ---------------------------------------------------------------------------
# update_phase2_digitized_summary
# ---------------------------------------------------------------------------

class TestPhase2DigitizedSummary:
    def test_summarises_csv_files(self, output_dir, digitized_dir):
        update_phase2_digitized_summary(output_dir, digitized_dir)
        data = load_review_data(output_dir)
        summary = data["phase2"]["digitized_summary"]
        assert len(summary) == 1

    def test_correct_filename(self, output_dir, digitized_dir):
        update_phase2_digitized_summary(output_dir, digitized_dir)
        data = load_review_data(output_dir)
        assert data["phase2"]["digitized_summary"][0]["file"] == "fig2b_pk.csv"

    def test_correct_curve_count(self, output_dir, digitized_dir):
        update_phase2_digitized_summary(output_dir, digitized_dir)
        data = load_review_data(output_dir)
        assert data["phase2"]["digitized_summary"][0]["n_curves"] == 2

    def test_correct_point_count(self, output_dir, digitized_dir):
        update_phase2_digitized_summary(output_dir, digitized_dir)
        data = load_review_data(output_dir)
        assert data["phase2"]["digitized_summary"][0]["n_points"] == 3

    def test_curve_labels_listed(self, output_dir, digitized_dir):
        update_phase2_digitized_summary(output_dir, digitized_dir)
        data = load_review_data(output_dir)
        curves = data["phase2"]["digitized_summary"][0]["curves"]
        assert "anf_300mg" in curves
        assert "anf_1000mg" in curves

    def test_multiple_files(self, output_dir, tmp_path):
        dd = tmp_path / "dig2"
        dd.mkdir()
        (dd / "alpha.csv").write_text("curve_label,x,y\ncurve_a,0,1\n")
        (dd / "beta.csv").write_text("curve_label,x,y\ncurve_b,0,2\ncurve_c,1,3\n")
        update_phase2_digitized_summary(output_dir, str(dd))
        data = load_review_data(output_dir)
        summary = data["phase2"]["digitized_summary"]
        assert len(summary) == 2
        filenames = [s["file"] for s in summary]
        assert "alpha.csv" in filenames
        assert "beta.csv" in filenames

    def test_empty_directory(self, output_dir, tmp_path):
        empty = tmp_path / "empty_dig"
        empty.mkdir()
        update_phase2_digitized_summary(output_dir, str(empty))
        data = load_review_data(output_dir)
        assert data["phase2"]["digitized_summary"] == []


# ---------------------------------------------------------------------------
# render — smoke test with phase2 data
# ---------------------------------------------------------------------------

class TestRenderWithPhase2:
    def test_render_does_not_crash_with_all_phase2_data(
        self, output_dir, sample_cpp, sample_gate_result, digitized_dir, overlay_dir
    ):
        update_phase2_model_code(output_dir, sample_cpp)
        update_phase2_gate_result(output_dir, sample_gate_result, overlay_dir)
        update_phase2_digitized_summary(output_dir, digitized_dir)
        html_path = render(output_dir, open_viewer=False)
        assert Path(html_path).exists()
        html = Path(html_path).read_text(encoding="utf-8")
        assert "Phase 2" in html

    def test_render_does_not_crash_with_empty_sidecar(self, output_dir):
        html_path = render(output_dir, open_viewer=False)
        assert Path(html_path).exists()
