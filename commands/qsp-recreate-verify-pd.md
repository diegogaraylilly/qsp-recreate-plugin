---
name: qsp-recreate-verify-pd
description: Resume Phase 2 PD verification for a paper whose PK gate has already passed
argument: "[docs_path] — path to the paper folder, e.g. docs/hurez"
agent: qsp-supervisor
---

# /qsp-recreate --verify-pd

Resume Phase 2 at the PD verification step. Use this when the PK gate has already passed and you want to run PD pathway verification — either for the first time or to re-run it after providing new digitized data.

## Prerequisites

- `output/<paper_name>/model_artifact.yaml` must exist (Phase 1 complete)
- `output/<paper_name>/<paper_name>_model.cpp` must exist (Phase 2 build complete)
- PK gate should have passed. If it has not, the supervisor will warn you and ask whether to proceed anyway.

## What happens

1. Validates that both prerequisite files exist — exits with a clear message if either is missing
2. Checks `phase_gates` in `model_artifact.yaml` for PK gate status — warns if not yet passed
3. Reads `figure_manifest.yaml` to identify PD-relevant figures (is_pd_relevant, is_calibration_data, is_vpop_relevant)
4. Presents PD figure suggestions grouped by pathway — the user decides which to digitize
5. Waits for digitized data (paste into chat or CSV file)
6. Runs PD gate per pathway
7. Updates `review.html` with gate results

## Usage

```
/qsp-recreate --verify-pd docs/hurez
/qsp-recreate --verify-pd docs/volkova
```

## Initialization

On receiving this command, derive:
- `docs_path` = the argument (default: `./docs/`)
- `paper_name` = last path component of `docs_path`
- `output_dir` = `output/<paper_name>`

Pass `docs_path`, `output_dir`, and `entry_point: verify_pd` to the supervisor.
The supervisor will skip all Phase 1, Phase 2 build, and PK stages and jump directly to Stage P2-4.
