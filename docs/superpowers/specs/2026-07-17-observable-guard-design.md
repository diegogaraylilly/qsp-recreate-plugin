# Design: Deterministic Observable Guard (over-generation quarantine)

- **Date:** 2026-07-17
- **Status:** Design — approved, pending spec review
- **Scope:** `qsp-recreate-plugin` (Phase-1 extraction). Pure addition.
- **Author:** brainstormed with the TDA maintainer

## 1. Problem

In the first full 4-paper run (`run_all4_20260716_135403`), the Hurez artifact scored a
composite of **0.064** against gold — a sharp regression from the ~0.53 baseline. The core
extraction was actually strong (params precision 1.0, ODEs 50/50 exact, states 0.96), but the
composite was crushed ~10× by the reward's faithfulness multiplier.

**Confirmed root cause** (from the run's progress logs, not inference):

- The supervisor classifies the mmc7 **"Model Fluxes"** sheet as observable-relevant and
  dispatches the `observable-extractor` to *"extract fluxes"* — 8 of the 10 observable-extractor
  dispatches were flux-sheet chunks.
- The extractor obeys the *specific* dispatch instruction ("extract these flux rows"),
  overriding the *general* rule in its own skill (`extracting-observables`) that says exclude
  `_rate`/`_flux` quantities. A concrete task handed down beats a general prohibition.
- Result: **115 observables vs the gold's 16**; **94 are rate/flux-named**. Of those 94, **92
  are referenced by nothing** (no `ode[].rhs`, no other `observables[].expr`) and **0 are
  plotted** — i.e. pure spurious duplicates. The ODE math is already complete on its own
  (ode component = 1.0; the gold inlines these fluxes into the ODE RHS).
- Because `faithfulness = min(per-section precision)` (see `tda/reward/core.py`), the observables
  section's precision (~12/115 = 0.104) becomes the multiplier on the *whole* composite.

**Why a prompt fix ("just tighten the skill") is the wrong instrument.** These exclusion rules —
including the exact banned names (`KC_Basal_Apop_Rate`, …) — were already present in the run's
genome (`agents/observable-extractor.md`, `skills/extracting-observables/SKILL.md`, edited before
the run) and have been iterated ≥3 times in git. They were overridden anyway. This is the
project's central lesson in miniature: **a load-bearing rule encoded only as agent prose gets
ignored at scale.** The fix must be deterministic enforcement, not more prose.

## 2. Goals / Non-goals

**Goals**
- Stop observable over-generation from crushing faithfulness, **generally, for any paper** — no
  paper-specific values or gold knowledge.
- Preserve genuinely-named/referenced intermediates and genuinely-reported outputs (no recall loss
  on faithful extractions).
- Keep the reward, gold, and existing gates untouched (they are frozen expert artifacts).

**Non-goals (explicit — separate follow-ups)**
- The `dosing-extractor`-never-dispatched miss (dosing 0.0). Distinct dispatch-completeness issue.
- The 106 unresolved symbols / gates 0.0 (missing compartment-volume params, loop closure).
- Introducing a first-class `derived_intermediates` schema section. In this plugin, `observables`
  already *is* the home for named intermediates (the gold's `KC_Diff_Rate`, `IFNAR_Bound_*`,
  partition concentrations live there), and the ODE RHS inline the rest. A new section would
  require re-curating the frozen gold + reward and is deferred.

## 3. Measured motivation

Applying the exact quarantine rule below to the *actual* Hurez artifact (deterministic, no re-run)
and re-scoring against gold:

| metric | before | after |
|---|---|---|
| observables | 115 | 23 (92 quarantined) |
| composite | 0.064 | **0.340** (5.3×) |
| faithfulness multiplier | 0.104 | 0.522 |
| observables component | 0.183 | 0.615 |
| completeness multiplier | 0.882 | 0.882 (unchanged — nothing lost) |

Every gold observable survived, including `KC_Diff_Rate` — which *ends in `_Rate`* but is kept
because `KC_Activity`'s expr references it. This is why the "referenced" condition is load-bearing.

Note the residual: 23 kept vs gold's 16 (observables precision 0.615, not 1.0). The extra ~7 are
non-rate over-generations (e.g. `Cells_Total`) that v1's name patterns do not target; they are a
smaller, separate precision leak, not addressed here. The measured re-score above was
*removal-only* (observables dropped, not yet appended to `gaps`); §5 requires confirming the full
`--apply` is score-neutral relative to it.

## 4. Design

A new deterministic, pure-Python tool that flags and quarantines over-generated observables, wired
into the supervisor's Phase-1 finalize as a gate. It is an **addition** that mechanizes a rule the
expert skill already declares "unambiguous"; it modifies no frozen component.

### 4.1 The rule

An observable is flagged `SUSPECT_INTERMEDIATE` iff **all three** hold:

1. **Name pattern** — the (canonicalized) name matches one of the unambiguous internal-quantity
   patterns already named in `extracting-observables`:
   - suffix `_rate` / `_Rate` / `_flux` / `_Flux` / `_clearance` (case-insensitive), or
   - contains `_Apop_Rate`, `_Diff_Rate`, `_Recruit_Flux`.
   *(v1 deliberately excludes `_Total` handling — biomarker totals like `R_total` are legitimate
   reported outputs the skill exempts; a `_Total` extension would rely on conditions 2–3 and is
   out of scope for v1.)*
2. **Unreferenced** — the name does not appear as a symbol token in any `ode[].rhs` or in any
   *other* `observables[].expr`. Tokenization/canonicalization MUST match `symcheck`'s
   (`canon_name`) so a reference is never missed.
3. **Not reported** — `plotted_in` is empty/absent (and any explicit `reported`/output flag is
   falsey).

`SUSPECT` = (1) AND (2) AND (3). All three are required, so a flux that is referenced by an ODE, or
plotted, or not rate-named, is always kept.

### 4.2 Action: quarantine, not delete

Flagged observables are **moved** from `observables[]` into `gaps[]`, each as:

```yaml
- field: <observable name>
  reason: "suspected internal flux/rate intermediate — rate/flux-named, referenced by no ODE or
           observable, and not plotted; the ODEs already inline this term. Quarantined to protect
           observable precision."
  suggested_action: "restore to observables only if the paper reports/plots this quantity"
```

Quarantine (not deletion) preserves recall: the reviewer/human sees every removed item and can
restore a genuinely-reported one. This aligns with the existing `qsp-gap-handling` discipline.

### 4.3 Safety guarantee

Because a `SUSPECT` item is unreferenced by construction (condition 2), moving it out of
`observables[]` **cannot create a new unresolved symbol** — nothing in any ODE or observable refers
to it. This is asserted by a test (symcheck unresolved-count is non-increasing across `--apply`).

### 4.4 Tool contract

`tools/observable_guard.py`:

```
python tools/observable_guard.py --artifact <path> [--apply] [--json]
```
- **default (report):** print the `SUSPECT` list + counts; exit 0. Non-mutating.
- **`--apply`:** move `SUSPECT` observables into `gaps[]`, write the artifact back. Idempotent
  (re-running quarantines nothing new). Prints/append a summary for `extraction_log.md`.
- **`--json`:** machine-readable `{kept: [...], quarantined: [{name, reason}], counts: {...}}`.

Reference/canonicalization logic is imported from the existing `symcheck` tokenizer, not
re-implemented, so "referenced" means exactly what the loop-closure gate means.

### 4.5 Wiring

The supervisor runs the guard after observables are merged (end of Stage 6) and again at Stage-7
finalize, appending the quarantine summary to `extraction_log.md`:

```
python tools/observable_guard.py --artifact {output_dir}/model_artifact.yaml --apply
```

This is a **wiring** edit to `qsp-supervisor.md` (advisory-editable), adding a deterministic gate
call — the same shape as the existing `unitcheck`/`symcheck` calls. It does not alter any consensus,
threshold, ordering, or escalation rule.

## 5. Testing (TDD)

Unit tests (`tools/tests/test_observable_guard.py`) on synthetic artifacts:
- unreferenced rate-named observable → quarantined
- rate-named but referenced by an ODE rhs → kept
- rate-named but referenced by another observable's expr (`KC_Diff_Rate` case) → kept
- rate-named but `plotted_in` non-empty → kept
- plain reported observable (`Erythema`, `R_total`) → kept
- idempotency: second `--apply` quarantines nothing
- symcheck unresolved count is non-increasing after `--apply`

Regression / integration:
- **Gold-survival (critical):** run the guard on the Hurez *gold* artifact → **0 quarantined**
  (a faithful extraction must never be harmed).
- Deterministic re-score on the four existing run artifacts; assert Hurez composite rises from
  0.064 to ≈0.34 and completeness is unchanged.
- **`--apply` score-neutrality:** the full `--apply` (which appends the quarantined items to
  `gaps[]`) must yield the same composite as removal-only — i.e. `gaps` are unscored and the
  anti-hack multiplier is unaffected by the added gap entries.
- Full plugin test suite stays green.

## 6. Risks & mitigations

- **False positive** (a genuinely-reported rate the extractor failed to mark plotted and that is
  unreferenced): mitigated by quarantine-to-gaps (recoverable) + reviewer visibility. Never a
  silent delete.
- **Reference-match brittleness** (tokenization drift vs symcheck): mitigated by importing
  symcheck's canonicalizer rather than re-implementing.
- **`_clearance` over-match** (a model that reports a clearance): protected by conditions 2–3.

## 7. Rollout / validation on all papers

- Validate deterministically on the four existing artifacts (Hurez scored; gadkar/park/volkova
  checked for "no real observable quarantined"), since they are already on disk — no API cost.
- The change is general: a structural rule (name + reference graph + plotted flag) with no
  paper-specific data. Confidence beyond Hurez remains bounded by single-paper labels until the
  multi-paper gold benchmark exists (separate roadmap item).

## 8. Follow-ups (not this spec)

- Dosing-extractor dispatch-completeness gate (dosing 0.0).
- Loop-closure / missing compartment-volume params (gates 0.0, 106 unresolved symbols).
- Prose cleanup: once the guard owns exclusions, trim the ~40 lines of exclusion tug-of-war in
  `extracting-observables` to reduce context-rot (cleanup, not mechanism).
