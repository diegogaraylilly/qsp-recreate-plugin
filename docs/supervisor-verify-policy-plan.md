> **SUPERSEDED (2026-07-15)** by docs/superpowers/specs/2026-07-15-xlsx-fanout-staged-pivot-design.md. This document describes the ABANDONED self-parse-CLEAN + N=3 policy; the plugin now ALWAYS fans out XLSX (never self-parses) at N=2. Do not implement from this file.

# Supervisor Verify-Policy — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use `- [ ]`.

**Goal:** Implement the finalized supervisor verify/fan-out policy (see `supervisor-verify-policy-design.md`): CLEAN structured regions (params/states/observables) self-parse + deterministic verify; ODEs/dosing/figures always fan out.

**Architecture:** Two new/extended deterministic Python tools in the plugin (`tools/cleanliness_gate.py`, `tools/xlsx_verify.py`), then a reconciling prompt edit to `agents/qsp-supervisor.md`. The tools are unit-tested; the prompt edit is validated by adversarial review + a live run.

**Tech Stack:** Python 3.14 + openpyxl (already a plugin dep), pytest. Run from the plugin repo. Plugin has no venv on this box for running its own tests — use the harness venv: `"C:/Users/.../tda-harness/.venv/Scripts/python.exe"` (openpyxl is installed there).

## Global Constraints
- Deterministic tools only (no LLM in the gate/verifier) — this is the whole point (independent of the model's self-parse).
- `cleanliness_gate.py` FAILs CLOSED: any doubt → NOT_CLEAN (exit 1). Conservative.
- Do NOT edit the frozen guardrail files (`tools/*_gate.py` EXCEPT the new cleanliness_gate which is new, `qsp_priors.yaml`, discipline skills, round-trip-verifier). The supervisor edit (T3) is wiring/advisory but STRENGTHENS zero-trust.
- ODEs, dosing, and figure-sourced values are ALWAYS NOT-CLEAN — never routed to the CLEAN path.

---

### Task 1: `tools/cleanliness_gate.py` (deterministic CLEAN/NOT-CLEAN gate)

**Files:** Create `tools/cleanliness_gate.py`; Test `tools/tests/test_cleanliness_gate.py`

**Interfaces:**
- CLI: `python tools/cleanliness_gate.py --file <path.xlsx> [--sheet <name>] [--expected-rows <N>]`
- Exit 0 + prints `CLEAN` iff the sheet is safely self-parseable; else exit 1 + prints `NOT_CLEAN: <reasons>`.
- Checks (any failure → NOT_CLEAN): (1) no merged cells in the sheet; (2) no cell value contains a newline (multi-line/continuation cell); (3) data rows are rectangular — every non-empty data row has the same count of trailing-nonempty columns as the header row (catches ragged/continuation rows); (4) if `--expected-rows` given, the parsed non-empty data-row count (excluding the header) equals it (catches silent truncation).

- [ ] **Step 1: Write failing tests**

```python
# tools/tests/test_cleanliness_gate.py
import subprocess, sys
from pathlib import Path
import openpyxl

PY = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe"
GATE = str(Path(__file__).resolve().parents[2] / "tools" / "cleanliness_gate.py")

def _wb(tmp, rows, merge=None):
    wb = openpyxl.Workbook(); ws = wb.active
    for r in rows:
        ws.append(r)
    if merge:
        ws.merge_cells(merge)
    p = tmp / "s.xlsx"; wb.save(p); return str(p)

def _run(path, *extra):
    r = subprocess.run([PY, GATE, "--file", path, *extra], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr)

def test_clean_sheet_passes(tmp_path):
    p = _wb(tmp_path, [["name","value","units"],["k1","0.5","1/h"],["k2","1.2","1/h"]])
    rc, out = _run(p, "--expected-rows", "2")
    assert rc == 0 and "CLEAN" in out

def test_merged_cells_fail(tmp_path):
    p = _wb(tmp_path, [["name","value","units"],["k1","0.5","1/h"]], merge="A1:B1")
    rc, out = _run(p); assert rc == 1 and "merged" in out.lower()

def test_multiline_cell_fail(tmp_path):
    p = _wb(tmp_path, [["name","value","units"],["k1","0.5\n(note)","1/h"]])
    rc, out = _run(p); assert rc == 1 and ("multi" in out.lower() or "newline" in out.lower())

def test_ragged_continuation_row_fail(tmp_path):
    p = _wb(tmp_path, [["name","value","units"],["k1","0.5","1/h"],["  continued description only"]])
    rc, out = _run(p); assert rc == 1

def test_row_count_mismatch_fail(tmp_path):
    p = _wb(tmp_path, [["name","value","units"],["k1","0.5","1/h"]])
    rc, out = _run(p, "--expected-rows", "9")
    assert rc == 1 and "count" in out.lower()
```

- [ ] **Step 2: Run to verify FAIL** — `<harness venv python> -m pytest tools/tests/test_cleanliness_gate.py -v` → FAIL (no such file).

- [ ] **Step 3: Implement `tools/cleanliness_gate.py`**

```python
"""Deterministic CLEAN/NOT-CLEAN gate for self-parsing a structured sheet.
CLEAN (exit 0) only if the sheet is unambiguously, deterministically parseable; else NOT_CLEAN
(exit 1) with reasons. Used by qsp-supervisor to decide the self-parse-then-verify path vs the
N=3 fan-out. Conservative: any doubt -> NOT_CLEAN. Does NOT judge column semantics (that residual
risk is covered by xlsx_verify + unitcheck on the parsed values)."""
from __future__ import annotations
import argparse, sys
from pathlib import Path

def evaluate(path: str, sheet: str | None, expected_rows: int | None) -> list[str]:
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[sheet] if sheet else wb.active
    reasons = []
    if ws.merged_cells.ranges:
        reasons.append(f"merged cells present ({len(ws.merged_cells.ranges)})")
    rows = []
    for row in ws.iter_rows(values_only=True):
        cells = [("" if c is None else str(c)) for c in row]
        if any("\n" in c for c in cells):
            reasons.append("multi-line/continuation cell (newline in a cell)")
        if any(c.strip() for c in cells):
            rows.append(cells)
    if not rows:
        reasons.append("no data rows")
        return reasons
    def width(cells):
        w = 0
        for i, c in enumerate(cells):
            if c.strip():
                w = i + 1
        return w
    header_w = width(rows[0])
    for r in rows[1:]:
        if width(r) != header_w:
            reasons.append("ragged rows (a data row's filled-column count != header)")
            break
    if expected_rows is not None and (len(rows) - 1) != expected_rows:
        reasons.append(f"row-count mismatch: {len(rows)-1} data rows != expected {expected_rows} (possible silent truncation)")
    return reasons

def main() -> int:
    ap = argparse.ArgumentParser(description="Deterministic CLEAN/NOT-CLEAN gate for a structured sheet.")
    ap.add_argument("--file", required=True)
    ap.add_argument("--sheet", default=None)
    ap.add_argument("--expected-rows", type=int, default=None)
    a = ap.parse_args()
    if not Path(a.file).exists():
        print(f"NOT_CLEAN: file not found: {a.file}"); return 1
    try:
        reasons = evaluate(a.file, a.sheet, a.expected_rows)
    except Exception as e:
        print(f"NOT_CLEAN: could not evaluate ({e})"); return 1
    if reasons:
        print("NOT_CLEAN: " + "; ".join(reasons)); return 1
    print("CLEAN"); return 0

if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run to verify PASS** — `<harness venv python> -m pytest tools/tests/test_cleanliness_gate.py -v` → all pass.

- [ ] **Step 5: Commit** — `git add tools/cleanliness_gate.py tools/tests/test_cleanliness_gate.py && git commit` (msg `feat(cleanliness_gate): deterministic CLEAN/NOT-CLEAN gate for self-parse`; trailer `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>`).

---

### Task 2: `xlsx_verify.py` — add `--sheet` so it verifies the right sheet

**Files:** Modify `tools/xlsx_verify.py`; Test `tools/tests/test_xlsx_verify.py` (create/extend)

**Interfaces:** add optional `--sheet <name>`; when given, verify claims against that sheet instead of `wb.active`. Preserve existing behavior (default = active sheet), exit codes, and output format exactly.

- [ ] **Step 1: Write failing test** — a 2-sheet workbook; a `(row,value)` that exists only in the non-active sheet PASSes with `--sheet <that>` and FAILs without it.

```python
# tools/tests/test_xlsx_verify.py
import subprocess
from pathlib import Path
import openpyxl
PY = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe"
TOOL = str(Path(__file__).resolve().parents[2] / "tools" / "xlsx_verify.py")
def test_sheet_arg_targets_named_sheet(tmp_path):
    wb = openpyxl.Workbook(); wb.active.title = "first"; wb.active.append(["a","1"])
    ws2 = wb.create_sheet("second"); ws2.append(["k1","0.5"])
    p = tmp_path / "m.xlsx"; wb.save(p)
    ok = subprocess.run([PY, TOOL, "--file", str(p), "--sheet", "second", "--claim", "1,0.5"], capture_output=True, text=True)
    assert ok.returncode == 0 and "PASS" in ok.stdout
    bad = subprocess.run([PY, TOOL, "--file", str(p), "--claim", "1,0.5"], capture_output=True, text=True)
    assert bad.returncode == 1  # active sheet 'first' row 1 has no 0.5
```

- [ ] **Step 2: FAIL** (no `--sheet` arg). **Step 3:** add `--sheet`; in `_verify_claims` accept a `sheet` param and use `wb[sheet]` when provided, else `wb.active`. **Step 4: PASS** + rerun existing xlsx_verify tests if any. **Step 5: Commit** (`feat(xlsx_verify): optional --sheet to target a named sheet`; trailer).

---

### Task 3: Reconcile `agents/qsp-supervisor.md` (prompt surgery — the 6 points)

**Files:** Modify `agents/qsp-supervisor.md`. No unit test (prompt) — validated by the adversarial review (T4, run by the controller) + the live run (T5, run by the expert).

**The 6 edits (all must be mutually consistent — the prior naive attempt failed by doing only some):**
- [ ] **1.** Zero-trust line ~16 ("N=3 … No exceptions"): append an explicit carve-out — "…except a CLEAN region (per the *Data-source verification policy*), which enters after self-parse + deterministic `xlsx_verify`/`unitcheck` PASS."
- [ ] **2.** Add a **Data-source verification policy** section after the zero-trust list: CLEAN = `cleanliness_gate.py` PASS AND component ∈ {params, states, observables}; CLEAN path = self-parse recording source `row` per value → `cleanliness_gate` → `xlsx_verify.py --file … --sheet … --claim row,value` (+ `unitcheck` for units) **before merge, per row** → all PASS merges, any non-PASS demotes the region to NOT-CLEAN fan-out. **ODEs, dosing, figure-sourced = ALWAYS NOT-CLEAN.** When `cleanliness_gate` FAILs → NOT-CLEAN.
- [ ] **3.** "Self-consistency: N=3 fan-out for ALL items" section (~380-391): change the scope line to "This applies to every value extracted via the N=3 fan-out (all NOT-CLEAN regions). CLEAN self-parsed values are verified deterministically per the Data-source verification policy."
- [ ] **4.** Stage 2 planning: replace any LLM "classify clean" wording with "run `cleanliness_gate.py` per structured region; its exit code sets CLEAN/NOT-CLEAN." Extend the checklist counts.
- [ ] **5.** Stage 4 (parameters) + Stage 6 (observables) + the states extraction: add "For each region: if CLEAN, self-parse + xlsx_verify/unitcheck before merge (do NOT dispatch extractors); if NOT-CLEAN, dispatch the N=3 fan-out below." **Leave Stage 3 (equations) UNCHANGED — always fan out.** Reconcile Stage 6's "XLSX … same N=3 fan-out" line with the CLEAN exception.
- [ ] **6.** Stage 1c cleanup: guard the `xlsx_json` deletion — "do NOT delete `xlsx_json` if any region is classified CLEAN (the self-parse reads it)." Retry section (~386-397): "a CLEAN-path verify FAIL demotes to NOT-CLEAN fan-out; it does not use the Reflexion ladder."
- [ ] **Commit** (`feat(qsp-supervisor): source-aware verify policy — CLEAN self-parse+verify / NOT-CLEAN fan-out`; trailer).

## Self-Review
- Spec coverage: cleanliness_gate → T1; xlsx_verify --sheet → T2; all 6 prompt reconciliations → T3. Live test (T5) + adversarial review (T4) are controller/expert steps, not plan tasks.
- No placeholders: T1/T2 have complete code + tests; T3 lists each exact edit point (the prompt text is authored at edit time against the live file, since line numbers drift).
- The prior naive attempt's failures are each addressed: PDF-only verifier → xlsx_verify (T2); LLM judgment → cleanliness_gate (T1); contradictions → edits 1/3/5; merge-before-verify → edit 2 ("before merge, per row"); deleted json → edit 6; unwired branch → edit 5.
