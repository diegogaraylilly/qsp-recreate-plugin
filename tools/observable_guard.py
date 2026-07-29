"""Deterministic observable over-generation guard.

Quarantines observables that are (1) rate/flux-named, (2) referenced by no ODE
rhs and no OTHER observable expr, and (3) not plotted — moving them to
derived_intermediates[] rather than deleting them. Mechanizes the exclusion rule
extracting-observables already declares "unambiguous", enforced deterministically
because per-region dispatch overrides the prose ("Extract fluxes" beat "exclude
fluxes").

"referenced" is defined by symcheck's canonicalizer/free-symbol logic so it means
exactly what the loop-closure gate means.

CLI:
    python tools/observable_guard.py --artifact model_artifact.yaml           # report
    python tools/observable_guard.py --artifact model_artifact.yaml --apply   # quarantine -> derived_intermediates
    python tools/observable_guard.py --artifact model_artifact.yaml --json     # machine-readable
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

# Same-directory import (tool is invoked as `python tools/observable_guard.py`
# with tools/ on sys.path[0]); reuse symcheck's canon so "referenced" is identical
# to the loop-closure gate.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from symcheck import _artifact_canon_name, _artifact_free_symbols  # noqa: E402

# Unambiguous internal-quantity name patterns (mirror extracting-observables).
_RATE_FLUX_RE = re.compile(
    r"(_rate|_flux|_clearance)$|_Apop_Rate|_Diff_Rate|_Recruit_Flux",
    re.IGNORECASE,
)


def _obs_expr(o: dict) -> str:
    return str(o.get("expr", o.get("expression", "")) or "")


def _is_plotted(o: dict) -> bool:
    return bool(o.get("plotted_in"))


def classify_observables(artifact: dict) -> dict:
    """Partition observables[] into kept vs quarantined (fixpoint).

    An observable is quarantined iff ALL hold:
      (1) name matches _RATE_FLUX_RE,
      (2) its canon name is a free symbol in NO ode[].rhs and NO OTHER *surviving*
          observable expr,
      (3) it is not plotted (plotted_in empty/absent).

    Applied to a fixpoint: quarantining a spurious flux can leave another flux that
    was referenced only by it now unreferenced, so we iterate until stable. This
    makes the result order-independent and idempotent (re-running over the kept set
    quarantines nothing new).
    """
    odes = artifact.get("ode", []) or []
    ode_syms: set[str] = set()
    for od in odes:
        ode_syms |= {_artifact_canon_name(s) for s in _artifact_free_symbols(od.get("rhs", ""))}

    survivors = list(artifact.get("observables", []) or [])
    quarantined: list[dict] = []
    while True:
        surv_syms = [
            {_artifact_canon_name(s) for s in _artifact_free_symbols(_obs_expr(o))}
            for o in survivors
        ]
        keep: list[dict] = []
        newly: list[dict] = []
        for i, o in enumerate(survivors):
            cname = _artifact_canon_name(o.get("name"))
            name_hit = bool(_RATE_FLUX_RE.search(str(o.get("name", ""))))
            ref_by_ode = cname in ode_syms
            ref_by_other_obs = any(cname in surv_syms[j]
                                   for j in range(len(survivors)) if j != i)
            if name_hit and not ref_by_ode and not ref_by_other_obs and not _is_plotted(o):
                newly.append(o)
            else:
                keep.append(o)
        if not newly:
            break
        quarantined.extend(newly)
        survivors = keep
    return {"kept": survivors, "quarantined": quarantined}


def apply_guard(artifact: dict) -> dict:
    """Move quarantined observables into derived_intermediates[] or gaps[]; return
    the artifact.

    A rate/flux term referenced by nothing external is an internal assignment the
    ODEs inline -- it belongs in $MAIN, not in the reported gap register and not in
    observables[] where it collapses the faithfulness multiplier.

    Exception: an observable with no (or whitespace-only) expr cannot become a
    $MAIN assignment -- there is nothing to assign. schema.DerivedIntermediate.expr
    has a non-empty validator (unlike Observable.expr, which has none), so routing
    it there would turn a harmless gap into a hard Stage-7 pydantic failure. That
    case is genuinely a gap: it goes to gaps[] instead, with enough detail for a
    human to supply the missing expression or drop the item.

    Reward-neutral: the item leaves observables[] either way, so the scored section
    is unchanged; only the destination differs, and neither derived_intermediates[]
    nor gaps[] is scored.

    Idempotent: a re-run finds nothing to quarantine and de-dupes on name (gaps[]
    de-dupes on field, derived_intermediates[] de-dupes on name).
    """
    res = classify_observables(artifact)
    artifact["observables"] = res["kept"]
    dis = artifact.get("derived_intermediates") or []
    gaps = artifact.get("gaps") or []
    dis_seen = {d.get("name") for d in dis}
    gap_seen = {g.get("field") for g in gaps}
    for o in res["quarantined"]:
        name = o.get("name")
        expr = _obs_expr(o)
        if not expr.strip():
            if name in gap_seen:
                continue
            gaps.append({
                "field": name,
                "reason": (f"observable {name!r} was quarantined as an unreferenced, "
                           "unplotted rate/flux term but carries no expr, so it "
                           "cannot be emitted as a $MAIN assignment"),
                "suggested_action": ("supply an expr for this observable so it can "
                                      "be promoted to derived_intermediates[], or "
                                      "confirm it should be dropped entirely"),
            })
            gap_seen.add(name)
            continue
        if name in dis_seen:
            continue
        dis.append({
            "name": name,
            "expr": expr,
            "units": o.get("units"),
            "source": o.get("source"),
        })
        dis_seen.add(name)
    artifact["derived_intermediates"] = dis
    artifact["gaps"] = gaps
    return artifact


def _load(path: str):
    import yaml
    try:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    except UnicodeDecodeError:
        # Mirror symcheck/_load_yaml: tolerate a stray cp1252 byte rather than hard-fail.
        print(f"Warning: {path}: non-UTF-8 byte(s) replaced on load", file=sys.stderr)
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return yaml.safe_load(f)


def main() -> int:
    ap = argparse.ArgumentParser(description="Deterministic observable over-generation guard")
    ap.add_argument("--artifact", required=True, help="Path to model_artifact.yaml")
    ap.add_argument("--apply", action="store_true",
                     help="Move suspects into derived_intermediates[] and write back")
    ap.add_argument("--json", action="store_true", help="Machine-readable output")
    args = ap.parse_args()

    try:
        artifact = _load(args.artifact)
    except Exception as e:
        print(f"Error: could not load artifact {args.artifact}: {e}", file=sys.stderr)
        return 2
    if not isinstance(artifact, dict):
        print(f"Error: artifact {args.artifact} did not parse to a mapping", file=sys.stderr)
        return 2

    res = classify_observables(artifact)
    quarantined_names = [o.get("name") for o in res["quarantined"]]

    if args.apply:
        import yaml
        apply_guard(artifact)
        with open(args.artifact, "w", encoding="utf-8") as f:
            yaml.safe_dump(artifact, f, sort_keys=False, allow_unicode=True)

    if args.json:
        print(json.dumps({
            "counts": {"kept": len(res["kept"]), "quarantined": len(res["quarantined"])},
            "quarantined": [{"name": o.get("name"), "destination": "derived_intermediates"}
                            for o in res["quarantined"]],
            "applied": bool(args.apply),
        }, indent=2))
    else:
        print(f"observables: {len(res['kept']) + len(res['quarantined'])} "
              f"-> kept {len(res['kept'])}, quarantined {len(res['quarantined'])}"
              f"{' (written)' if args.apply else ''}")
        for n in quarantined_names:
            print(f"QUARANTINE\t{n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
