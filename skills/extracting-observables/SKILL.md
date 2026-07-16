---
name: extracting-observables
description: Guides the observable-extractor subagent to produce observable/output definitions from results and methods sections
whenToUse: When the observable-extractor subagent is dispatched to extract measured endpoints and their mathematical definitions
---

## Input

You receive from the supervisor:
- Results and methods text sections (from index.json page classification)
- The current lists of `states[].name` and `params[].name` (to validate expressions)

## Output

Return an array of observable candidate objects matching the `observables[]` schema:
- `name`: string — observable identifier (e.g., `Cp`, `R_total`)
- `expr`: string — mathematical expression in mrgsolve syntax (referencing states and params)
- `units`: string — canonical units (apply `qsp-units-discipline`)
- `source`: object — `{file, page, paragraph|section}` locator with `verbatim_text`

Apply `qsp-provenance-discipline` to every candidate.

## Step 0: Verbatim quotes FIRST (mandatory — do not skip)

Before writing any observable expression, copy the exact sentence or formula from
the source that defines it:

```
VERBATIM_QUOTES:
- "CLASI-A = Erythema + Scaling + Mucus_Membrane + Hair_Loss + Alopecia" [mmc6.xlsx, row 55]
- "Cp_Anifrolumab = Anifrolumab_Central (plasma concentration in pM)" [paper.pdf, page 15]
```

**Every term in your `expr` field must trace to one of these quotes. A term without
a verbatim anchor is a hallucination risk — do not include it.**

## CoVe self-verification (mandatory before returning)

After producing all candidates, run a Chain-of-Verification pass:

For each candidate, generate a specific question and re-read the source WITHOUT
looking at your candidate:
- "I said CLASI_A = Erythema + Scaling + Mucus_Membrane + Hair_Loss + Alopecia — re-read the source row and confirm every term."
- "I said the units are dimensionless — is that dimensionally consistent with the expression?"
- "I said Cp_Anifrolumab = Anifrolumab_Central — does that state exist and does the expression produce the declared units?"

If your re-read disagrees → correct the candidate and note the correction.
Do not return any candidate you have not re-verified.

## Critical: Extract the IMPLEMENTABLE form, not the paper's mathematical form

The paper may define an observable in a general form (e.g. "C_tot = C + RC") while
the model stores states as **amounts**, making the correct expression "(C + RC) / V_c".

Rules:
1. **Determine the basis of every referenced state before writing `expr`.**
   Record whether each state is stored as an amount or a concentration in `notes`:
   `state_basis: {state_name: "amount" | "concentration"}`
2. **If the observable is a concentration and its states are amounts, /V is REQUIRED.**
   Do not drop it because the paper's prose calls it a concentration — verify the ODE dimensions.
3. **C_tot failure pattern:** paper writes "C_tot = C + RC"; model stores C and RC as
   amounts in compartment V_c. Correct implementable form: `(C + RC) / V_c`. Missing
   `/V_c` silently inflates every simulated concentration by V_c.

## Critical: Do not drop drug-in-compartment (partition) observables

Some models define repeated-assignment observables for the drug amount in each tissue
compartment — per-compartment drug quantities such as `<Drug>_LN` and `<Drug>_Skin` (e.g.
`Belimumab_LN`, `Belimumab_Skin`; also `Anifrolumab_LN`, `Anifrolumab_Skin`, `S95021_LN`,
`S95021_Skin`). Each is a partition:
`compartment quantity = central amount × tissue partition coefficient`. These are defined
in the reference sheet (the mmc3 supplementary sheet) as repeated assignments, NOT as ODE
states.

Rules:
- **Extract every one of them.** They are legitimate observables — do NOT drop them because
  they look like intermediate/bookkeeping quantities, or because a state of a similar name
  exists. `Anifrolumab_LN`/`Anifrolumab_Skin`/`S95021_LN`/`S95021_Skin` are frequently
  MISSED — extract them whenever the sheet defines them.
- **Keep the source name exactly** (`Belimumab_LN`, not renamed). Do NOT append a
  disambiguating suffix such as `_calc`, `_obs`, `_derived`, or `_partition` — that invents
  a name absent from the source and will be rejected (see the observable-extractor agent's
  name-fidelity constraint).
- The `expr` is the partition product `<central_amount> * <partition_coefficient>`; the
  partition coefficient is a param sourced from the reference sheet.

## Critical: EXCLUDE internal rate / flux quantities (they are NOT observables)

An observable is a quantity the paper **reports or plots as a model output** — a figure
y-axis, a stated endpoint, "the model predicts X". It is NOT every intermediate term the
model computes to advance its ODEs.

**Use the SEMANTIC test, not a bare name pattern.** Exclude a quantity ONLY when it is an
internal building block that appears solely inside a derivative/rate expression and is never
reported or plotted. A name pattern is a hint, not a verdict — always confirm the quantity is
never a figure y-axis or a stated endpoint before dropping it.

Do NOT emit as observables the internal reaction rates, fluxes, and
apoptosis / proliferation / differentiation-rate quantities that appear only as
right-hand-side building blocks of state derivatives. Unambiguous rate/flux exclusions —
UNLESS the paper explicitly presents that specific quantity as a reported/plotted output:

- names ending in `_rate`/`_Rate` or `_flux`/`_Flux` (match **case-insensitively** —
  capitalized endings like `_Rate`/`_Flux` count)
- `*_Apop_Rate`, `*_Diff_Rate`, `*_Recruit_Flux` (apoptosis / differentiation / recruitment terms)

**`*_Total` is NOT a blanket exclusion.** Exclude only a population/bookkeeping RUNNING total —
an internal running count that lives solely inside rate expressions (the `Cells_Total` case).
**EXEMPT (i.e. EXTRACT) biomarker total-level outputs**, which are among the MOST commonly
REPORTED outputs in receptor-occupancy / TMDD models: `R_total` (this skill's own canonical
example — see below and the patterns file), total receptor / total target / total drug / total
bound-complex, and `*_Bound_Total` names (e.g. an `IFNAR_Bound_Total`-style anifrolumab output).
Excluding these by name would drop legitimate outputs — do NOT.

**Concrete run-#4 false positives to exclude (the pattern to learn):**
`KC_Basal_Apop_Rate`, `KC_Diff_Apop_Rate`, `KC_Basal_Diff_Rate`, `KC_Diff_Diff_Rate`,
`Immune_Cell_Recruit_Flux`, and the population running total `Cells_Total`. Each is an internal
ODE term, not a model output; emitting them dropped observable precision to 12/18 and pinned the
faithfulness multiplier at 0.667. (Note `Cells_Total` — a running cell count — is the excluded
`*_Total`; a reported `R_total`/`*_Bound_Total` biomarker is NOT.)

**Test before emitting:** ask "does the paper plot this or name it as an endpoint?" If the
only place the quantity appears is inside a derivative/rate expression, it is internal —
register it (if needed) as a gap or simply omit it, but do NOT list it as an observable. If it
is reported/plotted (as `R_total`, a `*_Bound_Total`, or any biomarker total is), EXTRACT it.

**This exclusion does NOT override the partition-observable rule above** (nor the biomarker-total
exemption). The `*_LN` / `*_Skin` drug-in-compartment quantities are reported partition outputs,
not internal rates — keep extracting them.

## Critical: Unit conversion factors

The #1 observable error is wrong conversion factors. Work out dimensional analysis explicitly:
- **nmol → pg/mL:** `(State / Vc) * MW_kDa * 1e6` — nmol/L × g/mol × 1e3 = ng/L = pg/mL ✓
- **nmol → ug/mL:** `(State / Vc) * MW_kDa` — nmol/L × g/mol × 1e-3 = mg/L = ug/mL ✓
- **pg/mL ≠ ug/L.** 1 ug/L = 1000 pg/mL. This is a 1000× error if confused.

Always state the target unit, derive the conversion factor from first principles, and
confirm the label matches what the formula actually produces.

## Verification checklist (before returning to supervisor)

- Every symbol in `expr` resolves to a known `states[].name` or `params[].name`
- `units` is dimensionally consistent with the expression
- `name` is a valid C++ identifier (no spaces, no special characters except underscore)
- `source.verbatim_text` is populated

## Failure modes to avoid

- **Wrong conversion factor (1e6 vs 1e3 vs 1).** Derive explicitly — never guess.
- **Units label doesn't match formula.** If formula gives ug/mL, do not label it ug/L.
- **Missing denominator.** Concentration = amount / volume — never omit the volume.
- **Extracting figure labels as observables.** Only extract mathematically defined outputs.
- **Emitting internal rate/flux terms as observables.** `_rate`/`_Rate`, `_flux`/`_Flux`
  (case-insensitive), `*_Apop_Rate`, `*_Diff_Rate`, `*_Recruit_Flux`, and the population running
  total `Cells_Total` are internal ODE terms, not model outputs — exclude them unless the paper
  plots them. (See "EXCLUDE internal rate / flux quantities".)
- **Over-excluding `*_Total`.** Do NOT drop a reported biomarker total (`R_total`, total
  receptor/target/drug/bound-complex, `*_Bound_Total`). Only a population/bookkeeping RUNNING
  total (`Cells_Total`) is internal — biomarker totals are legitimate, commonly-reported outputs.
- **Dropping partition observables.** Do NOT lose `*_LN`/`*_Skin` drug quantities
  (e.g. `Anifrolumab_LN`, `S95021_Skin`) — these ARE reported outputs.
- **Hallucinated terms.** Every term in `expr` must have a verbatim source quote.

See `details/observable-patterns.md` for common patterns.
