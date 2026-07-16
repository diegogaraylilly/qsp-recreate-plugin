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



## Critical: Completeness — every non-state symbol in the rhs is a required param

When you list the free symbols of an rhs (step 5 of the procedure), every symbol that is
NOT one of the system's states is a **parameter that must be defined** — you may not drop
the term that uses it and you may not leave the symbol dangling. Flag each such symbol to
the supervisor / parameter-extractor as a required param. Watch specifically for:

- **(a) Compartment volumes used as divisors** — a `1/<Name>` factor or a `[<Name>]`
  bracket (e.g. `1/[Lymph Node]`). The volume is a param: keep the divisor in the rhs and
  record the volume symbol as a required param. Note that a bracketed divisor canonicalizes
  to a single underscore-joined token — `1/[Lymph Node]` becomes the symbol `Lymph_Node` —
  and the param that resolves it must be named for that canonical token (the parameter-extractor
  handles the naming; see its rule (a)).
- **(b) Non-state scalar constants** — master switches (`Activation_LN_master`,
  `IFN_prod_master`), therapy on/off switches, steroid terms (`Steroid_*`), inhibition /
  multiplier factors, and Hill terms (`Emax`, `EC50`, `Imax`, `IC50`). Each is a param.

These are sourced from the paper's parameter / compartment reference sheet at their stated
reference values (the parameter-extractor does the sourcing; never invent a value). Dropping
such a term, or silently treating its symbol as noise, makes the ODE non-implementable. This
is a completeness obligation, not a license to fabricate: a symbol an equation references must
be resolved — but ONLY by re-extraction from source, or, if the source genuinely does not
define it, by escalation to the user as a documented gap (supervisor trigger 2) per
`qsp-gap-handling`. Never define it with an invented or "placeholder" value the source does
not state.

## Critical: Parenthesization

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
