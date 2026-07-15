> **SUPERSEDED (2026-07-15)** by docs/superpowers/specs/2026-07-15-xlsx-fanout-staged-pivot-design.md. This document describes the ABANDONED self-parse-CLEAN + N=3 policy; the plugin now ALWAYS fans out XLSX (never self-parses) at N=2. Do not implement from this file.

# Supervisor verification policy — self-parse-then-verify vs. fan-out (design; UNVALIDATED)

**Date:** 2026-07-14
**Status:** DESIGN ONLY — decided with the expert, NOT yet implemented, NOT yet live-tested. Implement + test
in a future session (needs a real ~$12 pipeline run to validate). Discovered via the TDA diagnostic loop.

## Problem (what the diagnostic tool found)
On the Hurez paper, the frozen `qsp-supervisor` recognizes that the core model content (ODEs, states, most
parameters, observables) is already in machine-readable XLSX and **self-parses it directly**, dispatching the
specialist extractor agents only for content NOT cleanly in the structured data (dosing from figures, the few
missing PK/compartment params, figure classification, characterization). Verbatim from the run trace:
"All core model content … is in machine-readable XLSX already … build the deterministic [artifact]."

This **violates the plugin's own "zero trust in Claude" rule** ("never skip verification because the source is
machine-readable — wrong row/column/unit selection and hallucinated entries all occur on structured data").
The N=3 fan-out + round-trip verification exist precisely to catch those. Self-parsing bypasses that safety
net: it scored well on Hurez's *clean* spreadsheet (ode 1.0, states 0.90, params 0.93) but the composite rests
on **unverified** extraction and is fragile on messier papers.

## Decision (expert, 2026-07-14)
Make the supervisor's data-source assessment explicit and add verification:
- **CLEAN structured source** → self-parse the structured components, THEN **dispatch the
  `round-trip-verifier` over the self-parsed values** (per component/region) to catch parse errors cheaply —
  no full re-extraction fan-out.
- **NOT-CLEAN source** → **full N=3 extractor fan-out + consensus + round-trip verification**, per the
  documented Stages 3-6. (Prose/PDF content, or structured data that is ambiguous/incomplete/needs
  interpretation.)
- The dosing path already fans out (dosing lives in figures = not-clean); this change is about the currently
  self-parsed equations/states/params/observables.

## Open sub-question to nail at build time: what is "CLEAN"?
Proposed criterion (refine when implementing): a source region is CLEAN iff its values are in a
**deterministically parseable table** (XLSX/CSV/JSON) with **unambiguous columns** (name, value, units, and for
ODEs an RHS expression) that map 1:1 to artifact fields **without interpretation** — no merged cells, no
free-text in numeric fields, no unit inference required, complete rows. Anything failing this (or where the
verifier flags a discrepancy) drops to the not-clean fan-out path for that content.

## Implementation notes (for the future session)
- Edit target: `agents/qsp-supervisor.md` (Layer-A but classified WIRING/advisory-editable in the diagnostic
  loop's split freeze; this edit STRENGTHENS the zero-trust guardrail rather than weakening it).
- Do NOT edit the frozen `round-trip-verifier` / `verifying-by-roundtrip` guardrail — call it MORE, don't
  change it.
- Cost tradeoff is the whole point: verify-over-self-parse is cheap; full fan-out on 326 params × 25-row
  chunks is the expensive ~42-agent path — reserve it for genuinely not-clean content.
- Validation: a live `docs/<paper>` full run, then read the diagnostic screen — expect the previously
  self-parsed components to now show either a verifier pass or (on not-clean content) actual extractor
  dispatches. Adversarially review the supervisor edit before trusting it (it changes the core verification
  policy).

## Adversarial review (2026-07-14) — the NAIVE form is broken; revised requirements

A first prompt edit implementing this policy was drafted and adversarially reviewed (3 lenses, all
`revise_before_proceeding`) BEFORE any live run. The edit was reverted. The review exposed that the naive
"self-parse + round-trip-verify" cannot be done as a simple prompt tweak:

1. **BLOCKER — the `round-trip-verifier` is PDF-only.** Its inputs are `pdf_file/page_num/bbox/source_text`;
   every pipeline re-reads a PDF page or rasterizes a crop. It has NO XLSX/CSV/JSON path, the `Read` tool can't
   parse binary `.xlsx`, and the parseable `xlsx_json` is DELETED at Stage 1c cleanup. So "round-trip-verify a
   self-parsed spreadsheet value" is inoperable. **The right tool is `tools/xlsx_verify.py`** (verifies values
   against actual XLSX cell content) — plus `symcheck.py`/`unitcheck.py` for ODE RHS. The policy must name
   these, NOT the round-trip-verifier, for CLEAN structured regions; and `xlsx_json` must be PRESERVED through
   the self-parse stages.
2. **N=1 verify ≠ N=3 consensus.** The round-trip-verifier is a single same-model agent; N=3 exists precisely
   to catch correlated same-model misreads (e.g. a 1/h-vs-1/day column). A single verify is weaker; state the
   tradeoff honestly, or keep N≥2 for CLEAN numeric value+units.
3. **CLEAN classification must be a deterministic TOOL, not LLM judgment** (line 17 forbids judgment calls a
   rule can make; the LLM has a cost incentive to declare CLEAN). Build a `cleanliness_gate` over the xlsx_json
   (merged cells, blank value/units cells, row-count == index.json consensus, multi-line/continuation cells).
4. **Verify BEFORE merge** (line 416), **per-row** (the verifier is per-candidate, not per-region), with
   **row-count reconciliation** vs index.json (self-parse of a big sheet can silently truncate at the token
   limit — the exact silent-omission class chunking+N=3 was built to close).
5. **Reconcile ALL the still-absolute text** the naive edit contradicted: zero-trust line 16 ("no exceptions"),
   the "N=3 fan-out for ALL items" section (~399-416), and Stages 3/4/6 ("dispatch ALL regions … N=3") — and
   WIRE the CLEAN/NOT-CLEAN branch into those stages (the naive edit left the Stage-2 classification unconsumed).
6. **Dosing/figure = ALWAYS NOT-CLEAN**, categorically (drop the "commonly in figure legends" escape-hatch);
   consider excluding ODE RHS from CLEAN (most interpretation-heavy field).

**Implication:** this is a real multi-part build (a cleanliness gate + xlsx-verify wiring + preserving
xlsx_json + reconciling the frozen prompt's absolute rules + per-row verify-before-merge), NOT a prompt tweak —
its own spec → plan → review → live-test cycle. Full review output: `tasks/w92dc5fcc.output`.

## FINALIZED design (2026-07-14, post-review) — this section is the spec

The two deterministic tools resolve the review's two biggest concerns: `xlsx_verify.py` is a PARSER (not an
LLM), so its check is independent of the model's self-parse (kills the "single same-model verifier is weak"
finding); and a deterministic cleanliness gate makes CLEAN/NOT-CLEAN a tool decision, not LLM judgment.

**Policy:**
- A region is **CLEAN** iff a new `tools/cleanliness_gate.py` PASSES it. **Only scalar-valued components are
  CLEAN-eligible: parameters, states, observables (name/value/units).** **ODE equations, dosing, and any
  figure-sourced value are ALWAYS NOT-CLEAN** (expert decision: equations are the highest-consequence,
  most-interpretation-heavy field; xlsx_verify's value-in-row check is too weak for a long RHS string).
- **CLEAN region:** self-parse the values **recording the source row per value**, then verify each
  `(row, value)` deterministically with `xlsx_verify.py` and units with `unitcheck` — **before merge, per row**.
  All PASS → merge. Any FAIL / ROW_MISSING / unverifiable → demote the region to NOT-CLEAN and fan out.
- **NOT-CLEAN region:** the existing N=3 extractor fan-out + 2/3 consensus + round-trip verification (unchanged).

**`tools/cleanliness_gate.py` (NEW, deterministic, unit-testable)** — input: the `.xlsx` file + sheet + the
region's expected row count (from index.json consensus). Returns PASS only if: no merged cells in the region
(openpyxl `ws.merged_cells.ranges`), the name/value/units columns are present and unambiguous, no blank
value-or-units cell in any data row, no multi-line/continuation cell, and the parsed data-row count == the
index.json consensus count for that region (catches silent truncation). Otherwise FAIL with reasons.

**Prompt reconciliation (the frozen-core surgery — all must be consistent):**
1. Zero-trust line 16 ("N=3 … no exceptions"): carve out the CLEAN self-parse+deterministic-verify exception explicitly.
2. "Self-consistency: N=3 fan-out for ALL items" section (~380-391): scope to NOT-CLEAN regions.
3. Stage 4 (parameters) + Stage 6 (observables) + the states path: add the CLEAN branch (cleanliness_gate →
   self-parse+xlsx_verify+unitcheck before merge, else fan out). **Stage 3 (equations) is UNCHANGED — always fan out.**
4. Retry section (~386-397): a CLEAN-path verify FAIL demotes to fan-out; it does NOT use the Reflexion ladder.
5. Stage 1c cleanup: **preserve `xlsx_json`** (do not delete) whenever any region is CLEAN — the self-parse reads it.
6. Stage 2: replace the LLM "classify CLEAN/NOT-CLEAN" judgment with running `cleanliness_gate.py` per region.

**Components / task shape:** (T1) build `tools/cleanliness_gate.py` + tests [pure Python, TDD]; (T2) confirm/extend
`xlsx_verify.py` (may need a `--sheet` arg — it currently reads only the active sheet) + tests; (T3) the supervisor
prompt reconciliation (items 1-6) [prompt edit, no unit test]; then (T4) adversarial review of the whole change;
(T5) EXPERT live-test (a real ~$12 `docs/<paper>` run) — read the diagnostic screen: CLEAN params/states/obs should
show `xlsx_verify` PASS + merge; equations/dosing should still fan out.

**Testing:** cleanliness_gate + xlsx_verify are deterministic Python → real unit tests (synthetic clean vs
dirty sheets: merged cell, blank units, short row-count, continuation row each → NOT-CLEAN; a well-formed sheet
→ CLEAN). The prompt change is validated only by the live run + adversarial review. gold-vs-gold is a harness
reward invariant, unaffected (this is a plugin change).

**Blocker to clear first:** the Stage-1b anti-injection linter false-positives on generic integers (confirmed:
it flagged this policy's own edit via 1/2/3/6). Fix the linter's specific-value/cluster rule before the loop
lints prompt edits live — independent of this build, but on the same critical path.

See the TDA diagnostic-loop memory + `tda-harness/docs/superpowers/specs/2026-07-14-diagnostic-refinement-loop-design.md`.
