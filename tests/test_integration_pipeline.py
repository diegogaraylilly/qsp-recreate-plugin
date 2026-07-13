"""Integration test: full pipeline on the mock one-compartment paper.

This test validates the FULL pipeline:
  pdf_index → extractors → verifier → supervisor merge → YAML output

It invokes the pipeline programmatically (not via Claude Code CLI) by calling
the Python tool modules directly in sequence, simulating what the supervisor
agent would orchestrate.
"""

import yaml
import pytest
from pathlib import Path

# Ensure the plugin root is importable (for pipeline.py and tools/)
import sys

PLUGIN_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))
sys.path.insert(0, str(PLUGIN_ROOT / "tools"))

from tools.schema import ModelArtifact  # noqa: E402


class TestFullPipeline:
    """End-to-end integration test on the mock one-compartment paper."""

    @pytest.fixture(autouse=True)
    def run_pipeline(self, work_dir, docs_dir):
        """Run the extraction pipeline and store the output path."""
        # Store paths for assertions
        self.work_dir = work_dir
        self.artifact_path = work_dir / "model_artifact.yaml"

        # Run the full pipeline — produces model_artifact.yaml
        from pipeline import run_extraction_pipeline

        run_extraction_pipeline(
            docs_path=str(docs_dir),
            output_dir=str(work_dir),
        )

    def test_artifact_exists(self):
        """model_artifact.yaml is written to the output directory."""
        assert self.artifact_path.exists(), (
            f"model_artifact.yaml not found at {self.artifact_path}"
        )

    def test_artifact_valid_schema(self):
        """model_artifact.yaml passes pydantic validation."""
        with open(self.artifact_path) as f:
            data = yaml.safe_load(f)
        # This raises ValidationError if schema is violated
        artifact = ModelArtifact(**data)
        assert artifact is not None

    def test_params_cl_value(self):
        """CL parameter has value 1.2."""
        with open(self.artifact_path) as f:
            data = yaml.safe_load(f)
        artifact = ModelArtifact(**data)
        cl_params = [p for p in artifact.params if p.name == "CL"]
        assert len(cl_params) == 1, f"Expected 1 CL param, found {len(cl_params)}"
        assert cl_params[0].value == pytest.approx(1.2)

    def test_params_cl_units(self):
        """CL parameter has units L/h."""
        with open(self.artifact_path) as f:
            data = yaml.safe_load(f)
        artifact = ModelArtifact(**data)
        cl_params = [p for p in artifact.params if p.name == "CL"]
        assert cl_params[0].units == "L/h"

    def test_params_v_value(self):
        """V parameter has value 10."""
        with open(self.artifact_path) as f:
            data = yaml.safe_load(f)
        artifact = ModelArtifact(**data)
        v_params = [p for p in artifact.params if p.name == "V"]
        assert len(v_params) == 1, f"Expected 1 V param, found {len(v_params)}"
        assert v_params[0].value == pytest.approx(10.0)

    def test_ode_contains_expected_symbols(self):
        """ODE RHS for A (or A_central) contains CL and V."""
        with open(self.artifact_path) as f:
            data = yaml.safe_load(f)
        artifact = ModelArtifact(**data)
        # Find the ODE for the central compartment state
        ode_entries = [
            o for o in artifact.ode if "A" in o.state or "central" in o.state.lower()
        ]
        assert len(ode_entries) >= 1, "No ODE found for central compartment state"
        rhs = ode_entries[0].rhs
        assert "CL" in rhs, f"CL not found in ODE rhs: {rhs}"
        assert "V" in rhs, f"V not found in ODE rhs: {rhs}"

    def test_observable_cp_defined(self):
        """Cp observable is present with correct units."""
        with open(self.artifact_path) as f:
            data = yaml.safe_load(f)
        artifact = ModelArtifact(**data)
        cp_obs = [o for o in artifact.observables if o.name == "Cp"]
        assert len(cp_obs) == 1, f"Expected 1 Cp observable, found {len(cp_obs)}"
        assert cp_obs[0].units == "ug/L"

    def test_dosing_present(self):
        """Dosing block is present with 100 mg IV."""
        with open(self.artifact_path) as f:
            data = yaml.safe_load(f)
        artifact = ModelArtifact(**data)
        assert len(artifact.dosing) >= 1, "No dosing entries found"
        dose = artifact.dosing[0]
        assert dose.amt == pytest.approx(100.0)
        assert dose.route == "IV"

    def test_provenance_summary(self):
        """Provenance summary reports correct total parameter count."""
        with open(self.artifact_path) as f:
            data = yaml.safe_load(f)
        artifact = ModelArtifact(**data)
        assert artifact.provenance_summary.total_params == len(artifact.params)
        assert artifact.provenance_summary.total_params >= 2
