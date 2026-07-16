# Phase-1 hardening — design (starve the supervisor + static assembly gate + observable precision)

**Date:** 2026-07-16
**Status:** DESIGN for expert review. Grounded on run #4 (out4, composite 0.4837), which VALIDATED the gates
bundle (symbol closure 90→0, `ARTIFACT_OK`) and the observable-naming fix (observables 0.5→0.706), with NO
self-parse. This spec builds on that confirmed behavior.

## Why (what run #4 tells us)
- **The static symbol-closure gate works.** The Stage-7 loop-closure gate fired, dispatched extractors to
  define the 90 dangling symbols, terminated, and reached `ARTIFACT_OK` (0 unresolved vs gold's 17 baseline).
  → Extending it into a full static assembly gate is well-justified (Part B).
- **The supervisor did not cheat** (no `build_core`; fan-out fired). → "Starve the supervisor" is
  defense-in-depth, not a fire — design it cleanly (Part A).
- **The top remaining composite lever is `faithfulness ×0.667`**, driven by 6 SPURIOUS observables
  (internal rate/flux quantities mislabeled as observables). This multiplier scales the whole composite. → a
  cheap, adjacent precision fix (Part C).

---

## Part A — Starve the supervisor of raw source data  (improvement #1)

**Principle:** the supervisor plans and adjudicates from **metadata + agent outputs + tool verdicts only** —
it never holds raw cell values or PDF page text. If it structurally cannot see the raw data, it cannot
self-parse, and the prohibition prose we added becomes belt-and-suspenders rather than the only guardrail.

**Current raw-data touchpoints to remove (from `agents/qsp-supervisor.md`):**
1. **Stage-1a inline `openpyxl` script** (lines ~50–86) — the supervisor itself reads every raw `.xlsx` cell.
   → Move this into a deterministic preprocessing step run by the `/qsp-recreate` command (or a
   `tools/xlsx_preextract.py`), BEFORE the supervisor agent starts. The supervisor receives only the paths to
   the produced `xlsx_json`, never runs the reader itself.
2. **`index.json` carries the raw row content** (`merge_index_partials.py` emits `rows: all_rows`). At Stage 2
   the supervisor reads `index.json` to plan — so it still sees raw values.
   → **Split the index into two artifacts:**
   - `index.json` (**structural map** — what the supervisor reads): per region `{ region_id, source_file,
     sheet, section_type, row_count, header, dosing_relevant, observable_relevant }` — **counts and shape, no
     values.**
   - `regions/<region_id>.json` (**payloads** — handed ONLY to extractors at dispatch): the raw rows.
   The supervisor plans dispatches from the structural map; at dispatch it passes the matching payload to the
   extractor without reading its contents.
3. **Ad-hoc `xlsx_json` / PDF "planning-context" reads** — forbid entirely; planning uses the structural map.

**What the supervisor still does** (unchanged): dispatch fan-outs, collect extractor outputs, run gates/tools,
merge verified outputs, run the loop-closure gate, adjudicate disagreements by *re-dispatch* (never by reading
source), escalate. It loses only the ability to eyeball a value against the source — which it was never
allowed to trust anyway.

**KEY DECISION for review:** the index.json split is the crux. It touches the indexer output contract,
`merge_index_partials.py`, and the Stage-2/3-6 dispatch wiring. Confirm this two-artifact split (structural
map vs payloads) is the shape we want before building.

---

## Part B — Static assembly gate  (addition #2, Phase-1 half)

Extend the symbol-closure check (`symcheck.py --artifact`, already built) into a full **static self-consistency
gate** — all checks read the assembled YAML, no simulation, and are gold-free (work on any unseen paper):

1. **Symbol closure** — every `ode[].rhs` symbol resolves to a state/param/observable/function. ✓ (built)
2. **State↔ODE bijection** — every state has exactly one ODE; every ODE LHS is a declared state; flag orphans
   and duplicates.
3. **Initial-condition completeness** — every state has an initial condition (or a declared, non-dangling gap).
4. **Unit / mass balance** — every term in an ODE is dimensionally consistent with the state's units
   (whole-system, beyond the current per-term `unitcheck`).

**Form:** extend `symcheck.py --artifact` (or a sibling `tools/assemble_check.py`) to emit each failing class
the same way symbol-closure does (typed line + count, exit non-zero), and wire it as the Stage-7 blocking gate
alongside symbol closure — same **definition-effort-based, terminating** loop (define/repair via re-dispatch;
cap attempts; genuine source-absent items become documented gaps, never a hard block). Mirror any harness-gate
semantics where one exists (as symbol-closure mirrors `gates.py`), so the self-check agrees with scoring.

**Deferred to Phase 2:** the **dynamic** check — does the built model integrate to a sensible steady state.
Phase 2 already has PK/PD verification (`run_pk_gate_fig2b.py`, `verify-pk`/`verify-pd`); add a cheap
"does-it-integrate / numerically-stable" pre-flight there, before the expensive curve-matching. Out of scope
for this spec.

---

## Part C — Observable precision (adjacent, cheap; current top lever)

Run #4: 6 spurious observables (`Cells_Total`, `KC_Basal_Apop_Rate`, `KC_Diff_Apop_Rate`,
`KC_Basal_Diff_Rate`, `KC_Diff_Diff_Rate`, `Immune_Cell_Recruit_Flux`) — internal **rate/flux** quantities the
model computes, not model **outputs** the paper reports/plots. Their presence drops observable precision to
12/18 → `faithfulness ×0.667`, scaling the whole composite.

**Fix (Layer-B, `agents/observable-extractor.md` + `skills/extracting-observables`):** an observable is a
quantity the paper **reports or plots** (a model output), not an internal reaction rate, flux, or apoptosis/
differentiation rate. Add an explicit exclusion: do NOT emit `*_rate`, `*_flux`, apoptosis/proliferation/
differentiation-rate, or internal recruitment quantities as observables unless the paper presents them as a
reported output. (Keep the partition-observable *inclusion* rule from the prior fix — still missing the 4
drug-partition observables, so reinforce it.)

---

## Freeze / scope
Editable: `agents/qsp-supervisor.md` (wiring), `agents/pdf-indexer.md` (wiring), `tools/symcheck.py`/new tool,
`merge_index_partials.py` + the index output contract (utility), `agents/observable-extractor.md` +
`skills/extracting-observables` (Layer-B), the `/qsp-recreate` command (to run the pre-extraction).
**Not touched:** frozen guardrails (discipline skills, round-trip-verifier, other `*_gate.py`, `qsp_priors.yaml`,
model-characterizer, indexing-pdfs), the harness reward. N=2/N=3 unchanged.

## Testing
- Static-gate checks (bijection, IC, unit/mass balance) are deterministic Python → TDD unit tests + a
  gold-vs-gold/mirror cross-check like symbol-closure has.
- Part A + C are prompt/pipeline edits → adversarial review + validated by the next `docs/hurez` full run
  (watch: supervisor never reads raw; gates → higher; faithfulness off 0.667; composite vs run #4's 0.4837).

## Risks
- **Part A is the biggest change** (index.json split) and could disrupt the just-validated fan-out; build it
  behind its own review + run, ideally SEPARATELY from B/C so a regression is attributable.
- Sequencing recommendation: land **C (cheap, top lever)** and **B (extends proven work)** first — likely a
  single run to validate — then take **A** as its own change on confirmed ground.

See memory `tda-xlsx-verify-exploration` (run #4 result) and `tda-diagnostic-loop`.
