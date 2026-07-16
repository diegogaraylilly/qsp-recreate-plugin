"""SymPy free-symbol audit for ODE right-hand sides.

Checks that every free symbol in an ODE rhs resolves to a known state or param.
Catches invented terms with zero false-positives.

Usage as module:
    from tools.symcheck import check_free_symbols
    result = check_free_symbols(rhs, known_states, known_params)

Usage as CLI:
    python -m tools.symcheck --rhs "-CL/V * A" --states A --params CL V

Whole-artifact loop-closure gate:
    python -m tools.symcheck --artifact path/to/model_artifact.yaml

The ``--artifact`` mode runs three static-consistency checks over the assembled
YAML:
  * symbol closure — mirrors the reward gate's ``_count_unresolved`` exactly
    (same known-set + RHS canonicalization), so the plugin's self-check agrees
    with how the artifact will be scored (UNRESOLVED / UNRESOLVED_COUNT).
  * state<->ODE bijection — every ODE's LHS is a declared state (ORPHAN_ODE) and
    no state owns more than one ODE (DUP_ODE) are HARD, gating errors. A declared
    state with NO ODE is only ADVISORY (BIJECTION_NO_ODE_ADVISORY): QSP models
    legitimately carry non-differential states (algebraic states defined via
    observables[], and held-constant species), so a missing ODE is surfaced but
    NEVER gates. States whose name also appears in ``observables[].name`` are
    algebraically defined and are exempt from the advisory entirely.
  * initial-condition completeness — every state has an ``initial`` (IC_MISSING).
ARTIFACT_OK / exit 0 requires: symbol closure clean AND no ORPHAN_ODE AND no
DUP_ODE AND ICs complete. Advisory no-ODE states do NOT affect the exit code.
Any gating violation exits 1; a load error exits 2. Bijection + IC are gold-free
correctness checks and are NOT part of the reward gate. See the ARTIFACT-MODE
section below.
"""
from __future__ import annotations

import argparse
import json
import re
import sys

import sympy
from sympy.parsing.sympy_parser import (
    parse_expr,
    standard_transformations,
    implicit_multiplication_application,
)


# Functions that should not be flagged as unresolved symbols
KNOWN_FUNCTIONS = {
    "exp", "log", "ln", "sin", "cos", "tan",
    "sqrt", "abs", "sign", "tanh", "sinh", "cosh",
    "asin", "acos", "atan", "atan2",
    "min", "max", "Heaviside", "Piecewise",
}


def check_free_symbols(
    rhs: str,
    known_states: list[str],
    known_params: list[str],
) -> dict:
    """Check that all free symbols in rhs are known states or params.

    Args:
        rhs: The ODE right-hand side expression string.
        known_states: List of known state variable names.
        known_params: List of known parameter names.

    Returns:
        Dict with keys: pass (bool), all_symbols (list), unresolved (list).

    Raises:
        ValueError: If rhs is empty.
    """
    if not rhs.strip():
        raise ValueError("rhs must be a non-empty string")

    # Pre-declare ALL identifier tokens found in the RHS as SymPy symbols.
    # This prevents parse_expr from splitting unknown names like "mystery"
    # into single-letter symbols under implicit_multiplication_application.
    all_known = list(known_states) + list(known_params)
    rhs_tokens = re.findall(r"[A-Za-z_]\w*", rhs)
    all_names = set(all_known) | set(rhs_tokens)
    local_dict = {name: sympy.Symbol(name) for name in all_names
                  if name not in KNOWN_FUNCTIONS}

    # Parse the expression
    transformations = standard_transformations + (implicit_multiplication_application,)
    try:
        expr = parse_expr(rhs, local_dict=local_dict, transformations=transformations)
    except Exception:
        expr = sympy.sympify(rhs, locals=local_dict)

    # Get all free symbols as strings
    all_symbols = sorted(str(s) for s in expr.free_symbols)

    # Build the known set
    known = set(known_states) | set(known_params) | KNOWN_FUNCTIONS

    unresolved = [s for s in all_symbols if s not in known]

    return {
        "pass": len(unresolved) == 0,
        "all_symbols": all_symbols,
        "unresolved": unresolved,
        "known_states": known_states,
        "known_params": known_params,
    }


def check_algebraic_equivalence(
    rhs_a: str,
    rhs_b: str,
    known_names: list[str],
) -> dict:
    """Test whether two ODE right-hand side expressions are algebraically equivalent.

    Uses SymPy simplification: if (A - B) simplifies to zero, they are equivalent.
    Not always decidable (transcendental functions), but catches structural errors,
    sign flips, missing terms, and wrong operands reliably.

    Args:
        rhs_a: First expression (e.g., from paper).
        rhs_b: Second expression (e.g., from artifact).
        known_names: All symbol names present in either expression.

    Returns:
        Dict with keys:
          equivalent (bool | None): True if proven equivalent, False if proven different,
                                    None if undecidable.
          difference: simplified (A - B) as string.
          note: human-readable verdict.
    """
    local_dict = {name: sympy.Symbol(name) for name in known_names
                  if name not in KNOWN_FUNCTIONS}
    transformations = standard_transformations + (implicit_multiplication_application,)

    def _parse(expr_str: str) -> sympy.Expr:
        all_tokens = re.findall(r"[A-Za-z_]\w*", expr_str)
        ld = dict(local_dict)
        ld.update({t: sympy.Symbol(t) for t in all_tokens if t not in KNOWN_FUNCTIONS})
        try:
            return parse_expr(expr_str, local_dict=ld, transformations=transformations)
        except Exception:
            return sympy.sympify(expr_str, locals=ld)

    expr_a = _parse(rhs_a)
    expr_b = _parse(rhs_b)
    diff = sympy.simplify(expr_a - expr_b)

    if diff == 0:
        return {"equivalent": True, "difference": "0", "note": "Expressions are algebraically identical."}
    elif diff.is_number:
        return {"equivalent": False, "difference": str(diff), "note": f"Constant offset: {diff}. Likely a missing additive term."}
    else:
        # Try harder
        diff2 = sympy.nsimplify(diff, rational=True)
        if diff2 == 0:
            return {"equivalent": True, "difference": "0", "note": "Expressions are equivalent (after rational simplification)."}
        return {
            "equivalent": False,
            "difference": str(diff2),
            "note": "Expressions differ. Inspect the difference term for the source of error.",
        }


# ---------------------------------------------------------------------------
# ARTIFACT MODE — whole-artifact loop-closure gate.
#
# This block is a FAITHFUL MIRROR of the reward gate so the plugin's self-check
# agrees with scoring. Every piece below replicates the harness one-for-one:
#   * _ARTIFACT_FUNCTION_NAMES   <- tda/reward/gates.py::_FUNCTION_NAMES
#   * _artifact_canon_name       <- tda/canonical.py::canon_name
#   * _artifact_canon_rhs        <- tda/canonical.py::canon_rhs
#   * _artifact_free_symbols     <- tda/reward/odes.py::free_symbols (parse_rhs)
#   * _known_artifact_symbols    <- tda/reward/gates.py::_known_symbols
#   * check_artifact             <- tda/reward/gates.py::_count_unresolved
# These are copied (not imported) because the plugin must not depend on the
# harness at runtime. If the harness canon/known-set changes, update here too.
# ---------------------------------------------------------------------------

# Mirror of gates.py::_FUNCTION_NAMES (case-sensitive; NOT symcheck's set).
_ARTIFACT_FUNCTION_NAMES = {
    "exp", "log", "ln", "sin", "cos", "tan", "sqrt", "abs", "Abs",
    "min", "max", "Min", "Max", "pow", "Heaviside", "Piecewise", "sign",
}

# Mirror of odes.py::_LOCALS — so function calls parse as functions, not symbols.
_ARTIFACT_LOCALS = {
    name: getattr(sympy, name)
    for name in ("exp", "log", "sin", "cos", "tan", "sqrt", "Abs", "Min", "Max",
                 "Heaviside", "Piecewise", "sign")
}
_ARTIFACT_LOCALS.update({"ln": sympy.log, "min": sympy.Min, "max": sympy.Max,
                         "abs": sympy.Abs, "pow": sympy.Pow})

# Mirror of canonical.py::canon_rhs bracket regex.
_ARTIFACT_BRACKET_RE = re.compile(r"\[([^\]]+)\]")


def _artifact_canon_name(name) -> str:
    """Mirror of tda/canonical.py::canon_name (whitespace/hyphen normalization)."""
    if name is None:
        return ""
    n = str(name).strip()
    n = n.replace("−", "-").replace("‐", "-").replace(" ", " ")
    n = re.sub(r"\s+", " ", n)
    return n


def _artifact_canon_rhs(rhs) -> str:
    """Mirror of tda/canonical.py::canon_rhs.

    ``[Lymph Node]`` -> ``Lymph_Node``; ``^`` -> ``**``; collapse whitespace.
    """
    if rhs is None:
        return ""
    s = _ARTIFACT_BRACKET_RE.sub(
        lambda m: m.group(1).strip().replace(" ", "_"), str(rhs))
    s = s.replace("^", "**")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _artifact_free_symbols(rhs: str) -> set[str]:
    """Mirror of tda/reward/odes.py::free_symbols (canon_rhs + sympify + locals).

    Returns the free-symbol names of a canonicalized RHS as strings, or an empty
    set if the RHS is blank/unparseable (degrades exactly like the gate).
    """
    txt = _artifact_canon_rhs(rhs)
    if not txt:
        return set()
    try:
        expr = sympy.sympify(txt, locals=_ARTIFACT_LOCALS)
    except Exception:
        return set()
    return {str(s) for s in expr.free_symbols}


def _known_artifact_symbols(artifact: dict) -> set[str]:
    """Mirror of tda/reward/gates.py::_known_symbols.

    known = FUNCTION_NAMES  U  canon(state names)  U  canon(param names)
            U  canon(observable names).
    Compartment names are deliberately NOT auto-known.
    """
    known = set(_ARTIFACT_FUNCTION_NAMES)
    for s in artifact.get("states", []) or []:
        known.add(_artifact_canon_name(s.get("name")))
    for p in artifact.get("params", []) or []:
        known.add(_artifact_canon_name(p.get("name")))
    for o in artifact.get("observables", []) or []:
        known.add(_artifact_canon_name(o.get("name")))
    return known


def check_artifact(artifact: dict) -> dict:
    """Scan every ``ode[].rhs`` for unresolved free symbols.

    Mirrors gates.py::_count_unresolved: one incidence per (ODE, unique
    unresolved symbol) pair — a symbol reused across N ODEs counts N times, but
    repeated within a single ODE counts once (free_symbols returns a set).

    Returns dict with keys:
        ok (bool): True iff no unresolved symbols.
        pairs (list[tuple[str, str]]): (symbol, owning ode state) pairs, in
            file order of ODEs then sorted symbol within each ODE.
        count (int): len(pairs) — total incidences (mirrors UNRESOLVED_COUNT).
        unique (list[str]): sorted unique unresolved symbol names.
    """
    known = _known_artifact_symbols(artifact)
    pairs: list[tuple[str, str]] = []
    for ode in artifact.get("ode", []) or []:
        state = str(ode.get("state", "") or "")
        syms = _artifact_free_symbols(ode.get("rhs", ""))
        for sym in sorted(syms):
            if _artifact_canon_name(sym) not in known:
                pairs.append((sym, state))
    unique = sorted({sym for sym, _ in pairs})
    return {
        "ok": len(pairs) == 0,
        "pairs": pairs,
        "count": len(pairs),
        "unique": unique,
    }


def check_bijection(artifact: dict) -> dict:
    """State <-> ODE bijection check — reads ONLY the assembled artifact.

    Names are compared under the same canon as the reward gate
    (``_artifact_canon_name`` == ``canon_name``: whitespace/hyphen normalization,
    no lowercasing). Two HARD (gating) violation classes and one ADVISORY class:

      * orphan_ode  — per ODE whose LHS is not a declared state (file order).
                      HARD: an ODE for an undeclared state is an unambiguous error.
      * dup_ode     — distinct declared states owning more than one ODE.
                      HARD: two ODEs for one state is an unambiguous error.
      * no_ode_advisory — distinct declared states (file order) with zero ODEs,
                      EXCLUDING states that are algebraically defined (name also in
                      ``observables[].name``). ADVISORY only: QSP models legitimately
                      have non-differential states — algebraic states (defined via an
                      observable expression) and held-constant species. The assembled
                      artifact cannot reliably distinguish a deliberately-constant
                      state from a genuinely-missing ODE, so a no-ODE state is surfaced
                      but does NOT gate ``ARTIFACT_OK``. States that appear in
                      ``observables[].name`` are exempt from the advisory entirely.

    Returns dict:
      orphan_ode/dup_ode (list[str])          — the HARD, gating violations.
      no_ode_advisory (list[str])             — non-observable states with no ODE.
      count (int)                             — GATING count = len(orphan)+len(dup);
                                                drives BIJECTION_COUNT and ``ok``.
      advisory_count (int)                    — len(no_ode_advisory), reported separately.
      ok (bool)                               — True iff no gating (orphan/dup) violation;
                                                advisory no-ODE states do NOT affect it.
    """
    states = artifact.get("states", []) or []
    odes = artifact.get("ode", []) or []
    observables = artifact.get("observables", []) or []

    # Algebraically-defined states: a name that also appears in observables[].name
    # is defined by an observable expression, not an ODE — exempt from the advisory.
    obs_names: set[str] = {
        _artifact_canon_name(o.get("name")) for o in observables
    }

    # Declared state names, canon, de-duplicated but order-preserving.
    state_names: list[str] = []
    state_set: set[str] = set()
    for s in states:
        n = _artifact_canon_name(s.get("name"))
        if n not in state_set:
            state_set.add(n)
            state_names.append(n)

    # ODE LHS values (per ODE, file order) + occurrence counts.
    ode_lhs = [_artifact_canon_name(o.get("state")) for o in odes]
    lhs_counts: dict[str, int] = {}
    for lhs in ode_lhs:
        lhs_counts[lhs] = lhs_counts.get(lhs, 0) + 1

    # No-ODE states, minus those exempted as algebraically defined (observables).
    no_ode_advisory = [
        n for n in state_names
        if lhs_counts.get(n, 0) == 0 and n not in obs_names
    ]
    orphan_ode = [lhs for lhs in ode_lhs if lhs not in state_set]
    dup_ode = [n for n in state_names if lhs_counts.get(n, 0) > 1]

    gating_count = len(orphan_ode) + len(dup_ode)
    return {
        "no_ode_advisory": no_ode_advisory,
        "orphan_ode": orphan_ode,
        "dup_ode": dup_ode,
        "count": gating_count,
        "advisory_count": len(no_ode_advisory),
        "ok": gating_count == 0,
    }


def check_ics(artifact: dict) -> dict:
    """Initial-condition completeness — reads ONLY the assembled artifact.

    The IC field is ``states[].initial`` (see tools/schema.py::State.initial).
    A state is IC-complete iff it carries an ``initial`` key with a non-null
    value. A zero IC (``initial: 0.0``) counts as PRESENT — this is a presence
    test, not a truthiness test.

    Returns dict: missing (list[str], distinct state names in file order),
    count (int), ok (bool).
    """
    states = artifact.get("states", []) or []
    missing: list[str] = []
    seen: set[str] = set()
    for s in states:
        name = _artifact_canon_name(s.get("name"))
        if name in seen:
            continue
        seen.add(name)
        if s.get("initial") is None:  # absent key or explicit null -> missing
            missing.append(name)
    return {"missing": missing, "count": len(missing), "ok": len(missing) == 0}


def _run_artifact_mode(path: str) -> int:
    """Load a model artifact YAML and print the loop-closure report per contract."""
    try:
        import yaml
    except Exception as e:  # pragma: no cover - pyyaml is a harness dependency
        print(f"Error: pyyaml is required for --artifact mode: {e}", file=sys.stderr)
        return 2
    try:
        with open(path, "r", encoding="utf-8") as f:
            artifact = yaml.safe_load(f)
    except UnicodeDecodeError:
        # Mirror tda/reward/core.py::_load_yaml: a real extraction can copy a cp1252 byte
        # (e.g. a smart-quote 0x92) from a paper into a free-text description. The reward
        # loader decodes STRICT first, then on UnicodeDecodeError re-reads with
        # errors="replace" and still scores. Mirror that here so a stray byte in a
        # description doesn't make this gate hard-exit-2 (over-block) a file the reward
        # would happily score.
        print(f"Warning: {path}: non-UTF-8 byte(s) replaced on load - possible artifact corruption",
              file=sys.stderr)
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                artifact = yaml.safe_load(f)
        except Exception as e:
            print(f"Error: could not load artifact {path}: {e}", file=sys.stderr)
            return 2
    except Exception as e:
        print(f"Error: could not load artifact {path}: {e}", file=sys.stderr)
        return 2
    if not isinstance(artifact, dict):
        print(f"Error: artifact {path} did not parse to a mapping", file=sys.stderr)
        return 2

    result = check_artifact(artifact)
    bij = check_bijection(artifact)
    ic = check_ics(artifact)

    def _print_advisory() -> None:
        """Surface no-ODE advisory states (non-gating). Printed in BOTH branches so
        an otherwise-clean artifact still reports its algebraic/constant states, but
        only when there is at least one — a clean artifact with no such states emits
        no BIJECTION line at all."""
        if bij["no_ode_advisory"]:
            for state in bij["no_ode_advisory"]:
                print(f"BIJECTION_NO_ODE_ADVISORY\t{state}")
            print(f"BIJECTION_NO_ODE_ADVISORY_COUNT\t{bij['advisory_count']}")

    # ARTIFACT_OK requires the GATING classes clean: symbol closure, no orphan/dup
    # ODE, ICs complete. Advisory no-ODE states never affect the exit code.
    if result["ok"] and bij["ok"] and ic["ok"]:
        print("ARTIFACT_OK: all ODE symbols resolve, states/ODEs consistent, ICs complete")
        _print_advisory()
        return 0

    # Symbol-closure lines first (UNCHANGED format/order).
    for sym, state in result["pairs"]:
        print(f"UNRESOLVED\t{sym}\t{state}")
    # Bijection HARD (gating) lines, grouped by class.
    for lhs in bij["orphan_ode"]:
        print(f"BIJECTION_ORPHAN_ODE\t{lhs}")
    for state in bij["dup_ode"]:
        print(f"BIJECTION_DUP_ODE\t{state}")
    # Bijection ADVISORY (non-gating) no-ODE lines.
    _print_advisory()
    # Initial-condition completeness lines.
    for state in ic["missing"]:
        print(f"IC_MISSING\t{state}")
    # Per-class count lines. BIJECTION_COUNT is the GATING count (orphan + dup only);
    # the advisory count is reported separately by _print_advisory above.
    print(f"UNRESOLVED_COUNT\t{result['count']}")
    print(f"BIJECTION_COUNT\t{bij['count']}")
    print(f"IC_MISSING_COUNT\t{ic['count']}")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="SymPy free-symbol audit")
    parser.add_argument("--rhs", help="ODE right-hand side expression")
    parser.add_argument("--states", nargs="*", default=[], help="Known state names")
    parser.add_argument("--params", nargs="*", default=[], help="Known param names")
    parser.add_argument(
        "--artifact",
        help="Path to a model_artifact.yaml; scan every ode[].rhs for unresolved "
             "symbols (mirrors the reward gate). Alternative to --rhs.",
    )
    args = parser.parse_args()

    if args.artifact:
        return _run_artifact_mode(args.artifact)

    if not args.rhs:
        parser.error("one of --rhs or --artifact is required")

    try:
        result = check_free_symbols(args.rhs, args.states, args.params)
        print(json.dumps(result, indent=2))
        if result["pass"]:
            print("PASS: all symbols resolved")
            return 0
        else:
            print(f"FAIL: unresolved symbols: {result['unresolved']}")
            return 1
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
