"""Tests for plausibility_gate.py.

Failure-class coverage:

  A mAb tissue partition coefficient orders of magnitude above the physical
  range was accepted during PD calibration because it made the fit work.  It
  only worked because it was compensating for a structural PK bug.  The
  physical range for mAb partition into LN is 0.05–0.5 (Shah 2013 /
  qsp-priors).

Five guarantees, each proven by a test:
  1. mAb Kp_LN far above physical range → FAIL (gate fires on failure class)
  2. mAb Kp_LN = 0.15 (in-range) → PASS (no false positive on correct value)
  3. mAb PK params all in range → PASS
  4. mAb CL far above range → FAIL with structural-cause message
  5. Param with no matching prior → INDETERMINATE, not PASS (silent PASS is the failure mode)
  6. Small-molecule CL does NOT trigger mAb rule (entity-type keying works)
  7. Untagged param with no matching rule → INDETERMINATE
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from plausibility_gate import check_plausibility

PLUGIN_ROOT = Path(__file__).resolve().parent.parent.parent
PRIORS_PATH = str(PLUGIN_ROOT / "tools" / "qsp_priors.yaml")


def _make_artifact(params: list[dict]) -> dict:
    """Minimal valid artifact with a custom params list."""
    return {
        "meta": {
            "paper_title": "Test",
            "doi": "test",
            "model_name": "test",
            "extraction_date": "2026-01-01",
            "pdf_files": ["test.pdf"],
        },
        "states": [],
        "params": params,
        "ode": [],
        "observables": [],
        "dosing": [],
        "gaps": [],
        "output_constraints": [],
        "phase_gates": [],
        "provenance_summary": {"total_params": len(params), "round_trip_verified": 0},
    }


def _p(name: str, value: float, units: str, entity_type: str | None = None) -> dict:
    d = {
        "name": name,
        "value": value,
        "units": units,
        "source": {"file": "test.pdf"},
        "confidence": "high",
    }
    if entity_type is not None:
        d["entity_type"] = entity_type
    return d


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_implausible_mab_partition_LN_fails(tmp_path):
    """mAb Kp_LN = 211,500 (orders of magnitude above physical range) → FAIL.

    Physical range from qsp-priors: [0.05, 0.5] for monoclonal_antibody.
    A value this far outside the range signals a compensating error masking
    a structural PK bug — this is the failure class the gate exists to catch.
    """
    artifact = _make_artifact([
        _p("drug_partition_LN", 211_500.0, "dimensionless",
           entity_type="monoclonal_antibody"),
    ])
    artifact_path = tmp_path / "artifact.yaml"
    artifact_path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(artifact_path), PRIORS_PATH)

    assert result["status"] == "FAIL", (
        f"mAb Kp_LN=211,500 must FAIL; got status={result['status']}"
    )
    assert result["n_violations"] >= 1
    v = result["violations"][0]
    assert v["value"] == 211_500.0
    assert v["entity_type"] == "monoclonal_antibody"
    assert "upstream structural cause" in v["message"].lower(), (
        f"Message must reference structural cause; got: {v['message'][:200]}"
    )
    assert "0.5" in v["message"] or "physical" in v["message"].lower()


def test_plausible_mab_partition_LN_passes(tmp_path):
    """mAb Kp_LN = 0.15 (within [0.05, 0.5]) → PASS, zero false positive."""
    artifact = _make_artifact([
        _p("drug_partition_LN", 0.15, "dimensionless",
           entity_type="monoclonal_antibody"),
    ])
    artifact_path = tmp_path / "artifact.yaml"
    artifact_path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(artifact_path), PRIORS_PATH)

    assert result["status"] == "PASS", (
        f"mAb Kp_LN=0.15 should PASS; got {result}"
    )
    assert result["n_violations"] == 0
    assert result["n_checked"] >= 1, "Gate must have evaluated this param"


def test_correct_mab_pk_params_pass(tmp_path):
    """Standard mAb PK parameters tagged monoclonal_antibody → all PASS."""
    artifact = _make_artifact([
        _p("CL",  0.00638, "L/hr",  entity_type="monoclonal_antibody"),
        _p("Vc",  2.93,    "L",     entity_type="monoclonal_antibody"),
        _p("ka",  0.012,   "1/hr",  entity_type="monoclonal_antibody"),
    ])
    artifact_path = tmp_path / "artifact.yaml"
    artifact_path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(artifact_path), PRIORS_PATH)

    assert result["status"] == "PASS", (
        f"Correct mAb PK params should PASS; got {result}"
    )
    assert result["n_violations"] == 0


def test_inflated_mab_cl_fails(tmp_path):
    """mAb CL = 0.5 L/hr (~80× normal) → FAIL with structural-cause message."""
    artifact = _make_artifact([
        _p("CL", 0.5, "L/hr", entity_type="monoclonal_antibody"),
    ])
    artifact_path = tmp_path / "artifact.yaml"
    artifact_path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(artifact_path), PRIORS_PATH)

    assert result["status"] == "FAIL"
    assert any(v["param"] == "CL" for v in result["violations"])
    msg = next(v["message"] for v in result["violations"] if v["param"] == "CL")
    assert "upstream structural cause" in msg.lower()


def test_untagged_param_is_indeterminate_not_pass(tmp_path):
    """A param with no entity_type tag and no matching "any" rule → INDETERMINATE.

    This is the critical guarantee: a silent PASS on an unchecked parameter is
    the failure mode — INDETERMINATE forces the user to decide whether the
    parameter needs a prior, not to silently assume verification occurred.

    kon_IFNa is a real mAb binding parameter.  It has no matching rule in
    qsp_priors.yaml (no "any"-type rule covers kon).  Without an entity_type
    tag it cannot match the entity-specific mAb rules either.
    Result must be INDETERMINATE, not PASS.
    """
    artifact = _make_artifact([
        # Real parameter name; no entity_type tag; no matching prior rule
        _p("kon_IFNa", 3.6e-4, "1/(pM*hr)"),
    ])
    artifact_path = tmp_path / "artifact.yaml"
    artifact_path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(artifact_path), PRIORS_PATH)

    assert result["status"] == "indeterminate", (
        f"Untagged param with no prior must be INDETERMINATE, not PASS; got {result['status']}"
    )
    assert result["n_indeterminate"] >= 1
    assert result["n_violations"] == 0
    names = [p["param"] for p in result["indeterminate"]]
    assert "kon_IFNa" in names


def test_small_molecule_cl_not_flagged_by_mab_rule(tmp_path):
    """Small-molecule CL = 50 L/hr does NOT trigger the mAb CL rule.

    Hepatic-extracted small molecules have CL 10–100 L/hr — many orders of
    magnitude above the mAb range [3e-4, 0.05] L/hr.  If entity-type keying
    is working, this must NOT be flagged as a violation.  Without entity-type
    keying, it would produce a false positive on every small-molecule model.
    """
    artifact = _make_artifact([
        # entity_type = small_molecule — must NOT match the mAb CL rule
        _p("CL", 50.0, "L/hr", entity_type="small_molecule"),
    ])
    artifact_path = tmp_path / "artifact.yaml"
    artifact_path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(artifact_path), PRIORS_PATH)

    # Must not be a FAIL (no false positive from mAb rule)
    assert result["status"] != "FAIL", (
        f"Small-molecule CL=50 L/hr must NOT trigger the mAb CL rule; got {result}"
    )
    # No mAb violations
    mab_violations = [v for v in result.get("violations", [])
                      if v.get("rule_entity") == "monoclonal_antibody"]
    assert len(mab_violations) == 0, (
        f"mAb rule must not fire on small_molecule param; got {mab_violations}"
    )


def test_missing_artifact_returns_error():
    """Non-existent artifact path → error, no crash."""
    result = check_plausibility("/nonexistent/artifact.yaml", PRIORS_PATH)
    assert result["status"] == "error"
    assert "artifact" in result["message"].lower()


def test_skin_partition_mab_implausible(tmp_path):
    """mAb skin Kp far above range → FAIL."""
    artifact = _make_artifact([
        _p("drug_partition_skin", 84_600.0, "dimensionless",
           entity_type="monoclonal_antibody"),
    ])
    artifact_path = tmp_path / "artifact.yaml"
    artifact_path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(artifact_path), PRIORS_PATH)

    assert result["status"] == "FAIL"
    v = result["violations"][0]
    assert "upstream structural cause" in v["message"].lower()
    assert v["entity_type"] == "monoclonal_antibody"
