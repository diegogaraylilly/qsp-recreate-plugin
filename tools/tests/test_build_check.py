"""Tests for tools/build_check.py — mrgsolve $MAIN/$ODE/$TABLE visibility gate."""
import subprocess
import sys
from pathlib import Path

import pytest
import os
import pathlib

yaml = pytest.importorskip("yaml")

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import build_check as bc  # noqa: E402

PY = sys.executable
CHECK = str(TOOLS / "build_check.py")
# --- portability -------------------------------------------------------------
# These were absolute paths on one developer's machine, so the whole file failed
# for anyone else instead of skipping. `papers/` is a SIBLING of this repo, not
# part of it, so its absence is normal and must skip rather than fail.
_TDA_ROOT = pathlib.Path(os.environ.get("TDA_ROOT",
                                        pathlib.Path(__file__).resolve().parents[3]))

GOLD = str(_TDA_ROOT / "papers" / "hurez" / "model_artifact.yaml")

requires_gold = pytest.mark.skipif(
    not pathlib.Path(GOLD).exists(),
    reason="Hurez gold not present -- papers/ is a sibling of this repo, not part of it")


def _art(**kw):
    base = {"states": [], "params": [], "ode": [], "observables": [],
            "derived_intermediates": []}
    base.update(kw)
    return base


def test_topo_sort_orders_by_dependency():
    entries = [{"name": "C", "expr": "B + 1"},
               {"name": "B", "expr": "A * 2"},
               {"name": "A", "expr": "1"}]
    assert [e["name"] for e in bc.topo_sort(entries)] == ["A", "B", "C"]


def test_topo_sort_detects_cycle():
    entries = [{"name": "A", "expr": "B"}, {"name": "B", "expr": "A"}]
    with pytest.raises(bc.CycleError) as ei:
        bc.topo_sort(entries)
    assert set(ei.value.cycle) == {"A", "B"}


def test_topo_sort_ignores_external_symbols():
    """Params and states are always available and must not affect ordering."""
    entries = [{"name": "A", "expr": "some_param * SomeState"}]
    assert [e["name"] for e in bc.topo_sort(entries)] == ["A"]


def test_ode_referencing_observable_warns_and_promotes():
    """The fallback promotes it into $MAIN, so it compiles -- warn, never fail."""
    a = _art(
        states=[{"name": "X"}],
        params=[{"name": "k"}],
        observables=[{"name": "Obs", "expr": "k * X"}],
        ode=[{"state": "X", "rhs": "Obs - k*X"}],
    )
    res = bc.check(a)
    assert res["ok"] is True, res["violations"]
    assert [w["kind"] for w in res["warnings"]] == ["ODE_REFERENCES_OBSERVABLE"]
    assert res["main_promoted"] == ["Obs"]
    assert res["table_order"] == []


def test_undefined_symbol_in_ode_is_a_violation():
    """A symbol that is nowhere -- not param, state, intermediate, or observable."""
    a = _art(
        states=[{"name": "X"}],
        params=[{"name": "k"}],
        derived_intermediates=[{"name": "Cc", "expr": "X / Nonexistent_Volume"}],
        ode=[{"state": "X", "rhs": "Cc - k*X"}],
    )
    res = bc.check(a)
    assert res["ok"] is False
    assert any(v["kind"] == "UNDEFINED_IN_MAIN" and v["symbol"] == "Nonexistent_Volume"
               for v in res["violations"])


def test_ode_referencing_derived_intermediate_is_clean():
    a = _art(
        states=[{"name": "X"}],
        params=[{"name": "k"}],
        derived_intermediates=[{"name": "Cc", "expr": "X / k"}],
        ode=[{"state": "X", "rhs": "Cc - k*X"}],
    )
    res = bc.check(a)
    assert res["ok"] is True, res["violations"]


def test_main_cannot_reference_a_table_observable():
    a = _art(
        states=[{"name": "X"}],
        params=[{"name": "k"}],
        observables=[{"name": "Obs", "expr": "k*X"}],
        derived_intermediates=[{"name": "Cc", "expr": "Obs + 1"}],
        ode=[{"state": "X", "rhs": "-k*X"}],
    )
    res = bc.check(a)
    assert res["ok"] is False
    assert any(v["kind"] == "UNDEFINED_IN_MAIN" and v["symbol"] == "Obs"
               for v in res["violations"])


def test_table_may_reference_a_derived_intermediate():
    a = _art(
        states=[{"name": "X"}],
        params=[{"name": "k"}],
        derived_intermediates=[{"name": "Cc", "expr": "X / k"}],
        observables=[{"name": "Obs", "expr": "Cc * 2"}],
        ode=[{"state": "X", "rhs": "-k*X"}],
    )
    assert bc.check(a)["ok"] is True


def test_cycle_in_observables_is_reported():
    a = _art(
        states=[{"name": "X"}], params=[{"name": "k"}],
        observables=[{"name": "A", "expr": "B"}, {"name": "B", "expr": "A"}],
        ode=[{"state": "X", "rhs": "-k*X"}],
    )
    res = bc.check(a)
    assert res["ok"] is False
    assert any(v["kind"] == "CYCLE" for v in res["violations"])


def test_cycle_in_observables_reports_only_the_cycle():
    """B is not undefined -- it's declared right there (expr: 'A'); its real
    problem (mutual recursion with A) is already reported by CYCLE. A raw-order
    fallback must not also flag a same-cycle reference as UNDEFINED_IN_TABLE."""
    a = _art(
        states=[{"name": "X"}], params=[{"name": "k"}],
        observables=[{"name": "A", "expr": "B"}, {"name": "B", "expr": "A"}],
        ode=[{"state": "X", "rhs": "-k*X"}],
    )
    res = bc.check(a)
    assert any(v["kind"] == "CYCLE" for v in res["violations"])
    assert not any(v["kind"].startswith("UNDEFINED_") and v["symbol"] in {"A", "B"}
                   for v in res["violations"]), res["violations"]


def test_cycle_in_derived_intermediates_reports_only_the_cycle():
    """Symmetric with the $TABLE case above, but for $MAIN (derived_intermediates)."""
    a = _art(
        states=[{"name": "X"}], params=[{"name": "k"}],
        derived_intermediates=[{"name": "A", "expr": "B"}, {"name": "B", "expr": "A"}],
        ode=[{"state": "X", "rhs": "-k*X"}],
    )
    res = bc.check(a)
    assert any(v["kind"] == "CYCLE" for v in res["violations"])
    assert not any(v["kind"].startswith("UNDEFINED_") and v["symbol"] in {"A", "B"}
                   for v in res["violations"]), res["violations"]


def test_cli_exit_codes(tmp_path):
    clean = tmp_path / "clean.yaml"
    clean.write_text(yaml.safe_dump(_art(
        states=[{"name": "X"}], params=[{"name": "k"}],
        ode=[{"state": "X", "rhs": "-k*X"}])), encoding="utf-8")
    r = subprocess.run([PY, CHECK, "--artifact", str(clean)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr

    warn_only = tmp_path / "warn.yaml"
    warn_only.write_text(yaml.safe_dump(_art(
        states=[{"name": "X"}], params=[{"name": "k"}],
        observables=[{"name": "Obs", "expr": "k*X"}],
        ode=[{"state": "X", "rhs": "Obs"}])), encoding="utf-8")
    r = subprocess.run([PY, CHECK, "--artifact", str(warn_only)], capture_output=True, text=True)
    assert r.returncode == 0, "promotion is a warning, not a failure"
    assert "ODE_REFERENCES_OBSERVABLE" in r.stdout
    assert "PROMOTED_TO_MAIN\tObs" in r.stdout

    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(_art(
        states=[{"name": "X"}], params=[{"name": "k"}],
        derived_intermediates=[{"name": "Cc", "expr": "X / Nope"}],
        ode=[{"state": "X", "rhs": "Cc"}])), encoding="utf-8")
    r = subprocess.run([PY, CHECK, "--artifact", str(bad)], capture_output=True, text=True)
    assert r.returncode == 1
    assert "UNDEFINED_IN_MAIN" in r.stdout

    r = subprocess.run([PY, CHECK, "--artifact", str(tmp_path / "nope.yaml")],
                       capture_output=True, text=True)
    assert r.returncode == 2


def test_write_order_emits_the_build_contract(tmp_path):
    """build_model.R consumes this file; Python owns the topological sort."""
    import json as _json
    art = tmp_path / "a.yaml"
    art.write_text(yaml.safe_dump(_art(
        states=[{"name": "X"}], params=[{"name": "k"}],
        derived_intermediates=[{"name": "B", "expr": "A + 1"},
                               {"name": "A", "expr": "X / k"}],
        ode=[{"state": "X", "rhs": "-k*X"}])), encoding="utf-8")
    order = tmp_path / "build_order.json"
    r = subprocess.run([PY, CHECK, "--artifact", str(art), "--write-order", str(order)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    doc = _json.loads(order.read_text(encoding="utf-8"))
    assert doc["main_order"] == ["A", "B"]   # dependency order, not artifact order
    assert doc["table_order"] == []


def test_promote_closure_is_transitive_two_hop():
    """Self-contained companion to the gold-based test below: a single-hop
    promotion (only symbols directly referenced by an ode[].rhs) would pass
    every other test in this file, so the transitive-closure guarantee needs
    its own fixture instead of relying on papers/hurez/model_artifact.yaml.

    ode -> Obs1 only; Obs1.expr -> Obs2; no ode mentions Obs2 directly. Both
    must still be promoted, since $MAIN cannot read a $TABLE name."""
    a = _art(
        states=[{"name": "X"}], params=[{"name": "k"}],
        observables=[{"name": "Obs1", "expr": "Obs2 + 1"},
                     {"name": "Obs2", "expr": "k * X"}],
        ode=[{"state": "X", "rhs": "-k*X + Obs1"}],
    )
    res = bc.check(a)
    assert res["ok"] is True, res["violations"]
    assert set(res["main_promoted"]) == {"Obs1", "Obs2"}
    assert res["table_order"] == []
    assert res["main_order"].index("Obs2") < res["main_order"].index("Obs1")


@requires_gold
def test_gold_promotes_expected_intermediates():
    """Hurez gold has no derived_intermediates[] yet, so the fallback must
    promote the ODE-referenced observables rather than fail.

    Checked against the scientist_inputs-merged gold (Task 7 Step 3c): the raw
    gold now legitimately reports UNDEFINED_IN_ODE for Lymph_Node, which is
    orthogonal to what this test is about (observable promotion). The gold on
    disk is read-only; the merge is in memory, never written back."""
    import scientist_inputs as si

    data = yaml.safe_load(open(GOLD, encoding="utf-8"))
    si.merge(data, si.load(str(Path(GOLD).parent)))
    res = bc.check(data)
    assert res["ok"] is True, res["violations"]
    assert "KC_Activity" in res["main_promoted"]


# --- artifact defects the builder used to absorb silently (final-review I3) ----

def _p(name, value=1.0, units="L"):
    return {"name": name, "value": value, "units": units}


def test_duplicate_param_identical_values_is_a_warning():
    """De-duping is lossless here, so the build is safe -- but still reported."""
    a = _art(states=[{"name": "X"}], params=[_p("k"), _p("k")],
             ode=[{"state": "X", "rhs": "-k*X"}])
    res = bc.check(a)
    assert res["ok"] is True, res["violations"]
    assert [w["kind"] for w in res["warnings"]] == ["DUPLICATE_PARAM"]


def test_duplicate_param_differing_values_is_a_violation():
    """Which value is right cannot be decided by a builder, so it must fail."""
    a = _art(states=[{"name": "X"}], params=[_p("k", 1.0), _p("k", 2.0)],
             ode=[{"state": "X", "rhs": "-k*X"}])
    res = bc.check(a)
    assert res["ok"] is False
    v = [x for x in res["violations"] if x["kind"] == "DUPLICATE_PARAM"]
    assert v and "DIFFERING" in v[0]["context"]


def test_duplicate_param_differing_units_is_a_violation():
    a = _art(states=[{"name": "X"}], params=[_p("k", 1.0, "L"), _p("k", 1.0, "mL")],
             ode=[{"state": "X", "rhs": "-k*X"}])
    assert bc.check(a)["ok"] is False


def test_state_with_ode_colliding_with_observable_is_a_violation():
    """The integrated compartment and the expression cannot both own the name."""
    a = _art(states=[{"name": "X"}], params=[_p("k")],
             observables=[{"name": "X", "expr": "k*2"}],
             ode=[{"state": "X", "rhs": "-k*X"}])
    res = bc.check(a)
    assert res["ok"] is False
    assert any(v["kind"] == "STATE_OBSERVABLE_COLLISION" and v["symbol"] == "X"
               for v in res["violations"])


def test_state_without_ode_colliding_with_observable_is_algebraic_not_fatal():
    """Hurez's Erythema/Scaling/Alopecia/Dyspigmentation shape: legitimate."""
    a = _art(states=[{"name": "X"}, {"name": "Score"}], params=[_p("k")],
             observables=[{"name": "Score", "expr": "k*X"}],
             ode=[{"state": "X", "rhs": "-k*X"}])
    res = bc.check(a)
    assert res["ok"] is True, res["violations"]
    assert any(w["kind"] == "ALGEBRAIC_STATE" and w["symbol"] == "Score"
               for w in res["warnings"])


def test_unparseable_ode_rhs_is_a_violation():
    """A garbled rhs yields no symbols, so without this it passed having
    verified nothing at all."""
    a = _art(states=[{"name": "X"}], params=[_p("k")],
             ode=[{"state": "X", "rhs": "-k*(X"}])
    res = bc.check(a)
    assert res["ok"] is False
    assert any(v["kind"] == "RHS_UNPARSEABLE" and v["symbol"] == "X"
               for v in res["violations"])


def test_unparseable_observable_expr_is_a_violation():
    a = _art(states=[{"name": "X"}], params=[_p("k")],
             observables=[{"name": "Bad", "expr": "k +* X"}],
             ode=[{"state": "X", "rhs": "-k*X"}])
    res = bc.check(a)
    assert any(v["kind"] == "RHS_UNPARSEABLE" for v in res["violations"])


def test_empty_expression_is_not_reported_as_unparseable():
    """Blank is not the same as garbled; only garbled is a defect here."""
    assert bc._rhs_parses("") is True
    assert bc._rhs_parses(None) is True


@requires_gold
def test_gold_defect_warnings_match_the_known_artifact_state():
    """The real gold carries 2 identical-value duplicate params (Steroid_LN,
    Steroid_Skin) and 4 algebraic states. Both must be WARNINGS, never
    violations -- the gold is the frozen reference and must stay buildable."""
    data = yaml.safe_load(open(GOLD, encoding="utf-8"))
    res = bc.check(data)
    kinds = [w["kind"] for w in res["warnings"]]
    assert kinds.count("DUPLICATE_PARAM") == 2
    assert kinds.count("ALGEBRAIC_STATE") == 4
    assert not any(v["kind"] in ("DUPLICATE_PARAM", "STATE_OBSERVABLE_COLLISION",
                                 "RHS_UNPARSEABLE") for v in res["violations"])


@pytest.mark.parametrize("rhs", [
    "Q*Conc_Plasma - Q*Conc_Liver",   # Q = intercompartmental clearance, standard PK
    "S*k - E*I",                      # sympy singletons S, E, I
    "N*O*beta",                       # N, O, beta
    "pi*r",                           # pi
])
def test_sympy_singleton_names_are_not_reported_unparseable(rhs):
    """C++ has no opinion about a parameter named Q; sympy does.

    sympy resolves bare Q/S/E/I/N/O/pi/beta to its own singletons and function
    objects, so multiplying one raises and a valid expression looks like
    garbage. `Q` is THE standard symbol for intercompartmental clearance, so a
    naive parse check would false-fail most two-compartment PK models -- this
    caught the synthetic CompoundX fixture before it reached a real paper.
    """
    assert bc._rhs_parses(rhs) is True


@pytest.mark.parametrize("rhs", ["-k*(X", "k +* X", "a )( b"])
def test_genuinely_malformed_expressions_still_fail(rhs):
    """The permissive symbol binding must not swallow real syntax errors."""
    assert bc._rhs_parses(rhs) is False
