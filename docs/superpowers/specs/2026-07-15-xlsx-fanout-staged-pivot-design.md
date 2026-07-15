# XLSX fan-out staged pivot — design (Stage 1: make the fan-out work + safe pivot)

**Date:** 2026-07-15
**Status:** DESIGN for expert review. Grounded by a 9-agent plugin exploration (session task outputs
`wivkbjis1.output` + `wnxn83bky.output`; verdict `holds_with_changes`). This is **Stage 1** of a
two-stage plan; **Stage 2 (the deterministic `xlsx_verify`) is explicitly DEFERRED** and specced later.

## Why this exists (what exploration found)

The `qsp-supervisor` was observed self-parsing clean XLSX into the artifact unverified — a zero-trust
violation. The intended fix is the N=2 fan-out pivot (already partly landed in `qsp-supervisor.md`:
extraction is N=2/lazy-3rd; indexing + characterization stay N=3). But the exploration revealed the
XLSX fan-out **cannot actually work today**, which is almost certainly *why* self-parse happened:

- **The XLSX fan-out input is undefined.** Stage 4 says "dispatch one extractor per table from
  `index.json`" but the extractor's Input contract is PDF-only (`pdf_file/page_num/bbox`,
  `parameter-extractor.md:13-19`); `xlsx_json` is deleted at Stage 1c *before* Stages 4-6
  (`qsp-supervisor.md:181`); and `Read` cannot parse binary `.xlsx` (`qsp-supervisor.md:45`). So an
  extractor dispatched over an XLSX table has no defined source to read. Self-parse was the only path
  with the data.
- **XLSX candidates are routed to a verifier that cannot check them.** Stages 3-6 dispatch the
  `round-trip-verifier` for every candidate (`:255/:280/:288`), but that agent is PDF-only
  (`round-trip-verifier.md:15-18`, "re-read the source PDF page"). An XLSX candidate has no page.
- **The live ingestion drops the coordinate.** The inline Stage-1a openpyxl script
  (`qsp-supervisor.md:67-70`) drops empty rows and emits **no** row number, so the extractor's
  contract to "copy the Excel row number" (`parameter-extractor.md:67`) is unsatisfiable and
  `source.row` is model-improvised. (`tools/pdf_index.py::_read_xlsx:258-261` is the only code that
  emits true row numbers, and it is never invoked.)
- **Two residual self-fix hatches survive**, contradicting the gated Stage-7 Step-5 protocol:
  `qsp-supervisor.md:19` ("re-read the source row ... fix it silently") and `:445` ("fix the
  extraction error silently"); plus a loose `:454` ("fix the merge").
- **Stale docs describe the opposite policy.** `docs/supervisor-verify-policy-{design,plan}.md` +
  `docs/verify-policy-t1t2-report.md` specify a *self-parse-CLEAN + N=3* design; `cleanliness_gate.py`
  was built for it and is now dead. A future contributor could re-enable self-parse from them.

**Reframe:** the real lever is making the XLSX fan-out work end-to-end (readable input + trustworthy
coordinate), then verifying it. Stage 1 does the plumbing + safety; Stage 2 adds the deterministic
per-cell verifier on the now-working substrate.

## Stage 1 scope — IN

### 1. Ingestion coordinate + sheet fix (`qsp-supervisor.md` Stage 1a inline script; `tools/merge_index_partials.py`)
- Rewrite the inline Stage-1a XLSX pre-extraction so each emitted row carries its **true 1-based
  openpyxl row number**, preserved across dropped blank rows — mirroring `pdf_index.py::_read_xlsx`
  (`enumerate(ws.iter_rows(...), start=1)`, keep the index even when skipping blank rows). Record the
  **sheet name** alongside each region (it already writes `'sheet': sheet` into the `xlsx_json`
  object at `:74`; carry it forward).
- `merge_index_partials.py` rows-branch (`:82-95`) must **retain the sheet** per XLSX region (add a
  `sheet` key) so the supervisor knows which sheet a region came from at dispatch time. (This tool is
  not a frozen guardrail.)
- Result: `index.json` XLSX regions carry `[true_row, name, value, units, ...]` rows **and** the sheet.

### 2. Extractor XLSX input path (Layer-B extractor prompts: `parameter-extractor.md`, `dosing-extractor.md`, `observable-extractor.md`)
- Add an explicit XLSX input to each extractor's Input contract: an `xlsx_region` block =
  `{ file, sheet, rows: [[row_number, cell, cell, ...], ...] }` (the row-numbered rows from
  `index.json`).
- Instruct the extractor: for an XLSX source, extract candidates **from the provided
  `xlsx_region.rows`**, and set `source.file` = the workbook filename, `source.row` = the row_number
  copied verbatim from the provided row (never counted). Keep the existing PDF path unchanged.
- These are Layer-B phrasing edits (permitted); they do **not** touch the frozen discipline skills.
- Independence note: the two N=2 extractors each independently extract from the provided rows and must
  agree; indexing that produced the rows was N=3 consensus. This is weaker than an independent raw-cell
  re-read (a correlated indexing error could pass) — **that residual is exactly what Stage 2's
  deterministic `xlsx_verify` against the raw `.xlsx` closes.** Stated here as a known Stage-1 limit.

### 3. Supervisor wiring + safety (`qsp-supervisor.md`)
- Stages 4/5/6 dispatch: for an XLSX region, pass the `xlsx_region` block (file, sheet, row-numbered
  rows) to the extractor. For PDF regions, unchanged.
- **XLSX verification (Stage 1):** XLSX candidates are verified by the **N=2 consensus fan-out +
  `unitcheck`** (dimensional plausibility), **not** the PDF-only `round-trip-verifier`. Add an explicit
  branch: PDF candidate → `round-trip-verifier`; XLSX candidate → consensus + `unitcheck` (the
  deterministic per-cell `xlsx_verify` is **Stage 2**, noted inline as pending).
- Generalize the core invariant at `:16` so it does not hard-code round-trip as the sole gate:
  "a value enters the artifact only after independent extractor consensus **and** source-appropriate
  verification (round-trip for PDF; consensus + `unitcheck` for XLSX pending the deterministic
  `xlsx_verify` in Stage 2)."
- **Close the self-fix hatches:** rewrite `:19` and `:445` to route plausibility/escalation
  corrections through the gated re-dispatch + N=2 protocol already at `:336-343`/`:498` (never
  "fix it silently"); tighten `:454` to "reject the candidate and re-dispatch."

### 4. Governance (`docs/`)
- Add a `SUPERSEDED` header to `docs/supervisor-verify-policy-design.md`,
  `docs/supervisor-verify-policy-plan.md`, `docs/verify-policy-t1t2-report.md` pointing to this spec
  (they document the abandoned self-parse-CLEAN + N=3 policy).
- Note `tools/cleanliness_gate.py` is now dead code (built for the abandoned self-parse path); leave
  the file but add a deprecation note in its docstring so it is not re-wired. (Removal is out of scope.)

## Stage 1 scope — DEFERRED to Stage 2 (the deterministic verifier)
- **Raw-capture:** add structured `value_raw`/`units_raw` to the parameter candidate (the discipline
  skills convert units at extraction, so the canonical `value`/`units` do not match the raw cell —
  `qsp-units-discipline` SKILL.md:9/13, `extracting-parameters` SKILL.md:17-18). Resolve the in-code
  contradiction between the agent template (`parameter-extractor.md:40`, "as stated" + `units_normalized`)
  and the skills (canonical in place).
- **`source.sheet` in `schema.py`** (additive) if the verifier needs it persisted in the artifact.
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
- Editable here: `qsp-supervisor.md` (wiring), the three extractor prompts (Layer B),
  `merge_index_partials.py` (utility, not a guardrail), the `docs/` files. **No** edits to frozen
  guardrails: discipline skills, `round-trip-verifier` + `verifying-by-roundtrip`, gates,
  `qsp_priors.yaml`, `model-characterizer`/`characterize_model.py`, `indexing-pdfs`. No `schema.py`
  change in Stage 1.
- This is a plugin change; the harness reward is untouched, so `gold-vs-gold == 1.0` is unaffected.

## Testing / validation
- No new deterministic tool in Stage 1 → validation is (a) adversarial review of the whole change
  (freeze-respecting, zero-trust-consistent, internally consistent N-counts), and (b) an expert live
  `docs/<paper>` run reading the diagnostic screen: XLSX params should now show actual **extractor
  dispatches** (not self-parse), verified by consensus + `unitcheck`; the composite should hold or
  improve vs the current self-parse baseline (0.552 on Hurez), not regress.

## Risks / must-verify-live (carried from exploration)
- Does the live extractor, given `xlsx_region.rows`, produce candidates that cite the true row number?
  (Coordinate honesty — provenance only in Stage 1; load-bearing in Stage 2.)
- Does routing XLSX away from `round-trip-verifier` + relying on consensus + `unitcheck` hold the
  composite vs the self-parse baseline? (The core Stage-1 acceptance signal.)
- Multi-sheet workbooks: confirm the sheet survives merge and the correct region→sheet mapping reaches
  the extractor dispatch.
- Which `xlsx_verify.py`/plugin copy the AgentBackend actually runs (plugin `tools/` vs per-rollout
  genome copy) — relevant to Stage 2, noted now.

See memory `tda-xlsx-verify-exploration` for the full findings and the deferred Stage-2 list.
