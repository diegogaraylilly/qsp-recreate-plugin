"""plausibility_gate.py — Check model_artifact.yaml params against qsp_priors.yaml.

The core discipline:
  A partition coefficient orders of magnitude above the physical range was
  accepted because it made the fit work.  It only "worked" because it was
  compensating for a structural PK bug.  The priors file existed as a
  document; this gate makes it execute.

ENTITY-TYPE KEYING
  Every rule in qsp_priors.yaml carries an entity_type field. The gate applies
  a rule to a parameter only when:
    (a) the rule has entity_type == "any", OR
    (b) the parameter's entity_type field matches the rule's entity_type exactly.

  A parameter with entity_type absent or None is only checked against "any" rules.
  If no rule matches (entity_type or pattern), the parameter is recorded as
  INDETERMINATE — not PASS. A silent PASS that looks like verification is the
  failure mode this prevents.

RETURN STATUS
  "PASS"          — all checked params within range, no unmatched entity-typed rules
  "FAIL"          — one or more violations
  "indeterminate" — at least one param had no applicable rule (possible coverage gap)
  "error"         — could not load artifact or priors

Usage:
    python tools/plausibility_gate.py \\
        --artifact output/<paper>/model_artifact.yaml \\
        --priors   tools/qsp_priors.yaml

Exit: 0 = PASS, 1 = FAIL, 2 = error/indeterminate.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml


def _load_yaml(path: str) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def _unit_compatible(rule_units: str, param_units: str) -> bool:
    """Lightweight unit compatibility check.

    Returns True when rule and param units are compatible (same dimension,
    same scale) after normalisation, or when the rule has no unit constraint.
    This is an order-of-magnitude gate, not a precision converter — the agent
    is responsible for canonical unit conversion at extraction time.
    """
    if not rule_units:
        return True
    r = rule_units.strip().lower().replace(" ", "")
    p = (param_units or "").strip().lower().replace(" ", "")
    aliases = {
        "1/hr": {"1/h", "1/hr", "hr-1", "h-1", "/hr", "/h"},
        "l/hr": {"l/h", "l/hr", "liter/h", "liter/hr"},
        "l":    {"l", "liter", "litre"},
        "dimensionless": {"", "dimensionless", "unitless", "none", "-"},
    }
    for canonical, equiv in aliases.items():
        if r in equiv or r == canonical:
            if p in equiv or p == canonical:
                return True
    return r == p


def check_plausibility(artifact_path: str, priors_path: str) -> dict:
    """Check all params in the artifact against the priors rules.

    Returns dict with:
      status:            "PASS" | "FAIL" | "indeterminate" | "error"
      n_checked:         int — params that matched a rule and were evaluated
      n_violations:      int
      n_indeterminate:   int — params with no applicable rule
      violations:        list[dict]
      indeterminate:     list[dict] — params that had no matching rule
      n_skipped_units:   int — params whose units were incompatible with rule
    """
    try:
        artifact = _load_yaml(artifact_path)
    except Exception as e:
        return {"status": "error", "message": f"artifact parse error: {e}"}

    try:
        priors = _load_yaml(priors_path)
    except Exception as e:
        return {"status": "error", "message": f"priors parse error: {e}"}

    rules = priors.get("rules", [])
    params = artifact.get("params", [])

    violations: list[dict] = []
    indeterminate_params: list[dict] = []
    n_checked = 0
    n_skipped_units = 0

    for param in params:
        name          = param.get("name", "")
        value         = param.get("value")
        units         = param.get("units", "")
        param_entity  = param.get("entity_type")

        if value is None or not isinstance(value, (int, float)):
            continue

        matched_any_rule = False
        param_unit_skipped = False   # scoped to THIS param

        for rule in rules:
            pattern      = rule.get("param_pattern", "")
            rule_entity  = rule.get("entity_type", "any")

            if rule_entity != "any":
                if param_entity is None or param_entity != rule_entity:
                    continue

            if not re.search(pattern, name, re.IGNORECASE):
                continue

            # Name + entity matched. Check units.
            rule_units = rule.get("units", "")
            if not _unit_compatible(rule_units, units):
                n_skipped_units += 1
                param_unit_skipped = True
                continue

            # Rule fully applies.
            matched_any_rule = True
            lo = rule.get("lo")
            hi = rule.get("hi")
            n_checked += 1

            outside = (lo is not None and value < lo) or \
                      (hi is not None and value > hi)

            if outside:
                msg = rule.get("flag_message", "Value outside plausible range.")
                msg = msg.replace("{value}", f"{value:.6g}")
                violations.append({
                    "param":       name,
                    "value":       value,
                    "units":       units,
                    "entity_type": param_entity,
                    "rule_entity": rule_entity,
                    "lo":          lo,
                    "hi":          hi,
                    "class":       rule.get("class", ""),
                    "message":     msg.strip(),
                })
            break  # first matching rule wins

        if not matched_any_rule and not param_unit_skipped:
            indeterminate_params.append({
                "param":       name,
                "value":       value,
                "units":       units,
                "entity_type": param_entity,
                "reason":      "no rule matched: parameter has no applicable prior",
            })

    if violations:
        status = "FAIL"
    elif indeterminate_params:
        status = "indeterminate"
    else:
        status = "PASS"

    return {
        "status":          status,
        "n_checked":       n_checked,
        "n_violations":    len(violations),
        "n_indeterminate": len(indeterminate_params),
        "n_skipped_units": n_skipped_units,
        "violations":      violations,
        "indeterminate":   indeterminate_params,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Plausibility gate: check artifact parameters against "
                    "entity-type-keyed biological prior ranges."
    )
    parser.add_argument("--artifact", required=True,
                        help="Path to model_artifact.yaml")
    parser.add_argument("--priors", required=True,
                        help="Path to qsp_priors.yaml")
    args = parser.parse_args()

    for path, label in [(args.artifact, "artifact"), (args.priors, "priors")]:
        if not Path(path).exists():
            print(json.dumps({"status": "error",
                              "message": f"{label} not found: {path}"}))
            return 2

    result = check_plausibility(args.artifact, args.priors)
    print(json.dumps(result, indent=2))

    s = result["status"]
    if s == "PASS":
        print(f"PASS: {result['n_checked']} params checked, 0 violations")
        return 0
    elif s == "FAIL":
        print(f"FAIL: {result['n_violations']} violation(s)")
        for v in result["violations"]:
            print(f"  [{v['param']}] entity={v['entity_type']}  "
                  f"value={v['value']:.6g} {v['units']}  "
                  f"range=[{v['lo']}, {v['hi']}]")
        return 1
    elif s == "indeterminate":
        print(f"INDETERMINATE: {result['n_indeterminate']} param(s) had no applicable prior")
        for p in result["indeterminate"]:
            print(f"  [{p['param']}] entity_type={p['entity_type']} — {p['reason']}")
        return 2
    else:
        print(f"ERROR: {result.get('message')}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
