# Verification Pipeline — Full Procedure

## Overview

The round-trip verifier runs up to 5 checks depending on candidate type. Any single check failure means `pass: false`.

## Check 1: Render check (equations and observables)

**Applies to:** `ode[]` and `observables[]` candidates that have a `latex` field.

**Procedure:**
1. Call `tools/render_latex.py` with the candidate's `latex` string → produces a PNG.
2. Call `tools/ssim_diff.py` with the rendered PNG and the source crop image → returns SSIM score.
3. **Threshold:** SSIM ≥ 0.85 passes. Below 0.85 = fail.

**Common causes of low SSIM:**
- Missing terms (sign errors, dropped variables)
- Wrong subscript/superscript structure
- Different fraction layout (inline vs. display)

## Check 2: pix2tex cross-check (equations only)

**Applies to:** `ode[]` candidates.

**Procedure:**
1. Call `tools/pix2tex_check.py` with the source crop image → returns LaTeX string from OCR.
2. Normalize both LaTeX strings (strip whitespace, expand `\frac` to parenthesized form).
3. If SymPy can parse both: compare symbolic equality (`sympy.simplify(a - b) == 0`).
4. If SymPy cannot parse: fall back to normalized string comparison.
5. **Agreement** = symbolic equality OR normalized string match within minor formatting differences.

**On disagreement:**
- Include both the candidate LaTeX and pix2tex LaTeX in the `suggestion` field.
- Indicate which specific terms differ.

## Check 3: Symbolic free-symbol audit (ODEs)

**Applies to:** `ode[]` candidates.

**Procedure:**
1. Call `tools/symcheck.py` with the candidate's `rhs` expression and the current lists of `states[].name` + `params[].name`.
2. The tool parses `rhs` via SymPy and returns the set of free symbols.
3. Every free symbol must appear in either the states list or params list.
4. **Unresolved symbols** = fail. Report each unresolved symbol in `suggestion`.

## Check 4: Unit/dimensional check (all numeric)

**Applies to:** `ode[]`, `params[]`, `observables[]`, `dosing[]` — any candidate with units.

**Procedure:**
1. Call `tools/unitcheck.py` with the candidate and the current artifact context.
2. For ODEs: verify that `units(state) / h` equals the units of the RHS when all params are substituted.
3. For observables: verify that the expression's resulting units match the stated `units` field.
4. For params/dosing: verify internal consistency (e.g., CL in L/h, not L/min if time is hours).
5. **Mismatch** = fail. Report the expected vs. actual units in `suggestion`.

## Check 5: Cross-source consistency

**Applies to:** Any candidate whose value also appears elsewhere in the PDFs.

**Procedure:**
1. The supervisor flags if the same parameter/value was extracted from multiple locations.
2. Compare values: if they differ by more than rounding (>1% relative difference), flag as inconsistency.
3. **Inconsistency** = fail with escalation trigger (this is one of the 3 user-interrupt conditions).

## Constructing the `suggestion` field

When `pass: false`, the suggestion must be:
- **Specific:** "The RHS is missing a `-k_deg * R` term visible at the end of the source equation"
- **Actionable:** Tell the extractor exactly what to look for or fix
- **Evidence-based:** Reference what the verifier observed (SSIM score, pix2tex output, unresolved symbol name)

Bad suggestions (never do this):
- "Try again" (too vague)
- "Something looks wrong" (not actionable)
- "Check the equation" (not specific)

## Result object structure

```json
{
  "pass": false,
  "ssim_score": 0.72,
  "pix2tex_agreement": false,
  "suggestion": "The candidate LaTeX shows 'k_a * A_d' but pix2tex reads 'k_a * A_depot' and the source crop shows a subscript 'depot' not 'd'. Additionally, SSIM is 0.72 (below 0.85 threshold), likely due to this naming discrepancy in the rendered output."
}
```
