"""Tests for mrgsolve_harness.py — mocks Rscript calls."""

import json
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from tools.mrgsolve_harness import _call_rscript, build_model, simulate, check_gate, check_dependencies


@pytest.fixture
def mock_rscript_success():
    """Mock successful Rscript call returning JSON."""
    result = MagicMock()
    result.returncode = 0
    result.stdout = '{"status": "success", "cpp_path": "/tmp/test.cpp", "n_params": 79}\n'
    result.stderr = ""
    with patch("tools.mrgsolve_harness.subprocess.run", return_value=result) as mock:
        yield mock


@pytest.fixture
def mock_rscript_failure():
    """Mock failed Rscript call."""
    result = MagicMock()
    result.returncode = 1
    result.stdout = ""
    result.stderr = "Error in mread(): compilation failed\n"
    with patch("tools.mrgsolve_harness.subprocess.run", return_value=result) as mock:
        yield mock


@pytest.fixture(autouse=True)
def _skip_dep_check(request):
    """Bypass check_dependencies() for all tests except TestCheckDependencies."""
    if "TestCheckDependencies" in request.node.nodeid:
        yield
    else:
        with patch("tools.mrgsolve_harness.check_dependencies", return_value=None):
            yield


class TestCheckDependencies:
    def test_returns_none_when_rscript_present_and_packages_ok(self):
        with patch("tools.mrgsolve_harness._find_rscript", return_value="/usr/bin/Rscript"):
            mock_result = MagicMock()
            mock_result.returncode = 0
            mock_result.stdout = "[]"
            mock_result.stderr = ""
            with patch("tools.mrgsolve_harness.subprocess.run", return_value=mock_result):
                assert check_dependencies() is None

    def test_returns_missing_dependency_when_rscript_absent(self):
        with patch("tools.mrgsolve_harness._find_rscript", return_value=None):
            result = check_dependencies()
            assert result["status"] == "missing_dependency"
            assert result["missing"] == "Rscript"
            assert "setup_r.sh" in result["instructions"]

    def test_returns_missing_packages_list(self):
        with patch("tools.mrgsolve_harness._find_rscript", return_value="/usr/bin/Rscript"):
            mock_result = MagicMock()
            mock_result.returncode = 0
            mock_result.stdout = '["mrgsolve","yaml"]'
            mock_result.stderr = ""
            with patch("tools.mrgsolve_harness.subprocess.run", return_value=mock_result):
                result = check_dependencies()
                assert result["status"] == "missing_dependency"
                assert "mrgsolve" in result["missing"]
                assert "yaml" in result["missing"]
                assert "setup_r.sh" in result["instructions"]

    def test_build_model_short_circuits_on_missing_dep(self):
        with patch("tools.mrgsolve_harness.check_dependencies",
                   return_value={"status": "missing_dependency", "missing": "Rscript",
                                 "message": "R not found", "instructions": "run setup_r.sh"}):
            result = build_model("/tmp/art.yaml", "/tmp/out.cpp")
            assert result["status"] == "missing_dependency"

    def test_simulate_short_circuits_on_missing_dep(self):
        with patch("tools.mrgsolve_harness.check_dependencies",
                   return_value={"status": "missing_dependency", "missing": ["mrgsolve"],
                                 "message": "missing", "instructions": "run setup_r.sh"}):
            result = simulate("/tmp/model.cpp", [], ["CP"], outdir="/tmp/sim_outputs")
            assert result["status"] == "missing_dependency"

    def test_check_gate_short_circuits_on_missing_dep(self):
        with patch("tools.mrgsolve_harness.check_dependencies",
                   return_value={"status": "missing_dependency", "missing": ["mrgsolve"],
                                 "message": "missing", "instructions": "run setup_r.sh"}):
            result = check_gate("/tmp/sim.csv", "/tmp/dig.csv", {"gate_id": "g1"},
                                outdir="/tmp/gates", overlay_dir="/tmp/overlays")
            assert result["status"] == "missing_dependency"


class TestCallRscript:
    def test_success_parses_json(self, mock_rscript_success):
        result = _call_rscript("build_model.R", ["--artifact", "x.yaml", "--output", "x.cpp"])
        assert result["status"] == "success"
        assert result["n_params"] == 79

    def test_failure_returns_error(self, mock_rscript_failure):
        result = _call_rscript("build_model.R", ["--artifact", "x.yaml", "--output", "x.cpp"])
        assert result["status"] == "error"
        assert "compilation failed" in result["stderr"]

    def test_invalid_json_returns_error(self):
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = "Not JSON at all\n"
        mock_result.stderr = ""
        with patch("tools.mrgsolve_harness.subprocess.run", return_value=mock_result):
            result = _call_rscript("build_model.R", [])
            assert result["status"] == "error"
            assert "Failed to parse" in result["message"]

    def test_cmd_includes_script_path(self, mock_rscript_success):
        _call_rscript("build_model.R", ["--arg", "val"])
        call_args = mock_rscript_success.call_args[0][0]
        assert call_args[0].endswith("Rscript")
        assert call_args[1].endswith("build_model.R")
        assert "--arg" in call_args
        assert "val" in call_args

    def test_stderr_attached_when_no_warnings_key(self, mock_rscript_success):
        # Modify mock to have stderr content
        mock_rscript_success.return_value.stderr = "Some R warning\n"
        result = _call_rscript("build_model.R", [])
        assert "r_stderr" in result
        assert "Some R warning" in result["r_stderr"]

    def test_json_parsed_from_last_nonempty_line(self):
        """R warnings may appear before the JSON line."""
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = "Warning message: something\n\n{\"status\": \"success\", \"n\": 5}\n"
        mock_result.stderr = ""
        with patch("tools.mrgsolve_harness.subprocess.run", return_value=mock_result):
            result = _call_rscript("build_model.R", [])
            assert result["status"] == "success"
            assert result["n"] == 5


class TestBuildModel:
    def test_passes_correct_args(self, mock_rscript_success):
        build_model("/path/to/artifact.yaml", "/path/to/output.cpp")
        call_args = mock_rscript_success.call_args[0][0]
        assert "--artifact" in call_args
        assert "/path/to/artifact.yaml" in call_args
        assert "--output" in call_args
        assert "/path/to/output.cpp" in call_args

    def test_returns_dict(self, mock_rscript_success):
        result = build_model("/path/to/artifact.yaml", "/path/to/output.cpp")
        assert isinstance(result, dict)
        assert result["status"] == "success"


class TestSimulate:
    def test_writes_scenario_spec_to_temp_file(self, mock_rscript_success, tmp_path):
        scenarios = [{
            "name": "test",
            "doses": {"amt": 100, "cmt": 1},
            "tgrid": {"start": 0, "end": 100, "delta": 1},
        }]
        result = simulate("/tmp/model.cpp", scenarios, ["CP"], str(tmp_path))
        assert result["status"] == "success"
        call_args = mock_rscript_success.call_args[0][0]
        assert "--scenarios" in call_args

    def test_passes_model_and_outdir(self, mock_rscript_success, tmp_path):
        simulate("/tmp/model.cpp", [], ["CP"], str(tmp_path))
        call_args = mock_rscript_success.call_args[0][0]
        assert "--model" in call_args
        assert "/tmp/model.cpp" in call_args
        assert "--outdir" in call_args

    def test_temp_file_cleaned_up_on_success(self, mock_rscript_success, tmp_path):
        """Temp scenario JSON should be deleted after the call."""
        captured_paths = []

        original_run = mock_rscript_success.return_value
        def capturing_run(cmd, **kwargs):
            # Find the --scenarios path in cmd and record it
            idx = cmd.index("--scenarios")
            captured_paths.append(cmd[idx + 1])
            return original_run

        with patch("tools.mrgsolve_harness.subprocess.run", side_effect=capturing_run):
            simulate("/tmp/model.cpp", [], ["CP"], str(tmp_path))

        assert len(captured_paths) == 1
        assert not Path(captured_paths[0]).exists(), "Temp file was not cleaned up"

    def test_scenario_json_contains_outputs(self, mock_rscript_success, tmp_path):
        """Verify the scenario spec written to disk has the right structure."""
        scenarios = [{"name": "s1", "doses": {"amt": 300, "cmt": 1}, "tgrid": {"start": 0, "end": 100, "delta": 1}}]
        outputs = ["ANF_conc", "IFNGS"]

        captured_content = []

        def capturing_run(cmd, **kwargs):
            idx = cmd.index("--scenarios")
            with open(cmd[idx + 1]) as f:
                captured_content.append(json.load(f))
            return mock_rscript_success.return_value

        with patch("tools.mrgsolve_harness.subprocess.run", side_effect=capturing_run):
            simulate("/tmp/model.cpp", scenarios, outputs, str(tmp_path))

        assert captured_content[0]["outputs"] == outputs
        assert captured_content[0]["scenarios"][0]["name"] == "s1"


class TestCheckGate:
    def test_passes_gate_criteria(self, mock_rscript_success):
        gate = {"gate_id": "pk_test", "metric": "AAFE", "threshold": 1.5}
        result = check_gate("/tmp/sim.csv", "/tmp/dig.csv", gate,
                            outdir="/tmp/gates", overlay_dir="/tmp/overlays")
        assert result["status"] == "success"

    def test_passes_sim_and_digitized_paths(self, mock_rscript_success):
        gate = {"gate_id": "g1", "metric": "AAFE", "threshold": 1.5}
        check_gate("/tmp/sim.csv", "/tmp/dig.csv", gate,
                   outdir="/tmp/gates", overlay_dir="/tmp/overlays")
        call_args = mock_rscript_success.call_args[0][0]
        assert "--sim" in call_args
        assert "/tmp/sim.csv" in call_args
        assert "--digitized" in call_args
        assert "/tmp/dig.csv" in call_args

    def test_passes_outdir_and_overlay_dir(self, mock_rscript_success):
        gate = {"gate_id": "g1", "metric": "AAFE", "threshold": 1.5}
        check_gate("/tmp/sim.csv", "/tmp/dig.csv", gate,
                   outdir="/tmp/gates", overlay_dir="/tmp/overlays")
        call_args = mock_rscript_success.call_args[0][0]
        assert "--outdir" in call_args
        assert "/tmp/gates" in call_args
        assert "--overlay-dir" in call_args
        assert "/tmp/overlays" in call_args

    def test_gate_json_written_to_temp_file(self, mock_rscript_success):
        """Gate criteria dict must be serialized and passed via temp file."""
        gate = {"gate_id": "pk_test", "metric": "AAFE", "threshold": 1.5}
        captured_content = []

        def capturing_run(cmd, **kwargs):
            idx = cmd.index("--gate")
            with open(cmd[idx + 1]) as f:
                captured_content.append(json.load(f))
            return mock_rscript_success.return_value

        with patch("tools.mrgsolve_harness.subprocess.run", side_effect=capturing_run):
            check_gate("/tmp/sim.csv", "/tmp/dig.csv", gate,
                       outdir="/tmp/gates", overlay_dir="/tmp/overlays")

        assert captured_content[0]["gate_id"] == "pk_test"
        assert captured_content[0]["threshold"] == 1.5

    def test_temp_file_cleaned_up(self, mock_rscript_success):
        gate = {"gate_id": "g1", "metric": "AAFE", "threshold": 1.5}
        captured_paths = []

        def capturing_run(cmd, **kwargs):
            idx = cmd.index("--gate")
            captured_paths.append(cmd[idx + 1])
            return mock_rscript_success.return_value

        with patch("tools.mrgsolve_harness.subprocess.run", side_effect=capturing_run):
            check_gate("/tmp/sim.csv", "/tmp/dig.csv", gate,
                       outdir="/tmp/gates", overlay_dir="/tmp/overlays")

        assert not Path(captured_paths[0]).exists(), "Temp gate file was not cleaned up"
