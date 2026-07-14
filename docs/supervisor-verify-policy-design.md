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

See the TDA diagnostic-loop memory + `tda-harness/docs/superpowers/specs/2026-07-14-diagnostic-refinement-loop-design.md`.
