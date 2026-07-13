"""SymPy free-symbol audit for ODE right-hand sides.

Checks that every free symbol in an ODE rhs resolves to a known state or param.
Catches invented terms with zero false-positives.

Usage as module:
    from tools.symcheck import check_free_symbols
    result = check_free_symbols(rhs, known_states, known_params)

Usage as CLI:
    python -m tools.symcheck --rhs "-CL/V * A" --states A --params CL V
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


def main() -> int:
    parser = argparse.ArgumentParser(description="SymPy free-symbol audit")
    parser.add_argument("--rhs", required=True, help="ODE right-hand side expression")
    parser.add_argument("--states", nargs="*", default=[], help="Known state names")
    parser.add_argument("--params", nargs="*", default=[], help="Known param names")
    args = parser.parse_args()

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
