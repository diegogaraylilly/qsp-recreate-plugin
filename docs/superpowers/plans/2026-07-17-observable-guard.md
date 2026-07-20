# Observable Guard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a deterministic tool that quarantines over-generated (rate/flux-named, unreferenced, unplotted) observables into `gaps[]`, so the reward's faithfulness multiplier stops collapsing the composite.

**Architecture:** A pure-Python tool `tools/observable_guard.py` with an importable core (`classify_observables`, `apply_guard`) and a `--artifact/--apply/--json` CLI, plus one wiring call added to `qsp-supervisor.md`. It reuses `symcheck.py`'s canonicalizer/free-symbol logic so "referenced" means exactly what the loop-closure gate means. It is a pure addition — the reward, gold, and existing gates are untouched.

**Tech Stack:** Python 3, `pyyaml`, `sympy` (both already used by `symcheck.py`). Tests run under the harness venv with `pytest`, subprocess-driving the CLI (matching `tools/tests/test_symcheck_artifact.py`).

## Global Constraints

- **Pure addition.** Do NOT modify `tda/reward/*`, the gold `papers/*/model_artifact.yaml`, or any existing gate tool.
- **Reuse, don't reimplement, canonicalization.** Import `_artifact_canon_name` and `_artifact_free_symbols` from `symcheck.py`; do not copy them.
- **Quarantine, never delete.** Flagged observables move to `gaps[]`; nothing is dropped.
- **Deterministic.** No LLM, no network, no randomness. Same input → same output.
- **General.** No paper-specific names or values in the tool. The only patterns allowed are the generic rate/flux suffixes the `extracting-observables` skill already declares "unambiguous".
- **Gold-survival is a hard invariant:** running the guard on `papers/hurez/model_artifact.yaml` must quarantine **0** observables.
- **Schema field names (verbatim):** `Observable{name, expr, units, source}`; `Gap{field, reason, suggested_action}`; `ode[].rhs`, `ode[].state`; observables may also carry `plotted_in`.
- **Pinned interpreter for tests:** `PY = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe"`.
- **Run tests from the plugin root** (`qsp-recreate-plugin/`): `"$PY" -m pytest tools/tests/test_observable_guard.py -v`.

---

### Task 1: Core classification (`classify_observables`)

**Files:**
- Create: `qsp-recreate-plugin/tools/observable_guard.py`
- Test: `qsp-recreate-plugin/tools/tests/test_observable_guard.py`

**Interfaces:**
- Consumes: `symcheck._artifact_canon_name(name) -> str`, `symcheck._artifact_free_symbols(rhs: str) -> set[str]`.
- Produces:
  - `classify_observables(artifact: dict) -> {"kept": list[dict], "quarantined": list[dict]}`
  - `_RATE_FLUX_RE` (compiled regex), `_obs_expr(o: dict) -> str`, `_is_plotted(o: dict) -> bool`

- [ ] **Step 1: Write the failing test**

Create `qsp-recreate-plugin/tools/tests/test_observable_guard.py`:

```python
"""Tests for tools/observable_guard.py — deterministic observable over-gen guard.

Follows the test_symcheck_artifact.py convention: pinned venv PY, subprocess for
the CLI, Path(__file__).resolve().parents[2] for tool paths, importorskip('yaml').
"""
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `"$PY" -m pytest tools/tests/test_observable_guard.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'observable_guard'`.

- [ ] **Step 3: Write the minimal implementation**

Create `qsp-recreate-plugin/tools/observable_guard.py`:

```python
"""Deterministic observable over-generation guard.

Quarantines observables that are (1) rate/flux-named, (2) referenced by no ODE
rhs and no OTHER observable expr, and (3) not plotted — moving them to gaps[]
rather than deleting them. Mechanizes the exclusion rule extracting-observables
already declares "unambiguous", enforced deterministically because per-region
dispatch overrides the prose ("Extract fluxes" beat "exclude fluxes").

"referenced" is defined by symcheck's canonicalizer/free-symbol logic so it means
exactly what the loop-closure gate means.

CLI:
    python tools/observable_guard.py --artifact model_artifact.yaml           # report
    python tools/observable_guard.py --artifact model_artifact.yaml --apply   # quarantine -> gaps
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
    """Partition observables[] into kept vs quarantined.

    An observable is quarantined iff ALL hold:
      (1) name matches _RATE_FLUX_RE,
      (2) its canon name is a free symbol in NO ode[].rhs and NO OTHER observable expr,
      (3) it is not plotted (plotted_in empty/absent).
    """
    obs = artifact.get("observables", []) or []
    odes = artifact.get("ode", []) or []

    ode_syms: set[str] = set()
    for od in odes:
        ode_syms |= {_artifact_canon_name(s) for s in _artifact_free_symbols(od.get("rhs", ""))}

    obs_syms = [
        {_artifact_canon_name(s) for s in _artifact_free_symbols(_obs_expr(o))}
        for o in obs
    ]

    kept: list[dict] = []
    quarantined: list[dict] = []
    for i, o in enumerate(obs):
        cname = _artifact_canon_name(o.get("name"))
        name_hit = bool(_RATE_FLUX_RE.search(str(o.get("name", ""))))
        ref_by_ode = cname in ode_syms
        ref_by_other_obs = any(cname in syms for j, syms in enumerate(obs_syms) if j != i)
        referenced = ref_by_ode or ref_by_other_obs
        if name_hit and not referenced and not _is_plotted(o):
            quarantined.append(o)
        else:
            kept.append(o)
    return {"kept": kept, "quarantined": quarantined}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `"$PY" -m pytest tools/tests/test_observable_guard.py -v`
Expected: PASS (5 passed).

- [ ] **Step 5: Commit**

```bash
git add tools/observable_guard.py tools/tests/test_observable_guard.py
git commit -m "feat(observable-guard): classification core (rate/flux + unreferenced + unplotted)"
```

---

### Task 2: Quarantine action + CLI (`apply_guard`, `main`)

**Files:**
- Modify: `qsp-recreate-plugin/tools/observable_guard.py`
- Test: `qsp-recreate-plugin/tools/tests/test_observable_guard.py`

**Interfaces:**
- Consumes: `classify_observables` (Task 1).
- Produces:
  - `apply_guard(artifact: dict) -> dict` (mutates + returns; idempotent)
  - `main() -> int` CLI: `--artifact PATH` (required), `--apply` (mutate+write), `--json` (machine-readable). Exit 0 on success/report, 2 on load error.

- [ ] **Step 1: Write the failing tests**

Append to `tools/tests/test_observable_guard.py`:

```python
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
```

Add `import json` at the top of the test file if not present.

- [ ] **Step 2: Run tests to verify they fail**

Run: `"$PY" -m pytest tools/tests/test_observable_guard.py -k "apply or cli" -v`
Expected: FAIL — `AttributeError: module 'observable_guard' has no attribute 'apply_guard'` (and CLI tests fail: no `--apply`/`--json` handling / no output).

- [ ] **Step 3: Implement `apply_guard` + `main`**

Append to `tools/observable_guard.py`:

```python
_GAP_REASON = (
    "suspected internal flux/rate intermediate — rate/flux-named, referenced by no "
    "ODE or observable, and not plotted; the ODEs already inline this term. "
    "Quarantined to protect observable precision."
)
_GAP_ACTION = "restore to observables only if the paper reports/plots this quantity"


def apply_guard(artifact: dict) -> dict:
    """Move quarantined observables into gaps[]; return the mutated artifact.

    Idempotent: a re-run finds nothing to quarantine (already out of observables[])
    and de-dupes gap entries on (field, reason).
    """
    res = classify_observables(artifact)
    artifact["observables"] = res["kept"]
    gaps = artifact.get("gaps") or []
    seen = {(g.get("field"), g.get("reason")) for g in gaps}
    for o in res["quarantined"]:
        entry = {"field": o.get("name"), "reason": _GAP_REASON, "suggested_action": _GAP_ACTION}
        key = (entry["field"], entry["reason"])
        if key not in seen:
            gaps.append(entry)
            seen.add(key)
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
    ap.add_argument("--apply", action="store_true", help="Move suspects into gaps[] and write back")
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
            yaml.safe_dump(artifact, f, sort_keys=False)

    if args.json:
        print(json.dumps({
            "counts": {"kept": len(res["kept"]), "quarantined": len(res["quarantined"])},
            "quarantined": [{"name": o.get("name"), "reason": _GAP_REASON} for o in res["quarantined"]],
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `"$PY" -m pytest tools/tests/test_observable_guard.py -v`
Expected: PASS (all 8 tests).

- [ ] **Step 5: Commit**

```bash
git add tools/observable_guard.py tools/tests/test_observable_guard.py
git commit -m "feat(observable-guard): apply_guard (quarantine to gaps, idempotent) + CLI"
```

---

### Task 3: Safety regressions (gold-survival + no new unresolved symbols)

**Files:**
- Test: `qsp-recreate-plugin/tools/tests/test_observable_guard.py`

**Interfaces:**
- Consumes: `classify_observables`, the CLI (`--apply`), the `GOLD` path constant, and `symcheck.py` (subprocess).
- Produces: nothing new — regression assertions only.

- [ ] **Step 1: Write the failing/gating tests**

Append to `tools/tests/test_observable_guard.py`:

```python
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


@pytest.mark.skipif(not Path(GOLD).exists(), reason="gold artifact not present")
def test_apply_does_not_increase_unresolved_symbols(tmp_path):
    """Quarantining unreferenced observables can never create a new unresolved symbol."""
    with open(GOLD, encoding="utf-8") as f:
        gold = yaml.safe_load(f)
    # Inject spurious unreferenced flux observables, then guard them away.
    gold["observables"] = list(gold.get("observables", [])) + [
        {"name": "junk_flux", "expr": "kk*yy", "units": "1", "source": {"file": "x"}},
        {"name": "more_prod_rate", "expr": "zz", "units": "1", "source": {"file": "x"}},
    ]
    p = tmp_path / "model_artifact.yaml"
    with open(p, "w", encoding="utf-8") as f:
        yaml.safe_dump(gold, f, sort_keys=False)
    before = _symcheck_unresolved(str(p))
    r = subprocess.run([PY, GUARD, "--artifact", str(p), "--apply"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    after = _symcheck_unresolved(str(p))
    assert after <= before, f"unresolved rose {before} -> {after} after quarantine"
```

- [ ] **Step 2: Run the tests**

Run: `"$PY" -m pytest tools/tests/test_observable_guard.py -k "gold or unresolved" -v`
Expected: PASS. If `test_gold_survival_zero_quarantined` FAILS, a gold observable matched the pattern without being referenced — STOP and re-check the reference logic (Task 1 Step 3); do NOT weaken the gold, and do NOT proceed.

- [ ] **Step 3: Commit**

```bash
git add tools/tests/test_observable_guard.py
git commit -m "test(observable-guard): gold-survival + no-new-unresolved regressions"
```

---

### Task 4: Wire the guard into the supervisor + validate on the real run artifact

**Files:**
- Modify: `qsp-recreate-plugin/agents/qsp-supervisor.md` (Stage 6 end; Stage 7 final validation)

**Interfaces:**
- Consumes: the `observable_guard.py` CLI.
- Produces: no code interface — a wiring instruction + a logged run in `extraction_log.md`.

- [ ] **Step 1: Add the Stage-6 wiring**

In `qsp-supervisor.md`, in **Stage 6 — Observable extraction**, immediately after the existing "After all observables merged" block (the `check_observable_units` step, around the Hill/observable-units checks), add:

```markdown
4. **After all observables merged: run the observable over-generation guard.**
   Rate/flux-named observables that are referenced by no ODE and no other observable
   and are not plotted are internal intermediates the ODEs already inline — emitting
   them collapses observable precision. Quarantine them into `gaps[]` (never delete):
   ```bash
   python tools/observable_guard.py --artifact {output_dir}/model_artifact.yaml --apply
   ```
   Record the quarantined names in `extraction_log.md`. A quarantined item is surfaced
   as a gap for the reviewing scientist, who restores it to `observables` only if the
   paper actually reports/plots that quantity.
```

- [ ] **Step 2: Add the Stage-7 re-run (idempotent belt-and-suspenders)**

In `qsp-supervisor.md`, **Stage 7: Final validation**, after step 2 (`unitcheck`) and before the symbol-resolution gate (step 3), add:

```markdown
2b. **Re-run the observable guard** (idempotent — catches any observables added by
    a correction round since Stage 6):
    ```bash
    python tools/observable_guard.py --artifact {output_dir}/model_artifact.yaml --apply
    ```
```

- [ ] **Step 3: Verify the wiring text is coherent**

Run: `grep -n "observable_guard.py" agents/qsp-supervisor.md`
Expected: exactly two matches (Stage 6 and Stage 7), each an `--apply` call on `{output_dir}/model_artifact.yaml`.

- [ ] **Step 4: Validate on the real run artifact (deterministic, no re-run, no cost)**

Copy the completed run's Hurez artifact to a scratch path and run the guard end-to-end, confirming the 115→23 result the design measured:

```bash
RUN=$(ls -1dt /c/Users/L140197/tda_workspace/run_all4_* | head -1)
cp "$RUN/out/hurez/plugin/output/hurez/model_artifact.yaml" /tmp/guard_check.yaml
"$PY" tools/observable_guard.py --artifact /tmp/guard_check.yaml --json
"$PY" tools/observable_guard.py --artifact /tmp/guard_check.yaml --apply
```
Expected: `counts.quarantined` ≈ 92, kept ≈ 23; after `--apply`, `/tmp/guard_check.yaml` has ~23 observables and ~92 new `gaps[]` entries. (Optional, from the harness: re-score `/tmp/guard_check.yaml` with `python -m tda.reward.cli` and confirm composite ≈ 0.34 vs the gold, completeness unchanged.)

- [ ] **Step 5: Run the full plugin test suite**

Run: `"$PY" -m pytest tools/tests/ -q`
Expected: all pass (existing suite + the new `test_observable_guard.py`).

- [ ] **Step 6: Commit**

```bash
git add agents/qsp-supervisor.md
git commit -m "feat(supervisor): wire observable_guard into Stage 6 + Stage 7"
```

---

## Self-Review

**Spec coverage:**
- §4.1 rule (name + unreferenced + unplotted) → Task 1 `classify_observables` + tests. ✓
- §4.2 quarantine-to-gaps, idempotent → Task 2 `apply_guard` + idempotency test. ✓
- §4.3 safety guarantee (no new unresolved) → Task 3 `test_apply_does_not_increase_unresolved_symbols`. ✓
- §4.4 CLI contract (`--artifact/--apply/--json`, exit codes) → Task 2 `main` + CLI tests. ✓
- §4.5 wiring (Stage 6 + Stage 7) → Task 4. ✓
- §5 testing (unit cases, gold-survival, `--apply` score-neutrality, symcheck non-increase) → Tasks 1–3 + Task 4 Step 4 (score-neutral re-score is the optional harness check). ✓
- Reuse symcheck canonicalizer → Task 1 import. ✓
- Out-of-scope items (dosing, gates/unresolved, derived_intermediates section) → not implemented, as intended. ✓

**Placeholder scan:** No TBD/TODO; every code step shows complete code; every command has an expected result. ✓

**Type consistency:** `classify_observables` returns `{"kept","quarantined"}` used identically in Task 2/3; `apply_guard` writes `Gap{field,reason,suggested_action}` matching the schema; CLI `--json` shape (`counts.quarantined`) matches the Task 2 CLI test and Task 4 validation. ✓

## Execution Handoff

Plan complete and saved to `qsp-recreate-plugin/docs/superpowers/plans/2026-07-17-observable-guard.md`.
