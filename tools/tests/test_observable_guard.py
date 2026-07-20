"""Tests for tools/observable_guard.py — deterministic observable over-gen guard.

Follows the test_symcheck_artifact.py convention: pinned venv PY, subprocess for
the CLI, Path(__file__).resolve().parents[2] for tool paths, importorskip('yaml').
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

TOOLS = Path(__file__).resolve().parents[1]          # .../qsp-recreate-plugin/tools
sys.path.insert(0, str(TOOLS))
import observable_guard as og                          # noqa: E402

PY = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe"
GUARD = str(TOOLS / "observable_guard.py")
GOLD = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/papers/hurez/model_artifact.yaml"


def _art(observables, ode=None):
    return {"observables": observables, "ode": ode or [], "gaps": []}


def test_unreferenced_rate_observable_is_quarantined():
    a = _art([{"name": "IFNa_LN_prod_rate", "expr": "k*x", "units": "1/h",
               "source": {"file": "mmc7.xlsx"}}])
    res = og.classify_observables(a)
    assert [o["name"] for o in res["quarantined"]] == ["IFNa_LN_prod_rate"]
    assert res["kept"] == []


def test_rate_observable_referenced_by_ode_is_kept():
    a = _art(
        [{"name": "KC_Diff_Rate", "expr": "big", "units": "1",
          "source": {"file": "x"}}],
        ode=[{"state": "KC", "rhs": "KC_Diff_Rate - d*KC"}],
    )
    res = og.classify_observables(a)
    assert res["quarantined"] == []
    assert [o["name"] for o in res["kept"]] == ["KC_Diff_Rate"]


def test_rate_observable_referenced_by_other_observable_is_kept():
    a = _art([
        {"name": "KC_Diff_Rate", "expr": "big", "units": "1", "source": {"file": "x"}},
        {"name": "KC_Activity", "expr": "KC_Diff_Rate", "units": "1", "source": {"file": "x"}},
    ])
    res = og.classify_observables(a)
    assert res["quarantined"] == []


def test_plotted_rate_observable_is_kept():
    a = _art([{"name": "some_rate", "expr": "k*x", "units": "1/h",
               "source": {"file": "x"}, "plotted_in": ["fig2a"]}])
    res = og.classify_observables(a)
    assert res["quarantined"] == []


def test_reported_non_rate_observable_is_kept():
    a = _art([{"name": "Erythema", "expr": "a+b", "units": "1", "source": {"file": "x"}},
              {"name": "R_total", "expr": "R+RC", "units": "nM", "source": {"file": "x"}}])
    res = og.classify_observables(a)
    assert res["quarantined"] == []
    assert len(res["kept"]) == 2


def test_apply_moves_quarantined_to_gaps_and_is_idempotent():
    a = _art([
        {"name": "IFNa_LN_prod_rate", "expr": "k*x", "units": "1/h", "source": {"file": "x"}},
        {"name": "Erythema", "expr": "a+b", "units": "1", "source": {"file": "x"}},
    ])
    out = og.apply_guard(a)
    assert [o["name"] for o in out["observables"]] == ["Erythema"]
    assert [g["field"] for g in out["gaps"]] == ["IFNa_LN_prod_rate"]
    g = out["gaps"][0]
    assert set(g) == {"field", "reason", "suggested_action"}
    # idempotent: second apply changes nothing
    out2 = og.apply_guard(out)
    assert [o["name"] for o in out2["observables"]] == ["Erythema"]
    assert [g["field"] for g in out2["gaps"]] == ["IFNa_LN_prod_rate"]


def test_fixpoint_quarantines_rate_chain_and_is_idempotent():
    """A flux observable referenced ONLY by another (unreferenced) flux observable
    is also quarantined in a SINGLE apply, and a re-run is a no-op."""
    a = _art([
        {"name": "p_rate", "expr": "k", "units": "1/h", "source": {"file": "x"}},
        {"name": "q_rate", "expr": "p_rate", "units": "1/h", "source": {"file": "x"}},
    ])
    out = og.apply_guard(a)
    assert out["observables"] == []
    assert sorted(g["field"] for g in out["gaps"]) == ["p_rate", "q_rate"]
    out2 = og.apply_guard(out)   # idempotent
    assert out2["observables"] == []
    assert sorted(g["field"] for g in out2["gaps"]) == ["p_rate", "q_rate"]


def _write(tmp, artifact):
    p = tmp / "model_artifact.yaml"
    with open(p, "w", encoding="utf-8") as f:
        yaml.safe_dump(artifact, f, sort_keys=False)
    return str(p)


def test_cli_report_mode_lists_suspects_without_mutating(tmp_path):
    art = _art([{"name": "x_rate", "expr": "k", "units": "1/h", "source": {"file": "x"}}])
    path = _write(tmp_path, art)
    r = subprocess.run([PY, GUARD, "--artifact", path, "--json"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    payload = json.loads(r.stdout)
    assert payload["counts"]["quarantined"] == 1
    # report mode did NOT write
    with open(path, encoding="utf-8") as f:
        after = yaml.safe_load(f)
    assert len(after["observables"]) == 1


def test_cli_apply_writes_back(tmp_path):
    art = _art([{"name": "x_rate", "expr": "k", "units": "1/h", "source": {"file": "x"}},
                {"name": "CLASI", "expr": "a", "units": "1", "source": {"file": "x"}}])
    path = _write(tmp_path, art)
    r = subprocess.run([PY, GUARD, "--artifact", path, "--apply"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    with open(path, encoding="utf-8") as f:
        after = yaml.safe_load(f)
    assert [o["name"] for o in after["observables"]] == ["CLASI"]
    assert [g["field"] for g in after["gaps"]] == ["x_rate"]


SYMCHECK = str(TOOLS / "symcheck.py")


def _symcheck_unresolved(path):
    r = subprocess.run([PY, SYMCHECK, "--artifact", path], capture_output=True, text=True)
    out = r.stdout + r.stderr
    if "ARTIFACT_OK" in out:
        return 0
    for line in out.splitlines():
        if line.startswith("UNRESOLVED_COUNT"):
            return int(line.split("\t")[1])
    return 0


@pytest.mark.skipif(not Path(GOLD).exists(), reason="gold artifact not present")
def test_gold_survival_zero_quarantined():
    """A faithful extraction (the gold) must never be harmed."""
    with open(GOLD, encoding="utf-8") as f:
        gold = yaml.safe_load(f)
    res = og.classify_observables(gold)
    assert res["quarantined"] == [], \
        f"guard would quarantine gold observables: {[o['name'] for o in res['quarantined']]}"


def test_guard_keeps_ode_referenced_flux_and_never_adds_unresolved(tmp_path):
    """Safety property (§4.3): the guard quarantines only UNreferenced observables,
    so it can never create a new unresolved symbol. Discriminating construction:
    an ODE references a flux-named observable X_flux (which symcheck resolves only
    because X_flux is in observables[]) — the guard MUST keep it; an unreferenced
    flux-named observable Y_flux is quarantined. If the guard wrongly quarantined
    X_flux, symcheck would flag it unresolved and UNRESOLVED_COUNT would rise."""
    # NB: state is named "St" (not the single letter "S") because sympy binds a
    # bare "S" to its own SingletonRegistry on plain sympify(), which makes
    # _artifact_free_symbols() raise-and-swallow (return set()) for any RHS
    # containing it — an unrelated parser gotcha that would otherwise make this
    # construction spuriously fail to exercise the intended safety property.
    art = {
        "states": [{"name": "St", "initial": 1.0}],
        "params": [{"name": "k", "value": 1.0, "units": "1/h", "source": {"file": "x"}}],
        "ode": [{"state": "St", "rhs": "X_flux - k*St"}],
        "observables": [
            {"name": "X_flux", "expr": "k*St", "units": "1", "source": {"file": "x"}},
            {"name": "Y_flux", "expr": "zz", "units": "1", "source": {"file": "x"}},
        ],
        "gaps": [],
    }
    p = tmp_path / "model_artifact.yaml"
    with open(p, "w", encoding="utf-8") as f:
        yaml.safe_dump(art, f, sort_keys=False)
    before = _symcheck_unresolved(str(p))
    r = subprocess.run([PY, GUARD, "--artifact", str(p), "--apply"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    with open(p, encoding="utf-8") as f:
        after_art = yaml.safe_load(f)
    assert [o["name"] for o in after_art["observables"]] == ["X_flux"]
    assert [g["field"] for g in after_art["gaps"]] == ["Y_flux"]
    after = _symcheck_unresolved(str(p))
    assert after <= before, f"unresolved rose {before} -> {after}"
