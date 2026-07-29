---
name: classifying-figures
description: Guides the figure-classifier subagent to classify paper figures by reading the paper and reasoning scientifically — not by keyword matching
whenToUse: When the figure-classifier subagent is dispatched to produce figure_manifest.yaml
---

## Dispatch model

**The supervisor dispatches 3 independent figure-classifier agents in parallel.** Each reads the paper independently. The supervisor merges by 2/3 majority — a figure's classification is accepted only if at least 2 of 3 agents agree. Disagreements are flagged for user review, not silently resolved.

**Each classifier agent must run CoVe self-verification** before returning: re-read each figure's caption and body paragraph independently, then confirm or correct its classification. Do not skip CoVe.

## What you are doing

You are reading a QSP paper and classifying every figure and table into one of four categories that determine when and how it can be reproduced.

## The four categories

| Category | Assign when |
|---|---|
| `reproducible-now` | All information needed to reproduce this figure exists in `model_artifact.yaml` — no parameter fitting required |
| `needs-calibration` | Reproducing this figure requires parameter values estimated by fitting to experimental data (Phase 2) |
| `needs-vpop` | Shows population spread, so it cannot be reproduced from a single model run — out of scope |
| `table` | This is a numerical summary table or a schematic/diagram — nothing to plot from (x,y) data |

## Key rules

- **Read, don't match.** Read the caption and the paragraph that introduces the figure. Understand what it shows.
- **Default to `needs-calibration`** when uncertain. Never guess `reproducible-now` optimistically.
- **Model schematics → `table`.** No data series, nothing to digitize.
- **Mixed observed+predicted → `needs-calibration`.** The model curve requires fitted parameters.
- **Multi-panel figures:** classify by the most restrictive panel.
- **Supplementary tables:** include them as `table`, don't skip.

See `details/classification-procedure.md` for a worked decision tree with QSP-specific examples.
