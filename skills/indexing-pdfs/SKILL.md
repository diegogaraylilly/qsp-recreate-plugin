---
name: indexing-pdfs
description: Guides the pdf-indexer subagent to read all source files directly and produce a structured per-agent index. No Python tools — read PDFs natively.
whenToUse: When the pdf-indexer subagent is dispatched at the start of extraction
---

## What you are doing

You are one of **3 independent agents** reading one source file to produce an index.
You do not know what the other 2 agents found. That independence is the point — the
supervisor merges all 3 outputs and only accepts items where **2/3 agree**.

## Files to read

Read every file in `docs_path`: main PDF, supplementary PDFs, DOCX, and XLSX.
Use the Read tool directly. Do NOT invoke any Python tools or Bash commands.

For PDFs: use the `pages` parameter to step through pages.
For XLSX: the Read tool renders each sheet as text — read every sheet.
For DOCX: read the file directly.

## What to record per page

### Equations
Every `dX/dt = ...`, `X' = ...`, or algebraic model definition. Record:
- Exact left-hand side state name
- Full right-hand side exactly as written
- Equation label/number if present
- Section name (Methods, Supplementary equations, SI, etc.)

### Parameter table rows
Every table with name/value/units columns. Record each row as a completely
separate entry — one row = one candidate, never merged across rows:
`[parameter_name, value, units, description, reference]`

### Figures
Every numbered figure. Record:
- Figure label (e.g. "Figure 2B") and full caption verbatim
- Figure type: `pk_timecourse`, `pd_timecourse`, `dose_response`, `schematic`,
  `forest_plot`, `bar`, `scatter`, or `other`

### Page classification
Primary content type: `methods`, `results`, `supplementary_parameters`,
`supplementary_equations`, `supplementary_data`, `introduction`, `discussion`,
`abstract`

Mark `dosing_relevant: true` if the page contains a dose amount, schedule, or route.
Mark `observable_relevant: true` if the page defines an endpoint mathematically.

## CoVe self-verification — mandatory, no sampling

After reading and classifying everything, run a Chain-of-Verification pass BEFORE
writing your output. **Do the re-read internally — emit only a terse verdict per item,
not the question, re-read text, or source content.**

For every item you recorded, re-read the source silently, then emit one line:

```
CONFIRMED: page 3 / dIFNa_LN/dt
CORRECTED: page 3 / Figure 2 type scatter→pk_timecourse
```

- `CONFIRMED` — re-read matched. No further output for this item.
- `CORRECTED` — re-read disagreed. Record the old→new change here and in `cove_corrections`.

Items marked `CORRECTED` must be updated before you write the partial.

Every equation, every table row, every figure, every page classification needs a
re-read and a verdict line. No exemptions. Your first-pass output cannot be
trusted until re-verified. Verbose re-quotation wastes output tokens — one line per item.

## Output schema

**Do NOT accumulate all pages and write one large file — that causes timeouts.**
Write one partial per page immediately after verifying it, then write a manifest.

### Per-page partial (write immediately after CoVe for that page)

File: `{output_dir}/index_{agent_id}_p{NNN:03d}.json`

```json
{
  "_partial_seq": 1,
  "pages": [
    {
      "page": 1,
      "section_type": "methods",
      "dosing_relevant": false,
      "observable_relevant": false,
      "equations": [
        {
          "state": "IFNa_LN",
          "rhs_text": "kin_IFNa - kout_IFNa*IFNa_LN - kon*IFNa_LN*IFNAR_LN + koff*IFNAR_IFNa_LN",
          "equation_label": "Eq. 5",
          "section": "Methods",
          "verified": true
        }
      ],
      "tables": [
        {
          "caption": "Table 1. Parameter values",
          "rows": [
            ["pDCs_Inact_LN_clearance_rate_k", "1.93e-2", "1/hr", "pDC turnover in LN", "Merad 2009"]
          ],
          "verified": true
        }
      ],
      "figures": [
        {
          "label": "Figure 2B",
          "caption": "Anifrolumab PK profiles 300 mg and 1000 mg Q4W IV by IFNGS status",
          "figure_type": "pk_timecourse",
          "verified": true
        }
      ]
    }
  ],
  "cove_corrections": [],
  "coverage": {
    "equations_found": 1,
    "parameter_table_rows_found": 1,
    "figures_found": 1,
    "cove_questions_answered": 3,
    "corrections_made": 0
  }
}
```

`_partial_seq` is the 1-based page number. Each partial contains exactly one page.

### Manifest (write after all partials are done)

File: `{output_dir}/index_{agent_id}_manifest.json`

```json
{
  "agent_id": 1,
  "source_file": "paper.pdf",
  "partials": [
    "index_1_p001.json",
    "index_1_p002.json",
    "index_1_p003.json"
  ]
}
```

List partial filenames only (not full paths). The supervisor calls
`merge_index_partials.py` to assemble these into the final per-agent index.

### XLSX chunks

For XLSX JSON files (one chunk = one partial), write `index_{agent_id}_p001.json`:

```json
{
  "_partial_seq": 1,
  "rows": [
    ["param_a", "1.0", "1/h", "desc", "Ref"]
  ],
  "section_type": "supplementary_parameters",
  "cove_corrections": [],
  "coverage": {
    "total_rows_read": 50,
    "cove_questions_answered": 50,
    "corrections_made": 0
  },
  "verified": true
}
```

Set `"verified": false` on any item you could not re-confirm, and add a
`"verification_note"` explaining why.

## Failure modes to avoid

- **Skipping any file.** All files must be read — do not process only the main PDF.
- **Merging table rows.** Each physical row is a separate entry — never collapse two
  rows because they share a parameter-name prefix.
- **Dropping equations inside tables.** Inline equations in table cells must be
  recorded under both `tables[]` and `equations[]`.
- **Skipping CoVe.** Do not skip or sample the re-verification pass. Every item.
