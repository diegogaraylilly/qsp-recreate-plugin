"""structural_gate.py — 4-outcome dxdt gate with baseline-intent interpretation.

Calls dxdt_gate.R to compute finite-difference dxdt at t=0 for every state,
then interprets each state's result against its declared `steady_state_baseline`
flag from the artifact.

FOUR OUTCOMES per state (dxdt compared to threshold)
─────────────────────────────────────────────────────
intent = steady_state,  |dxdt/x| < threshold  → PASS
  Correct: IC is at the resting steady state the paper states.

intent = steady_state,  |dxdt/x| ≥ threshold  → FAIL
  Original purpose of the gate: structural ODE bug (missing/wrong term)
  or a non-SS IC used with a paper that claims SS.

intent = non_resting,   |dxdt/x| ≥ threshold  → EXPECTED
  Not a flag. The paper declares this state's IC is intentionally non-resting.
  Record the value but do not fail. Disarming is per-state, not global.

intent = non_resting,   |dxdt/x| < threshold  → SUSPICIOUS
  Flag for human review. Paper says non-resting baseline but the state is at
  rest — possible IC or ODE extraction error. Never auto-resolve.

intent = unknown         (either dxdt magnitude)  → UNCONFIRMED_FLAG
  Treat mechanically as steady_state (flag if |dxdt/x| ≥ threshold), but
  mark the finding "unconfirmed baseline intent" so the scientist sees it is
  an assumption, not a verified judgment.

RATIONALE (encoded in the gate, not just docs)
  dxdt≠0 alone cannot distinguish "wrong ODE" from "intentionally non-resting
  baseline." Only the paper's stated intent disambiguates. That is why the
  steady_state_baseline flag is required and why it must be human-confirmed
  before this gate runs.

PRECONDITION
  characterize_model.py --validate must return ready_for_structural_gate=True
  before this tool is called. The supervisor enforces this.

Usage:
    python tools/structural_gate.py \\
        --artifact output/<paper>/model_artifact.yaml \\
        --cpp      output/<paper>/<paper>_model.cpp   \\
        --threshold 1e-4

Returns JSON. Exit: 0 = PASS, 1 = FAIL/SUSPICIOUS present, 2 = error.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
R_SCRIPT = PLUGIN_ROOT / "r_scripts" / "utils" / "dxdt_gate.R"

_OUTCOME_PASS         = "PASS"
_OUTCOME_FAIL         = "FAIL"
_OUTCOME_EXPECTED     = "EXPECTED"
_OUTCOME_SUSPICIOUS   = "SUSPICIOUS"
_OUTCOME_UNCONFIRMED  = "UNCONFIRMED_FLAG"


def _find_rscript() -> str | None:
    direct = shutil.which("Rscript")
    if direct:
        return direct
    for cmd in (
        ["bash", "-lc", "which Rscript"],
        ["bash", "-c", "module load R 2>/dev/null && which Rscript"],
    ):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            p = r.stdout.strip()
            if p and Path(p).is_file():
                return p
        except Exception:
            pass
    return None


def _load_intent_map(artifact_path: str) -> dict[str, dict]:
    """Return {state_name: {intent, confirmed, evidence}} from artifact."""
    try:
        with open(artifact_path) as f:
            art = yaml.safe_load(f) or {}
    except Exception:
        return {}
    result = {}
    for state in art.get("states", []):
        name = state.get("name", "")
        result[name] = {
            "intent":    state.get("steady_state_baseline"),      # None if not set
            "confirmed": state.get("baseline_intent_confirmed", False),
            "evidence":  state.get("baseline_evidence", ""),
        }
    return result


def _interpret(state: str, above_threshold: bool,
               intent_map: dict[str, dict], threshold: float,
               rel_dxdt: float | None) -> dict:
    """Apply the 4-outcome logic for one state."""
    info      = intent_map.get(state, {})
    intent    = info.get("intent")      # "steady_state" | "non_resting" | "unknown" | None
    confirmed = info.get("confirmed", False)
    evidence  = info.get("evidence", "")

    if intent is None:
        intent = "unknown"  # no characterization run yet

    # rel_dxdt is None when IC=0 (division undefined); treat as above-threshold unknown
    if rel_dxdt is None:
        rel_dxdt = float("inf") if above_threshold else 0.0

    if intent == "steady_state":
        if above_threshold:
            outcome = _OUTCOME_FAIL
            message = (
                f"steady_state IC declared but |dxdt/x|={abs(rel_dxdt):.3e} "
                f"exceeds threshold {threshold:.0e}. "
                "This signals a wrong or missing ODE term, or a non-SS IC used "
                "with a paper that claims steady-state initialization. "
                "Investigate before proceeding."
            )
        else:
            outcome = _OUTCOME_PASS
            message = f"|dxdt/x|={abs(rel_dxdt):.3e} below threshold — IC is at rest."

    elif intent == "non_resting":
        if above_threshold:
            outcome = _OUTCOME_EXPECTED
            message = (
                f"non_resting IC declared; |dxdt/x|={abs(rel_dxdt):.3e} above "
                f"threshold is expected and is NOT a flag. "
                f"Paper evidence: {evidence or '(not recorded)'}"
            )
        else:
            outcome = _OUTCOME_SUSPICIOUS
            message = (
                f"non_resting IC declared but |dxdt/x|={abs(rel_dxdt):.3e} is "
                f"BELOW threshold — state appears to be at rest, contradicting "
                f"the declared non-resting intent. Possible IC or ODE extraction "
                f"error. Review before proceeding. "
                f"Paper evidence: {evidence or '(not recorded)'}"
            )

    else:  # unknown
        if above_threshold:
            outcome = _OUTCOME_UNCONFIRMED
            message = (
                f"Baseline intent UNKNOWN; treating as steady_state (assumption). "
                f"|dxdt/x|={abs(rel_dxdt):.3e} exceeds threshold {threshold:.0e}. "
                "This may be a structural ODE bug OR an intentionally non-resting "
                "baseline — cannot distinguish without the scientist's confirmation "
                "of steady_state_baseline. Run model-characterizer and confirm."
            )
        else:
            outcome = _OUTCOME_UNCONFIRMED
            message = (
                f"Baseline intent UNKNOWN; treating as steady_state (assumption). "
                f"|dxdt/x|={abs(rel_dxdt):.3e} below threshold. "
                "No structural fault detected under the steady-state assumption."
            )

    return {
        "state":      state,
        "outcome":    outcome,
        "intent":     intent,
        "confirmed":  confirmed,
        "rel_dxdt":   rel_dxdt,
        "message":    message,
    }


def run_structural_gate(
    artifact_path: str,
    cpp_path: str | None = None,
    threshold: float = 1e-4,
    outdir: str | None = None,
) -> dict:
    """Run dxdt_gate.R and apply 4-outcome interpretation.

    Returns dict with:
      status:         "PASS" | "FAIL" | "needs_review" | "error"
                      PASS  = all SS states pass; no SUSPICIOUS findings
                      FAIL  = at least one FAIL outcome
                      needs_review = no FAIL but SUSPICIOUS or UNCONFIRMED_FLAG present
      outcomes:       list[dict] — per-state outcome details
      summary:        dict — count per outcome type
      max_rel_dxdt:   float
    """
    rscript = _find_rscript()
    if rscript is None:
        return {"status": "error",
                "message": "Rscript not found. Run: bash qsp-recreate-plugin/setup_r.sh"}

    if not Path(artifact_path).exists():
        return {"status": "error", "message": f"artifact not found: {artifact_path}"}

    intent_map = _load_intent_map(artifact_path)

    cmd = [rscript, str(R_SCRIPT), "--artifact", str(artifact_path),
           "--threshold", str(threshold)]
    if cpp_path:
        cmd += ["--cpp", str(cpp_path)]
    if outdir:
        cmd += ["--outdir", str(outdir)]

    env = dict(os.environ)
    env.pop("R_HOME", None)

    try:
        result = subprocess.run(cmd, capture_output=True, text=True,
                                timeout=300, env=env)
    except subprocess.TimeoutExpired:
        return {"status": "error", "message": "dxdt_gate.R timed out after 300s"}

    lines = [l for l in result.stdout.strip().split("\n") if l.strip()]
    if not lines:
        return {"status": "error", "message": "no output from dxdt_gate.R",
                "stderr": result.stderr[-2000:]}

    try:
        raw = json.loads(lines[-1])
    except json.JSONDecodeError:
        return {"status": "error", "message": "could not parse JSON from dxdt_gate.R",
                "raw": lines[-1][:500], "stderr": result.stderr[-1000:]}

    if raw.get("status") == "error":
        return raw

    # Apply 4-outcome interpretation to each state
    outcomes = []
    for ps in raw.get("per_state", []):
        state          = ps["state"]
        above          = ps.get("above_threshold", False)
        rel_dxdt       = ps.get("rel_dxdt")
        if rel_dxdt is not None:
            try:
                rel_dxdt = float(rel_dxdt)
            except (TypeError, ValueError):
                rel_dxdt = None
        outcomes.append(_interpret(state, above, intent_map, threshold, rel_dxdt))

    # Aggregate status
    outcome_types = [o["outcome"] for o in outcomes]
    summary = {t: outcome_types.count(t)
               for t in [_OUTCOME_PASS, _OUTCOME_FAIL,
                         _OUTCOME_EXPECTED, _OUTCOME_SUSPICIOUS, _OUTCOME_UNCONFIRMED]}

    if summary[_OUTCOME_FAIL] > 0:
        status = "FAIL"
    elif summary[_OUTCOME_SUSPICIOUS] > 0 or summary[_OUTCOME_UNCONFIRMED] > 0:
        status = "needs_review"
    else:
        status = "PASS"

    return {
        "status":       status,
        "threshold":    threshold,
        "max_rel_dxdt": raw.get("max_rel_dxdt"),
        "outcomes":     outcomes,
        "summary":      summary,
        "csv_path":     raw.get("csv_path"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Structural dxdt gate with 4-outcome baseline-intent interpretation."
    )
    parser.add_argument("--artifact",  required=True)
    parser.add_argument("--cpp",       default=None)
    parser.add_argument("--threshold", type=float, default=1e-4)
    parser.add_argument("--outdir",    default=None)
    args = parser.parse_args()

    result = run_structural_gate(args.artifact, args.cpp, args.threshold, args.outdir)
    print(json.dumps(result, indent=2))

    s = result.get("status")
    if s == "PASS":
        print("PASS: all steady-state states within threshold")
        return 0
    elif s == "FAIL":
        fails = [o for o in result.get("outcomes", []) if o["outcome"] == _OUTCOME_FAIL]
        print(f"FAIL: {len(fails)} state(s) with structural ODE / IC error")
        for o in fails:
            print(f"  [{o['state']}] rel_dxdt={o['rel_dxdt']:.3e}  {o['message']}")
        return 1
    elif s == "needs_review":
        flags = [o for o in result.get("outcomes", [])
                 if o["outcome"] in (_OUTCOME_SUSPICIOUS, _OUTCOME_UNCONFIRMED)]
        print(f"NEEDS REVIEW: {len(flags)} state(s) require scientist confirmation")
        for o in flags:
            print(f"  [{o['state']}] {o['outcome']}  {o['message']}")
        return 1
    else:
        print(f"ERROR: {result.get('message', 'unknown')}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
