---
name: digitizing-figures
description: Guides the digitizer agent to analyze a figure, crop and show it to the user, produce digitization instructions, and validate the user-provided CSV
whenToUse: When the digitizer agent is analyzing a reproducible-now figure or validating a user-provided CSV
---

## Role

The digitizer agent does NOT extract (x, y) data from figures. LLM vision cannot do this reliably. Instead:

1. **Analyze** — read the figure, identify axes, curves, and data structure
2. **Crop and show** — extract a high-res PNG so the user can see exactly what needs to be digitized
3. **Instruct** — produce a clear digitization brief for the user (WebPlotDigitizer or similar)
4. **Validate** — when the user provides a CSV, check structure, plausibility, and completeness

## Analysis step

Read the PDF page via the `Read` tool (use `pages` parameter). Identify:
- Figure bounding box (PDF points: 72 pt/inch, origin top-left)
- X-axis: label, units, scale (linear/log), min and max values
- Y-axis: label, units, scale (linear/log), min and max values
- Curves: count and label each (from the legend)
- Expected CSV column names

Crop via `tools/digitizer.py::crop_figure()`. Then use `Read` on the PNG.

## Digitization brief

Present to the user:
- The cropped figure (via `Read` on the PNG path)
- The axes description (label, units, scale, range)
- The expected CSV path: `PK/<safe_label>.csv` for PK figures, `PD/<safe_label>.csv` for PD figures
- The expected columns: `curve_label, x, y`
- Link to WebPlotDigitizer: https://automeris.io/WebPlotDigitizer/
- Instruction to run `/qsp-recreate --update-digitization` when done

## Validation step (called via either option)

After the user provides data — by pasting into the chat OR by dropping a CSV file — use `tools/digitizer.py::validate_csv()` with:
- `expected_curves`: list of curve labels identified in analysis
- `x_range`: (min, max) from axis identification
- `y_range`: (min, max) from axis identification

**Pasted data:** parse the text, call `write_digitized_csv` first, then `validate_csv`.
**CSV file:** call `validate_csv` directly on the existing file.

- **valid=True, no issues** → integrate immediately
- **valid=True, warnings** → show warnings to user, ask to confirm
- **valid=False** → explain what to fix, do not integrate

## Tables (classification = "table")

**Do NOT read cell values from the PDF and write the CSV yourself.** Parameter tables and clinical summary tables are extracted through the parameter-extractor with round-trip verification and N=3 consensus — they are not the digitizer's responsibility. If the supervisor dispatches you for a `table`-classified figure, confirm with the supervisor what is needed and show the user the table crop for their direct input.

See `details/digitization-procedure.md` for step-by-step procedures.
