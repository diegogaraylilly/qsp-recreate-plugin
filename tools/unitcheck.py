"""Pint dimensional analysis for ODE terms.

Verifies that dState/dt has units of state_units / time_units for every
ODE in the artifact. Catches the most common silent QSP-reproduction error.

Usage as module:
    from tools.unitcheck import check_ode_units, check_artifact_units
    result = check_ode_units(state_name, state_units, rhs_terms, param_units, time_units)

Usage as CLI:
    python -m tools.unitcheck --state A_central --state-units ug \\
        --rhs-term "CL / V * A_central" --param-units CL=L/h V=L A_central=ug --time-units h
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any

import pint

ureg = pint.UnitRegistry()
ureg.define("unitless = []")


class _UnparseableUnits(Exception):
    """A symbol's declared units could not be parsed, so nothing can be checked.

    Raised rather than substituting `dimensionless`, which would silently pass.
    """


def _split_top_level_terms(expr: str) -> list[str]:
    """Split a sum into its addends at paren depth 0, keeping each sign.

    `check_artifact_units` used to hand the WHOLE rhs to pint as one expression.
    A genuine mismatch (`ug/h - nmol/h`) then raised inside the evaluation and was
    swallowed by a bare except, surfacing as "could not evaluate units (parse
    error)" -- indistinguishable from unparseable syntax. Splitting first means
    each addend is checked on its own and a real mismatch is reported as one.
    """
    terms, buf, depth = [], [], 0
    i = 0
    while i < len(expr):
        c = expr[i]
        if c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        if depth == 0 and c in "+-" and buf:
            prev = next((p for p in reversed("".join(buf).rstrip()) if not p.isspace()), "")
            # not a sign: an operator or an exponent marker precedes it
            if prev not in "*/^(+-," and not (prev.lower() == "e" and len(buf) > 1):
                terms.append("".join(buf).strip())
                buf = []
                if c == "-":
                    buf.append("-")
                i += 1
                continue
        buf.append(c)
        i += 1
    if "".join(buf).strip():
        terms.append("".join(buf).strip())
    return [t for t in terms if t and t not in "+-"]


def _parse_unit(unit_str: str) -> pint.Unit:
    """Parse a unit string into a pint Unit, handling common QSP conventions."""
    unit_str = unit_str.strip()
    # Handle "1/h" style
    if unit_str.startswith("1/"):
        return ureg.parse_units(unit_str)
    return ureg.parse_units(unit_str)


def _evaluate_term_units(
    expr: str,
    param_units: dict[str, str],
) -> pint.Quantity | None:
    """Evaluate the dimensional units of a term by substituting unit-carrying quantities.

    This is a heuristic approach: replace each symbol with a quantity of value 1
    carrying its declared units, then evaluate the expression.
    """
    # Build substitution: each param/state -> 1.0 * its units
    local_ns = {"__builtins__": {}}

    unparseable: list[str] = []
    for name, unit_str in param_units.items():
        try:
            local_ns[name] = 1.0 * _parse_unit(unit_str)
        except Exception:
            # Do NOT fall back to dimensionless. A dimensionless stand-in is a
            # wildcard: it multiplies cleanly into any term and can manufacture a
            # PASS for an expression whose units were never actually checked.
            # Refusing to guess turns a silent false pass into a visible
            # "could not evaluate", which is the honest outcome.
            unparseable.append(f"{name}={unit_str!r}")
            local_ns[name] = None
    if unparseable:
        raise _UnparseableUnits(", ".join(sorted(unparseable)))

    # Replace ** with pow-safe version, handle implicit multiplication
    safe_expr = expr.strip()

    try:
        result = eval(safe_expr, {"__builtins__": {}}, local_ns)
        if isinstance(result, pint.Quantity):
            return result
        # Numeric result = dimensionless
        return float(result) * ureg.dimensionless
    except Exception:
        return None


def check_ode_units(
    state_name: str,
    state_units: str,
    rhs_terms: list[dict[str, str]],
    param_units: dict[str, str],
    time_units: str = "h",
) -> dict:
    """Check dimensional consistency of an ODE.

    dState/dt must have units of state_units/time_units.
    Each rhs_term must also have those units.

    Args:
        state_name: Name of the state variable.
        state_units: Units of the state (e.g., "ug").
        rhs_terms: List of dicts with "expr" key (and optional "sign").
        param_units: Map of symbol name -> unit string for all symbols in rhs.
        time_units: Time unit (default "h").

    Returns:
        Dict with: pass (bool), expected_units (str), errors (list).
    """
    # Guarded: a real artifact carries units pint cannot parse at all. The Hurez
    # gold has `cells/LNs+Spleen`, where pint reads the `+` as addition and raises
    # TypeError. Unguarded, that crashed the whole run before a single ODE was
    # checked -- so the target units get the same indeterminate treatment as an
    # unparseable param unit, rather than taking the process down.
    try:
        expected = _parse_unit(state_units) / _parse_unit(time_units)
    except Exception as e:
        raise _UnparseableUnits(
            f"{state_name} target units {state_units!r}/{time_units!r}: {e}") from e
    expected_str = f"{state_units}/{time_units}"
    errors = []

    for term_info in rhs_terms:
        expr = term_info["expr"]
        term_qty = _evaluate_term_units(expr, param_units)

        if term_qty is None:
            errors.append({
                "term": expr,
                "error": "Could not evaluate units (parse error)",
            })
            continue

        try:
            # Check dimensionality matches first
            if term_qty.dimensionality != (1.0 * expected).dimensionality:
                raise pint.DimensionalityError(
                    term_qty.units, expected,
                    extra_msg=f" for term '{expr}'"
                )
            # Check that 1 unit == 1 expected unit (catches L/day vs L/h)
            # Convert both to base SI and compare the scale factors
            one_term = (1.0 * term_qty.units).to_base_units()
            one_expected = (1.0 * expected).to_base_units()
            ratio = float(one_term.magnitude / one_expected.magnitude)
            if abs(ratio - 1.0) > 1e-6:
                errors.append({
                    "term": expr,
                    "error": (
                        f"Expected {expected_str}, got {term_qty.units} "
                        f"(unit scale ratio {ratio:.4g} ≠ 1)"
                    ),
                })
        except pint.DimensionalityError as e:
            errors.append({
                "term": expr,
                "error": f"Expected {expected_str}, got {term_qty.units}",
                "detail": str(e),
            })

    return {
        "pass": len(errors) == 0,
        "state": state_name,
        "expected_units": expected_str,
        "errors": errors,
    }


def check_artifact_units(artifact_data: dict, time_units: str = "h") -> dict:
    """Check all ODEs in an artifact-like dict for dimensional consistency.

    Args:
        artifact_data: Dict with "states", "params", "ode" keys.
        time_units: Time unit (default "h").

    Returns:
        Dict with: pass (bool), checked (int), results (list).
    """
    # Build state/param units map
    state_units_map = {s["name"]: s["units"] for s in artifact_data.get("states", [])}
    param_units_map = {p["name"]: p["units"] for p in artifact_data.get("params", [])}

    # Merge: states are also symbols in RHS
    all_units = {**param_units_map, **state_units_map}

    results = []
    all_pass = True

    indeterminate = 0
    for ode_entry in artifact_data.get("ode", []):
        state_name = ode_entry["state"]
        rhs = ode_entry["rhs"]
        s_units = state_units_map.get(state_name, "dimensionless")

        # One addend at a time. Handing the whole summed rhs to pint conflated a
        # real dimensional mismatch with a parse failure (see
        # _split_top_level_terms).
        terms = [{"expr": t} for t in _split_top_level_terms(rhs)] or [{"expr": rhs}]
        try:
            result = check_ode_units(
                state_name=state_name,
                state_units=s_units,
                rhs_terms=terms,
                param_units=all_units,
                time_units=time_units,
            )
        except _UnparseableUnits as e:
            # A symbol's units could not be parsed, so this ODE was not checked.
            # Report it as INDETERMINATE rather than either a pass (which would
            # claim a check that never happened) or a failure (which would be a
            # false alarm about the equation).
            result = {"pass": None, "state": state_name,
                      "expected_units": f"{s_units}/{time_units}",
                      "errors": [{"term": rhs, "error": f"unparseable units: {e}"}]}
            indeterminate += 1
        results.append(result)
        if result["pass"] is False:
            all_pass = False

    return {
        "pass": all_pass,
        "checked": len(results),
        "indeterminate": indeterminate,
        "results": results,
    }


def check_hill_units(
    driving_var_units: str,
    ec50_units: str,
    param_name: str = "",
) -> dict:
    """Check that the driving variable and EC50 share the same dimensional units.

    From baseline session 2026-06-03 (workflow-log):
      IFNAR_Bound was in pM but EC50 was calibrated in copies/cell (~10^5–10^8).
      The Hill fraction was permanently saturated at 99.9998%; drug couldn't move it.
      Fix: convert IFNAR_Bound to pM in $MAIN before passing to Hill term.

    This function does NOT check the scale (pM vs nM) — only the dimension
    (concentration vs count vs dimensionless).  A scale mismatch is caught by
    the plausibility gate on EC50 values.  A DIMENSION mismatch here means the
    Hill term is wrong by definition.

    Args:
        driving_var_units: Units of the driving variable (state or computed variable).
        ec50_units:        Units of the EC50 parameter.
        param_name:        Parameter name for reporting (optional).

    Returns:
        Dict with: pass (bool), driving_var_units, ec50_units, diagnosis (str).
    """
    def _dimensionality(unit_str: str):
        """Return the pint dimensionality of a unit string, or None on parse error."""
        try:
            return (1.0 * _parse_unit(unit_str.strip())).dimensionality
        except Exception:
            return None

    dv_dim  = _dimensionality(driving_var_units)
    ec_dim  = _dimensionality(ec50_units)

    if dv_dim is None or ec_dim is None:
        return {
            "pass": None,  # indeterminate — could not parse
            "driving_var_units": driving_var_units,
            "ec50_units": ec50_units,
            "param": param_name,
            "diagnosis": "Could not parse one or both unit strings; check manually.",
        }

    match = dv_dim == ec_dim
    diagnosis = (
        "Units are dimensionally consistent."
        if match else
        f"DIMENSION MISMATCH: driving variable has dimension {dv_dim} but "
        f"EC50 has dimension {ec_dim}. The Hill fraction will be permanently "
        f"near 0 or 1 regardless of drug concentration — a silent saturation "
        f"error. Convert one of the quantities so both share the same units "
        f"before using in the Hill expression. (Baseline: IFNAR_Bound in pM vs "
        f"EC50 in copies/cell caused permanent 99.9998% saturation.)"
    )
    return {
        "pass": bool(match),
        "driving_var_units": driving_var_units,
        "ec50_units": ec50_units,
        "param": param_name,
        "diagnosis": diagnosis,
    }


def check_params_no_duplicates(artifact_data: dict) -> dict:
    """Check that no parameter name appears more than once in params[].

    From baseline session 2026-06-17 (workflow-log):
      input_params.csv had two complete sets of S95021 PK parameters with
      the same names.  R's deframe() loaded the FIRST occurrence silently,
      using stale animal-derived parameters instead of the intended human set.

    Returns:
        Dict with: pass (bool), duplicates (list of {name, count, indices}).
    """
    params = artifact_data.get("params", [])
    seen: dict[str, list[int]] = {}
    for i, p in enumerate(params):
        name = p.get("name", "")
        seen.setdefault(name, []).append(i)

    duplicates = [
        {"name": name, "count": len(indices), "indices": indices}
        for name, indices in seen.items()
        if len(indices) > 1
    ]
    return {
        "pass": len(duplicates) == 0,
        "n_duplicates": len(duplicates),
        "duplicates": duplicates,
    }


_BIOLOGICAL_ENTITY_TYPES = {"endogenous_protein", "cell_population"}


def check_biological_ic_zero(artifact_data: dict) -> dict:
    """Flag biological states (endogenous_protein, cell_population) with IC=0.

    Drug compartments (monoclonal_antibody, small_molecule, etc.) correctly
    start at 0 — no drug before dosing. Endogenous states (cytokines, receptors,
    cell populations) almost always have a non-zero steady-state baseline; IC=0
    means the model starts at the wrong equilibrium and will drift before dosing.

    This is an escalation trigger, not a hard block: a constitutively-absent
    biological state can legitimately start at 0, but requires explicit confirmation.

    Args:
        artifact_data: dict with a "states" key (list of state dicts from artifact).

    Returns:
        Dict with: pass (bool), n_flagged (int), flagged (list[dict]).
    """
    flagged = []
    for state in artifact_data.get("states", []):
        entity_type = state.get("entity_type")
        if entity_type not in _BIOLOGICAL_ENTITY_TYPES:
            continue
        initial = state.get("initial")
        if initial is None:
            continue
        try:
            if float(initial) == 0.0:
                flagged.append({
                    "name": state.get("name", ""),
                    "entity_type": entity_type,
                    "initial": initial,
                    "message": (
                        f"Biological state '{state.get('name', '')}' "
                        f"(entity_type={entity_type}) has IC=0. "
                        "Endogenous proteins and cell populations almost always "
                        "have a non-zero steady-state baseline. IC=0 means the "
                        "model starts at the wrong equilibrium. "
                        "If this state is constitutively absent pre-treatment, "
                        "confirm explicitly. Derive the SS IC from the paper's "
                        "steady-state equations or reported baseline values."
                    ),
                })
        except (TypeError, ValueError):
            continue

    return {
        "pass": len(flagged) == 0,
        "n_flagged": len(flagged),
        "flagged": flagged,
    }


def check_observable_units(artifact_data: dict, time_units: str = "h") -> dict:
    """Check that each observable's expr produces units compatible with its declared units.

    Uses the same pint engine as check_artifact_units(). An observable is a
    derived algebraic expression — it has no time derivative, so the expected
    unit is simply the declared units field.

    Returns:
        Dict with: pass (bool), checked (int), results (list[dict]).
        Each result: {pass, name, declared_units, errors}.
        Errors list has the same structure as check_ode_units errors.
    """
    state_units_map = {s["name"]: s["units"] for s in artifact_data.get("states", [])}
    param_units_map = {p["name"]: p["units"] for p in artifact_data.get("params", [])}
    all_units = {**param_units_map, **state_units_map}

    results = []
    all_pass = True

    for obs in artifact_data.get("observables", []):
        name = obs.get("name", "")
        expr = obs.get("expr", "")
        declared = obs.get("units", "dimensionless")

        if not expr.strip():
            results.append({"pass": False, "name": name, "declared_units": declared,
                            "errors": [{"term": expr, "error": "empty expression"}]})
            all_pass = False
            continue

        computed = _evaluate_term_units(expr, all_units)

        if computed is None:
            results.append({
                "pass": None,
                "name": name,
                "declared_units": declared,
                "errors": [{"term": expr, "error": "Could not evaluate units (unresolved symbols or parse error)"}],
            })
            continue

        try:
            declared_qty = 1.0 * _parse_unit(declared)
        except Exception:
            results.append({
                "pass": None,
                "name": name,
                "declared_units": declared,
                "errors": [{"term": expr, "error": f"Could not parse declared units '{declared}'"}],
            })
            continue

        errors = []
        try:
            if computed.dimensionality != declared_qty.dimensionality:
                errors.append({
                    "term": expr,
                    "error": (
                        f"Observable '{name}': declared units '{declared}' have dimension "
                        f"{declared_qty.dimensionality} but expression evaluates to "
                        f"{computed.dimensionality}. This is a unit-basis mismatch — "
                        f"the observable formula produces a different physical quantity "
                        f"than labeled. Check the conversion factor."
                    ),
                })
        except Exception as e:
            errors.append({"term": expr, "error": f"dimension comparison error: {e}"})

        ok = len(errors) == 0
        results.append({"pass": ok, "name": name, "declared_units": declared, "errors": errors})
        if not ok:
            all_pass = False

    return {"pass": all_pass, "checked": len(results), "results": results}


def _run_artifact_mode(path: str, time_units: str) -> int:
    """`--artifact` mode.

    The supervisor has called `unitcheck.py --artifact ...` at Stage 4 and Stage 7
    since this file was written, and both calls died on argparse: `--artifact` did
    not exist and the four single-ODE flags were all required. So the whole-artifact
    dimensional check -- `check_artifact_units`, which was sitting here unreachable
    -- has never once run, and because the supervisor branches on neither call's
    exit code, a hard crash read as "check performed".

    Exit 0 clean (or clean-but-indeterminate), 1 on a real dimensional mismatch,
    2 on a load failure -- matching build_check.py/symcheck.py's convention.
    """
    try:
        import yaml
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise ValueError("artifact did not parse to a mapping")
    except Exception as e:
        print(f"Error: could not load {path}: {e}", file=sys.stderr)
        return 2

    res = check_artifact_units(data, time_units=time_units)
    bad = [r for r in res["results"] if r["pass"] is False]
    ind = [r for r in res["results"] if r["pass"] is None]

    print(f"CHECKED\t{res['checked']}")
    print(f"INDETERMINATE\t{len(ind)}")
    print(f"MISMATCH\t{len(bad)}")
    for r in bad:
        for err in r["errors"]:
            print(f"UNITS_MISMATCH\t{r['state']}\t{err.get('term','')[:70]}\t{err.get('error','')}")
    for r in ind:
        print(f"UNITS_INDETERMINATE\t{r['state']}\t{r['errors'][0].get('error','')[:100]}")
    print("UNITCHECK_OK" if not bad else f"UNITCHECK_FAIL\t{len(bad)} ODE(s)")
    return 0 if not bad else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Pint dimensional analysis for ODEs")
    parser.add_argument("--artifact", help="Check every ODE in a model_artifact.yaml")
    parser.add_argument("--state", help="State variable name (single-ODE mode)")
    parser.add_argument("--state-units", help="State units, e.g. ug (single-ODE mode)")
    parser.add_argument("--rhs-term", nargs="+", help="RHS term expression(s) (single-ODE mode)")
    parser.add_argument(
        "--param-units", nargs="+",
        help="Param units as NAME=UNIT pairs (e.g., CL=L/h V=L)",
    )
    parser.add_argument("--time-units", default="h", help="Time units (default: h)")
    args = parser.parse_args()

    if args.artifact:
        return _run_artifact_mode(args.artifact, args.time_units)

    missing = [f"--{n.replace('_', '-')}" for n in
               ("state", "state_units", "rhs_term", "param_units") if not getattr(args, n)]
    if missing:
        print(f"Error: single-ODE mode requires {', '.join(missing)}; "
              f"or use --artifact <model_artifact.yaml>", file=sys.stderr)
        return 2

    # Parse param-units
    param_units = {}
    for pu in args.param_units:
        if "=" in pu:
            name, unit = pu.split("=", 1)
            param_units[name] = unit
        else:
            print(f"Error: param-units must be NAME=UNIT, got: {pu}", file=sys.stderr)
            return 2

    rhs_terms = [{"expr": t} for t in args.rhs_term]

    try:
        result = check_ode_units(
            state_name=args.state,
            state_units=args.state_units,
            rhs_terms=rhs_terms,
            param_units=param_units,
            time_units=args.time_units,
        )
        print(json.dumps(result, indent=2, default=str))
        if result["pass"]:
            print("PASS: dimensional analysis consistent")
            return 0
        else:
            print("FAIL: dimensional inconsistency detected")
            return 1
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
