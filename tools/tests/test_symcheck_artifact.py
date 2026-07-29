"""Tests for `symcheck.py --artifact` — the whole-artifact loop-closure gate.

This mode mirrors the reward gate's `_count_unresolved` (same known-set +
RHS canonicalization) so the plugin's self-check agrees with scoring:
  known = FUNCTION_NAMES U states[].name U params[].name U observables[].name
(case-sensitive, whitespace/hyphen-normalized; compartment names are NOT
auto-known). Follows the test_cleanliness_gate.py convention: pinned PY,
Path(__file__).resolve().parents[2], no cwd.
"""
import subprocess
import sys
from pathlib import Path

import pytest
import os
import pathlib

yaml = pytest.importorskip("yaml")

PY = sys.executable
SYMCHECK = str(Path(__file__).resolve().parents[2] / "tools" / "symcheck.py")

# For the mirror-drift cross-check (FIX F): the ACTUAL harness reward gate and the
# gold artifact it scores 1.0 (17 inherent Lymph_Node residuals).
# --- portability -------------------------------------------------------------
# These were absolute paths on one developer's machine, so the whole file failed
# for anyone else instead of skipping. `papers/` is a SIBLING of this repo, not
# part of it, so its absence is normal and must skip rather than fail.
_TDA_ROOT = pathlib.Path(os.environ.get("TDA_ROOT",
                                        pathlib.Path(__file__).resolve().parents[3]))

HARNESS_DIR = str(_TDA_ROOT / "tda-harness")
GOLD = str(_TDA_ROOT / "papers" / "hurez" / "model_artifact.yaml")

requires_gold = pytest.mark.skipif(
    not pathlib.Path(GOLD).exists(),
    reason="Hurez gold not present -- papers/ is a sibling of this repo, not part of it")


def _artifact(tmp, artifact):
    p = tmp / "model_artifact.yaml"
    with open(p, "w", encoding="utf-8") as f:
        yaml.safe_dump(artifact, f)
    return str(p)


def _artifact_raw(tmp, raw: bytes):
    """Write artifact bytes verbatim (so a stray non-UTF-8 byte survives to the loader)."""
    p = tmp / "model_artifact.yaml"
    with open(p, "wb") as f:
        f.write(raw)
    return str(p)


def _run(path):
    r = subprocess.run(
        [PY, SYMCHECK, "--artifact", path],
        capture_output=True,
        text=True,
    )
    return r.returncode, (r.stdout + r.stderr)


def _symcheck_count(out: str) -> int:
    """UNRESOLVED_COUNT from symcheck --artifact stdout; 0 when ARTIFACT_OK."""
    if "ARTIFACT_OK" in out:
        return 0
    for line in out.splitlines():
        if line.startswith("UNRESOLVED_COUNT"):
            return int(line.split("\t")[1])
    raise AssertionError(f"no UNRESOLVED_COUNT and no ARTIFACT_OK in output:\n{out}")


def _harness_count(path: str) -> int:
    """Unresolved incidence count via the ACTUAL harness reward gate
    (tda/reward/gates.py::_count_unresolved) on the same artifact file."""
    if HARNESS_DIR not in sys.path:
        sys.path.insert(0, HARNESS_DIR)
    from tda.reward.gates import _count_unresolved  # noqa: E402
    with open(path, "r", encoding="utf-8") as f:
        art = yaml.safe_load(f)
    n, _examples = _count_unresolved(art)
    return n


# The extended ARTIFACT_OK banner (symbol-closure + bijection + IC all clean).
OK_BANNER = "ARTIFACT_OK: all ODE symbols resolve, states/ODEs consistent, ICs complete"


def test_param_resolved_ok(tmp_path):
    """(a) An rhs symbol defined as a param resolves -> ARTIFACT_OK, exit 0."""
    art = {
        "states": [{"name": "A", "initial": 0.0}],
        "params": [{"name": "CL"}, {"name": "V"}],
        "ode": [{"state": "A", "rhs": "-CL/V*A"}],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 0
    assert OK_BANNER in out
    assert "UNRESOLVED" not in out


def test_undefined_symbol_unresolved(tmp_path):
    """(b) An undefined rhs symbol -> one UNRESOLVED line + count, exit 1."""
    art = {
        "states": [{"name": "A", "initial": 0.0}],
        "params": [{"name": "CL"}, {"name": "V"}],
        "ode": [{"state": "A", "rhs": "-CL/V*A + k_deg*A"}],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 1
    assert "UNRESOLVED\tk_deg\tA" in out
    assert "UNRESOLVED_COUNT\t1" in out
    assert "ARTIFACT_OK" not in out


def test_observable_name_resolves(tmp_path):
    """(c) An observable name used in an rhs resolves (known includes observables)."""
    art = {
        "states": [{"name": "A", "initial": 0.0}],
        "params": [{"name": "CL"}, {"name": "V"}],
        "observables": [{"name": "Effect", "expr": "A/V"}],
        "ode": [{"state": "A", "rhs": "-CL/V*A + Effect"}],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 0
    assert OK_BANNER in out


def test_observable_absent_is_unresolved(tmp_path):
    """(c-negative) Same rhs but the observable is NOT defined -> UNRESOLVED."""
    art = {
        "states": [{"name": "A", "initial": 0.0}],
        "params": [{"name": "CL"}, {"name": "V"}],
        "ode": [{"state": "A", "rhs": "-CL/V*A + Effect"}],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 1
    assert "UNRESOLVED\tEffect\tA" in out


def test_compartment_divisor_not_auto_known(tmp_path):
    """(d) `1/Skin` with Skin NOT a param -> UNRESOLVED (compartments not auto-known)."""
    art = {
        "states": [{"name": "A", "initial": 0.0}],
        "params": [{"name": "CL"}],
        "ode": [{"state": "A", "rhs": "1/Skin*(-CL*A)"}],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 1
    assert "UNRESOLVED\tSkin\tA" in out
    assert "UNRESOLVED_COUNT\t1" in out


def test_compartment_defined_as_param_resolves(tmp_path):
    """(d-positive) Once Skin is added as a param, the same rhs resolves -> exit 0.

    This is exactly the fix the supervisor is meant to apply.
    """
    art = {
        "states": [{"name": "A", "initial": 0.0}],
        "params": [{"name": "CL"}, {"name": "Skin"}],
        "ode": [{"state": "A", "rhs": "1/Skin*(-CL*A)"}],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 0
    assert OK_BANNER in out


def test_bracket_compartment_canonicalized(tmp_path):
    """Mirror check: `1/[Lymph Node]` canonicalizes to `Lymph_Node` (canon_rhs),

    which stays UNRESOLVED until defined — proving the RHS canonicalization
    matches the reward gate on the mmc6 bracket syntax.
    """
    art = {
        "states": [{"name": "A", "initial": 0.0}],
        "params": [{"name": "k"}],
        "ode": [{"state": "A", "rhs": "1/[Lymph Node]*(-k*A)"}],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 1
    assert "UNRESOLVED\tLymph_Node\tA" in out


def test_functions_and_power_not_flagged(tmp_path):
    """exp/log/max and `^`->`**` are recognized, not flagged as unresolved."""
    art = {
        "states": [{"name": "A", "initial": 0.0}],
        "params": [{"name": "k"}, {"name": "n"}],
        "ode": [{"state": "A", "rhs": "-k*exp(-A)*max(A, 0) + A^n"}],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 0
    assert OK_BANNER in out


def test_symbol_reused_across_odes_counts_per_ode(tmp_path):
    """Incidence counting mirrors the gate: one count per (ODE, unique symbol)."""
    art = {
        "states": [{"name": "A", "initial": 0.0}, {"name": "B", "initial": 0.0}],
        "params": [{"name": "k"}],
        "ode": [
            {"state": "A", "rhs": "-k*A + mystery"},
            {"state": "B", "rhs": "-k*B + mystery*mystery"},
        ],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 1
    # mystery appears in 2 ODEs -> counted twice; twice within B's rhs -> once for B.
    assert "UNRESOLVED\tmystery\tA" in out
    assert "UNRESOLVED\tmystery\tB" in out
    assert "UNRESOLVED_COUNT\t2" in out


# --- FIX D: UTF-8 load mirrors the reward loader (no hard exit-2 over-block) ---


def test_utf8_stray_byte_does_not_over_block(tmp_path):
    """FIX D: a stray cp1252 byte in a free-text field must not hard-exit-2.

    The reward loader (tda/reward/core.py::_load_yaml) decodes STRICT, then on
    UnicodeDecodeError re-reads with errors='replace' and STILL scores. symcheck
    --artifact must mirror that: a byte in a non-scored description must not make
    the gate over-block a file the reward would happily score.
    """
    # 0x92 is a cp1252 right single quote and an invalid UTF-8 start byte.
    raw = (
        b"states:\n"
        b"- name: A\n"
        b"  initial: 0.0\n"
        b"params:\n"
        b"- name: CL\n"
        b"- name: V\n"
        b"meta:\n"
        b"  note: \"a smart\x92quote copied from the paper\"\n"
        b"ode:\n"
        b"- state: A\n"
        b"  rhs: -CL/V*A\n"
    )
    rc, out = _run(_artifact_raw(tmp_path, raw))
    # Scored, not over-blocked: the ODE resolves -> exit 0 / ARTIFACT_OK (NOT exit 2).
    assert rc == 0, f"expected exit 0 (scored despite stray byte), got {rc}:\n{out}"
    assert OK_BANNER in out
    # ...and the replacement was surfaced (visible degradation, not silent).
    assert "non-UTF-8" in out


def test_utf8_stray_byte_still_reports_unresolved(tmp_path):
    """FIX D companion: with the byte replaced, an undefined symbol is still counted
    (the fallback re-read yields a fully scored artifact, not a truncated one)."""
    raw = (
        b"states:\n"
        b"- name: A\n"
        b"  initial: 0.0\n"
        b"params:\n"
        b"- name: CL\n"
        b"- name: V\n"
        b"meta:\n"
        b"  note: \"smart\x92quote\"\n"
        b"ode:\n"
        b"- state: A\n"
        b"  rhs: -CL/V*A + k_deg*A\n"
    )
    rc, out = _run(_artifact_raw(tmp_path, raw))
    assert rc == 1
    assert "UNRESOLVED\tk_deg\tA" in out
    assert "UNRESOLVED_COUNT\t1" in out
    assert "non-UTF-8" in out


# --- FIX F: mirror-drift cross-check against the ACTUAL harness reward gate ---


@requires_gold
def test_symcheck_matches_harness_gate_on_gold():
    """FIX F: symcheck --artifact UNRESOLVED_COUNT must equal the harness reward gate
    (_count_unresolved) on the gold artifact — the shared, canonical anti-drift anchor.
    Gold carries 17 inherent Lymph_Node residuals and the reward scores it 1.0."""
    if not Path(GOLD).exists():
        pytest.skip(f"gold artifact not present: {GOLD}")
    _rc, out = _run(GOLD)
    sc = _symcheck_count(out)
    hc = _harness_count(GOLD)
    assert sc == hc, f"mirror drift on gold: symcheck={sc}, harness gate={hc}"
    assert sc == 17, f"expected gold residual 17 (all Lymph_Node), got {sc}"


def test_symcheck_matches_harness_gate_on_synthetic_divisors(tmp_path):
    """FIX F: same equality on a synthetic artifact exercising BOTH divisor
    canonicalization paths — a bracket `1/[Lymph Node]` (-> Lymph_Node) and a bare
    `1/Skin`. Any divergence between the plugin mirror and the harness gate fails here."""
    art = {
        "states": [{"name": "A", "initial": 0.0}, {"name": "B", "initial": 0.0}],
        "params": [{"name": "k"}, {"name": "CL"}],
        "ode": [
            {"state": "A", "rhs": "1/[Lymph Node]*(-k*A)"},
            {"state": "B", "rhs": "1/Skin*(-CL*B)"},
        ],
    }
    path = _artifact(tmp_path, art)
    _rc, out = _run(path)
    sc = _symcheck_count(out)
    hc = _harness_count(path)
    assert sc == hc, f"mirror drift on synthetic: symcheck={sc}, harness gate={hc}"
    assert sc == 2, f"expected Lymph_Node + Skin = 2 unresolved, got {sc}"


# --- BIJECTION: state <-> ODE mapping (reads only the assembled artifact) ---


def test_bijection_state_with_no_ode_is_advisory(tmp_path):
    """A declared (non-observable) state with no ODE is ADVISORY, not gating.

    QSP models legitimately carry held-constant species with no ODE. If the rest of
    the artifact is clean, this is ARTIFACT_OK (exit 0) with B surfaced only as an
    advisory line — it does NOT block finalization and does NOT count as a gating
    bijection violation.
    """
    art = {
        "states": [{"name": "A", "initial": 0.0}, {"name": "B", "initial": 0.0}],
        "params": [{"name": "k"}],
        "ode": [{"state": "A", "rhs": "-k*A"}],  # B has no ODE (held constant)
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 0
    assert OK_BANNER in out
    assert "BIJECTION_NO_ODE_ADVISORY\tB" in out
    assert "BIJECTION_NO_ODE_ADVISORY_COUNT\t1" in out
    # It is advisory, not a gating violation: no bare gating line, no gating count.
    assert "BIJECTION_NO_ODE\tB" not in out
    assert "BIJECTION_COUNT" not in out


def test_bijection_no_ode_observable_state_exempt(tmp_path):
    """A no-ODE state whose name is ALSO an observable is algebraically defined ->
    exempt from the advisory entirely (not even surfaced). ARTIFACT_OK, exit 0."""
    art = {
        "states": [{"name": "A", "initial": 0.0}, {"name": "Erythema", "initial": 0.0}],
        "params": [{"name": "k"}],
        "observables": [{"name": "Erythema", "expr": "k*A"}],  # algebraic state
        "ode": [{"state": "A", "rhs": "-k*A + Erythema"}],  # Erythema has no ODE
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 0
    assert OK_BANNER in out
    # Erythema is exempt: it does NOT appear at all (no advisory, no bijection line).
    assert "Erythema" not in out
    assert "BIJECTION" not in out


def test_bijection_orphan_ode(tmp_path):
    """An ODE whose LHS is not a declared state -> BIJECTION_ORPHAN_ODE + exit 1."""
    art = {
        "states": [{"name": "A", "initial": 0.0}],
        "params": [{"name": "k"}],
        "ode": [
            {"state": "A", "rhs": "-k*A"},
            {"state": "Ghost", "rhs": "-k*A"},  # Ghost is not a declared state
        ],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 1
    assert "BIJECTION_ORPHAN_ODE\tGhost" in out
    assert "BIJECTION_COUNT\t1" in out
    assert "ARTIFACT_OK" not in out


def test_bijection_duplicate_ode(tmp_path):
    """A state with more than one ODE -> BIJECTION_DUP_ODE + exit 1."""
    art = {
        "states": [{"name": "A", "initial": 0.0}],
        "params": [{"name": "k"}],
        "ode": [
            {"state": "A", "rhs": "-k*A"},
            {"state": "A", "rhs": "-2*k*A"},  # duplicate ODE for A
        ],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 1
    assert "BIJECTION_DUP_ODE\tA" in out
    assert "BIJECTION_COUNT\t1" in out
    assert "ARTIFACT_OK" not in out


# --- IC: initial-condition completeness (schema field: State.initial) ---


def test_ic_missing(tmp_path):
    """A state with no initial condition -> IC_MISSING + exit 1 (symbols/bijection clean)."""
    art = {
        "states": [{"name": "A", "initial": 0.0}, {"name": "B"}],  # B has no initial
        "params": [{"name": "k"}],
        "ode": [
            {"state": "A", "rhs": "-k*A"},
            {"state": "B", "rhs": "-k*B"},
        ],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 1
    assert "IC_MISSING\tB" in out
    assert "IC_MISSING_COUNT\t1" in out
    assert "ARTIFACT_OK" not in out


def test_ic_zero_is_present(tmp_path):
    """A zero initial condition counts as present (not a truthiness miss)."""
    art = {
        "states": [{"name": "A", "initial": 0.0}],
        "params": [{"name": "k"}],
        "ode": [{"state": "A", "rhs": "-k*A"}],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 0
    assert OK_BANNER in out
    assert "IC_MISSING" not in out


def test_fully_consistent_artifact_ok(tmp_path):
    """Symbols resolve + state<->ODE bijection + ICs complete -> ARTIFACT_OK, exit 0."""
    art = {
        "states": [{"name": "A", "initial": 0.0}, {"name": "B", "initial": 1.0}],
        "params": [{"name": "k"}, {"name": "CL"}, {"name": "V"}],
        "ode": [
            {"state": "A", "rhs": "-CL/V*A"},
            {"state": "B", "rhs": "-k*B"},
        ],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 0
    assert OK_BANNER in out
    assert "UNRESOLVED" not in out
    assert "BIJECTION" not in out
    assert "IC_MISSING" not in out


def test_all_classes_reported_together(tmp_path):
    """When multiple classes are dirty, every class's lines + count lines appear in
    the SAME run, and the exit is 1. The no-ODE state B is ADVISORY (not gating), so
    BIJECTION_COUNT counts only the gating orphan; B's advisory is reported separately.
    """
    art = {
        # A: has ODE + IC (clean). B: declared state, no ODE, no IC.
        "states": [{"name": "A", "initial": 0.0}, {"name": "B"}],
        "params": [{"name": "k"}],
        "ode": [
            {"state": "A", "rhs": "-k*A + mystery"},  # unresolved: mystery
            {"state": "Ghost", "rhs": "-k*A"},          # orphan ODE (gating)
        ],
    }
    rc, out = _run(_artifact(tmp_path, art))
    assert rc == 1
    assert "UNRESOLVED\tmystery\tA" in out
    assert "BIJECTION_NO_ODE_ADVISORY\tB" in out  # B declared but no ODE (advisory)
    assert "BIJECTION_ORPHAN_ODE\tGhost" in out   # Ghost ODE has no state (gating)
    assert "IC_MISSING\tB" in out                 # B has no initial
    assert "UNRESOLVED_COUNT\t1" in out
    assert "BIJECTION_COUNT\t1" in out            # gating count = orphan only
    assert "BIJECTION_NO_ODE_ADVISORY_COUNT\t1" in out
    assert "IC_MISSING_COUNT\t1" in out
    assert "ARTIFACT_OK" not in out


def _advisory_states(out: str) -> set[str]:
    """States surfaced on BIJECTION_NO_ODE_ADVISORY lines."""
    return {
        line.split("\t")[1]
        for line in out.splitlines()
        if line.startswith("BIJECTION_NO_ODE_ADVISORY\t")
    }


@requires_gold
def test_gold_bijection_no_longer_gates(tmp_path):
    """Gold cross-check for the no-ODE advisory fix (spec FIX 1 gold validation).

    SPEC NOTE / DEVIATION: the review asked this to "assert GOLD returns exit 0 /
    ARTIFACT_OK". That premise is factually wrong for this gold artifact: gold
    inherently carries 17 unresolved `Lymph_Node` symbol-closure residuals (an
    expert-curated faithful residual — see test_symcheck_matches_harness_gate_on_gold,
    which asserts UNRESOLVED_COUNT==17 and the reward scores gold 1.0). Since
    ARTIFACT_OK requires symbol-closure clean, gold necessarily stays exit 1. What
    the fix DOES guarantee — and what this test verifies — is that gold is exit 1
    ONLY because of that inherent symbol residual, NOT because of bijection: every
    no-ODE state is now advisory (never gating), and the 4 algebraic states defined
    via observables[] are exempt entirely. IC completeness holds (IC_MISSING_COUNT==0).
    """
    if not Path(GOLD).exists():
        pytest.skip(f"gold artifact not present: {GOLD}")
    rc, out = _run(GOLD)
    # Exit 1 is driven ONLY by the inherent symbol-closure residual, not bijection/IC.
    assert rc == 1
    assert "UNRESOLVED_COUNT\t17" in out
    # Bijection no longer gates: no orphan/dup, gating count is zero.
    assert "BIJECTION_ORPHAN_ODE" not in out
    assert "BIJECTION_DUP_ODE" not in out
    assert "BIJECTION_COUNT\t0" in out
    # ICs complete (per the spec's IC_MISSING_COUNT==0 requirement).
    assert "IC_MISSING_COUNT\t0" in out
    # The 5 held-constant no-ODE states are advisory; the 4 algebraic (observable)
    # states are exempt entirely and must NOT appear as advisory.
    advisory = _advisory_states(out)
    assert advisory == {
        "T_Eff_Bl", "B_Cells_Bl", "pDCs_Bl", "Monocytes_Bl", "Scarring",
    }, f"unexpected advisory set: {sorted(advisory)}"
    assert "BIJECTION_NO_ODE_ADVISORY_COUNT\t5" in out
    for exempt in ("Erythema", "Scaling", "Dyspigmentation", "Alopecia"):
        assert exempt not in advisory, f"{exempt} is an observable — must be exempt"
