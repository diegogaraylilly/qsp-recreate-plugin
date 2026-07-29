"""Tests for tools/observable_guard.py — deterministic observable over-gen guard.

Follows the test_symcheck_artifact.py convention: pinned venv PY, subprocess for
the CLI, Path(__file__).resolve().parents[2] for tool paths, importorskip('yaml').
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest
import os
import pathlib

yaml = pytest.importorskip("yaml")

TOOLS = Path(__file__).resolve().parents[1]          # .../qsp-recreate-plugin/tools
sys.path.insert(0, str(TOOLS))
import observable_guard as og                          # noqa: E402

from tools.schema import ModelArtifact                 # noqa: E402

PY = sys.executable
GUARD = str(TOOLS / "observable_guard.py")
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


def test_apply_moves_quarantined_to_derived_intermediates_and_is_idempotent():
    a = _art([
        {"name": "IFNa_LN_prod_rate", "expr": "k*x", "units": "1/h", "source": {"file": "x"}},
        {"name": "Erythema", "expr": "a+b", "units": "1", "source": {"file": "x"}},
    ])
    out = og.apply_guard(a)
    assert [o["name"] for o in out["observables"]] == ["Erythema"]
    assert [d["name"] for d in out["derived_intermediates"]] == ["IFNa_LN_prod_rate"]
    d = out["derived_intermediates"][0]
    assert set(d) == {"name", "expr", "units", "source"}
    assert out["gaps"] == []
    # idempotent: second apply changes nothing
    out2 = og.apply_guard(out)
    assert [o["name"] for o in out2["observables"]] == ["Erythema"]
    assert [d["name"] for d in out2["derived_intermediates"]] == ["IFNa_LN_prod_rate"]


def test_fixpoint_quarantines_rate_chain_and_is_idempotent():
    """A flux observable referenced ONLY by another (unreferenced) flux observable
    is also quarantined in a SINGLE apply, and a re-run is a no-op."""
    a = _art([
        {"name": "p_rate", "expr": "k", "units": "1/h", "source": {"file": "x"}},
        {"name": "q_rate", "expr": "p_rate", "units": "1/h", "source": {"file": "x"}},
    ])
    out = og.apply_guard(a)
    assert out["observables"] == []
    assert sorted(d["name"] for d in out["derived_intermediates"]) == ["p_rate", "q_rate"]
    out2 = og.apply_guard(out)   # idempotent
    assert out2["observables"] == []
    assert sorted(d["name"] for d in out2["derived_intermediates"]) == ["p_rate", "q_rate"]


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
    assert [d["name"] for d in after["derived_intermediates"]] == ["x_rate"]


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
@requires_gold
def test_gold_survival_zero_quarantined():
    """A faithful extraction (the gold) must never be harmed."""
    with open(GOLD, encoding="utf-8") as f:
        gold = yaml.safe_load(f)
    res = og.classify_observables(gold)
    assert res["quarantined"] == [], \
        f"guard would quarantine gold observables: {[o['name'] for o in res['quarantined']]}"


def test_quarantine_lands_in_derived_intermediates():
    a = _art([{"name": "IFNa_LN_prod_rate", "expr": "k*x", "units": "1/h",
               "source": {"file": "mmc7.xlsx"}}])
    og.apply_guard(a)
    assert a["observables"] == []
    names = [d["name"] for d in a["derived_intermediates"]]
    assert names == ["IFNa_LN_prod_rate"]
    assert a["derived_intermediates"][0]["expr"] == "k*x"
    assert a["gaps"] == []


def test_retarget_is_idempotent():
    a = _art([{"name": "X_prod_rate", "expr": "k", "units": "1/h",
               "source": {"file": "f"}}])
    og.apply_guard(a)
    og.apply_guard(a)
    assert len(a["derived_intermediates"]) == 1


@requires_gold
def test_gold_still_survives_the_guard():
    data = yaml.safe_load(open(GOLD, encoding="utf-8"))
    before = len(data.get("observables", []))
    res = og.classify_observables(data)
    assert len(res["quarantined"]) == 0, [o["name"] for o in res["quarantined"]]
    assert len(res["kept"]) == before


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
    assert [d["name"] for d in after_art["derived_intermediates"]] == ["Y_flux"]
    after = _symcheck_unresolved(str(p))
    assert after <= before, f"unresolved rose {before} -> {after}"


def _full_artifact(out: dict) -> dict:
    """Wrap an apply_guard() result in the required top-level fields so the
    whole thing can go through tools/schema.py's real pydantic validation."""
    return {
        "meta": {
            "paper_title": "t", "doi": "10.0/t", "model_name": "t",
            "extraction_date": "2026-01-01", "pdf_files": ["t.pdf"],
        },
        "states": [],
        "params": [],
        "ode": out.get("ode", []),
        "observables": out["observables"],
        "derived_intermediates": out["derived_intermediates"],
        "dosing": [],
        "gaps": out["gaps"],
        "provenance_summary": {"total_params": 0, "round_trip_verified": 0},
    }


def test_empty_expr_quarantine_routes_to_gaps_not_derived_intermediates():
    """An observable with no expr can never become a $MAIN assignment --
    schema.DerivedIntermediate.expr requires non-empty, but Observable.expr does
    not, so a paper-real "observable with blank expr" can reach the guard. If
    quarantined, it is a genuine gap (nothing to assign), not a derived
    intermediate. A real-expr quarantine candidate and a blank-expr one must
    land in different sections, and the resulting artifact must still pass
    schema validation (Task 7 Deliverable A; review finding on the retarget in
    d3a4b60)."""
    a = _art([
        {"name": "IFNa_LN_prod_rate", "expr": "k*x", "units": "1/h", "source": {"file": "x"}},
        {"name": "Empty_expr_rate", "expr": "", "units": "1/h", "source": {"file": "x"}},
    ])
    out = og.apply_guard(a)

    assert out["observables"] == []
    di_names = [d["name"] for d in out["derived_intermediates"]]
    gap_fields = [g["field"] for g in out["gaps"]]
    assert di_names == ["IFNa_LN_prod_rate"], "real-expr quarantine must still land in derived_intermediates[]"
    assert gap_fields == ["Empty_expr_rate"], "empty-expr quarantine must land in gaps[], not derived_intermediates[]"

    gap = out["gaps"][0]
    assert gap["reason"].strip()
    assert gap["suggested_action"].strip()

    # The bug this guards against: before the fix, the empty-expr item became a
    # derived_intermediates[] entry with expr="", which DerivedIntermediate's
    # non-empty validator rejects -- silently turning a harmless gaps[] entry
    # into a hard Stage-7 validation failure.
    ModelArtifact(**_full_artifact(out))


def test_empty_expr_quarantine_is_idempotent():
    a = _art([{"name": "Empty_expr_rate", "expr": "", "units": "1/h", "source": {"file": "x"}}])
    out = og.apply_guard(a)
    out2 = og.apply_guard(out)
    assert [g["field"] for g in out2["gaps"]] == ["Empty_expr_rate"]
    assert out2["derived_intermediates"] == []


def test_whitespace_only_expr_also_routes_to_gaps():
    a = _art([{"name": "Blank_expr_rate", "expr": "   ", "units": "1/h", "source": {"file": "x"}}])
    out = og.apply_guard(a)
    assert out["derived_intermediates"] == []
    assert [g["field"] for g in out["gaps"]] == ["Blank_expr_rate"]
