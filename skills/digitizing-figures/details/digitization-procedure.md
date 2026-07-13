# Digitization Procedure

## For `reproducible-now` figures

### Step 1: Read the PDF page

Use `Read` on the PDF with the `pages` parameter set to the target page. Locate the figure.

### Step 2: Crop the figure

Estimate the bounding box in PDF points (72 pt/inch, origin top-left):
- `x0`: left edge (include y-axis label)
- `y0`: top edge (include title if any, exclude caption)
- `x1`: right edge (include legend if inside the figure)
- `y1`: bottom edge (include x-axis label, exclude caption)

Call `crop_figure(pdf_path, page_num, [x0, y0, x1, y1], output_dir=output_dir)`.

### Step 3: Identify axes and curves

Use `Read` on the cropped PNG. Extract:
- X-axis: label, units, scale type (linear/log), visible range (min, max)
- Y-axis: label, units, scale type (linear/log), visible range (min, max)
- Curves: names from the legend, expected count

### Step 4: Present the brief to the user

Show the crop and the following information:
```
Figure: <label>
X-axis: <label> (<units>), <scale> scale, range <min> to <max>
Y-axis: <label> (<units>), <scale> scale, range <min> to <max>
Curves to digitize: <curve 1>, <curve 2>, ...

Instructions:
1. Open https://automeris.io/WebPlotDigitizer/
2. Upload the crop at: <crop_path>
3. Define axes using the ranges above
4. Digitize each curve — aim for 20+ evenly-spaced points per curve
5. Export as CSV with columns: curve_label, x, y
   (use the exact curve names listed above as curve_label values)
6. Save to: <output_dir>/digitized_data/<safe_label>.csv
7. Run /qsp-recreate --update-digitization
```

### Step 5: Validate the CSV (when called via --update-digitization)

Call `validate_csv(csv_path, expected_curves, x_range, y_range)`.

- **valid=True, no issues** → integrate immediately
- **valid=True, warnings** → show warnings to user, ask to confirm
- **valid=False** → explain what to fix, do not integrate

### Step 6: Integrate into the report

Call `plot_digitized` to render the CSV as a PNG. Call `update_digitization_panel` with:
- `paper_crop_b64`: base64 of the crop PNG
- `digitized_plot_b64`: base64 of the rendered reconstruction
- `digitization_status`: `"done"`
- `csv_path`: relative path to the CSV

---

## For `table` classification

1. Read the PDF page via `Read`
2. Read every cell value row by row
3. Use first row (or caption) as column headers
4. Call `write_digitized_csv` with one row per data row
5. Call `update_digitization_panel` with `digitization_status="done"`, `paper_crop_b64` from crop

---

## Multi-panel figures

For figures with labelled sub-panels (A, B, C, D):
- Crop the entire figure including all panels
- In the brief, describe each panel separately with its own axis information
- The user can digitize all panels into a single CSV using `curve_label` to distinguish panels
