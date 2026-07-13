"""Tests for modality-keyed priors — small_molecule, peptide, adc.

Two-direction validation for each modality:
  - Same numeric value that fails for mAb PASSES for small_molecule (modality selection)
  - A value outside the small_molecule range FAILS (gate still works for SM)
  - peptide CL in range PASSES
  - parameter with no prior for its modality → INDETERMINATE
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
    return {
        "meta": {
            "paper_title": "T", "doi": "t", "model_name": "t",
            "extraction_date": "2026-01-01", "pdf_files": ["t.pdf"],
        },
        "states": [], "params": params, "ode": [],
        "observables": [], "dosing": [], "gaps": [],
        "output_constraints": [], "phase_gates": [],
        "provenance_summary": {"total_params": len(params), "round_trip_verified": 0},
    }


def _p(name, value, units, entity_type=None):
    d = {"name": name, "value": value, "units": units,
         "source": {"file": "t.pdf"}, "confidence": "high"}
    if entity_type:
        d["entity_type"] = entity_type
    return d


# ---------------------------------------------------------------------------
# Key test: same value, different modality → different verdict
# ---------------------------------------------------------------------------

def test_mab_cl_fails_sm_cl_passes_at_same_value(tmp_path):
    """CL = 50 L/hr: fails mAb range, passes small_molecule range.

    This is the central modality-selection guarantee: the SAME numeric value
    must produce FAIL for one modality and PASS for another.
    Arithmetic: 50 L/hr >> mAb hi=0.05; 50 L/hr is within SM [0.005, 250].
    """
    art_mab = _make_artifact([_p("CL", 50.0, "L/hr", "monoclonal_antibody")])
    art_sm  = _make_artifact([_p("CL", 50.0, "L/hr", "small_molecule")])

    path_mab = tmp_path / "mab.yaml"
    path_sm  = tmp_path / "sm.yaml"
    path_mab.write_text(yaml.dump(art_mab))
    path_sm.write_text(yaml.dump(art_sm))

    res_mab = check_plausibility(str(path_mab), PRIORS_PATH)
    res_sm  = check_plausibility(str(path_sm),  PRIORS_PATH)

    assert res_mab["status"] == "FAIL", (
        f"CL=50 L/hr must FAIL for mAb; got {res_mab['status']}"
    )
    assert res_sm["status"] == "PASS", (
        f"CL=50 L/hr must PASS for small_molecule; got {res_sm['status']}"
    )


def test_sm_cl_extreme_high_fails(tmp_path):
    """Small-molecule CL = 10,000 L/hr >> max 250 → FAIL."""
    artifact = _make_artifact([_p("CL", 10_000.0, "L/hr", "small_molecule")])
    path = tmp_path / "art.yaml"
    path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(path), PRIORS_PATH)

    assert result["status"] == "FAIL", (
        f"SM CL=10,000 L/hr must FAIL; got {result}"
    )
    v = result["violations"][0]
    assert "upstream structural cause" in v["message"].lower()


def test_sm_cl_normal_passes(tmp_path):
    """Small-molecule CL = 5 L/hr (typical oral drug) → PASS."""
    artifact = _make_artifact([_p("CL", 5.0, "L/hr", "small_molecule")])
    path = tmp_path / "art.yaml"
    path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(path), PRIORS_PATH)

    assert result["status"] == "PASS", (
        f"SM CL=5 L/hr should PASS; got {result}"
    )


def test_peptide_cl_in_range_passes(tmp_path):
    """Peptide CL = 0.5 L/hr (e.g. GLP-1 analog) → PASS."""
    artifact = _make_artifact([_p("CL", 0.5, "L/hr", "peptide")])
    path = tmp_path / "art.yaml"
    path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(path), PRIORS_PATH)

    assert result["status"] == "PASS", (
        f"Peptide CL=0.5 L/hr should PASS; got {result}"
    )


def test_peptide_cl_extreme_fails(tmp_path):
    """Peptide CL = 500 L/hr >> max 12 → FAIL."""
    artifact = _make_artifact([_p("CL", 500.0, "L/hr", "peptide")])
    path = tmp_path / "art.yaml"
    path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(path), PRIORS_PATH)

    assert result["status"] == "FAIL", (
        f"Peptide CL=500 L/hr must FAIL; got {result}"
    )


def test_adc_cl_in_range_passes(tmp_path):
    """ADC CL = 0.005 L/hr (slower than typical mAb) → PASS."""
    artifact = _make_artifact([_p("CL", 0.005, "L/hr", "adc")])
    path = tmp_path / "art.yaml"
    path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(path), PRIORS_PATH)

    assert result["status"] == "PASS", (
        f"ADC CL=0.005 L/hr should PASS; got {result}"
    )


def test_sm_partition_high_passes_mab_would_fail(tmp_path):
    """SM skin Kp = 20 (lipophilic): within SM range [0.01,500]; outside mAb range [0.005,0.5].

    Arithmetic: 20 >> mAb hi=0.5 → would FAIL as mAb.
    SM range [0.01, 500]: 20 is within → PASS.
    """
    art_sm  = _make_artifact([_p("drug_partition_skin", 20.0, "dimensionless", "small_molecule")])
    art_mab = _make_artifact([_p("drug_partition_skin", 20.0, "dimensionless", "monoclonal_antibody")])

    path_sm  = tmp_path / "sm.yaml"
    path_mab = tmp_path / "mab.yaml"
    path_sm.write_text(yaml.dump(art_sm))
    path_mab.write_text(yaml.dump(art_mab))

    res_sm  = check_plausibility(str(path_sm),  PRIORS_PATH)
    res_mab = check_plausibility(str(path_mab), PRIORS_PATH)

    assert res_sm["status"] == "PASS", (
        f"SM Kp_skin=20 must PASS (lipophilic SM is expected); got {res_sm}"
    )
    assert res_mab["status"] == "FAIL", (
        f"mAb Kp_skin=20 must FAIL (40× above mAb upper bound); got {res_mab}"
    )


def test_no_prior_for_modality_is_indeterminate(tmp_path):
    """A modality with no matching rules → INDETERMINATE, not PASS.

    'other' entity_type has no rules in qsp_priors.yaml.  A param tagged
    entity_type=other must be INDETERMINATE — the gate cannot verify it.
    """
    artifact = _make_artifact([
        _p("some_rate", 0.05, "1/hr", entity_type="other"),
    ])
    path = tmp_path / "art.yaml"
    path.write_text(yaml.dump(artifact))

    result = check_plausibility(str(path), PRIORS_PATH)

    assert result["status"] == "indeterminate", (
        f"entity_type=other with no rules must be INDETERMINATE; got {result['status']}"
    )
    assert result["n_indeterminate"] >= 1
