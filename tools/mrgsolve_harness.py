"""mrgsolve_harness.py — Thin Python orchestrator for the all-R mrgsolve pipeline.

Calls Rscript for build_model.R, simulate_model.R, check_gate.R.
Handles scenario JSON construction and result parsing.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

import yaml

# R packages required by the mrgsolve pipeline scripts
_REQUIRED_R_PACKAGES = ["mrgsolve", "jsonlite", "yaml", "dplyr", "ggplot2", "tidyr"]

_INSTALL_HINT = (
    "Run the setup script to install R and required packages:\n"
    "  bash qsp-recreate-plugin/setup_r.sh\n"
    "Or install manually — see setup_r.sh for per-platform commands."
)


def _find_rscript() -> Optional[str]:
    """Return path to Rscript, checking module-system PATH as a fallback.

    shutil.which() only searches the current process PATH, which misses
    module-loaded R on HPC systems.  We try two fallbacks:
      1. bash login shell (covers ~/.bashrc PATH additions)
      2. 'module load R && which Rscript' (covers Lmod/Tmod environments)
    """
    direct = shutil.which("Rscript")
    if direct:
        return direct
    for cmd in [
        ["bash", "-lc", "which Rscript"],
        ["bash", "-c", "module load R 2>/dev/null && which Rscript"],
    ]:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            path = r.stdout.strip()
            if path and Path(path).is_file():
                return path
        except Exception:
            pass
    return None


# Module-level cache so we resolve once per process
_RSCRIPT_PATH: Optional[str] = None


def _rscript_cmd() -> str:
    """Return resolved Rscript path (cached)."""
    global _RSCRIPT_PATH
    if _RSCRIPT_PATH is None:
        _RSCRIPT_PATH = _find_rscript()
    return _RSCRIPT_PATH or "Rscript"


def _clean_r_env() -> dict:
    """Return os.environ with R_HOME removed.

    A stale R_HOME pointing to a different R installation than what is on PATH
    (common when 'module load R' is used on HPC) causes Rscript to print a
    warning to stdout that corrupts JSON parsing.
    """
    import os
    env = dict(os.environ)
    env.pop("R_HOME", None)
    return env


def check_dependencies() -> Optional[dict]:
    """Check that Rscript is on PATH and all required R packages are installed.

    Returns None when everything is present.
    Returns a dict with status='missing_dependency' and actionable instructions
    when something is missing — the caller should surface this to the user and
    stop rather than attempting to run Rscript.
    """
    if _find_rscript() is None:
        return {
            "status": "missing_dependency",
            "missing": "Rscript",
            "message": "R is not installed or not on PATH.",
            "instructions": _INSTALL_HINT,
        }

    # One Rscript call to check all packages at once
    pkg_check = (
        "missing <- Filter(function(p) !requireNamespace(p, quietly=TRUE), "
        + repr(_REQUIRED_R_PACKAGES).replace("'", '"')
        + "); cat(jsonlite::toJSON(missing, auto_unbox=FALSE))"
    )
    result = subprocess.run(
        [_rscript_cmd(), "-e", pkg_check],
        capture_output=True,
        text=True,
        timeout=30,
        env=_clean_r_env(),
    )

    # jsonlite itself may be missing — fall back to a base-R check
    if result.returncode != 0 or not result.stdout.strip():
        pkg_check_base = (
            'missing <- Filter(function(p) !requireNamespace(p, quietly=TRUE), '
            + 'c("' + '","'.join(_REQUIRED_R_PACKAGES) + '"))'
            + '; cat(paste(missing, collapse=","))'
        )
        result2 = subprocess.run(
            [_rscript_cmd(), "-e", pkg_check_base],
            capture_output=True,
            text=True,
            timeout=30,
            env=_clean_r_env(),
        )
        raw = result2.stdout.strip()
        missing = [p.strip() for p in raw.split(",") if p.strip()] if raw else []
    else:
        try:
            missing = json.loads(result.stdout.strip())
        except json.JSONDecodeError:
            missing = []

    if missing:
        return {
            "status": "missing_dependency",
            "missing": missing,
            "message": f"Required R packages not installed: {', '.join(missing)}",
            "instructions": _INSTALL_HINT,
        }

    return None

# Resolve paths relative to plugin root
PLUGIN_ROOT = Path(__file__).resolve().parent.parent
R_SCRIPTS = PLUGIN_ROOT / "r_scripts"


def _call_rscript(script_name: str, args: list[str]) -> dict:
    """Call an R script and return parsed JSON from stdout."""
    script_path = R_SCRIPTS / script_name
    cmd = [_rscript_cmd(), str(script_path)] + args

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=600,  # 10 min max for simulation
        env=_clean_r_env(),
    )

    if result.returncode != 0 and not result.stdout.strip():
        return {
            "status": "error",
            "message": f"Rscript failed (exit {result.returncode})",
            "stderr": result.stderr[-2000:] if result.stderr else "",
        }

    # Parse JSON from stdout (R scripts output JSON as last line)
    try:
        # Take last non-empty line (R may print warnings before JSON)
        lines = [l for l in result.stdout.strip().split("\n") if l.strip()]
        json_line = lines[-1] if lines else "{}"
        output = json.loads(json_line)
    except (json.JSONDecodeError, IndexError):
        return {
            "status": "error",
            "message": "Failed to parse R output as JSON",
            "stdout": result.stdout[-2000:],
            "stderr": result.stderr[-2000:] if result.stderr else "",
        }

    # Attach stderr as warnings if present
    if result.stderr and "warnings" not in output:
        output["r_stderr"] = result.stderr[-2000:]

    return output


def build_model(artifact_path: str, output_cpp_path: str) -> dict:
    dep = check_dependencies()
    if dep:
        return dep

    """Generate .cpp from model artifact YAML.

    Args:
        artifact_path: Path to model_artifact.yaml
        output_cpp_path: Where to write the .cpp file

    Returns:
        Dict with status, cpp_path, n_params, n_states, warnings
    """
    return _call_rscript("build_model.R", [
        "--artifact", str(artifact_path),
        "--output", str(output_cpp_path),
    ])


def simulate(model_cpp_path: str, scenarios: list[dict], outputs: list[str],
             outdir: str) -> dict:
    dep = check_dependencies()
    if dep:
        return dep

    """Compile model and run simulation scenarios.

    Args:
        model_cpp_path: Path to .cpp file
        scenarios: List of scenario dicts (name, doses, tgrid)
        outputs: List of variable names to capture
        outdir: Directory for output CSVs

    Returns:
        Dict with status, output_paths, warnings
    """
    spec = {"scenarios": scenarios, "outputs": outputs}
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(spec, f)
        spec_path = f.name

    try:
        return _call_rscript("simulate_model.R", [
            "--model", str(model_cpp_path),
            "--scenarios", spec_path,
            "--outdir", str(outdir),
        ])
    finally:
        Path(spec_path).unlink(missing_ok=True)


def check_gate(sim_csv_path: str, digitized_csv_path: str,
               gate_criteria: dict, outdir: str,
               overlay_dir: str) -> dict:
    dep = check_dependencies()
    if dep:
        return dep

    """Compare simulated output against digitized data.

    Args:
        sim_csv_path: Path to simulation output CSV
        digitized_csv_path: Path to digitized data CSV
        gate_criteria: Dict with gate_id, metric, threshold, figures
        outdir: Directory for gate result JSON
        overlay_dir: Directory for overlay PNGs

    Returns:
        Dict with gate status (PASS/FAIL), test details, overlay paths
    """
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(gate_criteria, f)
        gate_path = f.name

    try:
        return _call_rscript("check_gate.R", [
            "--sim", str(sim_csv_path),
            "--digitized", str(digitized_csv_path),
            "--gate", gate_path,
            "--outdir", str(outdir),
            "--overlay-dir", str(overlay_dir),
        ])
    finally:
        Path(gate_path).unlink(missing_ok=True)


def run_pk_gate(artifact_path: str, digitized_dir: str,
                output_dir: str = "output") -> dict:
    dep = check_dependencies()
    if dep:
        return dep

    """Full PK gate pipeline: build → simulate → check.

    This is the main entry point for the pkpd-pressure-tester agent.

    Args:
        artifact_path: Path to model_artifact.yaml
        digitized_dir: Directory containing digitized CSVs
        output_dir: Root output directory

    Returns:
        Dict with overall gate status and per-test results
    """
    cpp_path = str(Path(output_dir) / "volkova_model.cpp")

    # Step 1: Build
    build_result = build_model(artifact_path, cpp_path)
    if build_result.get("status") != "success":
        return {"status": "BUILD_FAILED", "detail": build_result}

    # Step 2: Read artifact for dosing + gate info
    with open(artifact_path) as f:
        artifact = yaml.safe_load(f)

    # Step 3: For each phase gate, note that scenarios must be provided by the agent
    gate_results = []
    for gate in artifact.get("phase_gates", []):
        gate_results.append({
            "gate_id": gate["gate_id"],
            "status": "PENDING",
            "note": "Agent must provide scenario spec and digitized data path",
        })

    return {
        "status": "ready",
        "build": build_result,
        "gates": gate_results,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="mrgsolve harness CLI")
    sub = parser.add_subparsers(dest="command")

    # build subcommand
    build_p = sub.add_parser("build")
    build_p.add_argument("--artifact", required=True)
    build_p.add_argument("--output", required=True)

    # simulate subcommand
    sim_p = sub.add_parser("simulate")
    sim_p.add_argument("--model", required=True)
    sim_p.add_argument("--scenarios", required=True, help="Path to scenarios JSON")
    sim_p.add_argument("--outdir", required=True)

    # check subcommand
    chk_p = sub.add_parser("check")
    chk_p.add_argument("--sim", required=True)
    chk_p.add_argument("--digitized", required=True)
    chk_p.add_argument("--gate", required=True, help="Path to gate criteria JSON")
    chk_p.add_argument("--outdir", required=True)
    chk_p.add_argument("--overlay-dir", required=True, dest="overlay_dir")

    args = parser.parse_args()

    if args.command == "build":
        result = build_model(args.artifact, args.output)
    elif args.command == "simulate":
        with open(args.scenarios) as f:
            spec = json.load(f)
        result = simulate(args.model, spec["scenarios"], spec["outputs"], args.outdir)
    elif args.command == "check":
        with open(args.gate) as f:
            gate = json.load(f)
        result = check_gate(args.sim, args.digitized, gate, args.outdir, args.overlay_dir)
    else:
        parser.print_help()
        sys.exit(1)

    print(json.dumps(result, indent=2))
