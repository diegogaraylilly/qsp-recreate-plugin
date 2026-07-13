---
name: qsp-recreate-update-digitization
description: Validate and integrate user-provided WebPlotDigitizer CSVs into figure_manifest.yaml and review.html
argument: "[output_dir] — directory containing figure_manifest.yaml and PK/ or PD/ subfolders (default: ./output/)"
agent: qsp-supervisor
---

# /qsp-recreate --update-digitization

Integrate manually digitized figure data into the review page.

## When to use

After you have digitized one or more figures using WebPlotDigitizer and saved the CSV to `PK/<fig_label>.csv` or `PD/<fig_label>.csv`, run this command to validate and integrate the data.

## What it does

For each CSV found in `PK/` or `PD/` that is not yet in `figure_manifest.yaml` as `done`:
1. Identifies the matching figure entry in `figure_manifest.yaml`
2. Calls `validate_csv()` — checks columns, point density, and axis range plausibility
3. If valid: plots the data, updates the figure panel in `review.html` with side-by-side paper crop vs. your digitized reconstruction
4. If issues found: shows them to you and asks whether to proceed
5. Marks `digitization_status: done` in `figure_manifest.yaml`
6. Regenerates `review.html`

## How to provide data

**Option A — paste into the chat**
After the agent shows you the figure crop and digitization brief, paste your (x, y) values directly into the chat in any tabular format. The agent will parse, validate, and integrate immediately — no command needed.

**Option B — drop a CSV file**
Save to `PK/<fig_label>.csv` (for PK figures) or `PD/<fig_label>.csv` (for PD figures) and run this command.

## CSV format (for Option B)

Required columns: `curve_label, x, y`

Example:
```csv
curve_label,x,y
Anifrolumab,0.1,-12.5
Anifrolumab,1.0,-55.0
...
```

## Usage

```
/qsp-recreate --update-digitization
/qsp-recreate --update-digitization ./output/hurez/
```

## Validation

- `figure_manifest.yaml` must exist in the output directory
- At least one CSV must exist in `PK/` or `PD/` with a name matching a figure label

If no new CSVs are found, prints a message and exits without modifying anything.
