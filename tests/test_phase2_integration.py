"""Phase 2 integration test — end-to-end PK gate with mock data.

Requires: R + mrgsolve installed. Skip if unavailable.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def r_available():
    """Check if Rscript + mrgsolve are available."""
    try:
        result = subprocess.run(
            ["Rscript", "-e", "library(mrgsolve); cat('ok')"],
            capture_output=True, text=True, timeout=30
        )
        return result.returncode == 0 and "ok" in result.stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


@pytest.mark.skipif(not r_available(), reason="R + mrgsolve not available")
class TestPhase2Integration:
    """End-to-end: build -> simulate -> check gate."""

    @pytest.fixture(autouse=True)
    def setup(self, tmp_path):
        """Set up working directory with artifact and fixtures."""
        self.work_dir = tmp_path
        self.output_dir = tmp_path / "output"
        self.output_dir.mkdir()

        # Copy model artifact
        artifact_src = PLUGIN_ROOT.parent / "output" / "model_artifact.yaml"
        if not artifact_src.exists():
            pytest.skip("model_artifact.yaml not found")
        self.artifact_path = tmp_path / "model_artifact.yaml"
        shutil.copy(artifact_src, self.artifact_path)

        # Copy mock digitized data
        self.dig_dir = tmp_path / "digitized_data"
        self.dig_dir.mkdir()
        shutil.copy(FIXTURES / "mock_digitized_pk.csv", self.dig_dir / "fig2b_pk.csv")

    def test_build_model(self):
        """Task 1: build_model.R generates compilable .cpp."""
        cpp_path = self.output_dir / "volkova_model.cpp"
        result = subprocess.run(
            ["Rscript", str(PLUGIN_ROOT / "r_scripts" / "build_model.R"),
             "--artifact", str(self.artifact_path),
             "--output", str(cpp_path)],
            capture_output=True, text=True, timeout=120,
            cwd=str(self.work_dir),
        )
        # Parse JSON from last line
        output = json.loads(result.stdout.strip().split("\n")[-1])
        assert output["status"] == "success", f"Build failed: {output}"
        assert cpp_path.exists()
        assert output["n_params"] == 79
        assert output["n_states"] >= 17

    def test_simulate_model(self):
        """Task 2: simulate_model.R produces output CSV."""
        # First build
        cpp_path = self.output_dir / "volkova_model.cpp"
        subprocess.run(
            ["Rscript", str(PLUGIN_ROOT / "r_scripts" / "build_model.R"),
             "--artifact", str(self.artifact_path),
             "--output", str(cpp_path)],
            capture_output=True, text=True, timeout=120,
        )

        # Then simulate
        scenario = {
            "scenarios": [{
                "name": "anf_300mg_test",
                "doses": {"amt": 300, "cmt": 1, "ii": 672, "addl": 2},
                "tgrid": {"start": 0, "end": 2016, "delta": 24}
            }],
            "outputs": ["ANF_conc"]
        }
        scenario_path = self.work_dir / "test_scenario.json"
        scenario_path.write_text(json.dumps(scenario))

        sim_outdir = self.output_dir / "sim_outputs"
        result = subprocess.run(
            ["Rscript", str(PLUGIN_ROOT / "r_scripts" / "simulate_model.R"),
             "--model", str(cpp_path),
             "--scenarios", str(scenario_path),
             "--outdir", str(sim_outdir)],
            capture_output=True, text=True, timeout=120,
        )
        output = json.loads(result.stdout.strip().split("\n")[-1])
        assert output["status"] == "success", f"Simulate failed: {output}"
        assert output["n_completed"] == 1

    def test_full_pk_gate_pipeline(self):
        """Full pipeline: build -> simulate -> check gate."""
        import sys
        sys.path.insert(0, str(PLUGIN_ROOT))
        from tools.mrgsolve_harness import build_model, simulate, check_gate

        # Build
        cpp_path = str(self.output_dir / "volkova_model.cpp")
        build_result = build_model(str(self.artifact_path), cpp_path)
        assert build_result["status"] == "success"

        # Simulate
        scenarios = [{
            "name": "anf_300mg_test",
            "doses": {"amt": 300, "cmt": 1, "ii": 672, "addl": 2},
            "tgrid": {"start": 0, "end": 2016, "delta": 24}
        }]
        sim_result = simulate(cpp_path, scenarios, ["ANF_conc"],
                              str(self.output_dir / "sim_outputs"))
        assert sim_result["status"] == "success"

        # Check gate (will likely FAIL with mock data — that's fine)
        gate_criteria = json.loads((FIXTURES / "mock_gate_criteria.json").read_text())
        gate_result = check_gate(
            sim_result["output_paths"][0],
            str(self.dig_dir / "fig2b_pk.csv"),
            gate_criteria,
            str(self.output_dir / "gate_results"),
            str(self.output_dir / "overlays"),
        )
        # Gate may PASS or FAIL with mock data — we just verify the pipeline runs
        assert gate_result["status"] in ("PASS", "FAIL")
        assert "tests" in gate_result
        assert "summary" in gate_result
