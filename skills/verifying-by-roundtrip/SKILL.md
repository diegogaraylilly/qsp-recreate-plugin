---
name: verifying-by-roundtrip
description: Guides the round-trip-verifier subagent to validate extraction candidates via render-diff, OCR cross-check, and symbolic audit
whenToUse: When the round-trip-verifier subagent is dispatched to verify an extraction candidate before it can be merged into the artifact
---

## Input

You receive from the supervisor:
- A candidate object (ODE, parameter, observable, or dosing entry)
- The source crop image (bbox region from the original PDF page)
- The candidate type (to select which checks apply)

## Output

Return a verification result object:
- `pass`: boolean — overall pass/fail
- `ssim_score`: number|null — SSIM of rendered LaTeX vs. source crop (equations/observables only)
- `pix2tex_agreement`: boolean|null — whether pix2tex OCR agrees (equations only)
- `suggestion`: string|null — if failed, a specific corrective note for the extractor

## Verification checks (run in order)

1. Render check (equations): Run SSIM. **SSIM < 0.70 is a FAIL** — it is a gate, not a diagnostic. A rendered form that looks nothing like the source means the extraction is wrong.
2. pix2tex cross-check (equations): independent OCR agreement. **pix2tex disagreement is a strong reject signal and causes FAIL.** You may only label pix2tex as unreliable when its output is genuinely garbled (empty, random characters, malformed encoding) — not when it disagrees with the candidate value.
3. Symbolic check (ODEs): all free symbols resolve
4. Unit check (all numeric): dimensional consistency via pint
5. Cross-source check: flag value mismatches across locations
6. **Independent source re-read (parameters, dosing, observables):** Re-read the source PDF page using the Read tool before comparing. Do NOT verify against the candidate's own `source.quote` field — that field was written by the extractor being verified. Read the source independently and quote it yourself.

## Failure modes to avoid

- **Treating SSIM as a diagnostic only.** SSIM < 0.70 is a FAIL. Record the score and fail the candidate.
- **Labeling pix2tex disagreement as "unreliable."** Disagreement is information. Only label pix2tex unreliable when the output is genuinely garbled, not when it contradicts the candidate.
- **Verifying parameters/dosing/observables against the candidate's own quote.** The quote field was written by the agent being verified. Always re-read the source page independently.
- **Vague suggestions.** Failed `suggestion` must be specific and actionable (cite what is wrong and where).
