"""Tests for tools/merge_index_partials.py"""

import json
import pytest
from pathlib import Path

from tools.merge_index_partials import merge


def _manifest(tmp_path, agent_id, source_file, partials):
    data = {"agent_id": agent_id, "source_file": source_file, "partials": partials}
    p = tmp_path / f"index_{source_file.replace('.', '_')}_{agent_id}_manifest.json"
    p.write_text(json.dumps(data))
    return p


def _partial_pdf(tmp_path, name, seq, pages, corrections=None, coverage_extra=None):
    cov = {
        "equations_found": sum(len(pg.get("equations", [])) for pg in pages),
        "parameter_table_rows_found": sum(len(pg.get("tables", [])) for pg in pages),
        "figures_found": sum(len(pg.get("figures", [])) for pg in pages),
        "cove_questions_answered": len(pages),
        "corrections_made": len(corrections or []),
    }
    if coverage_extra:
        cov.update(coverage_extra)
    data = {
        "_partial_seq": seq,
        "pages": pages,
        "cove_corrections": corrections or [],
        "coverage": cov,
    }
    p = tmp_path / name
    p.write_text(json.dumps(data))
    return p


def _partial_xlsx(tmp_path, name, seq, rows, section_type="supplementary_parameters"):
    data = {
        "_partial_seq": seq,
        "rows": rows,
        "section_type": section_type,
        "cove_corrections": [],
        "coverage": {
            "total_rows_read": len(rows),
            "cove_questions_answered": len(rows),
            "corrections_made": 0,
        },
        "verified": True,
    }
    p = tmp_path / name
    p.write_text(json.dumps(data))
    return p


class TestMergeIndexPartialsPDF:
    def test_merges_pages_in_order(self, tmp_path):
        _partial_pdf(tmp_path, "p001.json", 1, [{"page": 1, "section_type": "methods", "equations": [], "tables": [], "figures": []}])
        _partial_pdf(tmp_path, "p002.json", 2, [{"page": 2, "section_type": "results", "equations": [], "tables": [], "figures": []}])
        _partial_pdf(tmp_path, "p003.json", 3, [{"page": 3, "section_type": "discussion", "equations": [], "tables": [], "figures": []}])
        manifest = _manifest(tmp_path, 1, "main.pdf", ["p001.json", "p002.json", "p003.json"])
        out = tmp_path / "index_main_pdf_1.json"

        merge(manifest, out)

        result = json.loads(out.read_text())
        assert result["agent_id"] == 1
        assert result["source_file"] == "main.pdf"
        assert [p["page"] for p in result["pages"]] == [1, 2, 3]
        assert result["coverage"]["total_pages_read"] == 3

    def test_accumulates_equation_and_figure_counts(self, tmp_path):
        eq = {"state": "X", "rhs_text": "kin - kout*X", "equation_label": "Eq1", "verified": True}
        fig = {"label": "Fig1", "caption": "PK", "figure_type": "pk_timecourse", "verified": True}
        _partial_pdf(tmp_path, "p001.json", 1, [{"page": 1, "section_type": "methods", "equations": [eq], "tables": [], "figures": [fig]}])
        _partial_pdf(tmp_path, "p002.json", 2, [{"page": 2, "section_type": "methods", "equations": [eq, eq], "tables": [], "figures": []}])
        manifest = _manifest(tmp_path, 2, "main.pdf", ["p001.json", "p002.json"])
        out = tmp_path / "index_main_pdf_2.json"

        merge(manifest, out)

        result = json.loads(out.read_text())
        assert result["coverage"]["equations_found"] == 3
        assert result["coverage"]["figures_found"] == 1

    def test_collects_cove_corrections(self, tmp_path):
        _partial_pdf(tmp_path, "p001.json", 1, [{"page": 1, "section_type": "methods", "equations": [], "tables": [], "figures": []}], corrections=["Fixed eq on p1"])
        _partial_pdf(tmp_path, "p002.json", 2, [{"page": 2, "section_type": "results", "equations": [], "tables": [], "figures": []}], corrections=["Fixed fig on p2"])
        manifest = _manifest(tmp_path, 1, "main.pdf", ["p001.json", "p002.json"])
        out = tmp_path / "merged.json"

        merge(manifest, out)

        result = json.loads(out.read_text())
        assert result["cove_corrections"] == ["Fixed eq on p1", "Fixed fig on p2"]

    def test_deletes_partials_and_manifest_on_success(self, tmp_path):
        p1 = _partial_pdf(tmp_path, "p001.json", 1, [{"page": 1, "section_type": "methods", "equations": [], "tables": [], "figures": []}])
        manifest = _manifest(tmp_path, 1, "main.pdf", ["p001.json"])
        out = tmp_path / "merged.json"

        merge(manifest, out)

        assert not p1.exists(), "partial should be deleted after success"
        assert not manifest.exists(), "manifest should be deleted after success"
        assert out.exists(), "output should exist"

    def test_missing_partial_raises_and_leaves_files_intact(self, tmp_path):
        p1 = _partial_pdf(tmp_path, "p001.json", 1, [{"page": 1, "section_type": "methods", "equations": [], "tables": [], "figures": []}])
        manifest = _manifest(tmp_path, 1, "main.pdf", ["p001.json", "p002_missing.json"])
        out = tmp_path / "merged.json"

        with pytest.raises(FileNotFoundError, match="p002_missing"):
            merge(manifest, out)

        assert p1.exists(), "existing partial must not be deleted when merge fails"
        assert manifest.exists(), "manifest must not be deleted when merge fails"
        assert not out.exists(), "output must not be written when merge fails"


class TestMergeIndexPartialsXLSX:
    def test_merges_rows_from_chunks(self, tmp_path):
        rows_a = [["param_a", "1.0", "1/h", "desc", "Ref"], ["param_b", "2.0", "L", "desc", "Ref"]]
        rows_b = [["param_c", "3.0", "nmol/L", "desc", "Ref"]]
        _partial_xlsx(tmp_path, "chunk1.json", 1, rows_a)
        _partial_xlsx(tmp_path, "chunk2.json", 2, rows_b)
        manifest = _manifest(tmp_path, 3, "mmc3.xlsx__Parameters.json", ["chunk1.json", "chunk2.json"])
        out = tmp_path / "index_mmc3_3.json"

        merge(manifest, out)

        result = json.loads(out.read_text())
        assert len(result["rows"]) == 3
        assert result["coverage"]["parameter_rows_found"] == 3
        assert result["coverage"]["total_rows_read"] == 3
        assert result["verified"] is True

    def test_deletes_partials_on_success(self, tmp_path):
        c1 = _partial_xlsx(tmp_path, "chunk1.json", 1, [["x", "1", "h", "", ""]])
        manifest = _manifest(tmp_path, 1, "mmc3.xlsx__Params.json", ["chunk1.json"])
        out = tmp_path / "merged.json"

        merge(manifest, out)

        assert not c1.exists()
        assert not manifest.exists()


class TestMergeIndexPartialsCLI:
    def test_cli_success(self, tmp_path):
        import subprocess, sys
        _partial_pdf(tmp_path, "p001.json", 1, [{"page": 1, "section_type": "methods", "equations": [], "tables": [], "figures": []}])
        manifest = _manifest(tmp_path, 1, "paper.pdf", ["p001.json"])
        out = tmp_path / "out.json"

        result = subprocess.run(
            [sys.executable, "tools/merge_index_partials.py",
             "--manifest", str(manifest), "--output", str(out)],
            capture_output=True, text=True,
            cwd=Path(__file__).parent.parent.parent,
        )
        assert result.returncode == 0
        assert out.exists()

    def test_cli_missing_manifest(self, tmp_path):
        import subprocess, sys
        out = tmp_path / "out.json"
        result = subprocess.run(
            [sys.executable, "tools/merge_index_partials.py",
             "--manifest", str(tmp_path / "no_such_manifest.json"),
             "--output", str(out)],
            capture_output=True, text=True,
            cwd=Path(__file__).parent.parent.parent,
        )
        assert result.returncode == 1
        assert "ERROR" in result.stderr
