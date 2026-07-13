---
name: qsp-recreate
description: Extract a structured QSP model artifact from paper PDFs and supplementary files (XLSX, DOCX) using mrgsolve-shaped YAML output
argument: "[docs_path] — path to folder containing paper PDFs and supplementary files, e.g. docs/hurez (default: ./docs/)"
agent: qsp-supervisor
---

# /qsp-recreate

Recreate a published QSP model from its paper and all supplementary materials (PDFs, XLSX, DOCX).

## What happens

1. **XLSX pre-extraction** — All XLSX files are converted to readable JSON before indexing.
2. **Indexing** — All source files (PDFs, DOCX, extracted XLSX JSON) are indexed by parallel agents.
3. **Extraction** — Specialist agents extract ODEs, parameters, dosing, and observables from the indexed content.
4. **Round-trip Verification** — Every extraction is verified by re-rendering and comparing against the source.
5. **Assembly** — The supervisor merges verified extractions into a single `model_artifact.yaml`.
6. **Gap Register** — Any missing information is logged (never invented).

## Per-paper output directories

All outputs are written to `output/<paper_name>/` where `<paper_name>` is the last component of the
`docs_path` argument (e.g. `docs/hurez` → `output/hurez/`).

This means each paper gets its own isolated output directory:

```
output/
  volkova/
    model_artifact.yaml
    extraction_log.md
    review.html
    ...
  hurez/
    model_artifact.yaml
    ...
```

## Outputs (under `output/<paper_name>/`)

- `model_artifact.yaml` — the structured model (states, params, ODEs, observables, dosing, gaps)
- `extraction_log.md` — audit trail of extraction attempts, rejections, and escalations
- `review.html` — self-contained HTML review page (opens in any browser, no server needed)
- `figure_manifest.yaml` — figure classification and digitization status for all figures
- `PK/` — digitized PK CSVs, simulation outputs, gate results, overlay plots
- `PD/` — digitized PD CSVs, simulation outputs, gate results, overlay plots

## Usage

```
/qsp-recreate docs/hurez
/qsp-recreate docs/volkova
```

## Initialization

On receiving the command, derive:
- `docs_path` = the argument (default: `./docs/`)
- `paper_name` = last path component of `docs_path` (e.g. `hurez`)
- `output_dir` = `output/<paper_name>` (e.g. `output/hurez`)

Create `output_dir` if it does not exist. Pass both `docs_path` and `output_dir` to the supervisor.

## Validation before start

The command validates that:
- The target directory exists
- At least one `.pdf` file is present in the target directory

Report ALL files found in the directory (PDFs, XLSX, DOCX) — not just PDFs. The
supervisor needs all of them. Example: "2 PDFs, 6 XLSX files found."

If validation fails (no PDFs found), tell the user what to fix and exit without invoking the supervisor.
