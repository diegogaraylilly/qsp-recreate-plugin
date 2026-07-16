# Common Observable Patterns

## Amount-based states require /V in concentration observables

This is the most common silent observable error in TMDD and receptor-occupancy models.

| Paper writes | States stored as | Correct `expr` |
|---|---|---|
| `C_tot = C + RC` | amounts | `(C + RC) / V_c` |
| `Cp = A_central` | amount | `A_central / V_central` |
| `R_total = R + DR` | nM (concentration) | `R + DR` (no /V needed) |

**Step 1 — determine state basis:** read `$ODE` and `$INIT` in the .cpp (or equivalent in the model artifact). If the initial condition is a mass/moles value (not concentration), the state is amount-based. The mrgsolve `.cpp` for Mager 2005 explicitly notes: "State variables track amounts in compartments of size 1 (SBML bookkeeping), so numeric values equal concentrations in the SBML sense. True observed concentration is C_tot = (C + RC) / V_c."

**Step 2 — write `expr` consistent with state basis:** never trust the paper's prose description of a state as "concentration" when the ODE integrates amounts.

**Scenario-specific forcing terms:**
Record per observable whether any input term (In(t), dose-rate forcing) is zero for the simulated scenario. If zero, omit from `expr` and note: `"In(t) omitted: IV-bolus scenario → In(t) = 0"`.



### Drug concentrations
- Plasma: `Cp = A_central / V_central` (units: ug/L)
- Peripheral: `Ct = A_peripheral / V_peripheral`
- Unbound: `Cp_free = fu * A_central / V_central`

### Drug-in-compartment (partition) observables
- Per-compartment drug quantity: `Belimumab_LN = Belimumab_Central * Kp_LN`, `Belimumab_Skin = Belimumab_Central * Kp_Skin` (same shape for `Anifrolumab_LN`/`Anifrolumab_Skin`, `S95021_LN`/`S95021_Skin`)
- These are repeated assignments defined in the reference sheet (mmc3), where `Kp_*` is the tissue partition coefficient (a param sourced from the sheet).
- **Do NOT drop them** and **do NOT rename them** (no `_calc`/`_partition`/`_derived` suffix) — keep the source name verbatim. `Anifrolumab_LN`/`Anifrolumab_Skin`/`S95021_LN`/`S95021_Skin` are commonly missed — extract them when defined.

### NOT observables — internal rate / flux terms (exclude)
- Reaction rates, fluxes, and apoptosis/proliferation/differentiation-rate terms that appear only inside state derivatives are NOT observables.
- **Semantic test, not a bare name:** exclude only when the quantity lives solely inside a derivative/rate expression and is never reported/plotted. Exclusion hints (unless the paper plots/reports that specific quantity): names ending `_rate`/`_Rate` or `_flux`/`_Flux` (case-insensitive), `*_Apop_Rate`, `*_Diff_Rate`, `*_Recruit_Flux`.
- **`*_Total` is NOT a blanket exclusion.** Exclude only a population/bookkeeping RUNNING total (`Cells_Total`). A reported biomarker total — `R_total` (see "Receptor/biomarker levels" below), total receptor/target/drug/bound-complex, `*_Bound_Total` — IS a legitimate observable; extract it.
- Run-#4 false positives to exclude: `KC_Basal_Apop_Rate`, `KC_Diff_Apop_Rate`, `KC_Basal_Diff_Rate`, `KC_Diff_Diff_Rate`, `Immune_Cell_Recruit_Flux`, and the running total `Cells_Total`.

### Receptor/biomarker levels
- Total receptor: `R_total = R_free + DR` (units: nM or ug/L)
- Free receptor: `R_free` (directly a state, but may still be an observable if reported)
- Percent receptor occupancy: `RO = DR / (R_free + DR) * 100` (units: %)

### Tumor/cell counts
- Tumor volume: may be a state itself, or `TV = (4/3) * pi * pow(r, 3)` if radius is the state
- Cell count fold-change: `fold = X / X0` where X0 is baseline

### PD endpoints
- Percent inhibition: `inhib = (1 - E/E0) * 100`
- Effect: `E = Emax * Cp / (EC50 + Cp)` (if the observable is an Emax model output, not a state)

## Identifying observables in papers

Look for:
1. **Y-axis labels in figures** — these are what the authors measured/simulated
2. **"The model predicts..."** or **"Simulated X was compared to..."** statements
3. **$TABLE or $CAPTURE** equivalent descriptions: "Plasma concentration was calculated as..."
4. **Measured endpoints in clinical section:** "Primary endpoint was trough concentration..."

Do NOT treat as an observable a quantity that appears ONLY inside a rate/derivative
expression (an ODE RHS building block) and is never plotted or named as an endpoint — that
is an internal rate/flux term (see "NOT observables" above), not a model output.

## Mapping to mrgsolve $CAPTURE

Each observable becomes a `$CAPTURE` variable in Phase 2. The `expr` field here becomes the assignment in `$TABLE`:

```cpp
// In $TABLE block (Phase 2):
double Cp = A_central / V_central;
```

Ensure the expression is valid C++ (use `pow()` not `^`, use `*` explicitly).
