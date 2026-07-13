# Table Parsing Heuristics

## Step 0: Extract verbatim quotes FIRST (mandatory — do not skip)

Before reading any table structure, copy the raw cell content exactly as parsed for every row you are about to extract:

```
VERBATIM_QUOTES:
- "CL  1.2  L/h  Clearance" [Table S2, row 3]
- "ka  0.23  1/h  Absorption rate" [Table S2, row 4]
- ...
```

**Rule: every `value`, `units`, and `name` in your output must trace to one of these quotes. If you cannot find a supporting quote for a field, do NOT fill it — set `value: null` and `confidence: low` instead.**

This step prevents filling gaps from training memory. A value that "looks right" but has no verbatim anchor is a hallucination risk.

---

## Row identity (critical — prevents silent multi-row collapse)

When index.json provides `tables[].rows` (structured), each entry in `rows` maps to exactly one physical table row. Extract it as one candidate.

When `tables[].source == "y_cluster"` (flat-text fallback, no rule lines), the first token of each row is still the parameter-name anchor. Two rows with names like `Rtotss1` and `Rtotss2` are different parameters even if their subsequent tokens look similar.

**Never read across rows.** Do not scan the flat text left-to-right and assign values to whichever parameter was last mentioned — that is the collapse bug.

**Ambiguous row identity:** if the name cell is blank or illegible, emit two separate candidates both flagged `confidence: low, notes: "row identity ambiguous"`. The supervisor resolves ambiguity; the extractor does not.



Parameter tables typically have columns: Name/Symbol | Description | Value | Units | Source/Reference

Identify columns by header keywords:
- **Name column:** "Parameter", "Symbol", "Variable", or single-letter Greek/Latin headers
- **Value column:** "Value", "Estimate", "Mean", "Typical", or columns with purely numeric content
- **Units column:** "Unit(s)", or columns containing unit-like strings (h, L, mg, 1/h, L/h)
- **Source column:** "Ref", "Reference", "Source", or columns with citation numbers

## Edge cases

### Merged cells
Tables may merge cells to group related parameters. When you see a spanning row like "Absorption parameters", the rows below it belong to that group. Use the group name as context for resolving ambiguous parameter names.

### Multiple value columns
Some tables provide values for multiple conditions (e.g., "Healthy" vs. "Disease"). Extract ALL columns as separate candidates with a note in `source` indicating which condition. Let the supervisor decide which to use.

### Scientific notation
Watch for: `1.2 × 10⁻³` → `0.0012`, or `1.2E-3` in some tables. Always convert to decimal for the `value` field.

### Footnote symbols
If a value has `*`, `†`, `‡`, etc., find the corresponding footnote. It may indicate:
- A different unit than the column header
- A fixed (not estimated) parameter
- A value taken from a different source

### Parameters stated in text (not tables)
When input is a text block rather than a table:
- Look for patterns like "k_el = 0.5 h⁻¹" or "clearance of 1.2 L/h"
- Source locator should use `paragraph` instead of `table`/`row`

## Confidence assignment for parameters

- **high:** Value appears in a clearly labeled table cell with units explicitly stated in the same row or column header.
- **med:** Value requires combining info from two places (e.g., value in table, units in footnote) or is stated as a range and you select the reported mean/median.
- **low:** Value is implied from context, back-calculated from another value, or the units are ambiguous.
