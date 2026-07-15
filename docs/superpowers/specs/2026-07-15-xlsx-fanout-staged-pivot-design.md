# XLSX fan-out staged pivot — design (Stage 1: make the fan-out work + safe pivot)

**Date:** 2026-07-15
**Status:** DESIGN for expert review. Grounded by a 9-agent plugin exploration (session task outputs
`wivkbjis1.output` + `wnxn83bky.output`; verdict `holds_with_changes`). This is **Stage 1** of a
two-stage plan; **Stage 2 (the deterministic `xlsx_verify` + its coordinate/sheet/raw substrate) is
explicitly DEFERRED** and specced later.

**Extractor-input decision (expert, 2026-07-15):** the XLSX extractor extracts from the **row content
already carried in `index.json`** (passed by the supervisor), NOT an independent raw-`.xlsx` re-read.
This is the lean, fast-to-signal choice; the residual "correlated indexing error" risk is exactly what
Stage 2's deterministic raw-cell `xlsx_verify` closes.

## Why this exists (what exploration found)

The `qsp-supervisor` was observed self-parsing clean XLSX into the artifact unverified — a zero-trust
violation. The N=2 fan-out pivot is already partly landed in `qsp-supervisor.md` (extraction N=2/lazy-3rd;
indexing + characterization stay N=3). But the exploration found the XLSX fan-out **cannot work today**,
which is almost certainly *why* self-parse happened:

- **The XLSX fan-out input is undefined.** Stage 4 says "dispatch one extractor per table from
  `index.json`" but the extractor's Input contract is PDF-only (`parameter-extractor.md:12-19`),
  `xlsx_json` is deleted at Stage 1c before Stages 4-6 (`qsp-supervisor.md:181`), and `Read` cannot
  parse binary `.xlsx` (`qsp-supervisor.md:45`). An extractor dispatched over an XLSX table has no
  defined source. Self-parse was the only path with the data. **The rows themselves DO survive** in
  `index.json` (`merge_index_partials.py:85`, `rows: all_rows` = `[name, value, units, desc, ref]`
  tuples from the N=3 indexing consensus) — Stage 1 hands those to the extractor.
- **XLSX candidates are routed to a verifier that cannot check them.** Stages 3-6 dispatch the
  `round-trip-verifier` for every candidate (`:255/:280/:288`), but it is PDF-only
  (`round-trip-verifier.md:15-18`, "re-read the source PDF page"). An XLSX candidate has no page.
- **Two residual self-fix hatches survive**, contradicting the gated Stage-7 Step-5 protocol
  (`:336-343`): `qsp-supervisor.md:19` ("re-read the source row ... fix it silently") and `:445`
  ("fix the extraction error silently"); plus a loose `:454` ("fix the merge").
- **Stale docs describe the opposite policy.** `docs/supervisor-verify-policy-{design,plan}.md` +
  `docs/verify-policy-t1t2-report.md` specify a *self-parse-CLEAN + N=3* design; `cleanliness_gate.py`
  was built for it and is now dead — a future contributor could re-enable self-parse from them.

**Reframe:** the real lever is making the XLSX fan-out work end-to-end, then verifying it. Stage 1 gives
the fan-out a defined input + a working (consensus-based) verification path + closes the safety hatches;
Stage 2 adds the deterministic per-cell verifier and the coordinate/sheet/raw substrate it needs.

## Stage 1 scope — IN

### 1. Extractor XLSX input path (Layer-B extractor prompts: `parameter-extractor.md`, `dosing-extractor.md`, `observable-extractor.md`)
- Add an explicit XLSX input to each extractor's Input contract: an `xlsx_region` block =
  `{ file, region_id, rows: [[cell, cell, ...], ...] }` (the row tuples the supervisor reads from
  `index.json` for that region).
- Instruct the extractor: for an XLSX source, extract candidates **from the provided
  `xlsx_region.rows`** (apply the same `extracting-parameters`/`extracting-dosing`/
  `extracting-observables` discipline as for a PDF table); set `source.file` = the workbook filename
  and `source.row` = the row's identifier **as given in the provided rows** (its position/label in
  `xlsx_region.rows`). Keep the existing PDF path unchanged.
- These are Layer-B phrasing edits (permitted); they do **not** touch the frozen discipline skills.
- **Provenance caveat (deferred to Stage 2):** `source.row` here is the row's position/label within the
  provided region, NOT a verified absolute openpyxl row. Stage 2 upgrades ingestion to carry true row
  numbers + sheet so the deterministic verifier can index the raw `.xlsx`. Note this inline so Stage 2
  knows to tighten it.
- **Independence note:** the two N=2 extractors each independently extract from the provided rows and
  must agree; the rows came from N=3 indexing consensus. This is weaker than an independent raw-cell
  re-read (a correlated indexing error could pass) — **that residual is exactly what Stage 2's
  deterministic `xlsx_verify` against the raw `.xlsx` closes.** Stated as a known Stage-1 limit.

### 2. Supervisor wiring + safety (`qsp-supervisor.md`)
- Stages 4/5/6 dispatch: for an XLSX region, read that region's `rows` from `index.json` and pass them
  as the `xlsx_region` block to the extractor. For PDF regions, unchanged.
- **XLSX verification (Stage 1):** XLSX candidates are verified by the **N=2 consensus fan-out +
  `unitcheck`** (dimensional plausibility), **not** the PDF-only `round-trip-verifier`. Add an explicit
  branch at Stages 3-6: PDF candidate → `round-trip-verifier`; XLSX candidate → consensus + `unitcheck`
  (the deterministic per-cell `xlsx_verify` is **Stage 2**, noted inline as pending).
- Generalize the core invariant at `:16` so it does not hard-code round-trip as the sole gate:
  "a value enters the artifact only after independent extractor consensus **and** source-appropriate
  verification (round-trip for PDF; consensus + `unitcheck` for XLSX pending the deterministic
  `xlsx_verify` in Stage 2)."
- **Close the self-fix hatches:** rewrite `:19` and `:445` to route plausibility/escalation corrections
  through the gated re-dispatch + N=2 protocol already at `:336-343`/`:498` (never "fix it silently");
  tighten `:454` to "reject the candidate and re-dispatch."

### 3. Governance (`docs/`, `tools/cleanliness_gate.py`)
- Add a `SUPERSEDED` header to `docs/supervisor-verify-policy-design.md`,
  `docs/supervisor-verify-policy-plan.md`, `docs/verify-policy-t1t2-report.md` pointing to this spec
  (they document the abandoned self-parse-CLEAN + N=3 policy).
- Add a deprecation note to `tools/cleanliness_gate.py`'s docstring (built for the abandoned self-parse
  path; not wired; do not re-wire). Leave the file (removal out of scope).

## Stage 1 scope — DEFERRED to Stage 2 (the deterministic verifier + its substrate)
- **Ingestion coordinate + sheet fix:** migrate the Stage-1a inline XLSX script (`qsp-supervisor.md:50-86`)
  to emit true 1-based openpyxl row numbers (mirror `pdf_index.py::_read_xlsx:258-261`, preserve across
  blank rows); carry the row number + sheet through the indexer partial → `merge_index_partials.py:82-95`
  (add a `sheet` key) → `index.json`, so `source.row`/sheet become verifiable coordinates.
- **`source.sheet` in `schema.py`** (additive) so a multi-sheet coordinate persists in the artifact.
- **Raw-capture:** add structured `value_raw`/`units_raw` to the parameter candidate (the discipline
  skills convert units at extraction, so canonical `value`/`units` do not match the raw cell —
  `qsp-units-discipline` SKILL.md:9/13, `extracting-parameters` SKILL.md:17-18). Resolve the in-code
  contradiction between the agent template (`parameter-extractor.md:40`, "as stated" + `units_normalized`)
  and the skills (canonical in place).
- **Harden `tools/xlsx_verify.py`:** numeric rel-tol (1%, the established convention) replacing the
  substring bug (`:59`); units-normalized match (h/hr, mL/ml, mm2/mm^2, µ/u); **name-anchor PRIMARY**
  (rows carry up to 5 numeric cells — `mmc4` — so a bare numeric match hits the wrong column); new
  claim contract carrying value+units+name; copy-then-read for share-locked files (`mmc4` raised
  PermissionError); rewrite `test_value_substring_match` + re-baseline tests on the
  `test_cleanliness_gate.py` convention (pinned venv PY, `Path(__file__).parents[2]`, no `cwd`).
- **Candidate-type scope branching:** ~half the real sheets (reaction/rule/ODE/flux: `s04,s05,mmc6,mmc7`)
  have no value/units columns; observables have no numeric value; `value:null` gap candidates assert
  absence; `mmc4` "Units" column is a cross-reference label. The verifier must branch by candidate type
  and never false-fail or vacuously pass these.
- **Wire `xlsx_verify`** into the XLSX branch, replacing consensus-only.

## Freeze / governance
- Editable here: `qsp-supervisor.md` (wiring), the three extractor prompts (Layer B), the `docs/` files,
  and `cleanliness_gate.py`'s docstring. **No** edits to frozen guardrails: discipline skills,
  `round-trip-verifier` + `verifying-by-roundtrip`, gates, `qsp_priors.yaml`,
  `model-characterizer`/`characterize_model.py`, `indexing-pdfs`. **No** `schema.py`,
  `merge_index_partials.py`, `pdf-indexer.md`, or ingestion-script change in Stage 1 (all deferred to
  Stage 2).
- This is a plugin change; the harness reward is untouched, so `gold-vs-gold == 1.0` is unaffected.

## Testing / validation
- No new deterministic tool or Python code in Stage 1 (prompt + doc edits only) → validation is
  (a) adversarial review of the whole change (freeze-respecting; zero-trust-consistent; no residual
  self-fix hatch; internally consistent N-counts and PDF/XLSX verification branches), and (b) an expert
  live `docs/<paper>` run reading the diagnostic screen: XLSX params should now show actual **extractor
  dispatches** (not self-parse), verified by consensus + `unitcheck`; the composite should hold or
  improve vs the current self-parse baseline (0.552 on Hurez), not regress.

## Risks / must-verify-live
- Does routing XLSX away from `round-trip-verifier` + relying on N=2 consensus + `unitcheck` hold the
  composite vs the self-parse baseline? (The core Stage-1 acceptance signal.)
- Are the `index.json` XLSX region rows rich enough for the extractor to produce good candidates
  (name/value/units per row), or do some regions need more context than the merged tuples carry?
- Confirm the dispatch actually reaches the extractor with the rows (the load-bearing wiring the
  supervisor previously left implicit).

See memory `tda-xlsx-verify-exploration` for the full findings and the deferred Stage-2 list.
