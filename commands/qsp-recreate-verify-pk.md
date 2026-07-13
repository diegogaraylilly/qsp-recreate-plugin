---
name: qsp-recreate-verify-pk
description: Resume Phase 2 PK verification for a paper whose mrgsolve model has already been built
argument: "[docs_path] — path to the paper folder, e.g. docs/hurez"
agent: qsp-supervisor
---

# /qsp-recreate --verify-pk

Resume Phase 2 at the PK verification step. Use this when the mrgsolve `.cpp` has already been built and you want to run the PK gate — either for the first time or to re-run it after providing new digitized data.

## Prerequisites

- `output/<paper_name>/model_artifact.yaml` must exist (Phase 1 complete)
- `output/<paper_name>/<paper_name>_model.cpp` must exist (Phase 2 build complete)

## What happens

1. Validates that both prerequisite files exist — exits with a clear message if either is missing
2. Reads `output/<paper_name>/figure_manifest.yaml` to identify PK-relevant figures
3. Presents PK figure suggestions to the user (or explains that no PK figures exist in the paper)
4. Waits for digitized data (paste into chat or CSV file)
5. Runs the PK gate (tests 1–5)
6. Updates `review.html` with gate results

## Usage

```
/qsp-recreate --verify-pk docs/hurez
/qsp-recreate --verify-pk docs/volkova
```

## Initialization

On receiving this command, derive:
- `docs_path` = the argument (default: `./docs/`)
- `paper_name` = last path component of `docs_path`
- `output_dir` = `output/<paper_name>`

Pass `docs_path`, `output_dir`, and `entry_point: verify_pk` to the supervisor.
The supervisor will skip all Phase 1 and Phase 2 build stages and jump directly to Stage P2-2.
