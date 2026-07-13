# Figure-Reading Addition — End-to-End Verification (run from a Bash terminal)

The figure-reading edits (commits after the pristine baseline `26ff9af`) let the `dosing-extractor`
**render its cited pages via `tools/pdf_crop.py` and read the images** when no pre-rendered image is
supplied. That render path needs **`Bash` + the harness venv at runtime**, which the agent-driven sandbox
does not have — so this end-to-end confirmation must be run **from a real terminal** (where `Bash` and the
plugin's `python tools/...` work).

Offline validation already done (in the sandbox, $0 / harness suite green): the `pdf_crop` full-page unit
tests pass, the Layer-B prompt edits are gold-free (anti-injection linter safe), and the harness suite is
137 passed / 1 skipped. What remains is confirming the extractor renders + reads the figure **unaided**.

## Recommended: cheap targeted test (~$0.6) — the render-yourself path

Run the isolation harness in **oracle** mode (one `dosing-extractor`, no harness-supplied images → the
extractor must render its own pages via `pdf_crop`). From `tda-harness/` **in a Bash-capable terminal**:

```bash
.venv/Scripts/python.exe -m tda.isolation.run --config configs/isolation_dosing.yaml --module dosing
```

`configs/isolation_dosing.yaml` has `mode: oracle`. Expected: the edited extractor renders pages 3–4 via
`pdf_crop.py`, reads Figure 2A's legend, and recovers the S95021 dose grid — dosing recall should rise
well above the text-only baseline (previously ~2/8 in the real pipeline). Read the printed
`detected=N/8`, `amt_match_rate`, and `missed`.

## Full end-to-end (~$16) — the real pipeline

```bash
.venv/Scripts/python.exe run_overnight.py --config configs/phase1_bestofn.yaml
```

This runs the whole `qsp-recreate` pipeline and scores the composite; dosing should now include the figure
grid.

## Watch: page-numbering (W11)

`pdf_crop.py --page N` is **0-based physical**; the extractor is handed `methods_pages` that trace to the
paper's cited page numbers. For Hurez these align (journal page 3 == fitz index 3, confirmed by probe), so
rendering the handed page numbers hits the right pages. On a different paper with a front-matter offset,
the extractor may render the wrong page and miss the figure — if dosing recall is unexpectedly low, check
that the rendered PNG actually shows the dose-ranging figure before concluding the prompt is at fault.

## If it works

Dosing recall rises from ~2/8 toward the 8/8 the isolation harness already demonstrated — confirming the
addition closed the real-pipeline gap. Record the number; that is the end-to-end result.
