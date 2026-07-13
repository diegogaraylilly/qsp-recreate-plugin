"""Tests for characterize_model.py.

Covers:
  - write mode: proposals written into artifact, scientist_confirmed=False
  - validate mode: detects unconfirmed states/params, returns incomplete
  - confirm mode: mark_confirmed sets all flags True, returns ready
  - no silent auto-decision: code path that sets confirmed=True without
    explicit scientist action is verified absent
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from characterize_model import (
    write_characterization,
    validate_characterization,
    mark_confirmed,
)


def _minimal_artifact(states=None, params=None) -> dict:
    return {
        "meta": {
            "paper_title": "Test",
            "doi": "test",
            "model_name": "test",
            "extraction_date": "2026-01-01",
            "pdf_files": ["test.pdf"],
        },
        "states": states or [],
        "params": params or [],
        "ode": [], "observables": [], "dosing": [], "gaps": [],
        "output_constraints": [], "phase_gates": [],
        "provenance_summary": {"total_params": len(params or []),
                               "round_trip_verified": 0},
    }


def _write(path: Path, data: dict) -> str:
    p = str(path)
    with open(p, "w") as f:
        yaml.dump(data, f, default_flow_style=False)
    return p


# ---------------------------------------------------------------------------
# write_characterization
# ---------------------------------------------------------------------------

def test_write_sets_proposals_not_confirmed(tmp_path):
    """Write mode populates states and params but leaves confirmed=False."""
    artifact = _minimal_artifact(
        states=[{"name": "IFNa", "initial": 0.001, "units": "nmol",
                 "source": {"file": "test.pdf"}}],
        params=[{"name": "CL", "value": 0.006, "units": "L/hr",
                 "source": {"file": "test.pdf"}, "confidence": "high"}],
    )
    art_path = _write(tmp_path / "artifact.yaml", artifact)

    proposals = {
        "states": [
            {"name": "IFNa",
             "steady_state_baseline": "steady_state",
             "baseline_evidence": "Paper p4: 'initialized at drug-free SS'"}
        ],
        "params": [
            {"name": "CL",
             "entity_type": "monoclonal_antibody",
             "entity_evidence": "Methods: 'anifrolumab, IgG1 mAb'"}
        ],
    }
    prop_path = _write(tmp_path / "proposals.yaml", proposals)

    result = write_characterization(art_path, prop_path)
    assert result["status"] == "written"
    assert result["n_states_written"] == 1
    assert result["n_params_written"] == 1

    # Read back and verify
    with open(art_path) as f:
        written = yaml.safe_load(f)

    state = written["states"][0]
    assert state["steady_state_baseline"] == "steady_state"
    assert state["baseline_intent_confirmed"] is False  # not confirmed yet
    assert "drug-free SS" in state["baseline_evidence"]

    param = written["params"][0]
    assert param["entity_type"] == "monoclonal_antibody"
    assert param["modality_confirmed"] is False
    # entity evidence goes in its own field, not variability_note
    assert param.get("entity_evidence") == "Methods: 'anifrolumab, IgG1 mAb'"
    # variability_note must be untouched (None or absent, not contaminated)
    assert param.get("variability_note") is None or \
           "entity_evidence" not in (param.get("variability_note") or "")

    char = written["characterization"]
    assert char["scientist_confirmed"] is False


def test_write_non_resting_recorded(tmp_path):
    """Non-resting baseline correctly written and appears in summary list."""
    artifact = _minimal_artifact(
        states=[
            {"name": "CLOCK", "initial": 0.5, "units": "AU",
             "source": {"file": "test.pdf"}},
        ],
    )
    art_path = _write(tmp_path / "artifact.yaml", artifact)
    proposals = {
        "states": [
            {"name": "CLOCK",
             "steady_state_baseline": "non_resting",
             "baseline_evidence": "Paper p2: 'initialized at circadian trough'"}
        ],
        "params": [],
    }
    prop_path = _write(tmp_path / "proposals.yaml", proposals)

    write_characterization(art_path, prop_path)
    with open(art_path) as f:
        written = yaml.safe_load(f)

    assert written["characterization"]["states_non_resting"] == ["CLOCK"]
    assert written["states"][0]["steady_state_baseline"] == "non_resting"
    assert written["states"][0]["baseline_intent_confirmed"] is False


# ---------------------------------------------------------------------------
# validate_characterization
# ---------------------------------------------------------------------------

def test_validate_incomplete_before_characterization(tmp_path):
    """Artifact with no baseline flags → incomplete."""
    artifact = _minimal_artifact(
        states=[{"name": "A", "initial": 1.0, "units": "nmol",
                 "source": {"file": "test.pdf"}}],
        params=[{"name": "k", "value": 0.1, "units": "1/hr",
                 "source": {"file": "test.pdf"}, "confidence": "high"}],
    )
    art_path = _write(tmp_path / "artifact.yaml", artifact)

    result = validate_characterization(art_path)
    assert result["status"] != "ready"
    assert result["ready_for_structural_gate"] is False
    assert result["ready_for_plausibility_gate"] is False
    assert result["n_issues"] > 0


def test_validate_unconfirmed_after_write(tmp_path):
    """After write (before confirm) → unconfirmed, not ready."""
    artifact = _minimal_artifact(
        states=[{"name": "IFNa", "initial": 0.001, "units": "nmol",
                 "source": {"file": "test.pdf"}}],
        params=[{"name": "CL", "value": 0.006, "units": "L/hr",
                 "source": {"file": "test.pdf"}, "confidence": "high"}],
    )
    art_path = _write(tmp_path / "artifact.yaml", artifact)

    proposals = {
        "states": [{"name": "IFNa", "steady_state_baseline": "steady_state",
                    "baseline_evidence": "p4"}],
        "params": [{"name": "CL", "entity_type": "monoclonal_antibody",
                    "entity_evidence": "Methods"}],
    }
    prop_path = _write(tmp_path / "proposals.yaml", proposals)
    write_characterization(art_path, prop_path)

    result = validate_characterization(art_path)
    assert result["status"] == "unconfirmed"
    assert result["ready_for_structural_gate"] is False


def test_validate_ready_after_confirm(tmp_path):
    """After write + confirm → status ready, both gates unlocked."""
    artifact = _minimal_artifact(
        states=[{"name": "IFNa", "initial": 0.001, "units": "nmol",
                 "source": {"file": "test.pdf"}}],
        params=[{"name": "CL", "value": 0.006, "units": "L/hr",
                 "source": {"file": "test.pdf"}, "confidence": "high"}],
    )
    art_path = _write(tmp_path / "artifact.yaml", artifact)

    proposals = {
        "states": [{"name": "IFNa", "steady_state_baseline": "steady_state",
                    "baseline_evidence": "p4"}],
        "params": [{"name": "CL", "entity_type": "monoclonal_antibody",
                    "entity_evidence": "Methods"}],
    }
    prop_path = _write(tmp_path / "proposals.yaml", proposals)
    write_characterization(art_path, prop_path)
    mark_confirmed(art_path)

    result = validate_characterization(art_path)
    assert result["status"] == "ready", (
        f"Expected ready after confirm; got {result}"
    )
    assert result["ready_for_structural_gate"] is True
    assert result["ready_for_plausibility_gate"] is True


def test_no_silent_auto_confirm(tmp_path):
    """write_characterization must NEVER set scientist_confirmed=True."""
    artifact = _minimal_artifact(
        states=[{"name": "A", "initial": 1.0, "units": "nmol",
                 "source": {"file": "test.pdf"}}],
    )
    art_path = _write(tmp_path / "artifact.yaml", artifact)
    proposals = {
        "states": [{"name": "A", "steady_state_baseline": "steady_state",
                    "baseline_evidence": "p1"}],
        "params": [],
    }
    prop_path = _write(tmp_path / "proposals.yaml", proposals)
    write_characterization(art_path, prop_path)

    with open(art_path) as f:
        written = yaml.safe_load(f)

    # The core guarantee: write never sets confirmed
    assert written["characterization"]["scientist_confirmed"] is False, (
        "write_characterization must not set scientist_confirmed=True — "
        "only mark_confirmed (called after scientist AskUserQuestion) may do this"
    )
    for s in written["states"]:
        assert s.get("baseline_intent_confirmed", False) is False


def test_mark_confirmed_does_not_confirm_items_added_after_proposal(tmp_path):
    """States/params added AFTER write_characterization must not be confirmed by mark_confirmed."""
    # Start with one state
    artifact = _minimal_artifact(
        states=[{"name": "IFNa", "initial": 0.001, "units": "nmol",
                 "source": {"file": "test.pdf"}}],
        params=[],
    )
    art_path = _write(tmp_path / "artifact.yaml", artifact)

    proposals = {
        "states": [{"name": "IFNa", "steady_state_baseline": "steady_state",
                    "baseline_evidence": "p4"}],
        "params": [],
    }
    prop_path = _write(tmp_path / "proposals.yaml", proposals)
    write_characterization(art_path, prop_path)

    # Simulate a new state added after write (as if extraction resumed)
    with open(art_path) as f:
        art = yaml.safe_load(f)
    art["states"].append({
        "name": "NEW_STATE",
        "initial": 0.0,
        "units": "nmol",
        "source": {"file": "test.pdf"},
        "steady_state_baseline": "steady_state",  # set directly, bypassing characterizer
    })
    with open(art_path, "w") as f:
        yaml.dump(art, f, default_flow_style=False)

    mark_confirmed(art_path)

    with open(art_path) as f:
        confirmed = yaml.safe_load(f)

    # IFNa was proposed and shown → should be confirmed
    ifna = next(s for s in confirmed["states"] if s["name"] == "IFNa")
    assert ifna["baseline_intent_confirmed"] is True

    # NEW_STATE was not in proposals and was not shown to scientist → must NOT be confirmed
    new_s = next(s for s in confirmed["states"] if s["name"] == "NEW_STATE")
    assert new_s.get("baseline_intent_confirmed", False) is False, (
        "mark_confirmed must not confirm states not included in the original proposals"
    )


def test_validate_blocks_gates_on_fresh_extraction(tmp_path):
    """A freshly-extracted artifact (states+params, no characterization) must block both gates."""
    # This is the exact state after Stages 3–4: states and params exist, Stage 4.5 has not run.
    artifact = _minimal_artifact(
        states=[
            {"name": "IFNa",   "initial": 0.001, "units": "nmol", "source": {"file": "t.pdf"}},
            {"name": "IFNAR1", "initial": 0.720, "units": "nmol", "source": {"file": "t.pdf"}},
        ],
        params=[
            {"name": "CL",    "value": 0.006, "units": "L/hr", "source": {"file": "t.pdf"}, "confidence": "high"},
            {"name": "kon",   "value": 3.6e8, "units": "1/(h·nmol/L)", "source": {"file": "t.pdf"}, "confidence": "high"},
        ],
    )
    art_path = _write(tmp_path / "artifact.yaml", artifact)

    result = validate_characterization(art_path)

    assert result["ready_for_structural_gate"] is False, (
        "Fresh artifact with no characterization must block structural gate"
    )
    assert result["ready_for_plausibility_gate"] is False, (
        "Fresh artifact with no characterization must block plausibility gate"
    )
    assert result["n_issues"] >= 4, (
        f"Expected ≥4 issues (2 states + 2 params without characterization), got {result['n_issues']}"
    )


def test_full_confirm_cycle_unblocks_both_gates(tmp_path):
    """Complete write → confirm cycle on all items → both gates unlocked."""
    artifact = _minimal_artifact(
        states=[
            {"name": "IFNa",   "initial": 0.001, "units": "nmol", "source": {"file": "t.pdf"}},
            {"name": "IFNAR1", "initial": 0.720, "units": "nmol", "source": {"file": "t.pdf"}},
        ],
        params=[
            {"name": "CL",  "value": 0.006, "units": "L/hr", "source": {"file": "t.pdf"}, "confidence": "high"},
            {"name": "kon", "value": 3.6e8, "units": "1/(h·nmol/L)", "source": {"file": "t.pdf"}, "confidence": "high"},
        ],
    )
    art_path = _write(tmp_path / "artifact.yaml", artifact)

    proposals = {
        "states": [
            {"name": "IFNa",   "steady_state_baseline": "steady_state", "baseline_evidence": "p4"},
            {"name": "IFNAR1", "steady_state_baseline": "steady_state", "baseline_evidence": "p4"},
        ],
        "params": [
            {"name": "CL",  "entity_type": "monoclonal_antibody", "entity_evidence": "Methods"},
            {"name": "kon", "entity_type": "monoclonal_antibody", "entity_evidence": "Table S2"},
        ],
    }
    prop_path = _write(tmp_path / "proposals.yaml", proposals)

    write_characterization(art_path, prop_path)
    mark_confirmed(art_path)

    result = validate_characterization(art_path)
    assert result["status"] == "ready"
    assert result["ready_for_structural_gate"] is True
    assert result["ready_for_plausibility_gate"] is True
    assert result["n_issues"] == 0
