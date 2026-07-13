---
name: qsp-units-discipline
description: Enforces unit conventions (h, L, ug/L) and unit tagging on all extracted values
whenToUse: When extracting any numeric value (parameter, initial condition, dose amount, observable expression) from a paper
---

## Rule

Every numeric value you extract MUST carry an explicit `units` field. Use canonical units: time = **h**, volume = **L**, concentration = **ug/L**. Convert at extraction time if the paper uses other units.

## How to apply

1. Read the value's units as stated in the paper. Record the original units in the `source` note.
2. If they differ from canonical (e.g., minutes, mL, ng/mL), convert immediately and record the conversion factor.
3. Set the `units` field on the output object (`params[].units`, `states[].units`, `dosing[].units`, `observables[].units`).

## What violation looks like

- A param entry with `units: null` or `units: ""`.
- A value left in paper-native units (e.g., `min`) without conversion.
- Mixing unit systems within the artifact (e.g., some params in hours, others in minutes).
- An ODE term whose dimensional analysis fails the pint check because the extractor did not convert.

Self-check: before returning ANY numeric value, confirm its `units` field is populated and canonical.
