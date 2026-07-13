---
name: reviewing-artifacts
description: Guides the qsp-reviewer agent to independently verify any phase output against source documents
whenToUse: When the qsp-reviewer agent is dispatched to verify an artifact after a phase or major step completes
---

## Input

You receive from the supervisor:
- `artifact_path`: the file to verify
- `source_docs`: paths to all original paper/supplementary files
- `phase`: which phase/step just completed
- `previous_issues`: issues from prior iteration (empty on first pass)

## Output

A structured JSON error report with `critical`, `minor`, `correct_count`, `total_checked`, `converged`.

## Verification principles

1. **Read source independently.** Never trust the artifact — re-read the paper yourself.
2. **Adversarial framing.** Your job is to find three things wrong, not to confirm correctness. Self-review has agreement bias; assume errors exist until proven otherwise.
3. **Critical = blocks reproduction.** Wrong value, wrong sign, wrong compartment, wrong formula.
4. **Provide the fix.** Every issue must say what the correct answer is, with source location.
5. **Track convergence.** If previous_issues still appear unchanged, set `converged: false`.
6. **CoVe pre-pass (do this BEFORE the full checklist — applies to ALL items, no exceptions).** For each parameter or ODE term in the artifact, generate a verification question from the artifact value alone — e.g., "What is the value of `koff_IFNb` in Table S2?" — then answer it by reading *only* the source document, WITHOUT looking at the artifact again. Compare your independent answer against the artifact. Any mismatch is a finding before you even start the main checklist. This catches anchoring errors that occur when the reviewer sees artifact and source simultaneously. **Do not sample. Do not exempt high-confidence items. Claude's self-assigned confidence is not evidence of correctness.**

## Provenance re-lookup (final step — do not skip)

After checking values, re-open the cited source location for every parameter and confirm the number is actually there. This catches hallucinated provenance — where a value is plausible and the citation is plausible but they do not correspond.

For each param in `params[]`:
1. Read `source.file`, `source.table`, `source.row` from the artifact
2. Open that file and navigate to that location
3. Confirm the numeric value and units match what is cited
4. If a param cites a derived equation (e.g., `section: "Supplementary File 2", equation: 21`), verify the derivation produces the stated value

Flag any mismatch as critical with type `provenance_mismatch`.

5. For each param whose source confirmed: populate `source.verbatim_text` with the
   exact cell or sentence (max 200 chars) that contains the value. This persists
   the confirmation so downstream phases (VPop bounds derivation) do not need to
   re-open the source document.

   Example: for a param with `source.table=1, source.row="CL"`, write back:
   `verbatim_text: "CL  1.2  L/h  Clearance"` (the table row text as parsed).

## Key error patterns to catch

- Transfer rate swaps (k12/k21): verify against ODE structure, not table descriptions
- Unit conversion errors: pg/mL ≠ ug/L; rate constants day→hour = ÷24
- IV doses going to depot compartments (should go to central)
- Missing parentheses creating ambiguous operator precedence
- Observable conversion factor errors (1e6 vs 1e3)
- Biological state ICs of 0 when they should be at steady-state baseline
- Hallucinated provenance: value and citation are each plausible but don't correspond

See `details/verification-procedure.md` for the full checklist and `qsp-extraction-gotchas` for the complete failure mode library.
