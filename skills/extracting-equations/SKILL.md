---
name: extracting-equations
description: Guides the equation-extractor subagent to produce ODE state/rhs/latex candidates from equation crops
whenToUse: When the equation-extractor subagent is dispatched to extract one ODE block from a page region
---

## Input

You receive from the supervisor:
- One equation crop (bbox coordinates + page reference from index.json)
- Surrounding text (±1 paragraph) for context on state variable names

## Output

Return one or more ODE candidate objects matching the `ode[]` schema:
- `state`: string — the state variable name (must match a `states[].name`)
- `rhs`: string — the right-hand side expression (Python/mrgsolve syntax, fully parenthesized)
- `latex`: string — the LaTeX representation as it appears in the paper
- `source`: object — `{file, page, equation}` locator

Apply `qsp-units-discipline` and `qsp-provenance-discipline` to every candidate.

## Critical: Extract the IMPLEMENTABLE ODE, not the paper's general form

The paper may write a general ODE including all possible terms (e.g. `dC/dt = In(t) - k_el*C - ...`). The implementation must reflect the **specific scenario being modelled**, not the general case.

Rules:
1. **Identify and note scenario-specific assumptions.** For each input or forcing term (`In(t)`, `dose_rate`, `F(t)`, etc.), state the scenario value explicitly in `notes`:
   - IV bolus: `In(t) = 0` after t=0 (dose enters as IC, not continuous infusion)
   - SC dosing: `In(t) = ka * depot` (non-zero, include it)
   - Zero-order infusion: `In(t) = R0` (constant, include it)
2. **Do not carry zero terms into the `rhs` field only when the paper explicitly states or the ODE source clearly shows the term is zero for the modelled scenario.** Do not omit a term based on your judgment of what the scenario implies — if the source equation includes the term and the paper does not explicitly exclude it for this scenario, include it. When in doubt, include the term and annotate it rather than dropping it.
3. **Annotate omissions.** When a term is omitted because the source explicitly shows it is zero for the scenario, write `notes: "In(t) omitted: IV-bolus scenario (zero after t=0)"`. The supervisor uses this annotation if the scenario ever changes.



Every compound expression MUST be explicitly parenthesized. No ambiguity allowed:
- `(CL / V) * A` not `CL/V * A`
- `(Emax * C) / (EC50 + C)` for Emax terms
- `(Imax * pow(C, Hill)) / (pow(IC50, Hill) + pow(C, Hill))` for Hill terms
- `ln(1 + kn * (X + Y))` — arguments fully wrapped

See `details/extraction-procedure.md` for the full procedure and examples.

## Failure modes to avoid

- **Ambiguous precedence.** `a/b * c` is unclear — write `(a/b) * c` or `a / (b * c)`.
- **Inventing subscripts.** Use exactly the notation in the paper.
- **Splitting coupled ODEs.** Return ALL ODEs from a coupled system together.
- **Dropping negative signs.** Double-check sign on decay/elimination terms.
