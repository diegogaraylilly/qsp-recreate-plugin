---
name: qsp-extraction-gotchas
description: Living checklist of failure modes found across QSP paper reproductions. Load into every extraction and review agent before processing any source document.
whenToUse: Always — loaded automatically by qsp-supervisor before dispatching any extraction or review subagent
---

Each entry is a real error that tripped this workflow on a real paper. They are ordered by frequency.

## Multi-row parameter table collapse (high impact, silent)

**Pattern:** A table has two rows of the same parameter sub-type (e.g. Rtotss1 = 8.19 nM and Rtotss2 = 1.42 nM). The extractor scans left-to-right, matches the last numeric token to both rows, and assigns the wrong value to one — a plausible nM number that no gate questions.

**Rule:** Each physical table row is one parameter candidate. The parameter-name cell (`rows[i][0]` in index.json) is the row-identity anchor. Never re-use a value token across rows. If row identity is ambiguous, escalate — do not silently pick one.

**Trigger:** ANY table where two or more rows start with similar parameter-name prefixes (subscript differing only in a number suffix).

## Observable amount vs. concentration basis (high impact, silent)

**Pattern:** The paper writes `C_tot = C + RC`. The model stores C and RC as amounts in a compartment of volume V_c. The correct implementable expression is `(C + RC) / V_c`. Dropping `/V_c` inflates every simulated concentration by V_c (e.g. 10-fold at V_c = 10).

**Rule:** Before writing any observable `expr`, determine the basis of each referenced state (amount vs. concentration). If the state is an amount and the observable should be a concentration, the `/V` normalisation is mandatory — regardless of what the paper's prose says.

**Check:** Read `$ODE`/`$INIT` for the sign of state units, not the paper's text description.

## Scenario-specific zero terms in ODEs and observables

**Pattern:** Paper writes `dC/dt = In(t) - k_el*C - ...` for the general model. The simulated case is IV bolus — `In(t) = 0` after t=0. Copying `In(t)` into the implementable ODE creates a ghost forcing term (zero-valued but present), and may cause the parameter-extractor to add a spurious `In` parameter.

**Rule:** For each input/forcing term, state the scenario value in `notes`. If zero for the scenario, omit from `rhs`/`expr` with an explicit note: `"In(t) omitted: IV-bolus (zero after t=0)"`.



- **Rate constants in 1/d, figure axes in hours.** When a table gives a rate in 1/d and the paper plots in hours, the ODE will simulate correctly but figures will not match. Always record converted value (÷24) AND the paper's original value in `variability_note`.
- **pg/mL ≠ ug/L.** 1 ug/L = 1000 pg/mL. If IFN-type cytokines appear in both units across tables and text, they are NOT the same number. Check every cytokine concentration unit independently.
- **Observable conversion factor.** nmol → pg/mL requires `× MW_kDa × 1000 / Vc_L`. A factor of 1e6 (wrong) vs 1e3 (correct) gives a 1000-fold error in the observable — silent until figure-match.
- **mg → nmol for mAb doses.** `dose_nmol = dose_mg / MW_kDa × 1e6`. Missing this factor makes all drug compartments dimensionally wrong.

## Transfer rate constant swap (k12/k21)

**Do not trust table descriptions.** They are frequently inverted relative to the ODE structure. Always verify:
- In `dCentral/dt`: `-k12 × Central + k21 × Peripheral` → k12 is central→peripheral, k21 is peripheral→central
- In `dPeripheral/dt`: `+k12 × Central - k21 × Peripheral`
If the paper's ODE and table description contradict, the ODE wins.

## Dosing route errors

- **IV bolus to depot compartment.** IV goes to `*_central`; SC goes to `*_depo`. If Table S2 lists a `ka` for a drug given IV, the ka is either unused for IV or applies only to SC formulation. Route must match compartment name.
- **Bioavailability scaling.** Fbio < 1 scales the dose entering the depot, not the central compartment. `F × dose → depo; ka × depo → central`.

## Derived vs. tabulated parameters

- **SS-derived production rates are not in the parameter table.** `kin_IFNa`, `kin_IFNb`, `kin_IFNAR1`, `kin_IC` are computed from steady-state equations, not tabulated directly. Source them from the supplementary derivation section, not Table S2. Searching Table S2 for them will produce a gap or a wrong value.
- **koff = kon × KD** when only kon and KD are in the table. koff is algebraically derived; flag it as `derived_from: [kon, KD]` in the artifact.
- **kon = koff / KD** when only koff and KD are in the table (sifalimumab pattern). Same rule.

## Biological initial conditions

- **Biological states must not start at 0.** Drug compartments correctly start at 0 (no drug pre-dose). Endogenous states (receptors, cytokines, cell populations) must start at their steady-state baseline. ICs of 0 for biological states are almost always wrong. Derive from SS equations if not given explicitly. **Programmatic gate:** `check_biological_ic_zero()` in `unitcheck.py` fires as an escalation trigger in Stage 3 for all states with `entity_type ∈ {endogenous_protein, cell_population}`.

## Arithmetic in bounds derivation

- **0.1 × value ≠ 0.01 × value.** When applying a 10-fold range: `lower = 0.1 × typical`, `upper = 10 × typical`. The decimal shift is one place, not two. `0.1 × 0.468 = 0.0468`, not `0.00468`. Verify arithmetic explicitly.
- **RSE-derived bounds that go negative require a floor.** If `value × (1 − 4 × RSE)` is negative (happens when RSE > 0.25), apply `lower = 0.1 × value` (paper's own 0.1× convention). Do not use 0.01×.
- **Derived parameter bounds propagate multiplicatively.** For `kon = koff / KD`: `kon_min = koff_min / KD_max`, `kon_max = koff_max / KD_min`. Do not assign kon its own independent bounds — sampling koff and KD independently then computing kon preserves thermodynamic consistency.

## Sources that hide parameters

- **SI Table footnotes.** Unit corrections, asterisked values, and alternate formulations live in footnotes. Always read them.
- **Supplementary file text sections.** SS derivation equations are often in a separate supplementary data file (not the main supplement), sometimes named "Data S3" or "Supplementary File 2". These contain `kin` parameters and IC derivations.
- **Figure captions.** Rate constants sometimes appear only in a figure legend (e.g., "simulated with k_deg = 0.1 1/h").
- **Methods section rate constants.** Fixed biological parameters (receptor half-lives, cytokine clearances) are often given once in Methods and never again.

## Free vs. total drug

- **Check whether the paper plots free or total drug.** If a PK figure caption says "total antibody" but the ODE tracks free antibody only, the observable expression needs a correction term. This is a silent error until figure-match.
