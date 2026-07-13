"""characterize_model.py — write or validate the characterization block.

This tool has two jobs:

1. WRITE mode (--write): merge agent-proposed characterization into the artifact.
   The agent (model-characterizer) reads the paper and proposes per-state
   baseline intents and per-param modalities; this tool writes them into the
   artifact YAML.  Sets scientist_confirmed=False — the values are proposals
   until the scientist confirms them via the escalation trigger.

2. VALIDATE mode (--validate): check that every state has a confirmed
   steady_state_baseline and every param has a confirmed entity_type before
   the structural gate or plausibility gate is allowed to run.  Returns a
   structured JSON report.

HARD RULE: Neither the structural gate nor the plausibility gate should be
called with `scientist_confirmed=False` in the characterization block.
The supervisor is responsible for enforcing this ordering.

Usage:
    # Write characterization proposals from agent output:
    python tools/characterize_model.py --write \\
        --artifact output/<paper>/model_artifact.yaml \\
        --proposals output/<paper>/characterization_proposals.yaml

    # Validate that characterization is complete and confirmed:
    python tools/characterize_model.py --validate \\
        --artifact output/<paper>/model_artifact.yaml

Returns JSON to stdout.
Exit: 0 = OK, 1 = incomplete/unconfirmed, 2 = error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml


def _load_yaml(path: str) -> dict:
    with open(path) as f:
        return yaml.safe_load(f) or {}


def _save_yaml(path: str, data: dict) -> None:
    with open(path, "w") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True, sort_keys=False)


def write_characterization(artifact_path: str, proposals_path: str) -> dict:
    """Merge agent proposals into the artifact YAML.

    Proposals YAML format:
        states:
          - name: IFNa
            steady_state_baseline: steady_state   # or non_resting / unknown
            baseline_evidence: "Paper page 4: 'the model is initialized at
              drug-free steady state'"
          - name: CLOCK_gene
            steady_state_baseline: non_resting
            baseline_evidence: "Paper page 2: 'initial conditions reflect the
              circadian trough at t=0'"
        params:
          - name: CL
            entity_type: monoclonal_antibody
            entity_evidence: "Methods: 'anifrolumab, a human IgG1 monoclonal
              antibody'"
          - name: k_IFNa_clear
            entity_type: endogenous_protein
            entity_evidence: "Table S2: endogenous IFNα clearance rate"
        characterization_notes: "Optional free text"

    Sets scientist_confirmed=False on all proposals — they are proposals until
    the scientist explicitly confirms them.
    """
    try:
        artifact = _load_yaml(artifact_path)
    except Exception as e:
        return {"status": "error", "message": f"artifact parse error: {e}"}

    try:
        proposals = _load_yaml(proposals_path)
    except Exception as e:
        return {"status": "error", "message": f"proposals parse error: {e}"}

    # Index states and params by name for fast lookup
    states_by_name = {s["name"]: s for s in artifact.get("states", [])}
    params_by_name = {p["name"]: p for p in artifact.get("params", [])}

    # Apply state proposals
    state_results = []
    for sp in proposals.get("states", []):
        name = sp.get("name", "")
        if name not in states_by_name:
            state_results.append({"name": name, "status": "not_found"})
            continue
        states_by_name[name]["steady_state_baseline"] = sp["steady_state_baseline"]
        states_by_name[name]["baseline_evidence"] = sp.get("baseline_evidence", "")
        states_by_name[name]["baseline_intent_confirmed"] = False
        states_by_name[name]["_in_characterization_proposal"] = True
        state_results.append({"name": name, "status": "written",
                               "proposed": sp["steady_state_baseline"]})

    # Apply param proposals
    param_results = []
    for pp in proposals.get("params", []):
        name = pp.get("name", "")
        if name not in params_by_name:
            param_results.append({"name": name, "status": "not_found"})
            continue
        params_by_name[name]["entity_type"] = pp["entity_type"]
        params_by_name[name]["modality_confirmed"] = False
        params_by_name[name]["_in_characterization_proposal"] = True
        if pp.get("entity_evidence"):
            params_by_name[name]["entity_evidence"] = pp["entity_evidence"]
        param_results.append({"name": name, "status": "written",
                               "proposed": pp["entity_type"]})

    # Update characterization block
    char = artifact.get("characterization") or {}
    char["scientist_confirmed"] = False
    char["characterization_notes"] = proposals.get("characterization_notes")
    char["states_non_resting"] = [
        s["name"] for s in artifact.get("states", [])
        if s.get("steady_state_baseline") == "non_resting"
    ]
    char["states_unknown"] = [
        s["name"] for s in artifact.get("states", [])
        if s.get("steady_state_baseline") == "unknown"
    ]
    char["modalities_found"] = sorted(set(
        p["entity_type"] for p in artifact.get("params", [])
        if p.get("entity_type")
    ))
    artifact["characterization"] = char

    _save_yaml(artifact_path, artifact)

    return {
        "status": "written",
        "scientist_confirmed": False,
        "state_results": state_results,
        "param_results": param_results,
        "n_states_written": sum(1 for r in state_results if r["status"] == "written"),
        "n_params_written": sum(1 for r in param_results if r["status"] == "written"),
        "not_found": [r["name"] for r in state_results + param_results
                      if r["status"] == "not_found"],
    }


def validate_characterization(artifact_path: str) -> dict:
    """Check that characterization is complete and confirmed.

    Returns:
        status: "ready" | "incomplete" | "unconfirmed" | "error"
        ready_for_structural_gate: bool
        ready_for_plausibility_gate: bool
        issues: list[str]
    """
    try:
        artifact = _load_yaml(artifact_path)
    except Exception as e:
        return {"status": "error", "message": f"artifact parse error: {e}"}

    char = artifact.get("characterization") or {}
    issues = []

    # Check overall confirmation
    if not char.get("scientist_confirmed", False):
        issues.append(
            "characterization.scientist_confirmed is False — scientist has not "
            "confirmed the baseline-intent and modality proposals"
        )

    # Check every state has a baseline intent
    for state in artifact.get("states", []):
        name = state.get("name", "?")
        intent = state.get("steady_state_baseline")
        if intent is None:
            issues.append(
                f"State '{name}' has no steady_state_baseline — run "
                f"model-characterizer and confirm with scientist"
            )
        elif not state.get("baseline_intent_confirmed", False):
            issues.append(
                f"State '{name}' baseline_intent_confirmed=False — "
                f"scientist has not confirmed proposed intent '{intent}'"
            )

    # Check every param has an entity_type
    for param in artifact.get("params", []):
        name = param.get("name", "?")
        et = param.get("entity_type")
        if et is None:
            issues.append(
                f"Param '{name}' has no entity_type — run model-characterizer"
            )
        elif not param.get("modality_confirmed", False):
            issues.append(
                f"Param '{name}' modality_confirmed=False — scientist has not "
                f"confirmed proposed modality '{et}'"
            )

    confirmed = len(issues) == 0

    return {
        "status":                    "ready" if confirmed else (
                                     "unconfirmed" if not char.get("scientist_confirmed")
                                     else "incomplete"),
        "ready_for_structural_gate": confirmed,
        "ready_for_plausibility_gate": confirmed,
        "n_issues":                  len(issues),
        "issues":                    issues,
    }


def mark_confirmed(artifact_path: str) -> dict:
    """Mark characterization as scientist-confirmed.

    Called by the supervisor ONLY after the scientist explicitly confirms
    via the AskUserQuestion escalation.  Sets baseline_intent_confirmed=True
    on all states and modality_confirmed=True on all params.
    """
    try:
        artifact = _load_yaml(artifact_path)
    except Exception as e:
        return {"status": "error", "message": f"artifact parse error: {e}"}

    n_states = 0
    for state in artifact.get("states", []):
        if state.get("_in_characterization_proposal") and \
           state.get("steady_state_baseline") is not None:
            state["baseline_intent_confirmed"] = True
            n_states += 1

    n_params = 0
    for param in artifact.get("params", []):
        if param.get("_in_characterization_proposal") and \
           param.get("entity_type") is not None:
            param["modality_confirmed"] = True
            n_params += 1

    char = artifact.get("characterization") or {}
    char["scientist_confirmed"] = True
    artifact["characterization"] = char

    _save_yaml(artifact_path, artifact)
    return {"status": "confirmed", "n_states_confirmed": n_states,
            "n_params_confirmed": n_params}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Characterize model baseline intent and parameter modalities."
    )
    parser.add_argument(
        "--mode", required=True, choices=["write", "validate", "confirm"],
        help="Operation mode: write proposals, validate readiness, or confirm scientist sign-off",
    )
    parser.add_argument("--artifact",  required=True, help="Path to model_artifact.yaml")
    parser.add_argument("--proposals", default=None,
                        help="Path to characterization_proposals.yaml (required for --mode write)")

    args = parser.parse_args()

    if not Path(args.artifact).exists():
        print(json.dumps({"status": "error",
                          "message": f"artifact not found: {args.artifact}"}))
        return 2

    if args.mode == "write":
        if not args.proposals or not Path(args.proposals).exists():
            print(json.dumps({"status": "error",
                              "message": f"proposals not found: {args.proposals}"}))
            return 2
        result = write_characterization(args.artifact, args.proposals)
    elif args.mode == "confirm":
        result = mark_confirmed(args.artifact)
    else:
        result = validate_characterization(args.artifact)

    print(json.dumps(result, indent=2))

    if result["status"] in ("ready", "written", "confirmed"):
        return 0
    elif result["status"] == "error":
        return 2
    else:
        return 1


if __name__ == "__main__":
    sys.exit(main())
