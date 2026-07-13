# PK Pressure Tests — Implementation Procedures

## Test 1: Figure overlay

**Prerequisite:** Before running this test, identify which digitized figures correspond to PK
concentration-time data. If PK figures have not been digitized yet, ask the user to digitize them
now (provide the figure label, dosing regimen shown, and WebPlotDigitizer instructions). The PK
gate CANNOT proceed without quantitative digitized data — do not attempt visual comparison.

Simulate the PK sub-model at the paper's dosing regimens using the paper's published parameters.
Compare the simulated Cp(t) against the digitized PK data points quantitatively.

**PASS criteria:** The simulated curve falls within the paper's stated SD or CI band at all
digitized time points. Specifically:
- If paper reports mean ± SD: simulated value at each time point must be within ±1 SD of digitized mean
- If paper reports median + 90% CI: simulated value must fall within the CI bounds
- If paper reports individual profiles (no variability): simulated value must be within ±10% of
  each digitized point (accounts for digitization imprecision)

**Common failure causes:**
- Unit mismatch (L/day extracted as L/h)
- Wrong compartment assignment (k12/k21 swapped)
- Missing bioavailability factor for SC/IM dosing
- Dose units not converted to canonical (ug)

## Test 2: Analytical PK relationship checks

Compute these from the extracted parameters and compare against the paper's stated values:

| Relationship | Formula | Tolerance |
|---|---|---|
| Terminal half-life | t½ = 0.693 / λz (or 0.693 × V/CL for 1-cpt) | ±10% of paper-stated t½ |
| AUC (single dose) | AUC = Dose × F / CL | ±10% of paper-stated AUC |
| Steady-state Ctrough | Css,min = (Dose × F / Vd) × e^(-ke×τ) / (1 - e^(-ke×τ)) | ±15% of paper-stated Ctrough |
| Dose proportionality | AUC₁/Dose₁ ≈ AUC₂/Dose₂ (if PK is linear) | ratio within 0.8–1.25 |

If the paper does not report a particular value, skip that row — do not invent a reference.

**Common failure causes:**
- Transcription error in parameter extraction (extra zero, decimal shift)
- Mixing up CL/F vs CL (oral vs IV)
- Using Vc where Vss was intended (or vice versa)

## Test 3: Mass balance (dynamic — model-specific)

Add temporary auxiliary states to the mrgsolve `.cpp` to track cumulative mass flow:

```cpp
// --- PK verification ODEs (remove after gate passes) ---
dxdt_AUC_CP    = CP;                    // for AUC check
dxdt_cumElim   = <elimination_term>;    // e.g., CL * CP / Vc
dxdt_cumAbs    = <absorption_term>;     // e.g., ka * DEPOT

// In [TABLE]:
double totalDrug = <sum of drug mass across all compartments>;
// e.g., DEPOT + CENT + PERIPH (multiply by volume if states are concentrations)
double massBal = cumAbs - totalDrug - cumElim;
```

**How to construct dynamically:**
1. Read the model artifact's `ode[]` entries. Identify all PK states (drug compartments).
2. Identify which ODE terms represent elimination (any term with CL, ke, or flow to a "void").
3. Identify which ODE terms represent absorption (any term adding mass from a depot/gut compartment).
4. Generate the auxiliary ODEs and the mass balance expression.
5. Simulate. Check that `massBal` stays < 1e-6 × Dose at all time points.

**PASS criteria:** |massBal| / Dose < 1e-6 at every sampled time point.

**Common failure causes:**
- Missing elimination term (drug accumulates forever)
- Sign error in transfer between compartments
- Volume scaling forgotten (state is concentration but summed as mass)
- Peripheral compartment elimination double-counted

## Test 4: Drug-class plausibility

The agent uses its pharmacology domain knowledge to check whether extracted PK parameters are
physiologically reasonable for the drug class. No hardcoded table — the agent should know:

**Monoclonal antibodies (IgG):**
- Vss: 3–7 L (roughly plasma + interstitial volume)
- CL: 0.1–0.5 L/day (typical for linear CL; target-mediated may be higher at low doses)
- t½: 10–30 days
- ka (SC): 0.1–0.4 /day

**Small molecules:**
- Vd varies widely (0.1–1000+ L depending on lipophilicity)
- CL: 1–100+ L/h depending on metabolism
- t½: minutes to days
- ka (oral): 0.5–5 /h typically

**ADCs, bispecifics, nanobodies:** intermediate — flag if outside 3× the typical mAb range.

**PASS criteria:** no extracted parameter is >10× outside the expected range for its drug class.
If a parameter looks unusual, check the paper for an explanation (e.g., TMDD, target sink)
before flagging as FAIL.

## Test 5: Limiting behavior

Run three boundary simulations:

1. **Washout:** Simulate for 10× the terminal t½ after last dose. All drug compartments must → 0.
2. **Zero initialization:** Confirm all drug states = 0 at t=0 before any dosing event.
3. **Zero dose:** Set dose = 0, simulate. All drug compartments must remain exactly 0.

**PASS criteria:** all three conditions hold.

**Common failure causes:**
- Non-zero initial condition on a drug compartment
- A constant source term that doesn't depend on dose
- Numerical instability (stiff solver settings)

## Test 6: Cross-paper comparison (optional, user-triggered)

**Trigger:** After tests 1–5 pass, ask the user:

> "PK sub-model passed all mandatory checks. Would you like to cross-validate against an
> external PK reference (e.g., FDA label, another paper with this drug's PK)?
> If yes, please upload the reference to `docs/` and I'll compare."

If the user opts in:
1. Read the reference PK data (FDA EPAR pop-PK table, another paper's reported CL/V/t½)
2. Compare extracted parameter values against the reference
3. Flag discrepancies > 2-fold (may be acceptable if populations differ — surface to user, don't auto-fail)

**PASS criteria:** user-adjudicated. The agent presents discrepancies; the user decides if acceptable.
