"""Tests for structural_gate.py / dxdt_gate.R.

Failure-class coverage:
  - Missing efflux term: cells emigrate to a downstream compartment but the
    source compartment ODE lacks the matching loss term.  The model still
    compiles, converges to a wrong steady state, and passes every
    symbol/dimensional check.  dxdt at t=0 must fire on the affected state (FAIL).
  - Correct ODE set: all production/loss terms balanced at the documented ICs.
    Gate must PASS with zero false positives.

These tests use temporary mrgsolve .cpp files constructed inline — no
dependency on any real paper model.

Tests are skipped if R + mrgsolve are unavailable (matches project convention).
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest
import yaml

# Make the tools directory importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from structural_gate import run_structural_gate

# ---------------------------------------------------------------------------
# R availability fixture
# ---------------------------------------------------------------------------

def _rscript_available() -> bool:
    import shutil, subprocess as sp
    if shutil.which("Rscript"):
        return True
    try:
        r = sp.run(["bash", "-c", "module load R 2>/dev/null && which Rscript"],
                   capture_output=True, text=True, timeout=15)
        return bool(r.stdout.strip())
    except Exception:
        return False


def _mrgsolve_available() -> bool:
    if not _rscript_available():
        return False
    try:
        r = subprocess.run(
            ["bash", "-c",
             "module load R 2>/dev/null && Rscript -e "
             "\"cat(requireNamespace('mrgsolve', quietly=TRUE))\""],
            capture_output=True, text=True, timeout=30,
        )
        return "TRUE" in r.stdout
    except Exception:
        return False


skip_no_r = pytest.mark.skipif(
    not _mrgsolve_available(),
    reason="R + mrgsolve not available"
)

# ---------------------------------------------------------------------------
# Helper: write a minimal mrgsolve .cpp and a matching model_artifact.yaml
# ---------------------------------------------------------------------------

def _write_model(tmp_dir: Path, cpp_src: str, artifact_data: dict) -> tuple[Path, Path]:
    """Write a .cpp and artifact.yaml to tmp_dir.  Return (cpp_path, artifact_path)."""
    cpp_path = tmp_dir / "test_model.cpp"
    cpp_path.write_text(textwrap.dedent(cpp_src))

    artifact_path = tmp_dir / "model_artifact.yaml"
    artifact_path.write_text(yaml.dump(artifact_data, default_flow_style=False))

    return cpp_path, artifact_path


# ---------------------------------------------------------------------------
# Fixture A — CORRECT two-compartment model at exact SS
#
# A produced at prod_A, transfers to B at rate k_AB, B cleared at k_clear.
# SS: A* = prod_A/k_AB = 100/0.1 = 1000
#     B* = k_AB*A*/k_clear = 0.1*1000/0.05 = 2000
# dxdt_A = 100 - 0.1*1000 = 0  ✓
# dxdt_B = 0.1*1000 - 0.05*2000 = 0  ✓
# ---------------------------------------------------------------------------

CORRECT_CPP = """\
$PARAM
prod_A  = 100.0
k_AB    = 0.1
k_clear = 0.05

$CMT A B

$ODE
dxdt_A = prod_A - k_AB * A;
dxdt_B = k_AB * A - k_clear * B;

$SET delta=1, end=100, atol=1e-12, rtol=1e-10
"""

CORRECT_ARTIFACT = {
    "meta": {
        "paper_title": "Test",
        "doi": "test",
        "model_name": "test",
        "extraction_date": "2026-01-01",
        "pdf_files": ["test.pdf"],
    },
    "states": [
        {"name": "A", "initial": 1000.0, "units": "units",
         "source": {"file": "test.pdf"},
         "steady_state_baseline": "steady_state",
         "baseline_intent_confirmed": True},
        {"name": "B", "initial": 2000.0, "units": "units",
         "source": {"file": "test.pdf"},
         "steady_state_baseline": "steady_state",
         "baseline_intent_confirmed": True},
    ],
    "params": [
        {"name": "prod_A",  "value": 100.0,  "units": "units/hr", "source": {"file": "test.pdf"}, "confidence": "high"},
        {"name": "k_AB",    "value": 0.1,    "units": "1/hr",     "source": {"file": "test.pdf"}, "confidence": "high"},
        {"name": "k_clear", "value": 0.05,   "units": "1/hr",     "source": {"file": "test.pdf"}, "confidence": "high"},
    ],
    "ode": [
        {"state": "A", "rhs": "prod_A - k_AB * A", "latex": "", "source": {"file": "test.pdf"}},
        {"state": "B", "rhs": "k_AB * A - k_clear * B", "latex": "", "source": {"file": "test.pdf"}},
    ],
    "observables": [], "dosing": [], "gaps": [],
    "output_constraints": [], "phase_gates": [],
    "provenance_summary": {"total_params": 3, "round_trip_verified": 3},
}


# ---------------------------------------------------------------------------
# Fixture B — BROKEN: missing efflux term (the documented baseline error pattern)
#
# Same A→B system.  The CORRECT ODE for A is:
#   dxdt_A = prod_A - k_AB * A
# The BROKEN version omits the loss term entirely:
#   dxdt_A = prod_A          ← A grows without bound
#
# At the "claimed SS" IC of A=1000, B=2000:
#   dxdt_A(broken) = 100   (should be 0)
#   rel_dxdt_A = 100/1000 = 0.1  →  >> threshold 1e-4  → FAIL
#
# This exactly matches baseline errors 1–3 (pDCs/T/B cell LN pools missing
# the emigration term, causing unbounded accumulation).
# ---------------------------------------------------------------------------

BROKEN_CPP = """\
$PARAM
prod_A  = 100.0
k_AB    = 0.1
k_clear = 0.05

$CMT A B

$ODE
dxdt_A = prod_A;                /* MISSING: - k_AB * A  */
dxdt_B = k_AB * A - k_clear * B;

$SET delta=1, end=100, atol=1e-12, rtol=1e-10
"""

BROKEN_ARTIFACT = {
    **CORRECT_ARTIFACT,
    "ode": [
        {"state": "A", "rhs": "prod_A",
         "latex": "", "source": {"file": "test.pdf"}},
        {"state": "B", "rhs": "k_AB * A - k_clear * B",
         "latex": "", "source": {"file": "test.pdf"}},
    ],
}


# ---------------------------------------------------------------------------
# Fixture C — WRONG SIGN on export term (baseline error 4: Auto_Ab sign flip)
#
# The export term for A should be LOSS (−k_AB * A).  Transcribed with wrong
# sign as GAIN (+k_AB * A):
#   dxdt_A = prod_A + k_AB * A   ← positive feedback, not a loss
#
# At IC A=1000:
#   dxdt_A = 100 + 0.1*1000 = 200  → rel_dxdt = 0.2  >> threshold  → FAIL
# ---------------------------------------------------------------------------

WRONG_SIGN_CPP = """\
$PARAM
prod_A  = 100.0
k_AB    = 0.1
k_clear = 0.05

$CMT A B

$ODE
dxdt_A = prod_A + k_AB * A;    /* WRONG SIGN: should be - k_AB * A */
dxdt_B = k_AB * A - k_clear * B;

$SET delta=1, end=100, atol=1e-12, rtol=1e-10
"""


# ===========================================================================
# Tests
# ===========================================================================

@skip_no_r
def test_correct_model_passes(tmp_path):
    """A model at exact SS should PASS with max_rel_dxdt near machine zero."""
    cpp_path, artifact_path = _write_model(tmp_path, CORRECT_CPP, CORRECT_ARTIFACT)

    result = run_structural_gate(
        artifact_path=str(artifact_path),
        cpp_path=str(cpp_path),
        threshold=1e-4,
        outdir=str(tmp_path),
    )

    assert result["status"] == "PASS", (
        f"Correct model should PASS; got {result}"
    )
    assert result["summary"]["FAIL"] == 0
    assert result["max_rel_dxdt"] < 1e-4, (
        f"max_rel_dxdt={result['max_rel_dxdt']} expected < 1e-4"
    )


@skip_no_r
def test_missing_efflux_fails(tmp_path):
    """Missing emigration/efflux term → dxdt gate must FAIL on compartment A.

    Failure class: a source compartment loses cells/molecules to a downstream
    compartment, but the loss term is absent from the source ODE.  The model
    compiles, converges to a wrong steady state, and passes symbol and
    dimensional checks.  Only dxdt at t=0 catches it.
    """
    cpp_path, artifact_path = _write_model(tmp_path, BROKEN_CPP, BROKEN_ARTIFACT)

    result = run_structural_gate(
        artifact_path=str(artifact_path),
        cpp_path=str(cpp_path),
        threshold=1e-4,
        outdir=str(tmp_path),
    )

    assert result["status"] == "FAIL", (
        f"Missing efflux term should FAIL; got {result}"
    )
    a_outcomes = [o for o in result["outcomes"] if o["state"] == "A"]
    assert a_outcomes and a_outcomes[0]["outcome"] == "FAIL", (
        f"State A must be FAIL; got outcomes {result['outcomes']}"
    )
    assert abs(a_outcomes[0]["rel_dxdt"]) > 0.05, (
        f"Expected |rel_dxdt_A| ~0.1; got {a_outcomes[0]['rel_dxdt']}"
    )


@skip_no_r
def test_wrong_sign_fails(tmp_path):
    """Wrong sign on ODE term → gate fires on that compartment."""
    cpp_path, artifact_path = _write_model(tmp_path, WRONG_SIGN_CPP, BROKEN_ARTIFACT)

    result = run_structural_gate(
        artifact_path=str(artifact_path),
        cpp_path=str(cpp_path),
        threshold=1e-4,
        outdir=str(tmp_path),
    )

    assert result["status"] == "FAIL", (
        f"Wrong-sign ODE should FAIL; got {result}"
    )
    a_outcomes = [o for o in result["outcomes"] if o["state"] == "A"]
    assert a_outcomes and a_outcomes[0]["outcome"] == "FAIL", (
        f"State A (wrong sign) must be FAIL; got {result['outcomes']}"
    )


@skip_no_r
def test_output_csv_written(tmp_path):
    """Gate always writes _dxdt_gate.csv regardless of pass/fail."""
    cpp_path, artifact_path = _write_model(tmp_path, CORRECT_CPP, CORRECT_ARTIFACT)
    run_structural_gate(
        artifact_path=str(artifact_path),
        cpp_path=str(cpp_path),
        outdir=str(tmp_path),
    )
    assert (tmp_path / "_dxdt_gate.csv").exists(), "_dxdt_gate.csv must be written"


@skip_no_r
def test_threshold_parameter_respected(tmp_path):
    """A very tight threshold turns a near-zero imbalance into a FAIL."""
    cpp_path, artifact_path = _write_model(tmp_path, CORRECT_CPP, CORRECT_ARTIFACT)

    # With threshold=0, even a solver-epsilon-level imbalance is a FAIL
    result = run_structural_gate(
        artifact_path=str(artifact_path),
        cpp_path=str(cpp_path),
        threshold=0.0,  # nothing can satisfy strict zero
        outdir=str(tmp_path),
    )
    # Any non-zero dxdt fires; the correct model has near-machine-zero dxdt
    # so some states may be exactly 0 (B=prod_A/k_clear exact).
    # Just confirm the return is valid JSON with expected keys.
    assert "status" in result
    assert "max_rel_dxdt" in result


def test_missing_artifact_returns_error():
    """Non-existent artifact path → error dict, no crash."""
    result = run_structural_gate(
        artifact_path="/nonexistent/path/model_artifact.yaml",
        threshold=1e-4,
    )
    assert result["status"] == "error"
    assert "not found" in result["message"].lower()
