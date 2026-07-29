# Verification Procedure

## General approach (all phases)

1. Load the artifact being reviewed
2. Load ALL source documents (PDFs via pymupdf, DOCX via python-docx)
3. **Run the CoVe pre-pass** (see below) before the phase-specific checklist
4. Work through the phase-specific checklist
5. For each item: compare artifact value vs. source value
6. Classify discrepancies as critical or minor
7. Return structured report

## CoVe pre-pass (Chain-of-Verification — run before any other check)

This pass prevents anchoring: the reviewer who sees both artifact and source simultaneously tends to accept artifact values that are close enough. CoVe breaks that by requiring independent answers before comparison.

For each parameter in `params[]` and each ODE in `ode[]`:

1. **Generate a verification question from the artifact alone.** Example:
   - Param: `koff_IFNb = 180.0 1/h` → question: "What is the value of koff_IFNb in the source?"
   - ODE: `dIFNa/dt = kin_IFNa * IC - kout_IFNa * IFNa - ...` → question: "What terms appear in the IFNa ODE?"

2. **Close the artifact.** Answer each question by reading ONLY the source document. Do not look at the artifact value while answering.

3. **Record your independent answer.** E.g. "koff_IFNb: found in Table S2 row 14 — value is 180 1/h" or "koff_IFNb: not directly tabulated, derived as kon*KD = 0.2 * 900 = 180 1/h."

4. **Compare against artifact.** If your independent answer matches → mark verified. If it disagrees → add to critical findings.

**Apply this pre-pass to ALL parameters, ALL ODE terms, ALL dosing entries, and ALL observable expressions, regardless of confidence level.** Claude's confidence rating cannot gate Claude's own verification — the model that made an extraction error also assigned the confidence level. There is no exemption for high-confidence items, and no exemption for dosing or observables.

---

## Phase 1: Extraction verification

### Parameters (check ALL)

For each parameter in `params[]`:
1. Find the value in the source table (Table S2 or equivalent)
2. Verify the numeric value matches (after unit conversion if applicable)
3. Verify units are in canonical form (1/h not 1/d, L not mL)
4. If rate constant: confirm conversion from paper units to artifact units (÷24 for day→hour)
5. If transfer rate (k12/k21): cross-reference against the ODE that uses it:
   - In `dCentral/dt`: the term `-k_out * Central` uses the central→peripheral rate (k12)
   - In `dCentral/dt`: the term `+k_in * Peripheral` uses the peripheral→central rate (k21)
   - Do NOT trust table descriptions — they are frequently inconsistent with the equations

### ODEs (check ALL)

For each ODE in `ode[]`:

**Step-level audit (do all four steps — catching where in the chain the error originated):**

1. **Boundary identification:** Was the correct equation block identified? Check that the page and equation id in `source` point to an expression that is actually `dX/dt = ...`, not a subsidiary definition or algebraic constraint.
2. **LaTeX transcription:** Does `latex` match the verbatim text at that source location, character for character? A difference here means the extractor mis-read the OCR output.
3. **RHS conversion:** Does `rhs` faithfully represent every term in `latex`? Check:
   - Fractions: `\frac{a}{b}` became `(a)/(b)` with parentheses
   - Superscripts: `x^n` became `pow(x, n)`
   - Signs: no flipped negative on elimination or export terms
4. **Symbol resolution:** Every symbol in `rhs` must resolve to a known state or parameter. If a symbol appears in `rhs` but is not in `states[]` or `params[]`, that is a critical finding.

Then the structural content check:
- Every addition/subtraction term present?
- Signs correct (production positive, elimination negative)?
- Parenthesization matches paper's fraction structure?

### States

For each state in `states[]`:
1. Verify initial condition:
   - PK states (drug compartments): should be 0 (no drug before dosing)
   - Biological states (endogenous): should be at steady-state baseline OR flagged as a gap with a derivation equation reference
   - If IC = 0 for a biological state, flag as critical unless the gap register explains it

### Observables

For each observable in `observables[]`:
1. Verify the formula is dimensionally correct
2. Check conversion factors:
   - nmol to pg/mL: multiply by MW(kDa) * 1000 / Vc(L) → pg/mL
   - nmol to ug/mL: multiply by MW(kDa) / Vc(L) → ug/mL (NOT ug/L)
   - nmol/L to nM: they are the same (1 nmol/L = 1 nM)
3. Check that units label matches what the formula actually produces

### Dosing

For each dosing entry:
1. Route must match compartment:
   - IV bolus → `*_central` compartment
   - SC injection → `*_depo` compartment
   - PO → `*_depot` or `*_gut` compartment
2. Check if unit conversion is documented (mg→nmol for mAbs: dose_nmol = dose_mg / MW_kDa * 1e6)
3. Bioavailability: if Fbio < 1, note how it's applied (scales dose entering depot)

## Phase 2: Digitization verification

1. For each classified figure: does the classification match the figure content?
2. For digitized figures: are axis ranges physiologically plausible?
3. Spot-check 2-3 data points against the actual figure

## Phase 2: mrgsolve verification

1. Every ODE in artifact → corresponding equation in .cpp
2. Every parameter value in artifact → correct `$PARAM` block value
3. Simulation at t=0 produces correct initial conditions
4. Steady-state (pre-dose) values are physiologically meaningful

## Parameter bounds and output constraints

Only when present — both sections are optional in the schema.

1. Parameter bounds match paper-stated ranges
2. Output constraints match paper
