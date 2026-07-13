# qsp-recreate — Claude Code Plugin

Recreate published QSP models in mrgsolve from paper PDFs.

## Changelog

### 0.3.0 (2026-06-24)

**Bug fixes**
- pdf-indexer agent no longer accumulates all pages before writing — each page is written as a separate partial file immediately after CoVe verification, eliminating Write-tool timeouts on long papers.

**New tools**
- `tools/merge_index_partials.py` — assembles per-page partial index files into a single per-agent index JSON; deletes partials and manifest on success, leaves them intact on failure so the agent can be rerun. Called by the supervisor (via Bash) after all 3 agents return for a file.

**Protocol change**
- pdf-indexer now reports `MANIFEST_PATH` instead of `INDEX_PATH` in its return status.
- Supervisor Step 1c runs `merge_index_partials.py` for each agent before starting 2/3 consensus.
- Final `output/<paper>/` directory contains only the 3 per-agent index files plus `index.json` — all `_p001`, `_p002`, `_manifest` scaffolding is deleted on success.

**Tests**
- 222 unit tests pass (up from 213 at 0.2.0).

### 0.2.0 (2026-06-23)

**Bug fixes**
- Model characterization (baseline intent + entity type) now runs after equation and parameter extraction (Stage 4.5), not before — so the characterizer sees the full artifact instead of an empty one.
- Structural gate no longer references a non-existent `.cpp` in Phase 1; it runs in artifact-only (symbolic) mode during extraction and with the compiled model in Phase 2.
- Added `pdf_crop.py` tool to rasterize PDF bbox regions; round-trip-verifier now produces the source crop before the SSIM comparison instead of referencing a non-existent file.
- `qsp-reviewer` agent given `Write` tool access; verbatim source text is now persisted to `source.verbatim_text` on confirmed parameters.
- N=3 self-consistency fan-out now runs **per-item before merge** rather than after all items in a stage are merged — prevents unpatched wrong values in the artifact.
- SSIM demoted from hard gate (≥ 0.85) to diagnostic signal; verification gate is now symcheck + pix2tex agreement.
- Debate tiebreaker no longer receives prior candidate values, fixing a contradiction with the Reflexion retry rule.
- `Param.entity_evidence` field added to schema; model-characterizer evidence is no longer mixed into `variability_note`.
- `mark_confirmed()` now only confirms items that were included in the original characterization proposals — prevents silent confirmation of states added after the scientist review.
- Model-characterizer reads from `index.json` first (filtered to relevant sections) rather than loading entire PDFs; fitz fallback is capped at 5 pages at a time.
- `characterize_model.py` CLI cleaned up: non-standard `--write`/`--validate`/`--confirm` subparsers removed; `--mode {write,validate,confirm}` is the sole interface.

**New tools**
- `tools/pdf_crop.py` — rasterize a PDF page bbox region to PNG (used by round-trip-verifier before SSIM).

**Tests**
- 213 unit tests pass (up from 97 at 0.1.0).
- Added gate-blocking tests: fresh extraction blocks structural and plausibility gates until characterization is confirmed.
- Added N=3 ordering contract test: verifies supervisor text encodes pre-merge fan-out.

### 0.1.0 (2026-06-17)

Initial release.

## Prerequisites

- Python 3.10+
- Claude Code (latest)
- System dependencies: none required for core operation; `tectonic` optional for fallback LaTeX rendering

## Installation

```bash
# Clone the repository
git clone <repo-url>
cd qsp-recreate-plugin

# Install Python dependencies
pip install -r requirements.txt

# Install the plugin into Claude Code
claude plugin install ./
```

## First-Run Note

On first invocation, the following model weights are downloaded automatically (~3 GB total):

| Component | Size | Cache location |
|-----------|------|----------------|
| Marker (PDF parser) | ~2.2 GB | `~/.cache/torch/hub/` |
| pix2tex (equation OCR) | ~800 MB | `~/.cache/pix2tex/` |

Ensure sufficient disk space and network access for the initial download.

## Usage

From any project directory containing paper PDFs in `./docs/`:

```bash
# Using the slash command
claude "/qsp-recreate"

# With a custom docs path
claude "/qsp-recreate ./papers/smith-2024/"

# Or via natural language
claude "I've uploaded the paper and supplementary materials, please recreate the QSP model."
```

## What It Produces

| File | Description |
|------|-------------|
| `model_artifact.yaml` | Structured QSP model: states, parameters (with units and provenance), ODEs, observables, dosing, and a gap register |
| `extraction_log.md` | Audit trail: what was extracted, what was rejected by round-trip verification, what was escalated |

## Pipeline Overview

```
PDF files → pdf-indexer → index.json
                ↓
        qsp-supervisor dispatches:
            equation-extractor
            parameter-extractor
            dosing-extractor
            observable-extractor
                ↓
        round-trip-verifier (on every extraction)
                ↓
        model_artifact.yaml + extraction_log.md
```

## Troubleshooting

### Marker/pix2tex weights not downloaded

If you see errors about missing model files, run manually:

```bash
python -c "from marker.models import load_all_models; load_all_models()"
python -c "from pix2tex.cli import LatexOCR; LatexOCR()"
```

### Missing system dependencies for tectonic (optional)

Tectonic is only needed if matplotlib mathtext fails on complex LaTeX. Install via:

```bash
# Ubuntu/Debian
sudo apt install tectonic

# macOS
brew install tectonic

# Or skip — the plugin falls back gracefully
```

### pymupdf installation issues

If `pymupdf` fails to install, ensure you have the system libraries:

```bash
# Ubuntu/Debian
sudo apt install libmupdf-dev

# Or use the pure-Python fallback
pip install pymupdf
```

### SSIM scores and equation verification

SSIM is now a **diagnostic signal only** — it is recorded in the extraction log but never causes a FAIL on its own. The verification gate is: symbolic resolution (symcheck) AND pix2tex OCR agreement. A note is added to the suggestion field if SSIM < 0.70, flagging the equation for manual spot-check. No action is required for moderate SSIM scores.

### Plugin not recognized by Claude Code

Ensure you ran `claude plugin install ./` from inside the `qsp-recreate-plugin/` directory. Verify with:

```bash
claude plugin list
```
