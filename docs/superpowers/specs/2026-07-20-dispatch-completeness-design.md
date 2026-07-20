# Design: Dispatch-Completeness Gate

- **Date:** 2026-07-20
- **Status:** Design — approved, pending spec review
- **Scope:** `qsp-recreate-plugin` (Phase-1 extraction). Pure addition.

## 1. Problem

A whole extractor class can silently produce nothing, and the pipeline finalizes anyway with that section empty.

Evidence from two identical Hurez runs:

| run | dosing-extractor dispatches | `dosing[]` | composite |
|-----|-----------------------------|-----------|-----------|
| 2026-07-16 (135403) | 0 | 0 | 0.064 |
| 2026-07-20 (094900) | 1 | 8 | 0.734 |

Same paper, same plugin. The supervisor's dispatch is stochastic: one run skipped the dosing-extractor entirely, scored `dosing = 0.0`, and nothing flagged it. The doses are plainly in the source ("150 mg", "300 mg", SC/IV). So `dosing = 0` here is not "the paper has no dosing" — it is a silent dispatch miss.

Nothing today catches this. The supervisor's own Stage-2 dispatch plan is prose it can skip, and there is no check that an expected class actually produced output.

## 2. Goals / Non-goals

**Goals**
- Catch the case where an extractor-owned section is empty but the source clearly contains that class's content. Turn a silent `0` into a blocking, re-dispatchable failure.
- Be general to any paper and any text-bearing format (PDF/DOCX/XLSX). No paper-specific values.
- Never false-fail a paper that genuinely lacks the class (e.g. a pure PD model with no dosing).

**Non-goals (explicit)**
- **Figure-only / scanned dosing.** The gate reads *text*. If dosing appears only in a figure/image, or in a scanned PDF with no text layer, the gate cannot see it and will not fire. This is the plugin's known figure-reading limit; out of scope here.
- Rewriting the supervisor's dispatch logic to be deterministic. This is a safety net that forces a re-dispatch, not an orchestration rewrite.
- The `gates = 0.0` / unresolved-symbols problem. Separate lever, separate work.
- Covering observables/params/equations in v1. The config makes them addable later; dosing is the demonstrated gap and always non-empty for the others in practice.

## 3. Why scan the raw inputs, not `index.json`

The index is unreliable as a signal source. On the two runs above, `index.json` was 197 KB (rich, full dosing signal) vs 3 KB (no dosing signal) — for the same paper. So "no dosing signal in the index" cannot be trusted to mean "no dosing in the source," which is exactly the judgment the gate must make when a section is empty. The raw input documents are constant across runs, so the gate scans those.

## 4. Design

A new deterministic, pure-Python tool, plus one wiring call in the supervisor. Pure addition — reward, gold, and existing gates are untouched.

### 4.1 The rule

For each covered class (v1: `dosing`):

1. If the artifact's section is **non-empty** → pass. (Nothing to check.)
2. If the section is **empty**, scan the raw source text for that class's signal:
   - **pass** if the signal is below threshold — the class is legitimately absent.
   - **FAIL** if the signal meets threshold — the source has the content but nothing was extracted.

### 4.2 Dosing signal (generic, not Hurez values)

Config table entry for `dosing`:
- `section`: `dosing`
- signal groups (case-insensitive regex over raw source text):
  - `amount`: a number followed by a dose unit — `\d+(\.\d+)?\s*(mg/kg|(mg|µg|μg|ug|mcg|nmol|IU|mU)(?!\s*/))`. The negative lookahead excludes concentration denominators (`mg/L`, `mg/mL`, `mg/dL`, `mg/m2`) so a pure-PD paper reporting biomarker concentrations doesn't false-fail, while `mg/kg` body-weight dosing is still matched.
  - `route`: `\b(SC|IV|PO|IM|subcutaneous|intravenous|intramuscular|oral)\b`
  - `schedule`: `\bQ\d?W\b|\bQD\b|\bBID\b|\bTID\b|\bq\d+h?\b|once[- ]weekly|every \d+ (?:week|day|hour)s?`
  - `keyword`: `administered|infusion|bolus|loading dose|maintenance dose|dosing regimen|dose (?:group|level|arm)`
- **threshold:** `amount` present (≥1) AND at least one of {route, schedule, keyword}. Requiring a real dose amount plus corroboration avoids false-failing on a stray "oral" or "SC."

On the failed Hurez run this fires (amount ✓ + route ✓); on a pure-PD paper with no dose amounts it does not.

### 4.3 Source text extraction (format-general)

The gate reads every input file under the inputs directory and extracts text by format, reusing the plugin's existing extractors:
- PDF → fitz (pymupdf)
- DOCX → python-docx (paragraphs + table cells)
- XLSX → openpyxl (cell values)

Extraction failure on one file is non-fatal: skip it, note it, continue. If *no* input text could be read at all, the gate reports `indeterminate` (exit 2) rather than a false pass.

### 4.4 Tool contract

`tools/dispatch_completeness.py`:

```
python tools/dispatch_completeness.py --artifact <artifact.yaml> --inputs-dir <dir> [--json]
```
- Exit 0: all covered classes complete (or legitimately empty).
- Exit 1: one or more classes are empty despite source signal. Prints one line per failing class with the signal evidence.
- Exit 2: could not read any source text (indeterminate — do not treat as pass).
- `--json`: `{ok, failures: [{class, section, signal: {...}}], indeterminate}`.

Importable core: `scan_signals(text, config) -> dict`, `check_completeness(artifact, inputs_dir) -> dict`.

### 4.5 Wiring + re-dispatch loop

The supervisor runs the gate in Stage 7, after extraction and before final validation:

```bash
python tools/dispatch_completeness.py --artifact {output_dir}/model_artifact.yaml --inputs-dir {docs_path}
```

On exit 1, for each named missing class: dispatch that extractor through the normal fan-out (the same protocol used elsewhere), merge, then re-run the gate. **Bounded:** at most one re-dispatch attempt per class. If the class is still empty after a genuine re-dispatch and the signal persists, record a gap (escalation: "source shows <class> but none extracted") and surface it to the user. This mirrors the Stage-7 loop-closure define-or-escalate pattern and cannot loop forever.

## 5. Testing (TDD)

Unit (synthetic artifact + synthetic source text):
- dosing empty + source `"300 mg Q2W SC"` → FAIL
- dosing empty + source with no dose amounts (pure-PD text) → PASS (no false fail)
- dosing empty + source with only `"oral"` (route, no amount) → PASS (below threshold)
- dosing non-empty → PASS regardless of signal

Format coverage: signal detected from a `.docx` and an `.xlsx` fixture, not just PDF (proves format-general extraction).

Regression / integration:
- **Gold-survival:** run on the Hurez gold (`dosing = 8`) → PASS (never fail a good artifact).
- Validate on the two real runs: `135403` (dosing=0, raw PDF has doses) → FAIL; `094900` (dosing=8) → PASS. Uses each run's staged `inputs/hurez/`.

## 6. Risks & mitigations

- **Figure-only dosing** → false pass. Documented non-goal; the gate is a text-signal net, not a figure reader.
- **False fail** (source mentions a dose in passing, no real dosing model) → mitigated by requiring an amount plus corroboration, and by quarantine-to-gap-and-escalate after one bounded re-dispatch rather than an infinite block.
- **Extraction dependency** (fitz/openpyxl/python-docx) → already plugin dependencies; per-file failures degrade gracefully.

## 7. Generality note

The signals are generic pharmacology vocabulary; the rule is source-grounded, so a paper with no dosing passes and a paper with text dosing is checked, on any of the three formats. The only papers it cannot help are those whose dosing is exclusively in a figure or a scanned image — the same class the rest of the pipeline needs a human/vision for.
