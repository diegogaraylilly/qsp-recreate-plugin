"""Tests for schema.py — pydantic models for model_artifact.yaml."""
import pytest
import yaml

import pathlib
# Repo root derived from this file. Was a hardcoded Linux path from a
# different machine, so every CLI test raised NotADirectoryError and had
# never run on this host -- which is how `unitcheck --artifact` stayed
# broken for months with a green-looking suite.
PLUGIN_ROOT = str(pathlib.Path(__file__).resolve().parents[2])
from pathlib import Path

from tools.schema import (
    ModelArtifact,
    Meta,
    State,
    Param,
    ODE,
    Observable,
    DosingEntry,
    Gap,
    OutputConstraint,
    ModelContext,
    ProvenanceSummary,
    Source,
)


# --- Fixture: minimal valid artifact ---

def _minimal_artifact_dict():
    return {
        "meta": {
            "paper_title": "A PK Model",
            "doi": "10.1234/test",
            "model_name": "pk_2cmt",
            "extraction_date": "2026-06-10",
            "pdf_files": ["paper.pdf"],
        },
        "states": [
            {
                "name": "A_central",
                "initial": 0.0,
                "units": "ug",
                "source": {"file": "paper.pdf", "page": 4, "equation": 2},
            }
        ],
        "params": [
            {
                "name": "CL",
                "value": 1.2,
                "units": "L/h",
                "source": {"file": "paper.pdf", "table": 1, "row": "Clearance"},
                "confidence": "high",
            }
        ],
        "ode": [
            {
                "state": "A_central",
                "rhs": "-CL/V_central * A_central",
                "latex": r"-\frac{CL}{V_c} A_c",
                "source": {"file": "paper.pdf", "page": 4, "equation": 2},
            }
        ],
        "observables": [
            {
                "name": "Cp",
                "expr": "A_central / V_central",
                "units": "ug/L",
                "source": {"file": "paper.pdf", "page": 4, "paragraph": 3},
            }
        ],
        "dosing": [
            {
                "compartment": "A_depot",
                "amt": 100.0,
                "units": "mg",
                "route": "PO",
                "schedule": "single dose",
                "source": {"file": "paper.pdf", "section": "Methods"},
            }
        ],
        "gaps": [
            {
                "field": "ka",
                "reason": "Absorption mentioned but rate not specified",
                "suggested_action": "ask user",
            }
        ],
        "provenance_summary": {
            "total_params": 1,
            "high_confidence": 1,
            "med_confidence": 0,
            "low_confidence": 0,
            "round_trip_verified": 1,
        },
    }


class TestModelArtifactValid:
    """Valid artifact passes validation."""

    def test_full_artifact_parses(self):
        data = _minimal_artifact_dict()
        artifact = ModelArtifact(**data)
        assert artifact.meta.paper_title == "A PK Model"
        assert len(artifact.states) == 1
        assert len(artifact.params) == 1
        assert len(artifact.ode) == 1
        assert len(artifact.observables) == 1
        assert len(artifact.dosing) == 1
        assert len(artifact.gaps) == 1

    def test_roundtrip_yaml(self, tmp_path):
        data = _minimal_artifact_dict()
        artifact = ModelArtifact(**data)
        out_path = tmp_path / "artifact.yaml"
        out_path.write_text(yaml.dump(artifact.model_dump(mode="json"), sort_keys=False))
        reloaded = yaml.safe_load(out_path.read_text())
        artifact2 = ModelArtifact(**reloaded)
        assert artifact2.meta.doi == artifact.meta.doi

    def test_source_flexible_fields(self):
        """Source allows any combination of locator fields."""
        s = Source(file="paper.pdf", page=1)
        assert s.file == "paper.pdf"
        s2 = Source(file="supp.pdf", table=2, row="CL")
        assert s2.table == 2


class TestModelArtifactValidation:
    """Validation rules reject bad data."""

    def test_param_missing_source_rejected(self):
        data = _minimal_artifact_dict()
        data["params"][0].pop("source")
        with pytest.raises(Exception):
            ModelArtifact(**data)

    def test_param_missing_units_rejected(self):
        data = _minimal_artifact_dict()
        data["params"][0].pop("units")
        with pytest.raises(Exception):
            ModelArtifact(**data)

    def test_param_missing_confidence_rejected(self):
        data = _minimal_artifact_dict()
        data["params"][0].pop("confidence")
        with pytest.raises(Exception):
            ModelArtifact(**data)

    def test_ode_empty_rhs_rejected(self):
        data = _minimal_artifact_dict()
        data["ode"][0]["rhs"] = ""
        with pytest.raises(Exception):
            ModelArtifact(**data)

    def test_ode_whitespace_rhs_rejected(self):
        data = _minimal_artifact_dict()
        data["ode"][0]["rhs"] = "   "
        with pytest.raises(Exception):
            ModelArtifact(**data)

    def test_state_missing_units_rejected(self):
        data = _minimal_artifact_dict()
        data["states"][0].pop("units")
        with pytest.raises(Exception):
            ModelArtifact(**data)

    def test_confidence_invalid_value_rejected(self):
        data = _minimal_artifact_dict()
        data["params"][0]["confidence"] = "unknown"
        with pytest.raises(Exception):
            ModelArtifact(**data)

    def test_meta_empty_pdf_files_rejected(self):
        data = _minimal_artifact_dict()
        data["meta"]["pdf_files"] = []
        with pytest.raises(Exception):
            ModelArtifact(**data)


class TestCLI:
    """schema.py CLI validates a YAML file."""

    def test_cli_validate_valid(self, tmp_path):
        import subprocess, sys

        data = _minimal_artifact_dict()
        f = tmp_path / "artifact.yaml"
        f.write_text(yaml.dump(data, sort_keys=False))
        result = subprocess.run(
            [sys.executable, "-m", "tools.schema", "--validate", str(f)],
            capture_output=True,
            text=True,
            cwd=PLUGIN_ROOT,
        )
        assert result.returncode == 0
        assert "VALID" in result.stdout

    def test_cli_validate_invalid(self, tmp_path):
        import subprocess, sys

        f = tmp_path / "bad.yaml"
        f.write_text(yaml.dump({"meta": {}}, sort_keys=False))
        result = subprocess.run(
            [sys.executable, "-m", "tools.schema", "--validate", str(f)],
            capture_output=True,
            text=True,
            cwd=PLUGIN_ROOT,
        )
        assert result.returncode == 1
        assert "INVALID" in result.stdout or "Error" in result.stderr or result.returncode == 1


from tools.schema import (
    FigureClassification,
    DigitizationStatus,
    DigitizedFigure,
    FigureManifest,
)


def test_figure_classification_values():
    assert FigureClassification.reproducible_now == "reproducible-now"
    assert FigureClassification.needs_calibration == "needs-calibration"
    assert FigureClassification.needs_vpop == "needs-vpop"
    assert FigureClassification.table == "table"


def test_digitization_status_values():
    assert DigitizationStatus.done == "done"
    assert DigitizationStatus.manual == "manual"
    assert DigitizationStatus.failed == "failed"
    assert DigitizationStatus.pending == "pending"


def test_digitized_figure_minimal():
    fig = DigitizedFigure(
        label="Fig. 1A",
        page=4,
        crop_coords=[10, 20, 300, 400],
        classification=FigureClassification.reproducible_now,
        digitization_status=DigitizationStatus.pending,
    )
    assert fig.label == "Fig. 1A"
    assert fig.confidence is None
    assert fig.csv_path is None
    assert fig.manual_fallback_triggered is False


def test_digitized_figure_full():
    fig = DigitizedFigure(
        label="Fig. 2B",
        page=6,
        crop_coords=[0, 0, 200, 200],
        classification=FigureClassification.reproducible_now,
        digitization_status=DigitizationStatus.done,
        confidence="high",
        csv_path="digitized_data/Fig_2B.csv",
        manual_fallback_triggered=False,
    )
    assert fig.confidence == "high"
    assert fig.csv_path == "digitized_data/Fig_2B.csv"


def test_figure_manifest_valid():
    manifest = FigureManifest(figures=[
        DigitizedFigure(
            label="Fig. 1A",
            page=4,
            crop_coords=[0, 0, 100, 100],
            classification=FigureClassification.needs_vpop,
            digitization_status=DigitizationStatus.pending,
        )
    ])
    assert len(manifest.figures) == 1


def test_figure_manifest_empty():
    manifest = FigureManifest(figures=[])
    assert manifest.figures == []


class TestSourceVerbatimText:
    """Source model accepts optional verbatim_text and round-trips through YAML."""

    def test_source_without_verbatim_passes(self):
        from tools.schema import Source
        s = Source(file="test.pdf", page=1)
        assert s.verbatim_text is None

    def test_source_with_verbatim_passes(self):
        from tools.schema import Source
        s = Source(file="test.pdf", page=5, table=2, row="CL",
                   verbatim_text="CL 1.2 L/h Clearance")
        assert s.verbatim_text == "CL 1.2 L/h Clearance"

    def test_verbatim_text_round_trips_yaml(self, tmp_path):
        """A full artifact with verbatim_text in a param source validates and round-trips."""
        import yaml
        from tools.schema import ModelArtifact
        artifact_dict = {
            "meta": {
                "paper_title": "Test", "doi": "test",
                "model_name": "test", "extraction_date": "2026-01-01",
                "pdf_files": ["t.pdf"],
            },
            "states": [],
            "params": [{
                "name": "CL", "value": 1.2, "units": "L/h",
                "source": {"file": "t.pdf", "page": 3, "table": 1, "row": "CL",
                           "verbatim_text": "CL  1.2  L/h  Clearance"},
                "confidence": "high",
            }],
            "ode": [], "observables": [], "dosing": [], "gaps": [],
            "output_constraints": [], "phase_gates": [],
            "provenance_summary": {"total_params": 1, "round_trip_verified": 1},
        }
        artifact = ModelArtifact(**artifact_dict)
        yaml_path = tmp_path / "artifact.yaml"
        yaml_path.write_text(yaml.dump(artifact.model_dump(mode="json"), sort_keys=False))
        reloaded = ModelArtifact(**yaml.safe_load(yaml_path.read_text()))
        assert reloaded.params[0].source.verbatim_text == "CL  1.2  L/h  Clearance"
