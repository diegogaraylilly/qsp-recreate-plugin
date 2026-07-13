"""Tests for the 4-outcome dxdt structural gate.

Tests both directions for each outcome:
  PASS:       steady_state intent, |dxdt/x| < threshold → correct
  FAIL:       steady_state intent, |dxdt/x| ≥ threshold → structural bug
  EXPECTED:   non_resting intent, |dxdt/x| ≥ threshold → NOT a flag
  SUSPICIOUS: non_resting intent, |dxdt/x| < threshold → flag for review
  UNCONFIRMED_FLAG: unknown intent, flagged as assumption

Critical guarantee to prove:
  A model with an intended NON-RESTING baseline does NOT produce FAIL when
  its flag is non_resting.  (Prevents false positives on oscillatory/
  circadian/active-turnover models.)

  A model with a STEADY-STATE baseline and a real structural bug STILL FAILS
  when its flag is steady_state.  (Disarming non_resting states didn't break
  the original gate.)

Skipped if R + mrgsolve unavailable.
"""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from structural_gate import run_structural_gate

PLUGIN_ROOT = Path(__file__).resolve().parent.parent.parent


# ---------------------------------------------------------------------------
# R availability
# ---------------------------------------------------------------------------

def _mrgsolve_available() -> bool:
    import shutil
    if not shutil.which("Rscript"):
        try:
            r = subprocess.run(
                ["bash", "-c", "module load R 2>/dev/null && which Rscript"],
                capture_output=True, text=True, timeout=15,
            )
            if not r.stdout.strip():
                return False
        except Exception:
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
    not _mrgsolve_available(), reason="R + mrgsolve not available"
)

# ---------------------------------------------------------------------------
# Model fixtures
# ---------------------------------------------------------------------------

# Correct SS model: A* = prod/k_AB = 1000, B* = 2000; dxdt=0 at these ICs
CORRECT_CPP = """\
$PARAM prod_A=100.0, k_AB=0.1, k_clear=0.05
$CMT A B
$ODE
dxdt_A = prod_A - k_AB * A;
dxdt_B = k_AB * A - k_clear * B;
$SET delta=1, end=100, atol=1e-12, rtol=1e-10
"""

# Broken model: missing loss term on A → dxdt_A = 100 at IC A=1000
BROKEN_CPP = """\
$PARAM prod_A=100.0, k_AB=0.1, k_clear=0.05
$CMT A B
$ODE
dxdt_A = prod_A;  /* MISSING: - k_AB * A */
dxdt_B = k_AB * A - k_clear * B;
$SET delta=1, end=100, atol=1e-12, rtol=1e-10
"""

BASE_PARAMS = [
    {"name": "prod_A",  "value": 100.0,  "units": "units/hr",
     "source": {"file": "t.pdf"}, "confidence": "high"},
    {"name": "k_AB",    "value": 0.1,    "units": "1/hr",
     "source": {"file": "t.pdf"}, "confidence": "high"},
    {"name": "k_clear", "value": 0.05,   "units": "1/hr",
     "source": {"file": "t.pdf"}, "confidence": "high"},
]

META = {
    "paper_title": "Test", "doi": "test", "model_name": "test",
    "extraction_date": "2026-01-01", "pdf_files": ["t.pdf"],
}

PROV = {"total_params": 3, "round_trip_verified": 3}


def _make_artifact(states_extra: list[dict]) -> dict:
    return {
        "meta": META,
        "states": [
            {"name": "A", "initial": 1000.0, "units": "units",
             "source": {"file": "t.pdf"}, **states_extra[0]},
            {"name": "B", "initial": 2000.0, "units": "units",
             "source": {"file": "t.pdf"}, **states_extra[1]},
        ],
        "params": BASE_PARAMS,
        "ode": [
            {"state": "A", "rhs": "prod_A - k_AB * A", "latex": "",
             "source": {"file": "t.pdf"}},
            {"state": "B", "rhs": "k_AB * A - k_clear * B", "latex": "",
             "source": {"file": "t.pdf"}},
        ],
        "observables": [], "dosing": [], "gaps": [],
        "output_constraints": [], "phase_gates": [],
        "provenance_summary": PROV,
    }


def _write(tmp: Path, cpp: str, artifact: dict):
    cpp_p = tmp / "model.cpp"
    art_p = tmp / "artifact.yaml"
    cpp_p.write_text(textwrap.dedent(cpp))
    art_p.write_text(yaml.dump(artifact, default_flow_style=False))
    return str(cpp_p), str(art_p)


def _outcome(result: dict, state: str) -> str:
    for o in result.get("outcomes", []):
        if o["state"] == state:
            return o["outcome"]
    return "NOT_FOUND"


# ===========================================================================
# Tests
# ===========================================================================

@skip_no_r
def test_steady_state_correct_passes(tmp_path):
    """SS intent + correct ODE → PASS for both states."""
    artifact = _make_artifact([
        {"steady_state_baseline": "steady_state", "baseline_intent_confirmed": True},
        {"steady_state_baseline": "steady_state", "baseline_intent_confirmed": True},
    ])
    cpp_p, art_p = _write(tmp_path, CORRECT_CPP, artifact)

    result = run_structural_gate(art_p, cpp_p, threshold=1e-4)

    assert result["status"] == "PASS", f"SS correct model must PASS; got {result}"
    assert _outcome(result, "A") == "PASS"
    assert _outcome(result, "B") == "PASS"


@skip_no_r
def test_steady_state_broken_fails(tmp_path):
    """SS intent + missing ODE term → FAIL for state A.

    Proves disarming non_resting states did NOT break the original gate.
    A steady-state model with a structural bug must still FAIL.
    """
    artifact = _make_artifact([
        {"steady_state_baseline": "steady_state", "baseline_intent_confirmed": True},
        {"steady_state_baseline": "steady_state", "baseline_intent_confirmed": True},
    ])
    cpp_p, art_p = _write(tmp_path, BROKEN_CPP, artifact)

    result = run_structural_gate(art_p, cpp_p, threshold=1e-4)

    assert result["status"] == "FAIL", (
        f"SS model with missing ODE term must FAIL; got {result}"
    )
    assert _outcome(result, "A") == "FAIL"
    assert _outcome(result, "B") == "PASS"  # B is correct


@skip_no_r
def test_non_resting_not_flagged(tmp_path):
    """non_resting intent + dxdt≠0 → EXPECTED (not a flag, not FAIL).

    This is the critical false-positive prevention test. An oscillatory or
    circadian model intentionally starts away from steady state. The gate
    must NOT fail it when the intent is declared.
    """
    artifact = _make_artifact([
        # A has non_resting intent — its dxdt≠0 is expected
        {"steady_state_baseline": "non_resting",
         "baseline_intent_confirmed": True,
         "baseline_evidence": "Paper: initialized at circadian trough"},
        {"steady_state_baseline": "steady_state", "baseline_intent_confirmed": True},
    ])
    cpp_p, art_p = _write(tmp_path, BROKEN_CPP, artifact)

    result = run_structural_gate(art_p, cpp_p, threshold=1e-4)

    # A should be EXPECTED (dxdt≠0 but declared non_resting)
    assert _outcome(result, "A") == "EXPECTED", (
        f"non_resting state with dxdt≠0 must be EXPECTED, not FAIL; "
        f"got {_outcome(result, 'A')}\nfull result: {result}"
    )
    # Overall status must NOT be FAIL (A is disarmed)
    assert result["status"] != "FAIL", (
        f"A non_resting state must not cause FAIL status; got {result['status']}"
    )
    # B is steady_state and correct → PASS
    assert _outcome(result, "B") == "PASS"


@skip_no_r
def test_non_resting_at_rest_is_suspicious(tmp_path):
    """non_resting declared but model IS at rest → SUSPICIOUS (review flag).

    Paper says non-resting but the state has dxdt≈0 — possible extraction error
    in the IC or ODE.  Must be flagged for human review.
    """
    artifact = _make_artifact([
        # A has non_resting intent but the CORRECT cpp puts it at exact SS
        {"steady_state_baseline": "non_resting",
         "baseline_intent_confirmed": True,
         "baseline_evidence": "Paper: claims circadian baseline"},
        {"steady_state_baseline": "steady_state", "baseline_intent_confirmed": True},
    ])
    cpp_p, art_p = _write(tmp_path, CORRECT_CPP, artifact)

    result = run_structural_gate(art_p, cpp_p, threshold=1e-4)

    assert _outcome(result, "A") == "SUSPICIOUS", (
        f"non_resting declared but dxdt≈0 must be SUSPICIOUS; "
        f"got {_outcome(result, 'A')}"
    )
    assert result["status"] in ("needs_review", "FAIL"), (
        "SUSPICIOUS finding must surface in status"
    )


@skip_no_r
def test_unknown_intent_is_unconfirmed_flag(tmp_path):
    """unknown intent + dxdt≠0 → UNCONFIRMED_FLAG (not a hard FAIL).

    The scientist hasn't confirmed the baseline intent, so the gate cannot
    distinguish "structural bug" from "intended non-resting baseline."
    Must flag but not treat as definitive FAIL.
    """
    artifact = _make_artifact([
        {"steady_state_baseline": "unknown", "baseline_intent_confirmed": False},
        {"steady_state_baseline": "steady_state", "baseline_intent_confirmed": True},
    ])
    cpp_p, art_p = _write(tmp_path, BROKEN_CPP, artifact)

    result = run_structural_gate(art_p, cpp_p, threshold=1e-4)

    assert _outcome(result, "A") == "UNCONFIRMED_FLAG", (
        f"unknown intent must produce UNCONFIRMED_FLAG; got {_outcome(result, 'A')}"
    )
    # Status is needs_review, not hard FAIL
    assert result["status"] == "needs_review", (
        f"UNCONFIRMED_FLAG must produce needs_review, not FAIL; got {result['status']}"
    )


def test_missing_artifact_returns_error():
    result = run_structural_gate("/nonexistent/artifact.yaml", threshold=1e-4)
    assert result["status"] == "error"
