# Equation Extraction Procedure

## Step-by-step

### Step 0: Extract verbatim quotes FIRST (mandatory — do not skip)

Before doing anything else, copy the raw text exactly as it appears in the source for every equation you are about to process. This grounds all subsequent work in the actual document and prevents training-memory contamination.

```
VERBATIM_QUOTES:
- "[equation block text exactly as parsed, including LaTeX]" [file, page, equation id]
- ...
```

**Rule: every term in your final `rhs` field must trace to one of these quotes. If you cannot find a supporting quote for a term, do NOT include it — register a gap instead.**

---

1. **Identify ODE boundaries.** An ODE is any expression of the form `dX/dt = ...` or `X' = ...`. A single equation block may contain multiple coupled ODEs.

2. **Extract LaTeX verbatim.** Copy the LaTeX exactly as Marker/pymupdf parsed it. Do not normalize at this stage.

3. **Parse state variable.** The left-hand side `dX/dt` gives you the state name `X`. Map it to a clean identifier (e.g., `A_central`, `R_free`). Use the surrounding text to resolve ambiguous notation.

4. **Parse RHS to mrgsolve syntax.** Convert LaTeX RHS to a string evaluable in C++/mrgsolve:
   - Fractions: `\frac{a}{b}` → `a/b` (with parentheses where needed)
   - Superscripts: `x^n` → `pow(x, n)`
   - Greek letters: use the spelled-out name as the parameter (e.g., `\lambda` → `lambda_` or the paper's named alias)
   - Subscripts: `k_{el}` → `k_el`

5. **Identify all free symbols.** List every symbol in the RHS. Classify each as state or parameter. If a symbol is not yet in the artifact, flag it for the supervisor.

6. **Cross-reference with text.** If the surrounding paragraph defines a parameter (e.g., "where k_el is the elimination rate constant"), note this for the parameter-extractor.

## Normalization rules for LaTeX

- Preserve the author's notation in `latex` field.
- In `rhs` field, use underscores for subscripts: `V_c` not `V_{central}` (unless the paper uses the long form).
- Never introduce new symbols not present in the paper.

## Coupled system handling

When equations form a coupled system (e.g., a two-compartment model), extract ALL simultaneously:
- Return them as an array of ODE objects.
- Cross-check that state variables referenced in one ODE's RHS appear as the `state` of another ODE in the system.
