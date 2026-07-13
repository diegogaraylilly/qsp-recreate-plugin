# Classification Procedure — Decision Guide

## Decision tree

```
Is the label "Table N" or "Tab. N"?
  YES → table
  NO ↓

Does the figure show only raw observed data (dots/bars) with no model curve?
  YES → Is the observed data a population distribution or percentile band?
          YES → needs-vpop
          NO  → reproducible-now (observed-only figures can be digitized directly)
  NO ↓

Is the figure a model schematic, compartment diagram, or topology diagram?
  YES → table (no data series to digitize)
  NO ↓

Does reproducing the figure require parameter values that were estimated by
fitting the model to experimental data?
  YES → needs-calibration
  NO ↓

Does reproducing the figure require a virtual population or population
distribution sampled from parameter uncertainty?
  YES → needs-vpop
  NO ↓

→ reproducible-now
```

## QSP-specific examples

| Figure type | Category | Reasoning |
|---|---|---|
| PK concentration–time individual fits | needs-calibration | Requires CL, V, ka estimated from data |
| GOF plot (observed vs. predicted) | needs-calibration | Requires fitted model output |
| PRCC/sensitivity heatmap | needs-calibration | Uses fitted parameter ranges from Table S3 |
| IC50-corrected exposure-response curve | needs-calibration | Steady-state derived from calibrated baseline ICs |
| Model compartment/topology diagram | table | No data series; schematic only |
| Parameter table (Table S2) | table | Numerical table, no axes |
| Clinical trial summary table | table | Numerical table, no axes |
| Baseline IFNGS distribution histogram | needs-vpop | Requires sampling a virtual population |
| Population percentile ribbons | needs-vpop | Requires VPop |
| In vitro dose-response (observed only, loess smooth) | needs-calibration | Loess curve requires raw trial data not in paper |
| Steady-state dose-response (all params in artifact) | reproducible-now | All required parameters are tabulated |

## Reading the paper

When the caption alone is insufficient:

1. Find the paragraph in the paper body that first references this figure (e.g., "As shown in Figure 3...").
2. Read that paragraph. It will describe what the figure shows and how it was generated.
3. Ask: could I generate this figure today using only `model_artifact.yaml` and the ODE system? If yes and only if yes: `reproducible-now`.

## Multi-panel figures

Classify by the most restrictive panel:
- If Fig. 3A is a GOF plot (`needs-calibration`) and Fig. 3B is a schematic (`table`), the whole figure is `needs-calibration`.
- Create one entry with the base label (e.g., "Fig. 3"), not separate entries per panel.
