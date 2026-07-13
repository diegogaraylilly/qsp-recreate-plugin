---
name: qsp-workflow-discipline
description: Enforces canonical QSP model-building order — PK verified before PD, hard gates between stages, with multi-level pressure testing
whenToUse: When building, simulating, or calibrating any mrgsolve model (Phase 2 onward)
---

## Rule

Build and verify the model in layers. Each layer is a **hard gate** — you cannot proceed to the next until the current layer passes all applicable pressure tests. Digitization requests to the user are **staged** — only ask for the figures needed for the current gate.

## Full workflow sequence

1. **Build mrgsolve `.cpp`** from model artifact YAML
2. **Check figure_manifest.yaml for PK figures** — if found in the paper, suggest those to the user; if not found, offer to read a user-uploaded reference paper instead. The user decides what to digitize and whether to do an overlay at all. Tests 4 and 5 (drug-class plausibility and limiting behavior) always run; test 1 (overlay) requires digitized data.
3. **PK pressure tests** (tests 1–5 mandatory except test 1 if user skips overlay, test 6 optional) → hard gate
4. **Once PK passes:** ask user which PD figures they want to digitize for the next layer
5. **PD sub-model verification** — simulate each pathway with verified PK as forcing function; overlay digitized PD data
6. **Full system** — all ODEs coupled; figure-match against all digitized panels

## PK pressure tests (all must pass before the PK gate opens)

See `details/pk-pressure-tests.md` for implementation procedures.

1. **Figure overlay** — simulate at paper's dosing with paper's params; overlay digitized PK data
2. **Analytical PK relationships** — computed t½, AUC, Css,trough must match paper's stated values
3. **Mass balance** — cumulative absorbed = drug in system + cumulative eliminated (at all times)
4. **Drug-class plausibility** — PK params must fall within known ranges for the drug class
5. **Limiting behavior** — all drug compartments → 0 as t → ∞; zero everywhere before first dose
6. **Cross-paper comparison** *(optional, user-triggered)* — ask user if they want to compare against external PK references

## Hard gate definition

A layer passes its gate when ALL applicable pressure tests return PASS. Any single FAIL → STOP and debug.

## What violation looks like

- Asking user to digitize all figures at once (front-loading work before PK is verified).
- Simulating the full ODE system before verifying PK in isolation.
- Proceeding past a failed gate with "close enough."
- Fitting/calibrating parameters to compensate for a structural error.

Self-check: before running any PD simulation, confirm PK gate status = **passed** (all 5 mandatory tests).
