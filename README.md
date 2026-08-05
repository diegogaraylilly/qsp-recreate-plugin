# qsp-recreate

A Claude Code plugin that rebuilds a published QSP model from the paper it came in.

## What it does

Quantitative Systems Pharmacology (QSP) models describe how a drug moves through the body and changes disease biology over time. They are usually a set of differential equations with dozens or hundreds of parameters, spread across a paper and its supplementary files.

Recreating one of these models by hand is slow and error-prone. This plugin does the first, tedious pass for you. You point it at a paper and its supplements, and it returns the model as one structured file you can read, check, and simulate.

It works as a small team of agents. Some read and index the documents. Others pull out the equations, parameters, dosing, and model outputs. A separate agent checks each value against the source before it is kept. The plugin never invents a number: anything it cannot find in the source is written down as a gap for you to fill.

## What you give it, and what you get back

You give it a folder with the paper and its supplements. It reads PDF, DOCX, and XLSX files.

You get back:

| File | What's in it |
|------|--------------|
| `model_artifact.yaml` | The model: states, parameters (with units and a source for each), equations, outputs, dosing, and a list of gaps |
| `extraction_log.md` | A record of what was extracted, what failed a check, and what was left as a gap |

Every value carries a pointer to where it came from in the source, so you can verify it.

## Requirements

- Python 3.10 or newer
- Claude Code (latest)
- `pandoc` (required) — parses DOCX supplement equations (OMML) into LaTeX.
  Install with `sudo apt install pandoc` (Debian/Ubuntu) or `brew install pandoc`
  (macOS). Without it, `prepare_inputs.py` exits with a clear error before
  touching any DOCX file — it does not silently drop equation content.
- `tectonic` is optional and only used as a fallback for rendering complex equations.

On the first run, the plugin downloads two models it uses to read PDFs and equations (about 3 GB total): Marker (PDF parsing) and pix2tex (equation OCR). Make sure you have the disk space and a network connection the first time.

## Install

The agents shell out to a `.venv` at the plugin root by relative path, so create the virtualenv there — anywhere else, and the agents won't find it.

```bash
git clone <repo-url>
cd qsp-recreate-plugin
python3 -m venv .venv          # needs Python 3.10+; check with `python3 --version`
source .venv/bin/activate
pip install -r requirements.txt
claude plugin install ./
```

## Run it

Put the paper and its supplements in a folder, then run the command from your project:

```bash
# Default: reads from ./docs/
claude "/qsp-recreate"

# Or point it at a specific paper folder
claude "/qsp-recreate ./papers/smith-2024/"
```

You can also just ask in plain language: "I've uploaded the paper and its supplements, please recreate the QSP model."

Give each paper its own folder (for example `docs/smith-2024/`). The plugin uses the folder name to organize its output and to keep papers separate.

## How it works

```
paper + supplements
        │
        ▼
   pdf-indexer          finds where the equations, tables, and figures are
        │
        ▼
   qsp-supervisor       hands each region to a specialist:
        ├── equation-extractor
        ├── parameter-extractor
        ├── dosing-extractor
        └── observable-extractor
        │
        ▼
   verifier             checks each extracted value against the source
        │
        ▼
   model_artifact.yaml + extraction_log.md
```

Two ideas keep the output honest:

1. **Nothing is trusted until it's checked.** A value enters the model only after independent agents agree on it and a check against the source passes.
2. **Missing is better than made up.** If a value isn't in the source, it becomes a gap, not a guess.

## Troubleshooting

**PDF or equation models didn't download.** Run them by hand:

```bash
python -c "from marker.models import load_all_models; load_all_models()"
python -c "from pix2tex.cli import LatexOCR; LatexOCR()"
```

**`pymupdf` won't install.** On Debian/Ubuntu, install the system library first: `sudo apt install libmupdf-dev`, then `pip install pymupdf`.

**`tectonic` (optional).** Only needed if equation rendering fails. Install with `sudo apt install tectonic` (Debian/Ubuntu) or `brew install tectonic` (macOS), or skip it — the plugin falls back on its own.

**Claude Code doesn't see the plugin.** Run `claude plugin install ./` from inside the `qsp-recreate-plugin/` folder, then check with `claude plugin list`.

## Changelog

### 0.3.3 (unreleased)
- Agent instructions no longer hardcode an absolute path to the `.venv` — they use a path relative to the plugin root, where the agents' Bash tool already starts. Fixes agents failing after the plugin is cloned somewhere other than its original install path.
- `README.md` install steps now create the `.venv` explicitly, since the agents depend on it existing at the plugin root.

### 0.3.0 (2026-06-24)
- The PDF indexer writes each page as it finishes instead of holding them all in memory, which fixes timeouts on long papers.
- Added `tools/merge_index_partials.py` to assemble those per-page files into one index.
- 222 unit tests pass.

### 0.2.0 (2026-06-23)
- Model characterization now runs after the equations and parameters are extracted, so it sees the full model.
- Structural checks run in symbolic mode during extraction and against the compiled model later.
- Equation verification no longer fails on image-similarity (SSIM) alone; it relies on symbolic resolution plus OCR agreement, with low SSIM flagged for a manual look.
- 213 unit tests pass.

### 0.1.0 (2026-06-17)
- First release.
