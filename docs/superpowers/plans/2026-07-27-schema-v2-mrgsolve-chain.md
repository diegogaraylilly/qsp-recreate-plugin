# Schema v2 and the paper → artifact → mrgsolve Chain — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `paper → model_artifact.yaml → compiling, simulating mrgsolve model` work for any paper, not just Hurez.

**Architecture:** Three additive schema sections (`Source.sheet`, `compartments[]`, `derived_intermediates[]`) give declared homes to things currently hardcoded or homeless. A new deterministic `build_check.py` enforces mrgsolve's `$MAIN`/`$ODE`/`$TABLE` visibility rules before the builder runs. `build_model.R` generates `$MAIN` from the artifact instead of emitting a stale Hurez literal. A persisted `scientist_inputs.yaml` channel supplies values the paper omits.

**Tech Stack:** Python 3.12 (pinned venv), pydantic v2, PyYAML, sympy (via `symcheck`), R 4.6.0 + mrgsolve + yaml + jsonlite, pytest.

**Spec:** `docs/superpowers/specs/2026-07-27-schema-v2-mrgsolve-chain-design.md`

## Global Constraints

- **Python interpreter (always this one):** `C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe`
- **`papers/hurez/model_artifact.yaml` is READ-ONLY.** Never edit it. If it fails validation, change the schema.
- **Reward-scored sections must not change meaning:** `params`, `ode`, `states`, `observables`, `dosing`, `gates`. New sections are unscored and additive.
- **Do not modify `tools/symcheck.py` behavior.** It feeds the frozen reward `gates` component. `build_check.py` imports its helpers read-only.
- **Host is Windows.** No POSIX-only shell in committed tooling (`find`, `xargs`, `mkdir -p`). Python or PowerShell.
- **R install:** `C:/Users/L140197/AppData/Local/Programs/R/R-4.6.0`
- **Test layout:** `tools/tests/test_*.py`, importing via `sys.path.insert(0, str(TOOLS))` — follow `test_observable_guard.py`.
- **No new runtime dependencies** beyond `pyyaml`, `pydantic`, `sympy` (installed) and R `yaml`, `jsonlite` (Task 3 installs them).

---

### Task 1: Schema v2 — make gold validate, then add the new sections

The gold has never validated against its own schema. Fix that first: every later task depends on the gold loading cleanly.

**Files:**
- Modify: `tools/schema.py`
- Test: `tools/tests/test_schema_v2.py` (create)

**Interfaces:**
- Consumes: nothing.
- Produces: `Compartment`, `DerivedIntermediate`, `CompartmentKind` classes; `ModelArtifact.compartments: list[Compartment]`, `ModelArtifact.derived_intermediates: list[DerivedIntermediate]`; `Source.sheet: Optional[str]`; `State.initial: float | str`; `Confidence.medium`; `Param.note: Optional[str]`.

- [ ] **Step 1: Write the failing gold-survival test**

Create `tools/tests/test_schema_v2.py`:

```python
"""Tests for schema v2 — new sections plus the gold-survival migration."""
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import schema  # noqa: E402

PY = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe"
GOLD = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/papers/hurez/model_artifact.yaml"


def test_gold_validates_unchanged():
    """The Hurez gold must load under v2 with no edits to the gold itself."""
    data = yaml.safe_load(open(GOLD, encoding="utf-8"))
    schema.ModelArtifact(**data)  # raises ValidationError on failure


def test_confidence_accepts_medium_and_med():
    assert schema.Confidence("medium") is schema.Confidence.medium
    assert schema.Confidence("med") is schema.Confidence.med


def test_state_initial_accepts_expression():
    s = schema.State(name="KC_Activity_Scaling", initial="KC_Activity",
                     units="cells/mm2-hr", source={"file": "x"})
    assert s.initial == "KC_Activity"


def test_state_initial_still_accepts_float():
    s = schema.State(name="A", initial=3.5, units="nmol", source={"file": "x"})
    assert s.initial == 3.5


def test_param_note_is_declared():
    p = schema.Param(name="p", value=1.0, units="L", confidence="high",
                     source={"file": "x"}, note="a note")
    assert p.note == "a note"


def test_source_sheet_is_declared():
    src = schema.Source(file="mmc3.xlsx", sheet="Parameters Reference VP", row="271")
    assert src.sheet == "Parameters Reference VP"


def test_extra_field_is_rejected():
    with pytest.raises(Exception):
        schema.Source(file="x.xlsx", nonsense_field="boom")
```

- [ ] **Step 2: Run it to verify it fails**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_schema_v2.py -v
```
Expected: `test_gold_validates_unchanged` FAILS with 4 validation errors (`states.58.initial` float_parsing, `params.0/9/10.confidence` enum). `test_confidence_accepts_medium_and_med`, `test_state_initial_accepts_expression`, `test_source_sheet_is_declared` FAIL. `test_extra_field_is_rejected` FAILS (extra is currently ignored).

- [ ] **Step 3: Fix the three migration blockers in `tools/schema.py`**

In `class Confidence`, add the `medium` alias the gold actually uses:

```python
class Confidence(str, Enum):
    high = "high"
    med = "med"
    medium = "medium"   # gold uses both spellings: 315 high, 8 med, 3 medium
    low = "low"
```

In `class Source`, add `sheet` immediately after `file`:

```python
    file: str
    sheet: Optional[str] = None   # XLSX sheet name; gold already writes it
```

In `class Param`, declare the `note` field 7 gold params carry:

```python
    note: Optional[str] = None    # free-text caveat, e.g. "held-constant parameter, no ODE"
```

In `class State`, widen `initial` to accept an expression. `KC_Activity_Scaling` has
`initial: 'KC_Activity'` — an IC computed from other states at t=0:

```python
    initial: float | str          # float, or an expression evaluated at t=0 in $MAIN
```

- [ ] **Step 4: Run the migration tests to verify they pass**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_schema_v2.py -v -k "gold or confidence or initial or note or sheet"
```
Expected: 6 passed. `test_extra_field_is_rejected` still fails.

- [ ] **Step 5: Commit the migration fix**

```bash
git add tools/schema.py tools/tests/test_schema_v2.py
git commit -m "fix(schema): make the Hurez gold validate (medium enum, note, expression IC, sheet)"
```

- [ ] **Step 6: Add the two new sections**

Append to `tools/schema.py` above `class ModelArtifact`:

```python
class CompartmentKind(str, Enum):
    """Which prior family supplies a missing volume for this compartment."""
    pk             = "pk"              # PK volume of distribution (Central, Peripheral)
    physiological  = "physiological"   # anatomical volume (Blood, Skin, Lymph Node)
    depot          = "depot"           # amount-only absorption site; no volume


class Compartment(BaseModel):
    """A declared compartment.

    `name` is the symbol the model uses to refer to this compartment:
      - pk / physiological -> the volume-divisor token in ode[].rhs (e.g. `Central`)
      - depot              -> the dosing-target state name (e.g. `Anifrolumab_SC`)

    `volume_param` REFERENCES a params[] entry; it never holds the value itself,
    so params[] stays the single source of truth and recall against gold is unchanged.
    """
    name: str
    kind: CompartmentKind
    volume_param: Optional[str] = None   # None is required for kind == depot
    units: Optional[str] = None
    drug: Optional[str] = None
    source: Optional[Source] = None

    @model_validator(mode="after")
    def depot_has_no_volume(self):
        if self.kind is CompartmentKind.depot and self.volume_param is not None:
            raise ValueError("a depot compartment must have volume_param: null")
        if self.kind is not CompartmentKind.depot and not self.volume_param:
            raise ValueError(f"compartment {self.name!r} of kind {self.kind.value} needs volume_param")
        return self


class DerivedIntermediate(BaseModel):
    """An assignment-rule quantity emitted into mrgsolve $MAIN.

    Visible to $ODE, unlike observables[], which are emitted to $TABLE and
    computed after the solve step.
    """
    name: str
    expr: str
    units: Optional[str] = None
    source: Optional[Source] = None

    @field_validator("expr")
    @classmethod
    def expr_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("derived_intermediates expr must be a non-empty string")
        return v
```

Add both to `ModelArtifact`, after `states`:

```python
    compartments: list[Compartment] = Field(default_factory=list)
    derived_intermediates: list[DerivedIntermediate] = Field(default_factory=list)
```

- [ ] **Step 7: Add tests for the new sections**

Append to `tools/tests/test_schema_v2.py`:

```python
def test_compartment_pk_requires_volume_param():
    with pytest.raises(Exception):
        schema.Compartment(name="Central", kind="pk", volume_param=None)


def test_compartment_depot_forbids_volume_param():
    with pytest.raises(Exception):
        schema.Compartment(name="Anifrolumab_SC", kind="depot", volume_param="Central")


def test_compartment_depot_valid_with_null_volume():
    c = schema.Compartment(name="Anifrolumab_SC", kind="depot", volume_param=None)
    assert c.kind is schema.CompartmentKind.depot


def test_derived_intermediate_rejects_blank_expr():
    with pytest.raises(Exception):
        schema.DerivedIntermediate(name="X", expr="   ")


def test_new_sections_default_to_empty():
    data = yaml.safe_load(open(GOLD, encoding="utf-8"))
    art = schema.ModelArtifact(**data)
    assert art.compartments == []
    assert art.derived_intermediates == []
```

- [ ] **Step 8: Run the new-section tests**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_schema_v2.py -v
```
Expected: all pass except `test_extra_field_is_rejected`.

- [ ] **Step 9: Turn on `extra='forbid'`**

Add the import at the top of `tools/schema.py`:

```python
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
```

Define the strict base **once**, immediately after the imports and before the first model:

```python
class _Strict(BaseModel):
    """Base for models where an unrecognized key is a bug, not free-form content.

    Silent-ignore is how `Source.sheet` was dropped for months: the gold wrote it,
    pydantic discarded it, nothing complained. A new sub-model inherits strictness
    here by default rather than by someone remembering to add a line.
    """
    model_config = ConfigDict(extra="forbid")
```

Then change the base class of exactly these ten from `BaseModel` to `_Strict`:
`Source`, `Meta`, `State`, `Param`, `ODE`, `Observable`, `DosingEntry`, `Gap`,
`Compartment`, `DerivedIntermediate` — e.g. `class Source(_Strict):`. `Compartment` and
`DerivedIntermediate` were written as `BaseModel` in Step 6; change them here too.

Leave `ModelArtifact`, `ModelCharacterization`, `ModelContext`, `OutputConstraint`, and
`PhaseGate` on plain `BaseModel` — they carry evolving free-form content and forbidding
extras there is out of scope.

- [ ] **Step 10: Run the full file — gold must still validate**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_schema_v2.py -v
```
Expected: all pass, including `test_gold_validates_unchanged` and `test_extra_field_is_rejected`.

If `test_gold_validates_unchanged` now fails on a newly-surfaced undeclared key, **add that field to the schema** with a comment naming the gold entry that carries it. Never edit the gold.

- [ ] **Step 11: Run the whole existing suite for regressions**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests -q
```
Expected: no new failures versus the pre-task baseline.

- [ ] **Step 12: Commit**

```bash
git add tools/schema.py tools/tests/test_schema_v2.py
git commit -m "feat(schema): add compartments[], derived_intermediates[], extra=forbid"
```

---

### Task 2: `build_check.py` — mrgsolve visibility rules and topological ordering

**Files:**
- Create: `tools/build_check.py`
- Test: `tools/tests/test_build_check.py` (create)

**Interfaces:**
- Consumes: `symcheck._artifact_canon_name`, `symcheck._artifact_free_symbols` (read-only import).
- Produces:
  - `topo_sort(entries: list[dict]) -> list[dict]` — orders by intra-block dependency; raises `CycleError(cycle: list[str])`.
  - `class CycleError(Exception)` with attribute `cycle: list[str]`.
  - `check(artifact: dict) -> dict` returning `{"ok": bool, "violations": list[dict], "warnings": list[dict], "main_promoted": list[str], "main_order": list[str], "table_order": list[str]}`. Both lists hold `{"kind": str, "symbol": str, "context": str}`.
    - **`violations`** (drive `ok` / exit 1): `UNDEFINED_IN_MAIN`, `UNDEFINED_IN_TABLE`, `CYCLE`. These genuinely will not compile.
    - **`warnings`** (reported, never fail): `ODE_REFERENCES_OBSERVABLE`. Under the approach-A fallback this case always compiles — the item is promoted into `$MAIN`. Per spec §4.6 promotion is "Warning, never silent". Making it fatal would keep the Hurez gold at exit 1 forever, since the gold carries no `derived_intermediates[]`, and acceptance test 1 could never pass.
  - CLI `--artifact <path>`, exit `0` clean / `1` violations / `2` load failure.
  - CLI `--write-order <path>` writes `{"main_order": [...], "table_order": [...], "main_promoted": [...]}` as JSON. **This is the ordering contract with `build_model.R` (Task 3):** Python owns the topological sort, R only emits in the order it is handed. Written even when `check` fails, so a partial order is still inspectable.

- [ ] **Step 1: Write the failing tests**

Create `tools/tests/test_build_check.py`:

```python
"""Tests for tools/build_check.py — mrgsolve $MAIN/$ODE/$TABLE visibility gate."""
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import build_check as bc  # noqa: E402

PY = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe"
CHECK = str(TOOLS / "build_check.py")
GOLD = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/papers/hurez/model_artifact.yaml"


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


def test_gold_promotes_expected_intermediates():
    """Hurez gold has no derived_intermediates[] yet, so the fallback must
    promote the ODE-referenced observables rather than fail."""
    data = yaml.safe_load(open(GOLD, encoding="utf-8"))
    res = bc.check(data)
    assert res["ok"] is True, res["violations"]
    assert "KC_Activity" in res["main_promoted"]
```

- [ ] **Step 2: Run to verify failure**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_build_check.py -v
```
Expected: collection error — `ModuleNotFoundError: No module named 'build_check'`.

- [ ] **Step 3: Implement `tools/build_check.py`**

```python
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

Exit codes: 0 clean, 1 violations, 2 load failure.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from symcheck import _artifact_canon_name, _artifact_free_symbols  # noqa: E402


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


def check(artifact: dict) -> dict:
    violations: list[dict] = []   # fatal: will not compile
    warnings: list[dict] = []     # reported, non-fatal

    params = {_artifact_canon_name(p.get("name")) for p in artifact.get("params") or []}
    states = {_artifact_canon_name(s.get("name")) for s in artifact.get("states") or []}
    declared = list(artifact.get("derived_intermediates") or [])

    main_extra, table, promoted = _promote_closure(artifact)
    main_entries = declared + main_extra

    for o in artifact.get("ode") or []:
        for sym in _artifact_free_symbols(o.get("rhs", "")):
            if sym in {_name(e) for e in main_extra}:
                # NON-FATAL: the fallback promotes it into $MAIN, so this compiles.
                # Reported so extractors get the signal to declare it properly.
                warnings.append({
                    "kind": "ODE_REFERENCES_OBSERVABLE", "symbol": sym,
                    "context": f"d({o.get('state')})/dt -- declare it in derived_intermediates[]",
                })

    main_order: list[str] = []
    table_order: list[str] = []
    try:
        main_sorted = topo_sort(main_entries)
        main_order = [_name(e) for e in main_sorted]
    except CycleError as e:
        violations.append({"kind": "CYCLE", "symbol": ", ".join(e.cycle),
                           "context": "$MAIN (derived_intermediates)"})
        main_sorted = main_entries
    try:
        table_sorted = topo_sort(table)
        table_order = [_name(e) for e in table_sorted]
    except CycleError as e:
        violations.append({"kind": "CYCLE", "symbol": ", ".join(e.cycle),
                           "context": "$TABLE (observables)"})
        table_sorted = table

    # $MAIN visibility: params, states, and earlier $MAIN names only.
    seen: set[str] = set()
    for e in main_sorted:
        for sym in _artifact_free_symbols(_expr(e)):
            if sym not in params and sym not in states and sym not in seen:
                violations.append({"kind": "UNDEFINED_IN_MAIN", "symbol": sym,
                                   "context": f"$MAIN {_name(e)}"})
        seen.add(_name(e))

    # $TABLE visibility: params, states, all $MAIN names, and earlier $TABLE names.
    seen_t = set(main_order)
    for e in table_sorted:
        for sym in _artifact_free_symbols(_expr(e)):
            if sym not in params and sym not in states and sym not in seen_t:
                violations.append({"kind": "UNDEFINED_IN_TABLE", "symbol": sym,
                                   "context": f"$TABLE {_name(e)}"})
        seen_t.add(_name(e))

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
```

- [ ] **Step 4: Run the tests**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_build_check.py -v
```
Expected: all pass.

Both halves must hold together: the item is promoted so the build succeeds, AND
`ODE_REFERENCES_OBSERVABLE` appears in `warnings` so extractors get the signal. If a
promoted item silently vanishes from `warnings`, the diagnostic is lost; if it lands in
`violations`, the Hurez gold can never build.

- [ ] **Step 5: Commit**

```bash
git add tools/build_check.py tools/tests/test_build_check.py
git commit -m "feat(build_check): mrgsolve MAIN/ODE/TABLE visibility gate with topo sort"
```

---

### Task 3: `build_model.R` — generate `$MAIN`, sort `$TABLE`, remove the Hurez hardcode

**Files:**
- Modify: `r_scripts/build_model.R:87-121`
- Modify: `setup_r.sh`
- Modify: `agents/qsp-supervisor.md` (Stage P2-1)
- Test: `r_scripts/tests/test_build_model.R`, `tools/tests/test_build_chain.py` (create)

**Interfaces:**
- Consumes: `build_check.check()` output shape from Task 2 (`main_order`, `table_order`); `derived_intermediates[]` and expression-valued `states[].initial` from Task 1.
- Produces: a `.cpp` whose `$MAIN` contains the derived intermediates in dependency order followed by `<state>_0 = <expr>;` lines for expression ICs.

- [ ] **Step 1: Install the missing R packages**

Run:
```bash
"C:/Users/L140197/AppData/Local/Programs/R/R-4.6.0/bin/Rscript.exe" -e "install.packages(c('yaml','jsonlite'), repos='https://cloud.r-project.org')"
```
Expected: both install. Verify:
```bash
"C:/Users/L140197/AppData/Local/Programs/R/R-4.6.0/bin/Rscript.exe" -e "library(yaml); library(jsonlite); cat('R_DEPS_OK\n')"
```
Expected: `R_DEPS_OK`

- [ ] **Step 2: Add them to `setup_r.sh`**

Append to `setup_r.sh`:

```bash
# build_model.R requires these to read model_artifact.yaml and emit its status JSON.
Rscript -e 'pkgs <- c("yaml","jsonlite"); miss <- pkgs[!pkgs %in% rownames(installed.packages())]; if (length(miss)) install.packages(miss, repos="https://cloud.r-project.org")'
Rscript -e 'library(yaml); library(jsonlite); cat("R_DEPS_OK\n")'
```

- [ ] **Step 3: Write the failing R test**

Append to `r_scripts/tests/test_build_model.R`:

```r
# --- $MAIN generation from derived_intermediates -----------------------------
art <- list(
  meta = list(paper_title = "t", model_name = "m"),
  params = list(list(name = "k", value = 2)),
  states = list(
    list(name = "X", initial = 1.0),
    list(name = "S", initial = "Cc")          # expression-valued IC
  ),
  derived_intermediates = list(
    list(name = "Cc2", expr = "Cc * 2"),      # deliberately out of order
    list(name = "Cc",  expr = "X / k")
  ),
  ode = list(list(state = "X", rhs = "-k*X")),
  observables = list()
)
main <- build_main_block(art, main_order = c("Cc", "Cc2"))
stopifnot(grepl("double Cc = X / k;", main, fixed = TRUE))
stopifnot(grepl("double Cc2 = Cc \\* 2;", main))
# dependency order: Cc must be emitted before Cc2
stopifnot(regexpr("double Cc =", main, fixed = TRUE) <
          regexpr("double Cc2 =", main, fixed = TRUE))
# expression IC emitted as <state>_0
stopifnot(grepl("S_0 = Cc;", main, fixed = TRUE))
# the Hurez hardcode must be gone
stopifnot(!grepl("Cc_ANF", main, fixed = TRUE))
cat("PASS: build_main_block generates $MAIN from the artifact\n")
```

- [ ] **Step 4: Run to verify it fails**

Run:
```bash
"C:/Users/L140197/AppData/Local/Programs/R/R-4.6.0/bin/Rscript.exe" r_scripts/tests/test_build_model.R
```
Expected: FAIL — `could not find function "build_main_block"`.

- [ ] **Step 5: Replace the hardcoded `$MAIN` in `r_scripts/build_model.R`**

Delete lines 87-101 (the comment block and the `main_block <- paste0(...)` literal) and put this in their place:

```r
# ---------------------------------------------------------------------------
# Build $MAIN — derived intermediates in dependency order, then expression ICs.
# Order comes from tools/build_check.py (main_order); this script never infers it.
# ---------------------------------------------------------------------------
build_main_block <- function(artifact, main_order = NULL) {
  dis <- artifact$derived_intermediates %||% list()
  by_name <- list()
  for (d in dis) by_name[[d$name]] <- d

  names_in_order <- if (!is.null(main_order)) main_order else vapply(dis, function(d) d$name, character(1))

  lines <- c("$MAIN", "// Derived intermediates (visible to $ODE)")
  for (nm in names_in_order) {
    d <- by_name[[nm]]
    if (is.null(d)) next
    lines <- c(lines, sprintf("double %s = %s;", d$name, rhs_to_cpp(d$expr)))
  }

  # Expression-valued initial conditions: mrgsolve sets <state>_0 in $MAIN.
  ic_lines <- character(0)
  for (s in artifact$states %||% list()) {
    if (is.character(s$initial)) {
      ic_lines <- c(ic_lines, sprintf("%s_0 = %s;", s$name, rhs_to_cpp(s$initial)))
    }
  }
  if (length(ic_lines)) {
    lines <- c(lines, "", "// Expression-valued initial conditions", ic_lines)
  }

  paste0(paste(lines, collapse = "\n"), "\n")
}

# Ordering comes from build_check.py --write-order. Python owns the topological
# sort so the gate and the emitter can never disagree.
main_order_arg  <- NULL
table_order_arg <- NULL
if (!is.null(order_file) && file.exists(order_file)) {
  ord <- jsonlite::fromJSON(order_file, simplifyVector = TRUE)
  main_order_arg  <- as.character(ord$main_order)
  table_order_arg <- as.character(ord$table_order)
}
main_block <- build_main_block(artifact, main_order_arg)
```

- [ ] **Step 5b: Make `$INIT` tolerate an expression-valued IC**

`states[].initial` is now `float | str` (Task 1). The existing `$INIT` builder at
`build_model.R:82-85` calls `format(s$initial, scientific = TRUE)`, which for the string
`'KC_Activity'` emits `KC_Activity_Scaling = KC_Activity` — not a number, and mrgsolve
rejects it. `$INIT` must carry a numeric placeholder; `$MAIN`'s `<state>_0 = <expr>` line
(Step 5) then overrides it at t=0.

Replace lines 82-85 with:

```r
init_lines <- vapply(artifact$states, function(s) {
  # An expression-valued IC is computed in $MAIN as <state>_0; $INIT needs a
  # number, so emit 0 as a placeholder that $MAIN immediately overwrites.
  val <- if (is.character(s$initial)) "0" else format(s$initial, scientific = TRUE)
  sprintf("%-25s = %s", s$name, val)
}, character(1))
```

Add to the R test from Step 3:

```r
init <- build_init_block(art)   # if $INIT is inline rather than a function, assert on the
                                # assembled .cpp text instead
stopifnot(grepl("S                         = 0", init))
stopifnot(!grepl("S .*= Cc", init))
cat("PASS: expression IC gets a numeric $INIT placeholder\n")
```

If `$INIT` is built inline rather than in a function, extract it into `build_init_block(artifact)`
alongside `build_main_block` so it can be tested directly — the two are now coupled and both
need coverage.

- [ ] **Step 6: Emit only non-promoted observables into `$TABLE`, in order**

Replace lines 115-121 (the `$TABLE`/`$CAPTURE` construction) with:

```r
# $TABLE holds only observables NOT promoted to $MAIN, in dependency order.
main_names <- vapply(artifact$derived_intermediates %||% list(),
                     function(d) d$name, character(1))
table_obs <- Filter(function(o) !(o$name %in% main_names),
                    artifact$observables %||% list())

# Apply the dependency order from build_check.py when we have it (fixes B2).
if (!is.null(table_order_arg) && length(table_order_arg)) {
  by_nm <- setNames(table_obs, vapply(table_obs, function(o) o$name, character(1)))
  ordered <- by_nm[table_order_arg[table_order_arg %in% names(by_nm)]]
  leftover <- by_nm[setdiff(names(by_nm), table_order_arg)]
  table_obs <- c(ordered, leftover)
}

table_lines <- vapply(table_obs, function(obs) {
  sprintf("double %s = %s;", obs$name, rhs_to_cpp(obs$expr))
}, character(1))
capture_names <- vapply(table_obs, function(obs) obs$name, character(1))
table_block   <- paste0("$TABLE\n", paste(table_lines, collapse = "\n"), "\n")
capture_block <- paste0("$CAPTURE\n", paste(capture_names, collapse = " "), "\n")
```

- [ ] **Step 7: Accept `--order-file` and add a dependency preflight**

Declare the variable next to `output_path <- NULL` at line 23:

```r
order_file    <- NULL
```

In the arg loop at lines 25-34, add before the final `else`:

```r
  } else if (args[i] == "--order-file") {
    order_file <- args[i + 1]; i <- i + 2
```

Then delete the two placeholder lines `main_order_arg <- NULL` / `table_order_arg <- NULL`
from the Step 5 block — the `order_file` branch immediately below them assigns both, and
they must be initialised once, before that branch, not after.

Replace the `suppressPackageStartupMessages({...})` block at lines 11-14 with a preflight
that names what is missing instead of dying inside `library()`:

```r
.missing <- setdiff(c("jsonlite", "yaml"), rownames(installed.packages()))
if (length(.missing)) {
  cat(sprintf(
    '{"status":"error","message":"missing R packages: %s. Run setup_r.sh, or: Rscript -e \\"install.packages(c(%s))\\""}\n',
    paste(.missing, collapse = ", "),
    paste(sprintf("'%s'", .missing), collapse = ", ")))
  quit(status = 1)
}
suppressPackageStartupMessages({
  library(jsonlite)
  library(yaml)
})
```

- [ ] **Step 8: Run the R test**

Run:
```bash
"C:/Users/L140197/AppData/Local/Programs/R/R-4.6.0/bin/Rscript.exe" r_scripts/tests/test_build_model.R
```
Expected: `PASS: build_main_block generates $MAIN from the artifact`, and all pre-existing assertions in that file still pass.

- [ ] **Step 9: Wire `build_check` into the supervisor at Stage P2-1**

In `agents/qsp-supervisor.md`, immediately before the `Dispatch mrgsolve-builder agent:` line in Stage P2-1, insert:

```markdown
**Before dispatching the builder, run the build-visibility gate:**
```bash
python tools/build_check.py --artifact {output_dir}/model_artifact.yaml \
    --write-order {output_dir}/build_order.json
```
On exit 0, pass the emitted order to the builder — dispatch `mrgsolve-builder` with
`--order-file {output_dir}/build_order.json` added to its `build_model.R` invocation.
Without it the builder falls back to artifact order, which can emit a C++
use-before-declaration.
- **Exit 0** → proceed to dispatch `mrgsolve-builder`.
- **Exit 1** → do NOT dispatch the builder. Each printed line is
  `<KIND>\t<symbol>\t<context>`. Run the Stage-7 define-or-escalate loop on each
  named symbol (same 2-attempt cap, same fan-out rule — never self-define), then
  re-run this gate.
- **Exit 2** → load failure. Repair the artifact/environment; do not treat as clean.

`PROMOTED_TO_MAIN\t<name>` lines are warnings, not failures: an observable was
promoted into `$MAIN` by the fallback. Record each in `extraction_log.md` — a high
count means extractors are not populating `derived_intermediates[]`.
```

- [ ] **Step 10: Verify the Hurez chain end to end**

Create `tools/tests/test_build_chain.py`:

```python
"""Acceptance: Hurez gold -> build_check -> .cpp -> compiles."""
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[2]
PY = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe"
RSCRIPT = "C:/Users/L140197/AppData/Local/Programs/R/R-4.6.0/bin/Rscript.exe"
GOLD = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/papers/hurez/model_artifact.yaml"


def test_gold_passes_build_check():
    r = subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"), "--artifact", GOLD],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_gold_generates_cpp_without_hurez_hardcode(tmp_path):
    out = tmp_path / "hurez_model.cpp"
    r = subprocess.run([RSCRIPT, str(PLUGIN / "r_scripts" / "build_model.R"),
                        "--artifact", GOLD, "--output", str(out)],
                       capture_output=True, text=True, cwd=str(PLUGIN))
    assert out.exists(), r.stdout + r.stderr
    cpp = out.read_text(encoding="utf-8")
    for stale in ("Cc_ANF", "ANF_central", "SIF_central", "DAX_central", "LIT_central"):
        assert stale not in cpp, f"stale Hurez hardcode {stale} still emitted"
    assert "$MAIN" in cpp
```

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_build_chain.py -v
```
Expected: both pass.

- [ ] **Step 11: Commit**

```bash
git add r_scripts/build_model.R r_scripts/tests/test_build_model.R setup_r.sh agents/qsp-supervisor.md tools/tests/test_build_chain.py
git commit -m "feat(build): generate \$MAIN from derived_intermediates, drop Hurez hardcode"
```

---

### Task 4: `scientist_inputs.py` — load, validate, merge

**Files:**
- Create: `tools/scientist_inputs.py`
- Modify: `agents/qsp-supervisor.md` (Stage 2)
- Test: `tools/tests/test_scientist_inputs.py` (create)

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces:
  - `load(docs_path: str) -> list[dict]` — returns `[]` when the file is absent; raises `InputsError` on malformed YAML or a `confirmed` row with `value: null`.
  - `class InputsError(Exception)`.
  - `merge(artifact: dict, inputs: list[dict]) -> dict` — appends `confirmed` rows to `params[]` with `source={"file": "scientist_provided", "verbatim_text": <rationale>}`; raises `InputsError` on a name collision with an existing param.
  - `unreferenced(artifact: dict, inputs: list[dict]) -> list[str]` — symbols supplied but referenced by no `ode[].rhs`. A warning, never an error: a scientist may pre-supply ahead of a later run.
  - `STATUS_NEEDED = "needed"`, `STATUS_PROPOSED = "proposed"`, `STATUS_CONFIRMED = "confirmed"`.

- [ ] **Step 1: Write the failing tests**

Create `tools/tests/test_scientist_inputs.py`:

```python
"""Tests for tools/scientist_inputs.py — the human-supplied value channel."""
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import scientist_inputs as si  # noqa: E402


def _write(tmp_path, doc):
    p = tmp_path / "scientist_inputs.yaml"
    p.write_text(yaml.safe_dump(doc), encoding="utf-8")
    return str(tmp_path)


def test_absent_file_is_not_an_error(tmp_path):
    assert si.load(str(tmp_path)) == []


def test_malformed_yaml_raises(tmp_path):
    (tmp_path / "scientist_inputs.yaml").write_text("inputs: [unclosed", encoding="utf-8")
    with pytest.raises(si.InputsError):
        si.load(str(tmp_path))


def test_confirmed_with_null_value_raises(tmp_path):
    d = _write(tmp_path, {"version": 1, "inputs": [
        {"symbol": "Central", "kind": "compartment_volume",
         "value": None, "status": "confirmed"}]})
    with pytest.raises(si.InputsError):
        si.load(d)


def test_only_confirmed_rows_merge(tmp_path):
    inputs = [
        {"symbol": "Central", "value": 3.0, "units": "L", "status": "confirmed",
         "rationale": "3 L, 70 kg human"},
        {"symbol": "Peripheral", "value": 3.0, "units": "L", "status": "proposed",
         "basis": "prior"},
        {"symbol": "Thymus", "value": None, "status": "needed"},
    ]
    art = {"params": []}
    si.merge(art, inputs)
    assert [p["name"] for p in art["params"]] == ["Central"]
    assert art["params"][0]["source"]["file"] == "scientist_provided"
    assert art["params"][0]["source"]["verbatim_text"] == "3 L, 70 kg human"
    assert art["params"][0]["value"] == 3.0


def test_collision_with_extracted_param_raises():
    art = {"params": [{"name": "Central", "value": 2.5, "units": "L",
                       "confidence": "high", "source": {"file": "mmc3.xlsx"}}]}
    inputs = [{"symbol": "Central", "value": 3.0, "units": "L",
               "status": "confirmed", "rationale": "r"}]
    with pytest.raises(si.InputsError) as ei:
        si.merge(art, inputs)
    assert "2.5" in str(ei.value) and "3.0" in str(ei.value)


def test_merge_is_idempotent(tmp_path):
    inputs = [{"symbol": "Blood", "value": 5.0, "units": "L",
               "status": "confirmed", "rationale": "r"}]
    art = {"params": []}
    si.merge(art, inputs)
    si.merge(art, inputs)
    assert len(art["params"]) == 1


def test_unreferenced_symbol_warns_but_does_not_raise():
    """A scientist may pre-supply a value for a later run. Warn, never fail."""
    art = {"params": [], "ode": [{"state": "X", "rhs": "-k*X"}]}
    inputs = [{"symbol": "Unused_Volume", "value": 1.0, "units": "L",
               "status": "confirmed", "rationale": "supplied ahead of time"}]
    warnings = si.unreferenced(art, inputs)
    assert warnings == ["Unused_Volume"]
    si.merge(art, inputs)          # must still merge
    assert [p["name"] for p in art["params"]] == ["Unused_Volume"]
```

- [ ] **Step 2: Run to verify failure**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_scientist_inputs.py -v
```
Expected: collection error — `ModuleNotFoundError: No module named 'scientist_inputs'`.

- [ ] **Step 3: Implement `tools/scientist_inputs.py`**

```python
#!/usr/bin/env python
"""Persisted channel for values the paper does not state.

Hurez's Central/Peripheral/Blood volumes carry source.file == 'scientist_provided'
and appear in no supplement sheet. No extraction fix can supply them, so they need
a reviewable file that survives re-runs.

Lives at {docs_path}/scientist_inputs.yaml -- an INPUT, alongside the paper, not in
output_dir which Stage-7 cleanup deletes.

Status lifecycle: needed -> proposed -> confirmed. Only `confirmed` merges.
The supervisor writes stubs; a human writes values.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

STATUS_NEEDED = "needed"
STATUS_PROPOSED = "proposed"
STATUS_CONFIRMED = "confirmed"
_VALID_STATUS = {STATUS_NEEDED, STATUS_PROPOSED, STATUS_CONFIRMED}

FILENAME = "scientist_inputs.yaml"
PROVENANCE_FILE = "scientist_provided"


class InputsError(Exception):
    """Malformed scientist_inputs.yaml, or an unsafe merge."""


def path_for(docs_path: str) -> str:
    return os.path.join(docs_path, FILENAME)


def load(docs_path: str) -> list[dict]:
    """Return the inputs list. Absent file -> []. Malformed -> InputsError."""
    import yaml

    p = path_for(docs_path)
    if not os.path.exists(p):
        return []
    try:
        with open(p, "r", encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except Exception as e:
        raise InputsError(f"{p}: could not parse: {e}") from e
    if doc is None:
        return []
    if not isinstance(doc, dict):
        raise InputsError(f"{p}: expected a mapping at top level")

    inputs = doc.get("inputs") or []
    if not isinstance(inputs, list):
        raise InputsError(f"{p}: 'inputs' must be a list")

    for row in inputs:
        if not isinstance(row, dict):
            raise InputsError(f"{p}: every inputs[] entry must be a mapping")
        sym = row.get("symbol")
        if not sym:
            raise InputsError(f"{p}: an inputs[] entry has no 'symbol'")
        status = row.get("status")
        if status not in _VALID_STATUS:
            raise InputsError(
                f"{p}: symbol {sym!r} has status {status!r}; expected one of {sorted(_VALID_STATUS)}")
        if status == STATUS_CONFIRMED and row.get("value") is None:
            raise InputsError(
                f"{p}: symbol {sym!r} is status=confirmed but has value: null -- "
                f"a confirmed input must carry a value")
    return inputs


def merge(artifact: dict, inputs: list[dict]) -> dict:
    """Append confirmed inputs to params[]. Idempotent. Collisions are fatal."""
    params = artifact.setdefault("params", [])
    existing = {p.get("name"): p for p in params}

    for row in inputs:
        if row.get("status") != STATUS_CONFIRMED:
            continue
        name = row["symbol"]
        prior = existing.get(name)
        if prior is not None:
            if prior.get("source", {}).get("file") == PROVENANCE_FILE:
                continue  # already merged by an earlier run
            raise InputsError(
                f"symbol {name!r} is both extracted and scientist-provided: "
                f"artifact has {prior.get('value')!r} from "
                f"{prior.get('source', {}).get('file')!r}, "
                f"scientist_inputs.yaml has {row.get('value')!r}. "
                f"A human must adjudicate; neither value may silently win.")
        entry = {
            "name": name,
            "value": row["value"],
            "units": row.get("units") or "dimensionless",
            "confidence": "high",
            "source": {"file": PROVENANCE_FILE,
                       "verbatim_text": row.get("rationale") or row.get("basis") or ""},
        }
        params.append(entry)
        existing[name] = entry
    return artifact


def unreferenced(artifact: dict, inputs: list[dict]) -> list[str]:
    """Symbols supplied but used by no ode[].rhs. A warning, never an error."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from symcheck import _artifact_free_symbols

    used: set[str] = set()
    for o in artifact.get("ode") or []:
        used |= _artifact_free_symbols(o.get("rhs", ""))
    return [r["symbol"] for r in inputs if r["symbol"] not in used]


def main() -> int:
    ap = argparse.ArgumentParser(description="Load/validate scientist_inputs.yaml")
    ap.add_argument("--docs-path", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        inputs = load(args.docs_path)
    except InputsError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    by_status = {s: [r["symbol"] for r in inputs if r.get("status") == s]
                 for s in sorted(_VALID_STATUS)}
    if args.json:
        print(json.dumps({"counts": {k: len(v) for k, v in by_status.items()},
                          "by_status": by_status}, indent=2))
    else:
        for status, syms in by_status.items():
            for s in syms:
                print(f"{status.upper()}\t{s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_scientist_inputs.py -v
```
Expected: all 6 pass.

- [ ] **Step 5: Wire the Stage-2 read into the supervisor**

In `agents/qsp-supervisor.md`, at the start of `### Stage 2: Planning`, insert before `Read {output_dir}/index.json.`:

```markdown
**First: load any scientist-supplied values.**
```bash
python tools/scientist_inputs.py --docs-path {docs_path} --json
```
- Exit 0 → for every row with `status: confirmed`, the value enters `params[]` with
  `source: {file: scientist_provided, verbatim_text: <rationale>}` when the artifact is
  first written. Do NOT dispatch extractors for those symbols — a human already supplied them.
- Exit 2 → the file is malformed or contradicts itself (e.g. `status: confirmed` with
  `value: null`). Stop and report the message; do not proceed with an empty input set,
  which is indistinguishable from "no inputs needed."
- No file → normal for a paper's first run. Proceed.
```

- [ ] **Step 6: Commit**

```bash
git add tools/scientist_inputs.py tools/tests/test_scientist_inputs.py agents/qsp-supervisor.md
git commit -m "feat(scientist_inputs): persisted channel for paper-absent values"
```

---

### Task 5: Priors table and the Stage-7 stub writer

**Files:**
- Modify: `tools/qsp_priors.yaml`
- Modify: `tools/scientist_inputs.py`
- Modify: `agents/qsp-supervisor.md` (Stage 7, after the symcheck loop)
- Test: `tools/tests/test_scientist_inputs.py` (extend)

**Interfaces:**
- Consumes: `scientist_inputs.load`, `InputsError`, `STATUS_*` from Task 4; `Compartment.kind` values from Task 1.
- Produces: `propose(symbol: str, kind: str, priors: dict) -> dict | None`; `write_stubs(docs_path: str, residuals: list[dict], priors: dict) -> list[dict]` which appends rows and returns the newly-added ones.

- [ ] **Step 1: Write the failing tests**

Append to `tools/tests/test_scientist_inputs.py`:

```python
PRIORS = {"compartment_volumes": {
    "physiological": {"Blood": {"value": 5.0, "units": "L", "basis": "70 kg human"}},
    "pk": {"Central_mAb": {"value": 3.0, "units": "L", "basis": "typical mAb Vc"}},
}}


def test_propose_matches_physiological_prior():
    r = si.propose("Blood", "physiological", PRIORS)
    assert r["value"] == 5.0 and r["status"] == si.STATUS_PROPOSED
    assert r["basis"] == "70 kg human"


def test_propose_returns_none_when_no_prior():
    assert si.propose("Volume_Thymus", "physiological", PRIORS) is None


def test_propose_never_returns_confirmed():
    assert si.propose("Blood", "physiological", PRIORS)["status"] != si.STATUS_CONFIRMED


def test_write_stubs_creates_file_and_appends(tmp_path):
    residuals = [{"symbol": "Blood", "kind": "physiological",
                  "context": "divisor 1/Blood in d(Auto_Ab_Bl)/dt"},
                 {"symbol": "Volume_Thymus", "kind": "physiological",
                  "context": "divisor 1/Volume_Thymus"}]
    added = si.write_stubs(str(tmp_path), residuals, PRIORS)
    assert {a["symbol"] for a in added} == {"Blood", "Volume_Thymus"}
    rows = si.load(str(tmp_path))
    by = {r["symbol"]: r for r in rows}
    assert by["Blood"]["status"] == si.STATUS_PROPOSED and by["Blood"]["value"] == 5.0
    assert by["Volume_Thymus"]["status"] == si.STATUS_NEEDED
    assert by["Volume_Thymus"]["value"] is None


def test_write_stubs_never_overwrites_a_confirmed_row(tmp_path):
    (tmp_path / "scientist_inputs.yaml").write_text(yaml.safe_dump({
        "version": 1, "inputs": [{"symbol": "Blood", "value": 4.7, "units": "L",
                                  "status": "confirmed", "rationale": "measured"}]}),
        encoding="utf-8")
    si.write_stubs(str(tmp_path), [{"symbol": "Blood", "kind": "physiological",
                                    "context": "x"}], PRIORS)
    rows = {r["symbol"]: r for r in si.load(str(tmp_path))}
    assert rows["Blood"]["value"] == 4.7
    assert rows["Blood"]["status"] == "confirmed"
```

- [ ] **Step 2: Run to verify failure**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_scientist_inputs.py -v -k "propose or stub"
```
Expected: 5 failures — `AttributeError: module 'scientist_inputs' has no attribute 'propose'`.

- [ ] **Step 3: Add the `compartment_volumes` section to `tools/qsp_priors.yaml`**

Append:

```yaml
# Textbook human reference volumes, used ONLY to pre-fill a scientist_inputs.yaml
# stub as status: proposed. A prior never auto-confirms and never enters the
# artifact without human sign-off.
compartment_volumes:
  physiological:
    Blood:       {value: 5.0,  units: L,  basis: "70 kg human, total blood volume"}
    Plasma:      {value: 3.0,  units: L,  basis: "70 kg human, plasma volume"}
    Lymph_Node:  {value: 1.0,  units: L,  basis: "total lymph node + spleen volume, order of magnitude"}
  pk:
    Central_mAb:     {value: 3.0, units: L, basis: "typical mAb Vc ~ plasma volume"}
    Peripheral_mAb:  {value: 3.0, units: L, basis: "typical mAb Vp for a 2-compartment model"}
```

- [ ] **Step 4: Implement `propose` and `write_stubs` in `tools/scientist_inputs.py`**

```python
def propose(symbol: str, kind: str, priors: dict) -> dict | None:
    """Return a status=proposed row if a prior matches, else None.

    A prior NEVER returns status=confirmed. Human sign-off is the only path in.
    """
    table = (priors or {}).get("compartment_volumes", {}).get(kind, {})
    hit = table.get(symbol)
    if hit is None:
        return None
    return {"symbol": symbol, "kind": "compartment_volume",
            "value": hit["value"], "units": hit.get("units"),
            "status": STATUS_PROPOSED, "basis": hit.get("basis", "")}


def write_stubs(docs_path: str, residuals: list[dict], priors: dict) -> list[dict]:
    """Append a row per unresolved residual. Never touches an existing symbol.

    residuals: [{"symbol": str, "kind": str, "context": str}, ...]
    Returns the rows actually added.
    """
    import yaml

    p = path_for(docs_path)
    doc = {"version": 1, "inputs": []}
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f)
        if isinstance(loaded, dict):
            doc = loaded
            doc.setdefault("inputs", [])

    have = {r.get("symbol") for r in doc["inputs"]}
    added = []
    for res in residuals:
        sym = res["symbol"]
        if sym in have:
            continue  # never overwrite -- a confirmed value is the human's, not ours
        row = propose(sym, res.get("kind", ""), priors)
        if row is None:
            row = {"symbol": sym, "kind": "compartment_volume", "value": None,
                   "status": STATUS_NEEDED, "context": res.get("context", "")}
        else:
            row["context"] = res.get("context", "")
        doc["inputs"].append(row)
        have.add(sym)
        added.append(row)

    with open(p, "w", encoding="utf-8") as f:
        yaml.safe_dump(doc, f, sort_keys=False, allow_unicode=True)
    return added
```

- [ ] **Step 5: Run the tests**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_scientist_inputs.py -v
```
Expected: all 11 pass.

- [ ] **Step 6: Wire the Stage-7 stub write into the supervisor**

In `agents/qsp-supervisor.md`, in Stage 7 step 3, immediately before the paragraph beginning
`**State plainly in the extraction log:**`, insert:

```markdown
**After the define-or-escalate loop terminates, record what is still missing.**
For every gating residual that ended as a confirmed source-absent gap, append a stub so the
next run does not re-ask:
```bash
python -c "import sys; sys.path.insert(0,'tools'); import yaml, scientist_inputs as si; \
si.write_stubs('{docs_path}', RESIDUALS, yaml.safe_load(open('tools/qsp_priors.yaml')))"
```
where `RESIDUALS` is `[{'symbol': <the UNRESOLVED token verbatim>, 'kind': 'physiological'|'pk', 'context': '<the ode[].state it appears in>'}, ...]`.

Report the added rows to the user and tell them the file path. A `status: proposed` row
carries a prior-suggested value that still needs their sign-off; a `status: needed` row has
none. **You never write a value — only a stub.** Changing `proposed` to `confirmed` is the
scientist's action, not yours.
```

- [ ] **Step 7: Commit**

```bash
git add tools/qsp_priors.yaml tools/scientist_inputs.py tools/tests/test_scientist_inputs.py agents/qsp-supervisor.md
git commit -m "feat(scientist_inputs): priors-backed stub writer wired at Stage 7"
```

---

### Task 6: Retarget `observable_guard` to `derived_intermediates[]`

**Files:**
- Modify: `tools/observable_guard.py:99-116`
- Test: `tools/tests/test_observable_guard.py` (extend)

**Interfaces:**
- Consumes: `derived_intermediates[]` from Task 1.
- Produces: `apply_guard` moves quarantined observables into `artifact["derived_intermediates"]` instead of `artifact["gaps"]`, still idempotent.

- [ ] **Step 1: Write the failing tests**

Append to `tools/tests/test_observable_guard.py`:

```python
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


def test_gold_still_survives_the_guard():
    data = yaml.safe_load(open(GOLD, encoding="utf-8"))
    before = len(data.get("observables", []))
    res = og.classify_observables(data)
    assert len(res["quarantined"]) == 0, [o["name"] for o in res["quarantined"]]
    assert len(res["kept"]) == before
```

- [ ] **Step 2: Run to verify failure**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_observable_guard.py -v -k "derived or retarget"
```
Expected: 2 failures — `KeyError: 'derived_intermediates'`.

- [ ] **Step 3: Replace `apply_guard` in `tools/observable_guard.py`**

```python
def apply_guard(artifact: dict) -> dict:
    """Move quarantined observables into derived_intermediates[]; return the artifact.

    A rate/flux term referenced by nothing external is an internal assignment the
    ODEs inline -- it belongs in $MAIN, not in the reported gap register and not in
    observables[] where it collapses the faithfulness multiplier.

    Reward-neutral: the item leaves observables[] either way, so the scored section
    is unchanged; only the destination differs, and derived_intermediates[] is unscored.

    Idempotent: a re-run finds nothing to quarantine and de-dupes on name.
    """
    res = classify_observables(artifact)
    artifact["observables"] = res["kept"]
    dis = artifact.get("derived_intermediates") or []
    seen = {d.get("name") for d in dis}
    for o in res["quarantined"]:
        if o.get("name") in seen:
            continue
        dis.append({
            "name": o.get("name"),
            "expr": _obs_expr(o),
            "units": o.get("units"),
            "source": o.get("source"),
        })
        seen.add(o.get("name"))
    artifact["derived_intermediates"] = dis
    return artifact
```

Delete the now-unused `_GAP_REASON` and `_GAP_ACTION` constants and any import they alone justified.
In `main()`, change the `--json` payload key `"reason": _GAP_REASON` to `"destination": "derived_intermediates"`.

- [ ] **Step 4: Run the guard tests**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_observable_guard.py -v
```
Expected: all pass, including the pre-existing gold-survival test.

- [ ] **Step 5: Update the two supervisor references**

In `agents/qsp-supervisor.md`, Stage 6 step 4 and Stage 7 step 2b, replace
"Quarantine them into `gaps[]` (never delete)" and the matching wording with
"Move them into `derived_intermediates[]` (never delete) — they are `$MAIN` assignments,
not reported gaps." Keep both `--apply` invocations unchanged.

- [ ] **Step 6: Commit**

```bash
git add tools/observable_guard.py tools/tests/test_observable_guard.py agents/qsp-supervisor.md
git commit -m "refactor(observable_guard): quarantine to derived_intermediates, not gaps"
```

---

### Task 7: Acceptance suite — reference diff, synthetic fixture, discrimination

**Files:**
- Create: `tools/tests/fixtures/synthetic_compoundx.yaml`
- Create: `tools/tests/fixtures/defect_undefined_symbol.yaml`
- Create: `tools/tests/fixtures/defect_table_cycle.yaml`
- Modify: `tools/tests/test_build_chain.py`

**Interfaces:**
- Consumes: everything from Tasks 1-6.
- Produces: no new API. This task only adds tests.

- [ ] **Step 1: Create the synthetic de-Hurez fixture**

Create `tools/tests/fixtures/synthetic_compoundx.yaml` — it must share **no** names with Hurez:

```yaml
meta:
  paper_title: Synthetic three-compartment test model
  doi: 10.0000/synthetic
  model_name: synthetic_compoundx
  extraction_date: '2026-07-27'
  pdf_files: [synthetic.pdf]
compartments:
  - {name: Plasma, kind: physiological, volume_param: Volume_Plasma, units: L}
  - {name: Liver,  kind: physiological, volume_param: Volume_Liver,  units: L}
  - {name: CompoundX_Gut, kind: depot, volume_param: null, drug: CompoundX}
params:
  - {name: Volume_Plasma, value: 3.0,  units: L,   confidence: high, source: {file: synthetic.pdf}}
  - {name: Volume_Liver,  value: 1.5,  units: L,   confidence: high, source: {file: synthetic.pdf}}
  - {name: ka,            value: 0.5,  units: 1/h, confidence: high, source: {file: synthetic.pdf}}
  - {name: CL,            value: 0.2,  units: L/h, confidence: high, source: {file: synthetic.pdf}}
  - {name: Q,             value: 0.1,  units: L/h, confidence: high, source: {file: synthetic.pdf}}
states:
  - {name: CompoundX_Gut,    initial: 0.0, units: nmol, source: {file: synthetic.pdf}}
  - {name: CompoundX_Plasma, initial: 0.0, units: nmol, source: {file: synthetic.pdf}}
  - {name: CompoundX_Liver,  initial: 0.0, units: nmol, source: {file: synthetic.pdf}}
derived_intermediates:
  - {name: Conc_Plasma, expr: CompoundX_Plasma / Volume_Plasma, units: nmol/L, source: {file: synthetic.pdf}}
  - {name: Conc_Liver,  expr: CompoundX_Liver / Volume_Liver,   units: nmol/L, source: {file: synthetic.pdf}}
ode:
  - {state: CompoundX_Gut,    rhs: '-ka*CompoundX_Gut', latex: '', source: {file: synthetic.pdf}}
  - {state: CompoundX_Plasma, rhs: 'ka*CompoundX_Gut - CL*Conc_Plasma - Q*Conc_Plasma + Q*Conc_Liver', latex: '', source: {file: synthetic.pdf}}
  - {state: CompoundX_Liver,  rhs: 'Q*Conc_Plasma - Q*Conc_Liver', latex: '', source: {file: synthetic.pdf}}
observables:
  - {name: Plasma_Report, expr: Conc_Plasma, units: nmol/L, source: {file: synthetic.pdf}}
dosing:
  - {compartment: CompoundX_Gut, amt: 100.0, units: nmol, route: PO, schedule: QD x 7, source: {file: synthetic.pdf}}
gaps: []
provenance_summary: {total_params: 5, round_trip_verified: 5}
```

- [ ] **Step 2: Create the two seeded-defect fixtures**

Both are byte-identical to `synthetic_compoundx.yaml` from Step 1 except for the one block
shown. Copy that file twice and apply exactly the edit below to each — do not hand-write a
different model, or the fixture stops isolating the defect it is named for.

`tools/tests/fixtures/defect_undefined_symbol.yaml` — replace the `derived_intermediates:`
block with one citing a symbol that exists nowhere (not a param, state, intermediate, or
observable). This must FAIL with `UNDEFINED_IN_MAIN`:

```yaml
derived_intermediates:
  - {name: Conc_Plasma, expr: CompoundX_Plasma / Nonexistent_Volume, units: nmol/L, source: {file: synthetic.pdf}}
  - {name: Conc_Liver,  expr: CompoundX_Liver / Volume_Liver,        units: nmol/L, source: {file: synthetic.pdf}}
```

`tools/tests/fixtures/defect_table_cycle.yaml` — replace the `observables:` block with a
two-node cycle. This must FAIL with `CYCLE`:

```yaml
observables:
  - {name: Loop_A, expr: Loop_B + 1, units: nmol/L, source: {file: synthetic.pdf}}
  - {name: Loop_B, expr: Loop_A * 2, units: nmol/L, source: {file: synthetic.pdf}}
```

- [ ] **Step 3: Write the acceptance tests**

Append to `tools/tests/test_build_chain.py`:

```python
import re

FIX = Path(__file__).resolve().parent / "fixtures"
REF_CPP = Path("C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/papers/hurez/hurez_model (2).cpp")


def _block(cpp: str, name: str) -> list[str]:
    """Return the non-comment, non-blank lines of one mrgsolve block."""
    m = re.search(rf"^\${name}\b(.*?)(?=^\$[A-Z]+\b|\Z)", cpp, re.S | re.M)
    if not m:
        return []
    out = []
    for ln in m.group(1).splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("//"):
            out.append(re.sub(r"\s+", " ", ln))
    return out


def test_synthetic_fixture_passes_build_check():
    r = subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"),
                        "--artifact", str(FIX / "synthetic_compoundx.yaml")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_synthetic_fixture_builds_and_has_no_hurez_names(tmp_path):
    out = tmp_path / "synthetic.cpp"
    order = tmp_path / "build_order.json"
    subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"),
                    "--artifact", str(FIX / "synthetic_compoundx.yaml"),
                    "--write-order", str(order)], capture_output=True, text=True)
    subprocess.run([RSCRIPT, str(PLUGIN / "r_scripts" / "build_model.R"),
                    "--artifact", str(FIX / "synthetic_compoundx.yaml"),
                    "--output", str(out), "--order-file", str(order)],
                   capture_output=True, text=True, cwd=str(PLUGIN))
    assert out.exists()
    cpp = out.read_text(encoding="utf-8")
    for hurez in ("ANF", "Cc_ANF", "SIF", "DAX", "LIT", "Anifrolumab", "S95021", "IFNAR"):
        assert hurez not in cpp, f"Hurez name {hurez} leaked into an unrelated model"
    assert "double Conc_Plasma = CompoundX_Plasma / Volume_Plasma;" in cpp


def test_defect_undefined_symbol_is_reported():
    r = subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"),
                        "--artifact", str(FIX / "defect_undefined_symbol.yaml")],
                       capture_output=True, text=True)
    assert r.returncode == 1
    assert "UNDEFINED_IN_MAIN" in r.stdout
    assert "Nonexistent_Volume" in r.stdout


def test_defect_table_cycle_is_reported():
    r = subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"),
                        "--artifact", str(FIX / "defect_table_cycle.yaml")],
                       capture_output=True, text=True)
    assert r.returncode == 1
    assert "CYCLE" in r.stdout


@pytest.mark.skipif(not REF_CPP.exists(), reason="reference cpp not present")
def test_generated_ode_block_matches_reference(tmp_path):
    """The $ODE block must match the working reference implementation."""
    out = tmp_path / "gen.cpp"
    subprocess.run([RSCRIPT, str(PLUGIN / "r_scripts" / "build_model.R"),
                    "--artifact", GOLD, "--output", str(out)],
                   capture_output=True, text=True, cwd=str(PLUGIN))
    gen = _block(out.read_text(encoding="utf-8"), "ODE")
    ref = _block(REF_CPP.read_text(encoding="utf-8"), "ODE")
    assert sorted(gen) == sorted(ref), (
        f"{len(set(gen) ^ set(ref))} ODE lines differ from the reference")


@pytest.mark.skipif(not REF_CPP.exists(), reason="reference cpp not present")
def test_generated_main_covers_reference_intermediates(tmp_path):
    """Every intermediate the reference hand-wrote must be generated, except the
    one documented carve-out."""
    CARVE_OUT = {"_KC_Activity_shared"}   # $GLOBAL temporary with no schema concept
    out = tmp_path / "gen.cpp"
    subprocess.run([RSCRIPT, str(PLUGIN / "r_scripts" / "build_model.R"),
                    "--artifact", GOLD, "--output", str(out)],
                   capture_output=True, text=True, cwd=str(PLUGIN))
    gen_txt = out.read_text(encoding="utf-8")
    ref_names = set(re.findall(r"double (\w+) =", "\n".join(_block(
        REF_CPP.read_text(encoding="utf-8"), "MAIN"))))
    missing = {n for n in ref_names - CARVE_OUT if f"{n} =" not in gen_txt}
    assert not missing, f"reference $MAIN intermediates not generated: {sorted(missing)}"
```

- [ ] **Step 3b: The mrgsolve compile assertion (moved here from Task 3)**

Task 3 established that the generated Hurez `.cpp` compiles except for **exactly one** undefined
symbol: `Lymph_Node`. That is the canonicalized form of the `1/[Lymph Node]` divisor in 17 LN ODEs.
It was verified as the sole remaining error — a `-fmax-errors=200` rerun produced byte-identical
output. The parameter is not in the paper; it is the `scientist_inputs.yaml` row from spec §4.2
(value 1000 mL, rationale citing the reference `.cpp` header's `[Lymph Node] -> Volume_LN` note).

So the compile test must merge scientist inputs first. The gold stays read-only — the merge is
in-memory:

```python
@pytest.mark.skipif(not Path(RSCRIPT).exists(), reason="R not available")
def test_hurez_compiles_after_scientist_input_merge(tmp_path):
    import sys
    sys.path.insert(0, str(PLUGIN / "tools"))
    import scientist_inputs as si
    import yaml as _yaml

    gold = _yaml.safe_load(open(GOLD, encoding="utf-8"))
    si.merge(gold, si.load(str(Path(GOLD).parent)))       # supplies Lymph_Node
    merged = tmp_path / "merged.yaml"
    merged.write_text(_yaml.safe_dump(gold), encoding="utf-8")

    order = tmp_path / "build_order.json"
    subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"),
                    "--artifact", str(merged), "--write-order", str(order)],
                   capture_output=True, text=True, check=True)
    out = tmp_path / "hurez_model.cpp"
    r = subprocess.run([RSCRIPT, str(PLUGIN / "r_scripts" / "build_model.R"),
                        "--artifact", str(merged), "--output", str(out),
                        "--order-file", str(order)],
                       capture_output=True, text=True, cwd=str(PLUGIN))
    assert out.exists(), r.stdout + r.stderr
    assert "Lymph_Node" not in _undefined_symbols(r.stdout + r.stderr)
```

Create `papers/hurez/scientist_inputs.yaml` with `Lymph_Node` `status: confirmed`, `value: 1000.0`,
`units: mL` if Task 5 did not already. Skip the test rather than failing it when R or mrgsolve is
unavailable.

- [ ] **Step 3c: Extend `build_check` to resolve `$ODE`'s own symbols**

Task 2's gate checks `$MAIN` and `$TABLE` visibility but never verifies that symbols in `ode[].rhs`
resolve at all — which is why it returned exit 0 on an artifact the compiler rejected. That defeats
its stated purpose.

In `tools/build_check.py`, add a violation kind `UNDEFINED_IN_ODE` for any `ode[].rhs` free symbol
that is not a param, a state, or a `$MAIN` name (declared intermediate or promoted observable).

Tests: the **pre-merge** Hurez gold must report `UNDEFINED_IN_ODE` naming `Lymph_Node`; the
**post-merge** artifact must report none. Update `test_gold_passes_build_check` in
`tools/tests/test_build_chain.py` — pre-merge gold now legitimately exits 1, so that test must assert
against the merged artifact instead.

- [ ] **Step 4: Run the acceptance suite**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests/test_build_chain.py -v
```
Expected: all pass.

`test_generated_main_covers_reference_intermediates` will fail until the Hurez artifact
actually carries a `derived_intermediates[]` section. The gold does not have one, so the
promotion fallback must supply the four drug-partition terms, both `IFNAR_Bound_*`,
`Total_Pigmentation`, and `KC_Activity`. If any is missing, the fallback's transitive
closure is incomplete — fix `_promote_closure` in `build_check.py`, not the test.

- [ ] **Step 5: Run the full suite**

Run:
```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests r_scripts -q
```
Expected: no failures. Record the pass count against the pre-Task-1 baseline.

- [ ] **Step 6: Commit**

```bash
git add tools/tests/fixtures tools/tests/test_build_chain.py
git commit -m "test: acceptance suite - reference diff, synthetic fixture, seeded defects"
```

---

## Verification

After all seven tasks:

```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -m pytest tools/tests -q
```

```bash
"C:/Users/L140197/AppData/Local/Programs/R/R-4.6.0/bin/Rscript.exe" r_scripts/tests/test_build_model.R
```

Then confirm reward neutrality — the six scored sections must be untouched:

```bash
"C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe" -c "import sys; sys.path.insert(0,'C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness'); from tda.reward.core import score_artifact; g='C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/papers/hurez/model_artifact.yaml'; r=score_artifact(g,g); print('composite', r.composite); assert abs(r.composite-1.0)<1e-9"
```

**Not automated:** a live `docs/hurez` run (~$35, ~31 min) confirming the extraction half still
behaves. Run once after merge; do not gate CI on it.
