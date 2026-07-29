#!/usr/bin/env python
"""Deterministic pre-build gate: can mrgsolve compile this artifact?

mrgsolve execution order per integration step is $MAIN -> $ODE -> $TABLE, so:
  * $ODE may reference params, states, and $MAIN (derived_intermediates)
  * $ODE may NOT reference observables -- $TABLE runs after the solve
  * $TABLE may reference params, states, $MAIN, and earlier observables

This is deliberately STRICTER than symcheck.py, which counts an observable as
resolving an ODE symbol. symcheck feeds the frozen reward `gates` component and
is not changed; the two tools answer different questions.

Fallback (spec approach A): an observable referenced by an ode[].rhs is promoted
into $MAIN, together with the transitive closure of what it depends on, and the
promotion is reported as a warning rather than a failure.

ode[].rhs symbols are checked too (violation kind UNDEFINED_IN_ODE): a free
symbol there must be a param, a state, or a $MAIN name (declared intermediate
or promoted observable) -- anything else will not compile. Without this check,
an artifact whose ODEs reference a symbol nobody declares anywhere (e.g. the
real Hurez gold's canonicalized "1/[Lymph Node]" divisor before the scientist
input is merged in) passed this gate clean while the compiler rejected it.

Exit codes: 0 clean, 1 violations, 2 load failure.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

# An identifier, plus whether it is immediately followed by an opening paren
# (i.e. used as a function call rather than as a bare name).
_IDENT_RE = re.compile(r"\b([A-Za-z_]\w*)\s*(\()?")

import sympy  # noqa: E402  (for the parse-failure probe below)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Read-only reuse of symcheck's canonicalization so the gate and the frozen
# reward component tokenize identically. _ARTIFACT_LOCALS is needed to attempt a
# parse the same way symcheck does, in order to tell "no symbols" apart from
# "could not be parsed" -- symcheck itself deliberately conflates them.
from symcheck import (  # noqa: E402
    _ARTIFACT_LOCALS,
    _artifact_canon_name,
    _artifact_canon_rhs,
    _artifact_free_symbols,
)


class CycleError(Exception):
    """Raised when an assignment block has a dependency cycle."""

    def __init__(self, cycle: list[str]):
        super().__init__(f"cycle among: {', '.join(cycle)}")
        self.cycle = cycle


def _name(entry: dict) -> str:
    return _artifact_canon_name(entry.get("name"))


def _expr(entry: dict) -> str:
    return entry.get("expr") or entry.get("expression") or ""


def topo_sort(entries: list[dict]) -> list[dict]:
    """Order assignment entries so each follows every same-block name it uses.

    Symbols not declared in this block (params, states) are always available and
    do not participate in the ordering. Raises CycleError on a cycle.
    """
    by_name = {_name(e): e for e in entries}
    deps = {n: (_artifact_free_symbols(_expr(e)) & set(by_name)) - {n}
            for n, e in by_name.items()}

    ordered: list[dict] = []
    done: set[str] = set()
    # Deterministic: repeatedly emit every node whose deps are satisfied.
    while len(done) < len(by_name):
        ready = sorted(n for n in by_name if n not in done and deps[n] <= done)
        if not ready:
            stuck = sorted(n for n in by_name if n not in done)
            raise CycleError(stuck)
        for n in ready:
            ordered.append(by_name[n])
            done.add(n)
    return ordered


def _promote_closure(artifact: dict) -> tuple[list[dict], list[dict], list[str]]:
    """Split observables into ($MAIN promotions, $TABLE remainder, promoted names).

    An observable referenced by any ode[].rhs must live in $MAIN, and so must
    everything it transitively depends on -- $MAIN cannot read a $TABLE name.
    """
    obs = list(artifact.get("observables") or [])
    by_name = {_name(o): o for o in obs}

    ode_syms: set[str] = set()
    for o in artifact.get("ode") or []:
        ode_syms |= _artifact_free_symbols(o.get("rhs", ""))

    frontier = {n for n in by_name if n in ode_syms}
    promoted: set[str] = set()
    while frontier:
        n = frontier.pop()
        if n in promoted:
            continue
        promoted.add(n)
        frontier |= (_artifact_free_symbols(_expr(by_name[n])) & set(by_name)) - promoted

    main_extra = [by_name[n] for n in sorted(promoted)]
    table = [o for o in obs if _name(o) not in promoted]
    return main_extra, table, sorted(promoted)


def _rhs_parses(text) -> bool:
    """Does this expression actually parse, as opposed to yielding no symbols?

    `_artifact_free_symbols` returns an empty set both for a blank expression
    and for one sympy cannot parse -- correct for symcheck, which mirrors a
    frozen reward component, but wrong for a gate whose question is "will this
    compile". A garbled rhs would otherwise contribute zero symbols, zero
    violations, and a clean exit.
    """
    txt = _artifact_canon_rhs(text)
    if not txt:
        return True          # genuinely empty: nothing to parse, not a failure

    # Bind every non-call identifier as a plain Symbol first. sympy otherwise
    # resolves bare `Q`, `S`, `E`, `I`, `N`, `O`, `pi`, `beta`... to its own
    # singletons and function objects, and multiplying one of those raises --
    # so a valid expression reads as garbage. `Q` is the standard symbol for
    # intercompartmental clearance and appears in most two-compartment PK
    # models, so without this the check would false-fail routine pharmacology.
    # Deliberately more permissive than symcheck's symbol extraction: the
    # question here is "will the C++ compiler accept this", and C++ has no
    # opinion about a parameter named Q.
    locals_ = dict(_ARTIFACT_LOCALS)
    for m in _IDENT_RE.finditer(txt):
        if m.group(2):
            continue         # followed by '(' -- a call, leave it callable
        locals_[m.group(1)] = sympy.Symbol(m.group(1))
    try:
        sympy.sympify(txt, locals=locals_)
        return True
    except Exception:
        return False


def _check_artifact_defects(artifact: dict) -> tuple[list[dict], list[dict]]:
    """Artifact-level defects mrgsolve refuses to compile.

    These were previously absorbed silently by `build_model.R` (it de-dupes
    $PARAM and skips state-colliding observables, warning into a JSON field
    nothing reads), so the gate answered "yes, this compiles" for a model the
    compiler rejects. Naming them here puts the diagnosis in the layer whose
    stated job it is.
    """
    violations: list[dict] = []
    warnings: list[dict] = []

    # -- duplicate parameter names: mrgsolve errors "Duplicated model names" --
    by_name: dict[str, list[dict]] = {}
    for p in artifact.get("params") or []:
        by_name.setdefault(_artifact_canon_name(p.get("name")), []).append(p)
    for name, entries in sorted(by_name.items()):
        if len(entries) < 2:
            continue
        vals = {(e.get("value"), e.get("units")) for e in entries}
        if len(vals) == 1:
            # Same value and units every time: de-duping is lossless, so the
            # builder's absorption is safe. Still reported -- the artifact has a
            # defect someone should fix upstream.
            warnings.append({
                "kind": "DUPLICATE_PARAM", "symbol": name,
                "context": f"declared {len(entries)}x with identical value/units",
            })
        else:
            violations.append({
                "kind": "DUPLICATE_PARAM", "symbol": name,
                "context": (f"declared {len(entries)}x with DIFFERING values: "
                            f"{sorted(str(v) for v in vals)} -- which one is correct "
                            f"cannot be decided here"),
            })

    # -- a name used as both a state and an observable --
    ode_states = {_artifact_canon_name(o.get("state")) for o in artifact.get("ode") or []}
    state_names = {_artifact_canon_name(s.get("name")) for s in artifact.get("states") or []}
    for o in artifact.get("observables") or []:
        nm = _artifact_canon_name(o.get("name"))
        if nm not in state_names:
            continue
        if nm in ode_states:
            # The state is integrated, so the compartment's trajectory is the
            # truth and a same-named $TABLE double is a redefinition of it.
            violations.append({
                "kind": "STATE_OBSERVABLE_COLLISION", "symbol": nm,
                "context": ("declared as both a state WITH an ODE and an observable -- "
                            "the integrated compartment and the expression cannot both "
                            "own this name"),
            })
        else:
            # No ODE: this is an algebraic state, which is legitimate and is
            # what the builder resolves by defining it from the expression
            # instead of pinning it in $INIT.
            warnings.append({
                "kind": "ALGEBRAIC_STATE", "symbol": nm,
                "context": ("state has no ODE and is defined by a same-named observable; "
                            "emitted from the expression, not as a compartment"),
            })
    return violations, warnings


def check(artifact: dict) -> dict:
    violations: list[dict] = []   # fatal: will not compile
    warnings: list[dict] = []     # reported, non-fatal

    _v, _w = _check_artifact_defects(artifact)
    violations.extend(_v)
    warnings.extend(_w)

    params = {_artifact_canon_name(p.get("name")) for p in artifact.get("params") or []}
    states = {_artifact_canon_name(s.get("name")) for s in artifact.get("states") or []}
    declared = list(artifact.get("derived_intermediates") or [])

    for o in artifact.get("ode") or []:
        if not _rhs_parses(o.get("rhs", "")):
            violations.append({
                "kind": "RHS_UNPARSEABLE", "symbol": str(o.get("state")),
                "context": ("ode[].rhs could not be parsed, so no symbols were checked "
                            "in it -- this would otherwise pass the gate having verified "
                            "nothing"),
            })
    for e in declared + list(artifact.get("observables") or []):
        if not _rhs_parses(_expr(e)):
            violations.append({
                "kind": "RHS_UNPARSEABLE", "symbol": _name(e),
                "context": "expression could not be parsed, so nothing in it was checked",
            })

    main_extra, table, promoted = _promote_closure(artifact)
    main_entries = declared + main_extra
    main_extra_names = {_name(e) for e in main_extra}
    main_names = {_name(e) for e in main_entries}

    for o in artifact.get("ode") or []:
        for sym in _artifact_free_symbols(o.get("rhs", "")):
            if sym in main_extra_names:
                # NON-FATAL: the fallback promotes it into $MAIN, so this compiles.
                # Reported so extractors get the signal to declare it properly.
                warnings.append({
                    "kind": "ODE_REFERENCES_OBSERVABLE", "symbol": sym,
                    "context": f"d({o.get('state')})/dt -- declare it in derived_intermediates[]",
                })
            elif sym not in params and sym not in states and sym not in main_names:
                # FATAL: resolves to nothing $ODE can see. mrgsolve executes
                # $MAIN -> $ODE -> $TABLE, so an ode[].rhs symbol must be a
                # param, a state, or a $MAIN name (declared intermediate or
                # promoted observable) -- there is nothing else it could be.
                # This is exactly the hole that let the real Hurez gold's
                # "1/[Lymph Node]" (canon: Lymph_Node -- not a param, not a
                # state, no compartments[] section either) pass build_check
                # clean while the compiler rejected it outright.
                violations.append({
                    "kind": "UNDEFINED_IN_ODE", "symbol": sym,
                    "context": f"d({o.get('state')})/dt",
                })

    main_order: list[str] = []
    table_order: list[str] = []
    main_cycle: set[str] = set()
    table_cycle: set[str] = set()
    try:
        main_sorted = topo_sort(main_entries)
        main_order = [_name(e) for e in main_sorted]
    except CycleError as e:
        violations.append({"kind": "CYCLE", "symbol": ", ".join(e.cycle),
                           "context": "$MAIN (derived_intermediates)"})
        main_sorted = main_entries
        main_cycle = set(e.cycle)
    try:
        table_sorted = topo_sort(table)
        table_order = [_name(e) for e in table_sorted]
    except CycleError as e:
        violations.append({"kind": "CYCLE", "symbol": ", ".join(e.cycle),
                           "context": "$TABLE (observables)"})
        table_sorted = table
        table_cycle = set(e.cycle)

    # $MAIN visibility: params, states, and earlier $MAIN names only.
    # Cycle members are skipped -- CycleError.cycle already fully explains their
    # status via the CYCLE violation above, and main_sorted falls back to raw
    # (unordered) entries on a cycle, so scanning them here would misreport a
    # same-cycle reference as UNDEFINED purely because of visit order.
    seen: set[str] = set()
    for e in main_sorted:
        name = _name(e)
        if name not in main_cycle:
            for sym in _artifact_free_symbols(_expr(e)):
                if sym not in params and sym not in states and sym not in seen:
                    violations.append({"kind": "UNDEFINED_IN_MAIN", "symbol": sym,
                                       "context": f"$MAIN {name}"})
        seen.add(name)

    # $TABLE visibility: params, states, all $MAIN names, and earlier $TABLE names.
    # Same cycle-member exclusion as $MAIN above.
    seen_t = set(main_order)
    for e in table_sorted:
        name = _name(e)
        if name not in table_cycle:
            for sym in _artifact_free_symbols(_expr(e)):
                if sym not in params and sym not in states and sym not in seen_t:
                    violations.append({"kind": "UNDEFINED_IN_TABLE", "symbol": sym,
                                       "context": f"$TABLE {name}"})
        seen_t.add(name)

    return {"ok": not violations, "violations": violations, "warnings": warnings,
            "main_promoted": promoted, "main_order": main_order,
            "table_order": table_order}


def main() -> int:
    ap = argparse.ArgumentParser(description="mrgsolve build-visibility gate")
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write-order", metavar="PATH",
                    help="write {main_order, table_order, main_promoted} JSON for build_model.R")
    args = ap.parse_args()

    try:
        import yaml
        with open(args.artifact, "r", encoding="utf-8") as f:
            artifact = yaml.safe_load(f)
        if not isinstance(artifact, dict):
            raise ValueError("artifact did not parse to a mapping")
    except Exception as e:
        print(f"Error: could not load {args.artifact}: {e}", file=sys.stderr)
        return 2

    res = check(artifact)
    if args.write_order:
        with open(args.write_order, "w", encoding="utf-8") as f:
            json.dump({k: res[k] for k in ("main_order", "table_order", "main_promoted")},
                      f, indent=2)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        for n in res["main_promoted"]:
            print(f"PROMOTED_TO_MAIN\t{n}")
        for w in res["warnings"]:
            print(f"{w['kind']}\t{w['symbol']}\t{w['context']}")
        for v in res["violations"]:
            print(f"{v['kind']}\t{v['symbol']}\t{v['context']}")
        print("BUILD_CHECK_OK" if res["ok"] else f"BUILD_CHECK_FAIL\t{len(res['violations'])}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
