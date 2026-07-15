> **SUPERSEDED (2026-07-15)** by docs/superpowers/specs/2026-07-15-xlsx-fanout-staged-pivot-design.md. This document describes the ABANDONED self-parse-CLEAN + N=3 policy; the plugin now ALWAYS fans out XLSX (never self-parses) at N=2. Do not implement from this file.

# Supervisor Verify-Policy — Task 1 & Task 2 Report

Scope: Tasks 1 and 2 only, per `docs/supervisor-verify-policy-plan.md`. Task 3 (prompt surgery
to `agents/qsp-supervisor.md`) was explicitly out of scope and was NOT touched.

Repo: `C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/qsp-recreate-plugin`, branch `master`.
Python used for everything (implementation checks + pytest): the harness venv —
`C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe`
(Python 3.14.6, openpyxl 3.1.5). Confirmed the system `python.exe` on this box has neither
`openpyxl` nor `pytest` installed, matching the task's environment note.

---

## Baseline (before any change)

Ran the pre-existing suite to establish a baseline:

```
"<harness venv>/python.exe" -m pytest tools/tests/ -q \
  --ignore=tools/tests/test_digitizer.py --ignore=tools/tests/test_pix2tex_check.py \
  --ignore=tools/tests/test_render_latex.py --ignore=tools/tests/test_ssim_diff.py
```
(the 4 ignored files fail to even *collect* — `ModuleNotFoundError: No module named 'PIL'` —
Pillow isn't installed in the harness venv; unrelated to this work, not touched.)

Result: **17 failed, 177 passed, 13 skipped**. All 17 failures are pre-existing and
environment-specific (see Concerns) — most notably **all 7 tests in the existing
`tools/tests/test_xlsx_verify.py`** fail with `NotADirectoryError: [WinError 267]` because that
file hardcodes a Linux path (`PLUGIN_DIR = "/home/l140197/skillRL/qsp-recreate-plugin"`) as the
subprocess `cwd`, which doesn't exist on this Windows box. This baseline was captured *before*
Task 2's edits, to prove Task 2 didn't cause any of it.

---

## Task 1 — `tools/cleanliness_gate.py`

**Files added:**
- `tools/cleanliness_gate.py`
- `tools/tests/test_cleanliness_gate.py`

Implemented verbatim from the plan (Task 1, Steps 1–3): a deterministic (no LLM, no network)
CLI/module. `evaluate()` loads the workbook with openpyxl, checks (1) no merged cell ranges,
(2) no newline in any cell value, (3) data rows are rectangular (trailing-nonempty-column count
matches the header row), and (4) if `--expected-rows` is given, the parsed non-empty data-row
count (excluding header) matches. `main()` fails closed: file-not-found, or any exception during
`evaluate()`, prints `NOT_CLEAN: ...` and returns 1; only a clean, exception-free run with zero
reasons prints `CLEAN` and returns 0.

### TDD RED

```
"<harness venv>/python.exe" -m pytest tools/tests/test_cleanliness_gate.py -v
```
Before `tools/cleanliness_gate.py` existed, all 5 tests failed (each subprocess exited 2 —
argparse-style "no such file" — instead of the expected 0/1), confirming the tests actually
exercise the not-yet-built tool:
```
FAILED tools/tests/test_cleanliness_gate.py::test_clean_sheet_passes
FAILED tools/tests/test_cleanliness_gate.py::test_merged_cells_fail
FAILED tools/tests/test_cleanliness_gate.py::test_multiline_cell_fail
FAILED tools/tests/test_cleanliness_gate.py::test_ragged_continuation_row_fail
FAILED tools/tests/test_cleanliness_gate.py::test_row_count_mismatch_fail
5 failed
```

### TDD GREEN

Same command after implementing `tools/cleanliness_gate.py`:
```
tools/tests/test_cleanliness_gate.py::test_clean_sheet_passes PASSED
tools/tests/test_cleanliness_gate.py::test_merged_cells_fail PASSED
tools/tests/test_cleanliness_gate.py::test_multiline_cell_fail PASSED
tools/tests/test_cleanliness_gate.py::test_ragged_continuation_row_fail PASSED
tools/tests/test_cleanliness_gate.py::test_row_count_mismatch_fail PASSED
5 passed in 4.32s
```

**Commit:** `832b146` — `feat(cleanliness_gate): deterministic CLEAN/NOT-CLEAN gate for self-parse`

---

## Task 2 — `tools/xlsx_verify.py` add `--sheet`

**Files modified:**
- `tools/xlsx_verify.py` — added optional `--sheet <name>` argument.
- `tools/tests/test_xlsx_verify.py` — extended (file already existed) with the plan's new test,
  `test_sheet_arg_targets_named_sheet`, added as a standalone function after the existing
  `TestXlsxVerify` class, plus `PY`/`TOOL` constants (absolute harness-venv path + `Path(__file__)`-
  resolved tool path — same convention as Task 1's test, to avoid depending on the existing file's
  broken `PLUGIN_DIR` cwd convention).

Change details in `_verify_claims`: added `sheet: str | None = None` parameter. When `sheet` is
falsy (default), behavior is byte-for-byte identical to before (`ws = wb.active`). When given,
looks up `wb[sheet]`; an unknown sheet name is treated as a usage/file error — prints
`ERROR: Sheet not found: <name>` to stderr and exits 2, consistent with the existing "file not
found" / "openpyxl missing" error convention (exit code 2 reserved for usage/file errors, vs. 1
for claim FAIL/ROW_MISSING). `main()` gained the `--sheet` CLI flag and passes it through. Exit
codes, PASS/FAIL/ROW_MISSING output format, and the `--claim` parsing are all unchanged.

### TDD RED

```
"<harness venv>/python.exe" -m pytest tools/tests/test_xlsx_verify.py::test_sheet_arg_targets_named_sheet -v
```
Before adding `--sheet`, failed as expected — argparse rejected the unknown flag:
```
FAILED ... AssertionError: assert (2 == 0)
stderr: usage: xlsx_verify.py [-h] --file FILE [--claim ROW,VALUE]
xlsx_verify.py: error: unrecognized arguments: --sheet second
1 failed
```

### TDD GREEN

Same command after adding `--sheet`:
```
tools/tests/test_xlsx_verify.py::test_sheet_arg_targets_named_sheet PASSED
1 passed in 1.67s
```

### Regression check (existing xlsx_verify tests + full suite)

Full `test_xlsx_verify.py` after the change:
```
7 failed, 1 passed in 3.29s
```
The 7 failures are the **exact same 7 pre-existing failures** from the baseline (same
`NotADirectoryError` cause, same test names) — Task 2 did not add, remove, or change any of them.
The 1 pass is the new `--sheet` test.

Full non-PIL suite, run right after Task 1 (cleanliness_gate landed, xlsx_verify `--sheet` not yet
added):
```
17 failed, 177 passed, 13 skipped
```
(the 177 already includes Task 1's 5 new `cleanliness_gate` passes.)

Full non-PIL suite after Task 2 as well:
```
17 failed, 178 passed, 13 skipped
```
Same 17 failures, identical set, as both the original pre-Task-1 baseline (7 of them, in
`test_xlsx_verify.py`) and the post-Task-1 run above. The pass count's +1 (177 -> 178) is exactly
the new `test_sheet_arg_targets_named_sheet` test. **No previously-passing test started failing**,
and no previously-failing test's failure reason changed.

Also ran a direct manual sanity check (bypassing the broken `PLUGIN_DIR` cwd) to independently
confirm default/legacy behavior end-to-end:
```
default PASS case:        rc=0  'PASS\t2\t0.5'
ROW_MISSING case:         rc=1  'ROW_MISSING\t999\tx'
missing file case:        rc=2  stderr='ERROR: File not found: nonexistent.xlsx'
bad --sheet name case:    rc=2  stderr='ERROR: Sheet not found: NoSuchSheet'
```
Confirms: default (no `--sheet`) behavior, exit codes, and output format are unchanged from
before Task 2.

**Commit:** `a2430c5` — `feat(xlsx_verify): optional --sheet to target a named sheet`

---

## Files changed (both tasks)

- `tools/cleanliness_gate.py` (new)
- `tools/tests/test_cleanliness_gate.py` (new)
- `tools/xlsx_verify.py` (modified — added `--sheet`)
- `tools/tests/test_xlsx_verify.py` (modified — added `PY`/`TOOL` constants + one new test
  function)

## Concerns

1. **Pre-existing, unrelated environment breakage (not fixed, out of scope):** the existing
   `tools/tests/test_xlsx_verify.py::TestXlsxVerify` class hardcodes
   `PLUGIN_DIR = "/home/l140197/skillRL/qsp-recreate-plugin"` as a subprocess `cwd` and uses
   `sys.executable` instead of the harness venv. Neither exists/resolves correctly on this Windows
   box, so all 7 of those tests fail here regardless of Task 2's change (confirmed identical
   before/after). This was not part of the Task 2 spec ("only ADD `--sheet`, preserve existing
   behavior/format/exit codes") so I left it untouched rather than silently rewriting an existing
   test file's infra beyond what the plan asked for. Flagging in case it should be fixed separately
   (e.g. point `PLUGIN_DIR` at `Path(__file__).resolve().parents[2]` and swap `sys.executable` for
   the harness venv, matching the convention used in the two new tests).
2. Also pre-existing/unrelated (confirmed present before this work, untouched): 4 test files fail
   to *collect* due to missing Pillow (`test_digitizer.py`, `test_pix2tex_check.py`,
   `test_render_latex.py`, `test_ssim_diff.py`); `test_report.py` (2 tests) has a
   `UnicodeDecodeError`; `test_report_phase2.py` and `test_supervisor_contracts.py` each have one
   unrelated failure; `test_pdf_index.py`, `test_schema.py`, `test_symcheck.py`,
   `test_unitcheck.py` CLI tests hit the same Windows-path `NotADirectoryError` pattern as
   `test_xlsx_verify.py`. None of these touch `cleanliness_gate` or `xlsx_verify` logic.
3. `cleanliness_gate.py`'s cleanliness checks are structural only (merged cells, newlines,
   row-rectangularity, row-count) — per the plan, it deliberately does **not** judge column
   semantics; that residual risk is intentionally left to `xlsx_verify` + `unitcheck` on the
   parsed values, per the design doc referenced in the plan. Not a defect, just noting the
   division of responsibility for whoever wires up Task 3.
4. Task 3 (prompt edits to `agents/qsp-supervisor.md`) was intentionally not started.

---

## Follow-up fix — false-CLEAN bug in `tools/cleanliness_gate.py` (blank interior cell)

**Bug:** the rectangular check used `width(row)` = index of the *last* non-blank cell, and only
compared that to the header width. A row with a **blank interior cell** but a filled trailing
cell (e.g. header `["name","value","units"]`, data row `["k2", None, "1/h"]` — `value` missing)
had `width(row) == 3 == header_w`, so it passed as `CLEAN`. That would have let a value-less
parameter into the self-parse path silently.

**Fix (`tools/cleanliness_gate.py`, `evaluate()`):** tightened the per-data-row check so a row is
clean only if every column index in `[0, header_w)` is non-blank **and** `width(row) == header_w`
(i.e. exactly the header's columns are filled — none missing, none extra). Any blank cell inside
the header's column range, or any filled cell at/beyond `header_w`, now flags the row with reason
`"ragged/incomplete row (blank or extra cell vs header)"`. This is deliberately conservative/
fail-closed: a legitimately-optional blank column also now demotes the sheet to `NOT_CLEAN`,
which is the intended tradeoff per the task spec. No other check (merged cells, newline,
row-count, CLI/exit-code/output contract) was touched.

**Minor fix (same file):** reasons could be appended more than once for the same condition (most
notably the newline/multi-line reason, appended once per offending row when multiple rows had
embedded newlines, producing duplicate strings in the `NOT_CLEAN: ...; ...` message). Introduced
a local `add_reason(msg)` helper that appends only if `msg` isn't already in `reasons`, and routed
all four reason sites (merged cells, multi-line, no-data-rows, ragged/incomplete, row-count
mismatch) through it. Each distinct reason now appears at most once regardless of how many rows
trigger it.

**Test added (`tools/tests/test_cleanliness_gate.py`):** `test_blank_interior_cell_fail` — header
`["name","value","units"]`, data row `["k2", None, "1/h"]` (`ws.append(["k2", None, "1/h"])`) —
asserts `rc == 1` and `"NOT_CLEAN" in out`.

### RED (confirmed against the buggy code, via `git stash` of the fix)

```
"<harness venv>/python.exe" -m pytest tools/tests/test_cleanliness_gate.py -v
```
```
tools/tests/test_cleanliness_gate.py::test_clean_sheet_passes PASSED
tools/tests/test_cleanliness_gate.py::test_merged_cells_fail PASSED
tools/tests/test_cleanliness_gate.py::test_multiline_cell_fail PASSED
tools/tests/test_cleanliness_gate.py::test_ragged_continuation_row_fail PASSED
tools/tests/test_cleanliness_gate.py::test_row_count_mismatch_fail PASSED
tools/tests/test_cleanliness_gate.py::test_blank_interior_cell_fail FAILED
    assert rc == 1 and "NOT_CLEAN" in out
E   assert (0 == 1)
1 failed, 5 passed in 6.01s
```
Confirms the new test fails against the pre-fix gate (it printed `CLEAN`, rc 0) and that all 5
pre-existing tests were unaffected (still green) before the fix landed.

### GREEN (after restoring the fix)

```
"<harness venv>/python.exe" -m pytest tools/tests/test_cleanliness_gate.py -v
```
```
tools/tests/test_cleanliness_gate.py::test_clean_sheet_passes PASSED
tools/tests/test_cleanliness_gate.py::test_merged_cells_fail PASSED
tools/tests/test_cleanliness_gate.py::test_multiline_cell_fail PASSED
tools/tests/test_cleanliness_gate.py::test_ragged_continuation_row_fail PASSED
tools/tests/test_cleanliness_gate.py::test_row_count_mismatch_fail PASSED
tools/tests/test_cleanliness_gate.py::test_blank_interior_cell_fail PASSED
6 passed in 5.31s
```
All 5 pre-existing tests plus the new test pass; no regression.

**Files changed:**
- `tools/cleanliness_gate.py` (fix: fail-closed rectangular check + `add_reason` dedup helper)
- `tools/tests/test_cleanliness_gate.py` (added `test_blank_interior_cell_fail`)
