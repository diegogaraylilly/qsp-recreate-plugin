# Index Schema

## Writing strategy: partials + manifest (no single large write)

Each pdf-indexer agent writes one small partial file per page immediately after
verifying that page, then a manifest at the end. The supervisor calls
`merge_index_partials.py` to assemble them into a single per-agent index before
running 2/3 consensus.

## Per-page partial: `index_{agent_id}_p{NNN:03d}.json`

```json
{
  "_partial_seq": 1,
  "pages": [
    {
      "page": 1,
      "section_type": "methods",
      "dosing_relevant": false,
      "observable_relevant": false,
      "equations": [ ... ],
      "tables": [ ... ],
      "figures": [ ... ]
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

`_partial_seq` is the 1-based page number. One partial per page — write immediately,
do not buffer.

## Manifest: `index_{agent_id}_manifest.json`

Written after all partials are done:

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

## Assembled per-agent index: `index_{file_stem}_{agent_id}.json`

Produced by `merge_index_partials.py` — never written directly by the agent:

```json
{
  "agent_id": 1,
  "source_file": "paper.pdf",
  "pages": [
    {
      "page": 1,
      "section_type": "methods",
      "dosing_relevant": false,
      "observable_relevant": false,
      "equations": [ ... ],
      "tables": [ ... ],
      "figures": [ ... ]
    }
  ],
  "cove_corrections": [],
  "coverage": {
    "total_pages_read": 17,
    "equations_found": 7,
    "parameter_table_rows_found": 0,
    "figures_found": 13,
    "cove_questions_answered": 20,
    "corrections_made": 1
  }
}
```

## XLSX partial

One partial per chunk (XLSX agents process one pre-extracted chunk):

```json
{
  "_partial_seq": 1,
  "rows": [
    ["pDCs_Inact_LN_clearance_rate_k", "1.93e-2", "1/hr", "pDC turnover in LN", "Merad 2009"]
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

## Equation entry

```json
{
  "state": "IFNa_LN",
  "rhs_text": "kin_IFNa - kout_IFNa*IFNa_LN - kon*IFNa_LN*IFNAR_LN + koff*IFNAR_IFNa_LN",
  "equation_label": "Eq. 5",
  "section": "Methods",
  "verified": true
}
```

## Table entry

```json
{
  "caption": "Table S1B. Model parameter values",
  "rows": [
    ["pDCs_Inact_LN_clearance_rate_k", "1.93e-2", "1/hr", "pDC turnover in LN", "Merad 2009"],
    ["pDCs_Act_LN_clearance_rate_k",   "1.93e-2", "1/hr", "Active pDC turnover", "Merad 2009"]
  ],
  "verified": true
}
```

Each entry in `rows` is one physical table row — never merge two rows.

## Figure entry

```json
{
  "label": "Figure 2B",
  "caption": "Anifrolumab PK profiles at 300 mg and 1000 mg Q4W IV by IFNGS status",
  "figure_type": "pk_timecourse",
  "verified": true
}
```

## Merged `index.json` (written by supervisor after 2/3 consensus)

```json
{
  "consensus_stats": {
    "equations_consensus": 51,
    "equations_flagged": 2,
    "parameter_rows_consensus": 310,
    "parameter_rows_flagged": 4,
    "figures_consensus": 12,
    "figures_flagged": 0,
    "pages_coverage_gaps": []
  }
}
```

Items without 2/3 consensus are added to the gaps register.

## Section classification values

| Value | Meaning |
|---|---|
| `methods` | Model equations, dosing protocols, study design |
| `results` | Simulation outputs, clinical outcomes, predictions |
| `supplementary_parameters` | Parameter tables in SI/supplementary |
| `supplementary_equations` | SS derivations, SI equation sections |
| `supplementary_data` | Raw data listings |
| `introduction` | Background, motivation |
| `discussion` | Interpretation, limitations |
| `abstract` | Summary |

## Figure type values

| Value | Meaning |
|---|---|
| `pk_timecourse` | Drug concentration vs. time |
| `pd_timecourse` | Biomarker or endpoint vs. time |
| `dose_response` | Endpoint vs. dose |
| `schematic` | Model diagram or flow chart |
| `forest_plot` | Parameter estimates with CIs |
| `bar` | Bar chart of group summaries |
| `scatter` | Observed vs. predicted or correlation |
| `other` | Anything else |
