# Design: Schema v2 and the paper → artifact → mrgsolve chain

- **Date:** 2026-07-27
- **Status:** Design — approved, pending spec review
- **Scope:** `qsp-recreate-plugin` (schema, build path, scientist input). Additive. Gold and reward are untouched.

## 1. Problem

The chain `paper → model_artifact.yaml → compiling mrgsolve model` does not complete for **any** paper, including Hurez. Four defects, all verified against the current tree.

| id | defect | evidence |
|----|--------|----------|
| B1 | `$MAIN` is a stale hardcode | `r_scripts/build_model.R:95-101` emits `double Cc_ANF = ANF_central / Vc;` (and `Cc_SIF`/`Cc_DAX`/`Cc_LIT`). The Hurez gold contains **zero** occurrences of `ANF_central`, `Vc`, `SIF_central`, `DAX_central`, `LIT_central`. Its states are `Anifrolumab_Central`/`S95021_Central`; its ODEs divide by the bare param `Central` (`rhs: 1/Central*(...)`, gold line 654). The generated C++ therefore references five undefined symbols on every paper. |
| B2 | `$TABLE` is not topologically sorted | `build_model.R:115-121` emits observables in artifact order. Gold defines `CLASI_A` (line 197) referencing `Scaling`, not declared until line 204 → use-before-declaration in C++. |
| B3 | no build-time free-symbol check | B1 and B2 surface as cryptic C++ compiler errors rather than an artifact-level message naming the missing symbol. |
| B4 | R environment incomplete | R 4.6.0 and `mrgsolve` are installed; `yaml` and `jsonlite` are **missing** from `C:/Users/L140197/AppData/Local/Programs/R/R-4.6.0/library`. `build_model.R:12-13` requires both, so it cannot load an artifact at all. |

**A fifth, distinct problem: the pipeline has no channel for values a human must supply.**
Hurez's `Central` (3.0 L), `Peripheral` (3.0 L) and `Blood` (5.0 L) all carry
`source: {file: scientist_provided, verbatim_text: '... provided by scientist 2026-06-25'}`
(gold lines 802-845). The paper never states them. The `gates = 0.0` / 106-unresolved-symbols
failure is therefore **not** an extraction miss — no fan-out, dispatch gate, or reward change can
fix it. Every QSP paper will have some values of this kind.

**Compartment inventory (Hurez), for reference.** Two overlapping systems sharing one namespace:

- **PK, per drug (×2 drugs):** SC depot → Central → Peripheral. States `*_SC` (the dosing targets), `*_Central`, `*_Peripheral`.
- **Physiological:** Skin (19 states), LN (17), Blood (5).
- 12 states carry no compartment suffix (`Erythema`, `Scaling`, `Alopecia`, `Scarring`, `Activated_Vasc`, …) — dimensionless clinical scores, several of which are also observables. 59 states, 50 ODEs.

Two data problems this surfaced:

```
Central       = 3.0     L    src=scientist_provided
Peripheral    = 3.0     L    src=scientist_provided
Blood         = 5.0     L    src=scientist_provided
Volume_Skin   = 8.0     ml   src=mmc3.xlsx
Volume_LN     = 1000.0  ml   src=mmc3.xlsx
Skin          = 8.0     mL   src=mmc3.xlsx
```

**These symbols carry two distinct roles** — verified against the workbooks and the reference implementation:

| symbol | value | role | evidence |
|---|---|---|---|
| `Central`, `Peripheral`, `Blood` | 3, 3, 5 | SimBiology **compartment** (divisor) | `1/Central*(...)`; defined in no supplement sheet |
| `Skin`, `[Lymph Node]` | 8, 1000 | SimBiology **compartment** (divisor) | `1/Skin*(...)` — 52 divisor uses across 26 ODEs |
| `Volume_Skin`, `Volume_LN` | 8, 1000 | **parameter** inside rate laws (multiplier only) | mmc3 rows 271-272; never appears as a divisor |

`Skin` and `Volume_Skin` hold the same number in different roles — a compartment and a parameter, not a duplicate. `check_params_no_duplicates` is right to keep them distinct.

**Mixed mL/L scales are deliberate in the source.** The model ships `ml_per_liter = 1000` and `pM_per_M = 1e12` as explicit conversion parameters and applies them inline, e.g. `(ml_per_liter/(Volume_LN*Mol_Mass_IFNa))*pM_per_M`. Mixed units across compartments is therefore not by itself evidence of an extraction error.

**One genuine inconsistency, faithfully reproduced from the source:**

```cpp
dxdt_Auto_Ab_Bl = 1/Blood*( (Auto_Ab_LN_recruit_rate_k*Auto_Ab_LN*Volume_LN)
                          - (Auto_Ab_Bl_clearance_rate_k*Auto_Ab_Bl*5000) );
// Blood = 5 (L-scale)          5000 (mL-scale) — same compartment, same equation
```

Influx and clearance are scaled 1000× apart relative to each other. `hurez_model (2).cpp` carries the identical line, so the gold artifact reproduced the paper correctly. This is a question for the modeller, not a defect to fix here — and it is exactly the class a working `check_artifact_units` would surface automatically (`unitcheck.py` has no `--artifact` mode; separate spec).

### 1.1 A reference implementation exists

`papers/hurez/hurez_model (2).cpp` is a working, hand-repaired mrgsolve model of this paper. Its header records what a human had to fix by hand:

```
// Manual fixes: [Lymph Node] -> Volume_LN; $MAIN computed intermediates;
//               KC_Activity_Scaling_0; $TABLE name conflicts
```

That list is B1, B2, and the missing-`derived_intermediates` problem — independently confirmed by someone who got the model running. Three consequences:

1. **`[Lymph Node]` resolves to `Volume_LN` = 1000** — one of the 106 unresolved symbols, answered. It becomes a `scientist_inputs.yaml` entry (§4.2).
2. **The hand-written `$MAIN` block is the Hurez `derived_intermediates[]` payload**, already enumerated (§4.1).
3. **It is a known-good diff target** for the acceptance test, which is far stronger than "compiles and runs" (§5).

## 2. Goals / Non-goals

**Goals**

- Hurez reaches a compiling, simulating mrgsolve model with no reward regression.
- A paper sharing no names with Hurez also builds — the hardcode is gone by construction, not by coincidence.
- Values the paper omits have a persistent, reviewable channel that survives re-runs.
- Rate/flux/concentration intermediates get a declared home instead of flooding `observables[]`.

**Non-goals (explicit)**

- **A real second paper end-to-end.** park/volkova/gadkar builds are hostage to extraction quality on unlabeled papers; a synthetic fixture proves de-Hurez-ing without that dependency. Separate work.
- **Reaction-network IR / `reactions[]` / `derive_odes.py`.** Follow-on spec.
- **`quantity_kind` (amount vs concentration) and `model_class` early refusal.** Both real; neither is read by this spec's build path. They move to the reactions follow-on.
- **`Source.row_abs`.** Belongs with `xlsx_verify`, already deferred.
- **Fixing `unitcheck.py`.** Separate spec. The `Auto_Ab_Bl` scale inconsistency (§1) is filed there as a motivating case, and is a finding about the published model — not something this spec repairs.
- **Changing `symcheck.py`.** See §4.5.
- **The literature scout** (PubMed/CrossRef lookup of values from cited papers). Follow-on spec; feasibility confirmed (NCBI E-utilities and CrossRef both reachable from the host).
- **Editing the Hurez gold.** Not one byte. See §5 (gold-survival) and §6 (risks).

## 3. Why "declared section with a build-time fallback"

Three options were considered for where `$MAIN` content comes from.

| approach | pro | con |
|---|---|---|
| **A. Declared `derived_intermediates[]`, authoritative, with build-time inference as fallback** | schema declares intent; build stays defensive; Hurez builds with no gold migration; the fallback's warning count measures how well extractors populate the new section | two paths into `$MAIN` |
| B. Pure inference (partition `observables[]` by ODE-reference at build time) | smallest change, no schema work | intermediates still have no home, so they keep flooding `observables[]` and tanking the faithfulness multiplier; `observable_guard.py` stays a permanent downstream patch |
| C. Declared section only, strict | cleanest semantics, strongest gate | gold must be migrated before anything builds; every extractor must learn the section before any paper runs; long red period |

**Chosen: A.** It gets the chain green fastest without giving up the schema fix, and the fallback
warning is a free diagnostic for the extractors — precisely the signal needed before pointing this
at park and volkova.

## 4. Design

Additive throughout. The reward scores only `params`/`ode`/`states`/`observables`/`dosing`/`gates`
(`tda/reward/core.py:25-32`), so every new section is reward-neutral by construction.

### 4.1 Schema v2 — three additions to `tools/schema.py`

**`Source.sheet: Optional[str]`** — catch-up, not a new feature. Gold already writes it
(`sheet: Model ODEs`, gold line 194) and pydantic silently drops it today.

**`compartments[]`** — declared and additive. `params[]` remains the single source of truth for the
numeric value, so nothing moves and recall against gold is untouched.

```yaml
compartments:
  - {name: Central,    kind: pk,            volume_param: Central,     units: L,  drug: Anifrolumab}
  - {name: Peripheral, kind: pk,            volume_param: Peripheral,  units: L,  drug: Anifrolumab}
  - {name: Anifrolumab_SC, kind: depot,     volume_param: null,        units: null, drug: Anifrolumab}
  - {name: Skin,       kind: physiological, volume_param: Volume_Skin, units: mL}
```

`kind` is `pk | physiological | depot`. It is load-bearing, not decoration: the priors lookup
(§4.3) differs by kind — a physiological blood volume is 5 L for a 70 kg human, while a PK central
volume of distribution for a mAb is ~3 L drawn from a different prior. `volume_param: null` on a
depot is explicit, so an amount-only absorption compartment never looks like a missing value, and a
`depot` compartment is never given a prior.

**`name` is defined precisely as: the symbol by which the model refers to this compartment.** The two
kinds resolve differently in Hurez and an implementer must not guess:

- `pk` / `physiological` → the **volume-divisor token** appearing in `ode[].rhs` (`Central` in
  `1/Central*(...)`). It is not a state name; the states in that compartment carry it as a suffix
  (`Anifrolumab_Central`).
- `depot` → the **dosing-target state name** itself (`Anifrolumab_SC`, matching `dosing[].compartment`).

Membership of states in a compartment is not modeled. Nothing in this spec needs it, and inferring it
from name suffixes would be a Hurez-shaped heuristic.

This section also replaces the ~20 lines of supervisor prose (`qsp-supervisor.md:498-505`)
instructing agents to name a param after an underscore-joined bracket token.

**`derived_intermediates[]`** — the `$MAIN` source.

```yaml
derived_intermediates:
  - name: Anifrolumab_LN
    expr: Anifrolumab_Central * Anifrolumab_partition_LN
    units: nmol/L
    source: {file: mmc6.xlsx, sheet: Model ODEs}
```

**The Hurez payload is already enumerated** in the reference `.cpp`'s hand-written `$MAIN` (§1.1), so
the acceptance test has a known-correct target rather than a guess:

| name | expr |
|---|---|
| `Anifrolumab_LN` / `Anifrolumab_Skin` | `Anifrolumab_Central * Anifrolumab_partition_{LN,Skin}` |
| `S95021_LN` / `S95021_Skin` | `S95021_Central * S95021_partition_{LN,skin}` |
| `IFNAR_Bound_LN` / `IFNAR_Bound_Skin` | `IFNAR_IFNa_{LN,Skin} + IFNAR_IFN_Type1_{LN,Skin}` |
| `Total_Pigmentation` | `Pigment_CC + Pigment_KC_Diff + Pigment_KC_Basal` |
| `KC_Activity` | large Hill-composed expression; referenced by many skin ODEs |

Note `Anifrolumab_partition_Skin` (capital) vs `S95021_partition_skin` (lowercase) — a real
case inconsistency in the source. Canonicalization is case-sensitive (`canon_name` normalizes only
whitespace and hyphens), so both spellings must be preserved verbatim.

**Expression-valued initial conditions are IN scope — the gold already has one.**
`states[58]` is `KC_Activity_Scaling` with `initial: 'KC_Activity'`, an IC computed from other
states at t=0 ("avoids 2-week ramp artifact" per the reference `$MAIN`). `states[].initial` is
typed `float`, so **the gold has never validated against its own schema.** Verified:

```
states.58.initial     float_parsing   input='KC_Activity'
params.0/9/10         enum            input='medium'      (enum is high|med|low)
params[].note         7 params carry an undeclared field
```

Since the gold is read-only, the schema must widen to `float | str`, `Confidence` must accept
`medium`, and `Param.note` must be declared — otherwise `extra='forbid'` rejects the gold and no
later task can load it. The builder then emits `<state>_0 = <expr>;` into `$MAIN`, exactly as the
reference does, so this needs **no** carve-out in the reference diff.

`observable_guard.py` retargets its quarantine here instead of `gaps[]`: a rate/flux term with no
external reference is a declared intermediate, not a reported gap. This is reward-neutral — the
quarantined item leaves `observables[]` either way, so the scored section is byte-identical to today;
only its destination changes, and `derived_intermediates[]` is unscored.

**Hardening:** set `extra='forbid'` on the sub-models. The dropped `sheet` field is exactly the bug
silent-ignore produces. If this rejects a key the gold legitimately carries, the fix is to add that
field to the schema — never to edit gold.

### 4.2 `scientist_inputs.yaml`

Lives at `{docs_path}/scientist_inputs.yaml`, alongside the paper — **not** in `output_dir`, which
Stage 7 cleanup deletes. It is an input.

```yaml
version: 1
paper: hurez
inputs:
  - symbol: Central
    kind: compartment_volume
    value: 3.0
    units: L
    status: confirmed
    rationale: 'Central compartment volume 3 L, standard 70 kg human'
  - symbol: Peripheral
    kind: compartment_volume
    value: 3.0
    units: L
    status: proposed
    basis: 'typical mAb Vc ~ plasma volume (qsp_priors.yaml)'
  - symbol: Lymph_Node
    kind: compartment_volume
    value: 1000.0
    units: mL
    status: confirmed
    rationale: '[Lymph Node] compartment == Volume_LN = 1000 mL; per hurez_model (2).cpp header'
  - symbol: Volume_Thymus
    kind: compartment_volume
    value: null
    status: needed
    context: 'divisor 1/Volume_Thymus in d(T_Eff_Thymus)/dt; no source row found'
```

The `Lymph_Node` row is real, not illustrative: it is the resolution of the bracket-token divisor
that accounts for part of the 106-unresolved-symbol count, recovered from §1.1.

Statuses: `needed` (pipeline asked, no value) → `proposed` (a prior suggested one) → `confirmed`
(human signed off). **Only `confirmed` merges**, entering `params[]` with
`source: {file: scientist_provided, verbatim_text: <rationale>}` — gold's existing convention, so no
new provenance class is introduced.

- **Read point — Stage 2, before fan-out.** Confirmed values become params, so extractors never chase
  a symbol a human already supplied and symcheck never reports it unresolved.
- **Write point — Stage 7, after the define-or-escalate loop terminates.** Each remaining gating
  residual is appended as `status: needed` with its ODE context; if a prior matches it is filled in
  as `status: proposed`. The scientist edits one file, re-runs, and the loop consumes it.

**The supervisor writes stubs, never values.** It is asking a question, not extracting one; the
no-self-parse invariant (`qsp-supervisor.md:21`) is unaffected.

### 4.3 Priors extension

`tools/qsp_priors.yaml` already exists for the plausibility gate. Add a section keyed by compartment
`kind`:

```yaml
compartment_volumes:
  physiological:
    Blood:  {value: 5.0, units: L, basis: '70 kg human, total blood volume'}
    Plasma: {value: 3.0, units: L, basis: '70 kg human, plasma volume'}
  pk:
    Central_mAb: {value: 3.0, units: L, basis: 'typical mAb Vc ~ plasma volume'}
```

A prior never auto-confirms. It only ever produces `status: proposed`.

### 4.4 Build path

`build_model.R` becomes:

- `$PARAM` from `params[]` — unchanged
- `$INIT` from `states[]` — unchanged
- `$MAIN` from `derived_intermediates[]`, **topologically sorted**, plus the approach-A fallback
- `$ODE` from `ode[]` — unchanged
- `$TABLE` from the remaining `observables[]`, **topologically sorted** (fixes B2)
- `$CAPTURE` from observable names — unchanged

**Topological sort key:** the free symbols of each entry's `expr`, restricted to names declared in the
same block. An entry is emitted only after every same-block name its expression references. Params and
states are always available and never participate in the ordering.

**The fallback is a transitive closure, not a single hop.** If an `ode[].rhs` references observable
`X`, then `X` moves to `$MAIN` — and so does every observable `X` transitively depends on, because
`$MAIN` cannot reference a `$TABLE` name. The promoted set is the closure of the ODE-referenced
observables under the "references" relation; the remainder stays in `$TABLE`. Each promoted item is
named in the warning, including the ones pulled in transitively.

**New gate: `tools/build_check.py --artifact <path>`**, run *before* `build_model.R`. It enforces
mrgsolve's visibility rules, which the pipeline currently gets wrong:

- `$ODE` may reference params, states, and derived intermediates — **not** observables, because
  `$TABLE` executes after the solve step.
- `$TABLE` may reference params, states, derived intermediates, and earlier observables.

It reuses symcheck's `_artifact_canon_name` / `_artifact_free_symbols` so both tools canonicalize
identically. Exit codes mirror symcheck: `0` clean, `1` violations with a named symbol list, `2`
tooling/load failure. Wired at Stage P2-1 **before** `mrgsolve-builder` is dispatched; on exit 1 the
builder is not dispatched, the named symbols go through the existing Stage-7 define-or-escalate loop,
then re-check.

**Environment:** add R `yaml` and `jsonlite` to `setup_r.sh`, plus a preflight check that reports
them by name instead of failing at `library(yaml)`.

### 4.5 Why `symcheck.py` is not changed

`symcheck` counts an observable as resolving an ODE symbol (`qsp-supervisor.md:410-411`). For
mrgsolve that is wrong — but `symcheck` feeds the reward's `gates` component, which is frozen. So the
two tools answer two different questions and both stay correct:

- `symcheck`: *is this symbol defined anywhere?* (reward gate, unchanged)
- `build_check`: *can mrgsolve compile this?* (new build gate, stricter)

### 4.6 Error handling

| condition | behavior |
|---|---|
| `scientist_inputs.yaml` absent | Not an error — treated as empty. Every new paper starts here. |
| Malformed YAML | **Hard fail** with the parse error. A typo'd file yielding zero values must not be indistinguishable from "no inputs needed." |
| `status: confirmed` with `value: null` | **Hard fail** — contradiction. |
| Symbol that nothing references | Warning. A scientist may pre-supply for a later run. |
| Symbol collides with an extracted param | **Hard fail**, both values shown, scientist adjudicates. |
| Cycle in `derived_intermediates[]` or `observables[]` | **Hard fail** with the cycle path named. Legal in ODEs, not in assignment rules. |
| Fallback promotes an observable to `$MAIN` | **Warning**, item named in `extraction_log.md`. Never silent. |

The collision row is the one that matters: it is the only place a human value could silently mask a
real extraction, or the reverse. Neither direction may resolve itself.

## 5. Testing (TDD)

**Unit**

- v2 fields validate; `extra='forbid'` rejects an unknown key.
- Each `build_check` visibility rule, violated, produces the correct named error; a clean artifact exits 0.
- Topological sort orders correctly and detects cycles.
- Every `scientist_inputs.yaml` row in §4.6.
- Priors lookup matches on `(kind, name)`; no match leaves `status: needed`.

**Acceptance**

1. **Hurez build chain** — `papers/hurez/model_artifact.yaml` → `build_check` clean → `.cpp` emitted →
   mrgsolve compiles → `simulate_model.R` returns without error. Deterministic, no LLM, runs in CI.
   This is the artifact → mrgsolve half of the chain, and it currently fails (B1-B4).
2. **Reward neutrality** — `score_artifact(gold, gold) == 1.0` under v2, and the six scored sections
   (`params`/`ode`/`states`/`observables`/`dosing`/`gates`) parse byte-identically before and after the
   schema change. This is the correct no-regression assertion for an additive schema.
3. **Synthetic de-Hurez fixture** — a hand-written 3-state artifact sharing no names with Hurez
   (`Gut`, `Liver`, `Plasma`, drug `CompoundX`) must `build_check` clean, compile, and simulate.
   Checked into the repo as a fixture. **This is the test that proves the hardcode is gone.**
4. **Reference `.cpp` diff** — the generated `$MAIN`, `$ODE` and `$TABLE` blocks must match
   `papers/hurez/hurez_model (2).cpp` after normalizing whitespace and statement order within a block.
   Far stronger than "compiles and runs": it asserts the *right* model, not merely a valid one.
   **Two carve-outs, recorded as known deviations rather than silently tolerated:**
   - (none for expression-valued ICs — the schema accepts them and the builder emits them; see §4.1)
   - `$GLOBAL double _KC_Activity_shared` — a hand-added cross-block temporary with no schema concept.

   Any *other* diff fails the test. The two carve-outs are asserted to be the only ones, so a third
   deviation appearing later cannot slip through.

**Not in the automated suite:** a live `docs/hurez` → artifact run (~$35, ~31 min) re-confirming
composite ≈ 0.734. The 0.734 figure came from a pipeline-produced artifact, *not* from the gold — so it
is not a valid assertion over test 1's input, where gold-vs-gold is 1.0 by definition. Run it once
manually after merge to confirm the extraction half of the chain still behaves; do not gate CI on it.

**Discrimination (must FAIL)** — seeded-defect fixtures: an ODE referencing an observable; a `$TABLE`
cycle; a `confirmed` input with a null value. Existing gates are all tested on gold, which only
proves that good input passes.

**Gold-survival** — `papers/hurez/model_artifact.yaml` validates under v2 unchanged (read-only).

## 6. Risks & mitigations

| risk | mitigation |
|---|---|
| `extra='forbid'` rejects a key gold legitimately carries | Add the field to the schema. Never edit gold. Caught by the gold-survival test on the first run. |
| Hurez ODEs genuinely reference observables, implying a gold edit | They do not need one: the approach-A fallback promotes them at build time with a warning. Gold stays byte-identical. This is the fallback's whole purpose. |
| `derived_intermediates[]` is a new section extractors do not populate | The fallback keeps builds green; the warning count measures adoption and drives the extractor-prompt work that follows. |
| Adding `compartments[]` tempts a future change to move volumes out of `params[]` | Explicitly forbidden here — gold carries volumes as params, so moving them would drop params recall. `compartments[].volume_param` is a reference, never a container. |
| The `Auto_Ab_Bl` 1000× scale inconsistency | Present in the reference `.cpp` too, so it is a property of the published model, not of extraction. Out of scope; filed against the `unitcheck` spec. Flagged, never silently normalized. |
| Copying `derived_intermediates[]` from the reference `.cpp` bakes in one human's reading | The entries are transcribed as the **expected content of the acceptance test**, not injected into the pipeline. Extractors must still produce them; the fixture only says what "correct" looks like for Hurez. |

## 7. Generality note

Nothing here is Hurez-specific. `compartments[]`, `derived_intermediates[]`, `scientist_inputs.yaml`
and `build_check.py` are paper-independent, and the synthetic fixture exists specifically to prove
that. The physiological priors table holds textbook human values (blood volume, plasma volume), not
paper-derived ones — drug-specific values remain the scientist's call until the literature-scout
follow-on lands.
