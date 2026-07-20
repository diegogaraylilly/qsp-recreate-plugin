# Dispatch-Completeness Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a deterministic gate that fails when an extractor-owned section (v1: `dosing`) is empty while the raw source documents clearly contain that class's content.

**Architecture:** A pure-Python tool `tools/dispatch_completeness.py` with an importable core (`scan_signals`, `class_has_signal`, `extract_file_text`, `read_inputs_text`, `check_completeness`) and a `--artifact/--inputs-dir/--json` CLI, plus one wiring call in `qsp-supervisor.md` Stage 7. It scans the raw input docs (PDF via fitz, DOCX via python-docx, XLSX via openpyxl), never `index.json`. Pure addition.

**Tech Stack:** Python 3, `fitz` (pymupdf), `python-docx`, `openpyxl`, `pyyaml` — all existing plugin deps. Tests run under the harness venv with `pytest`.

## Global Constraints

- **Pure addition.** Do NOT modify `tda/reward/*`, the gold `papers/*/model_artifact.yaml`, or any existing gate tool.
- **Scan raw inputs, never `index.json`.** The index varied 197 KB vs 3 KB across runs; the raw docs are constant.
- **Generic signals only.** Signal patterns are generic pharmacology vocabulary — no paper-specific values, names, or numbers.
- **Rule:** a class fails iff its artifact section is empty AND the source signal meets threshold. Empty + no signal → PASS (a pure-PD paper must not false-fail).
- **Dosing threshold:** `amount` present (≥1) AND ≥1 of {`route`, `schedule`, `keyword`}.
- **Exit codes:** 0 = all complete/legitimately-empty; 1 = a class is empty despite signal; 2 = indeterminate (no source text could be read — never a false pass).
- **Non-goals:** figure-only or scanned-PDF dosing (text scan can't see it); the `gates=0`/unresolved-symbols problem; non-dosing classes (config makes them addable, but not built in v1).
- **Pinned interpreter for tests:** `PY = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe"`.
- **Run tests from the plugin root** (`qsp-recreate-plugin/`): `"$PY" -m pytest tools/tests/test_dispatch_completeness.py -v`.

---

### Task 1: Signal scanning core

**Files:**
- Create: `qsp-recreate-plugin/tools/dispatch_completeness.py`
- Test: `qsp-recreate-plugin/tools/tests/test_dispatch_completeness.py`

**Interfaces:**
- Produces:
  - `DOSING_SIGNALS: dict[str, re.Pattern]`, `CLASSES: dict[str, dict]`
  - `scan_signals(text: str, signals: dict) -> dict[str, int]`
  - `class_has_signal(text: str, cls_cfg: dict) -> bool`

- [ ] **Step 1: Write the failing test**

Create `qsp-recreate-plugin/tools/tests/test_dispatch_completeness.py`:

```python
"""Tests for tools/dispatch_completeness.py — dispatch-completeness gate.

Convention (matches test_observable_guard.py): pinned venv PY, subprocess for
the CLI, Path(__file__).resolve().parents[1] for tools, importorskip('yaml').
"""
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import dispatch_completeness as dc  # noqa: E402

PY = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe"
GATE = str(TOOLS / "dispatch_completeness.py")
GOLD = "C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/papers/hurez/model_artifact.yaml"


def test_scan_signals_counts_groups():
    hits = dc.scan_signals("300 mg SC given Q2W", dc.DOSING_SIGNALS)
    assert hits["amount"] >= 1
    assert hits["route"] >= 1
    assert hits["schedule"] >= 1


def test_dosing_signal_true_with_amount_and_corroborator():
    assert dc.class_has_signal("anifrolumab 300 mg SC", dc.CLASSES["dosing"]) is True


def test_dosing_signal_false_without_amount():
    # route/keyword present but NO dose amount -> below threshold
    assert dc.class_has_signal("administered orally to patients", dc.CLASSES["dosing"]) is False


def test_dosing_signal_false_on_pure_pd_text():
    assert dc.class_has_signal("IFN signaling drives keratinocyte differentiation.",
                               dc.CLASSES["dosing"]) is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `"$PY" -m pytest tools/tests/test_dispatch_completeness.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'dispatch_completeness'`.

- [ ] **Step 3: Write the minimal implementation**

Create `qsp-recreate-plugin/tools/dispatch_completeness.py`:

```python
"""Dispatch-completeness gate: catch an extractor-owned section that is empty
while the RAW source documents clearly contain that class's content.

Scans the raw inputs (PDF via fitz, DOCX via python-docx, XLSX via openpyxl),
never index.json (which varies run-to-run). If a covered class's artifact section
is empty but the source signal meets threshold, the class was silently dropped.

CLI:
    python tools/dispatch_completeness.py --artifact model_artifact.yaml --inputs-dir docs/hurez
    python tools/dispatch_completeness.py --artifact ... --inputs-dir ... --json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Generic pharmacology vocabulary — NO paper-specific values.
DOSING_SIGNALS = {
    "amount":   re.compile(r"\d+(?:\.\d+)?\s*(?:mg|µg|ug|mcg|nmol|iu|mu|mg/kg)\b", re.I),
    "route":    re.compile(r"\b(?:sc|iv|im|po|subcutaneous|intravenous|intramuscular|oral)\b", re.I),
    "schedule": re.compile(r"\bq\d?w\b|\bqd\b|\bbid\b|\btid\b|\bq\d+h?\b|once[- ]weekly|"
                           r"every \d+ (?:week|day|hour)s?", re.I),
    "keyword":  re.compile(r"administered|infusion|bolus|loading dose|maintenance dose|"
                           r"dosing regimen|dose (?:group|level|arm)", re.I),
}


def _dosing_threshold(hits: dict) -> bool:
    """A real dose amount AND at least one corroborating group."""
    return hits.get("amount", 0) >= 1 and any(
        hits.get(g, 0) >= 1 for g in ("route", "schedule", "keyword"))


CLASSES = {
    "dosing": {"section": "dosing", "signals": DOSING_SIGNALS, "threshold": _dosing_threshold},
}


def scan_signals(text: str, signals: dict) -> dict:
    """Count matches per signal group."""
    return {name: len(rx.findall(text or "")) for name, rx in signals.items()}


def class_has_signal(text: str, cls_cfg: dict) -> bool:
    """True iff the source text meets the class's signal threshold."""
    return bool(cls_cfg["threshold"](scan_signals(text, cls_cfg["signals"])))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `"$PY" -m pytest tools/tests/test_dispatch_completeness.py -v`
Expected: PASS (4 passed).

- [ ] **Step 5: Commit**

```bash
git add tools/dispatch_completeness.py tools/tests/test_dispatch_completeness.py
git commit -m "feat(dispatch-gate): dosing signal scan + threshold"
```

---

### Task 2: Format-general source extraction

**Files:**
- Modify: `qsp-recreate-plugin/tools/dispatch_completeness.py`
- Test: `qsp-recreate-plugin/tools/tests/test_dispatch_completeness.py`

**Interfaces:**
- Produces:
  - `extract_file_text(path: Path) -> str` (routes by suffix: `.pdf`/`.docx`/`.xlsx`/`.xls`; `""` for others)
  - `read_inputs_text(inputs_dir) -> tuple[str, list[str], list[str]]` returns `(joined_text, files_read_ok, files_failed)`

- [ ] **Step 1: Write the failing tests**

Append to `tools/tests/test_dispatch_completeness.py`:

```python
def test_extract_docx(tmp_path):
    docx = pytest.importorskip("docx")
    p = tmp_path / "s.docx"
    d = docx.Document()
    d.add_paragraph("Anifrolumab 300 mg SC every 2 weeks.")
    d.save(str(p))
    assert "300 mg" in dc.extract_file_text(p)


def test_extract_xlsx(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    p = tmp_path / "s.xlsx"
    wb = openpyxl.Workbook()
    wb.active["A1"] = "dose"
    wb.active["B1"] = "150 mg SC"
    wb.save(str(p))
    assert "150 mg" in dc.extract_file_text(p)


def test_extract_pdf(tmp_path):
    fitz = pytest.importorskip("fitz")
    p = tmp_path / "s.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "S95021 300 mg SC Q2W")
    doc.save(str(p)); doc.close()
    assert "300 mg" in dc.extract_file_text(p)


def test_read_inputs_text_joins_and_skips_labels(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook(); wb.active["A1"] = "300 mg IV"; wb.save(str(tmp_path / "a.xlsx"))
    (tmp_path / "model_artifact.yaml").write_text("dosing: []\n", encoding="utf-8")  # not an input ext
    text, ok, failed = dc.read_inputs_text(tmp_path)
    assert "300 mg" in text
    assert ok == ["a.xlsx"]      # the .yaml is ignored
    assert failed == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `"$PY" -m pytest tools/tests/test_dispatch_completeness.py -k extract -v`
Expected: FAIL — `AttributeError: module 'dispatch_completeness' has no attribute 'extract_file_text'`.

- [ ] **Step 3: Implement the extractors**

Append to `tools/dispatch_completeness.py`:

```python
_INPUT_EXTS = {".pdf", ".docx", ".xlsx", ".xls"}


def extract_file_text(path: Path) -> str:
    """Extract plain text from one input file by format. Unknown ext -> ''. """
    path = Path(path)
    suf = path.suffix.lower()
    if suf == ".pdf":
        import fitz
        doc = fitz.open(str(path))
        try:
            return "\n".join(page.get_text() for page in doc)
        finally:
            doc.close()
    if suf == ".docx":
        from docx import Document
        d = Document(str(path))
        parts = [p.text for p in d.paragraphs]
        for tbl in d.tables:
            for row in tbl.rows:
                parts.append(" ".join(c.text for c in row.cells))
        return "\n".join(parts)
    if suf in (".xlsx", ".xls"):
        import openpyxl
        wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
        try:
            parts = []
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    parts.append(" ".join(str(c) for c in row if c is not None))
            return "\n".join(parts)
        finally:
            wb.close()
    return ""


def read_inputs_text(inputs_dir) -> tuple[str, list[str], list[str]]:
    """Read text from every input file under inputs_dir (recursively).

    Returns (joined_text, files_read_ok, files_failed). Per-file failure is
    non-fatal. Skips macOS junk and non-input extensions.
    """
    inputs_dir = Path(inputs_dir)
    chunks: list[str] = []
    ok: list[str] = []
    failed: list[str] = []
    for p in sorted(inputs_dir.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in _INPUT_EXTS:
            continue
        if "__MACOSX" in p.parts or p.name.startswith("._"):
            continue
        try:
            chunks.append(extract_file_text(p))
            ok.append(p.name)
        except Exception:
            failed.append(p.name)
    return "\n".join(chunks), ok, failed
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `"$PY" -m pytest tools/tests/test_dispatch_completeness.py -v`
Expected: PASS (8 passed).

- [ ] **Step 5: Commit**

```bash
git add tools/dispatch_completeness.py tools/tests/test_dispatch_completeness.py
git commit -m "feat(dispatch-gate): format-general source text extraction"
```

---

### Task 3: The gate + CLI, with real-run validation

**Files:**
- Modify: `qsp-recreate-plugin/tools/dispatch_completeness.py`
- Test: `qsp-recreate-plugin/tools/tests/test_dispatch_completeness.py`

**Interfaces:**
- Consumes: `read_inputs_text`, `class_has_signal`, `scan_signals`, `CLASSES` (Tasks 1-2).
- Produces:
  - `check_completeness(artifact: dict, inputs_dir) -> dict` with keys `ok`, `indeterminate`, `failures` (list of `{class, section, signal}`), `read`, `failed_reads`
  - `main() -> int` CLI: `--artifact PATH` (required), `--inputs-dir PATH` (required), `--json`. Exit 0/1/2.

- [ ] **Step 1: Write the failing tests**

Append to `tools/tests/test_dispatch_completeness.py`:

```python
def _artifact(tmp, dosing):
    return {"dosing": dosing}


def _inputs_with(tmp, text):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook(); wb.active["A1"] = text; wb.save(str(tmp / "src.xlsx"))
    return tmp


def test_empty_section_with_signal_fails(tmp_path):
    art = {"dosing": []}
    inp = _inputs_with(tmp_path, "S95021 300 mg SC Q2W")
    res = dc.check_completeness(art, inp)
    assert res["ok"] is False
    assert [f["class"] for f in res["failures"]] == ["dosing"]


def test_empty_section_no_signal_passes(tmp_path):
    art = {"dosing": []}
    inp = _inputs_with(tmp_path, "IFN drives keratinocyte differentiation")
    res = dc.check_completeness(art, inp)
    assert res["ok"] is True and res["failures"] == []


def test_nonempty_section_passes_regardless(tmp_path):
    art = {"dosing": [{"compartment": "SC", "amt": 300, "units": "mg"}]}
    inp = _inputs_with(tmp_path, "300 mg SC")
    res = dc.check_completeness(art, inp)
    assert res["ok"] is True


def test_no_readable_inputs_is_indeterminate(tmp_path):
    res = dc.check_completeness({"dosing": []}, tmp_path)  # empty dir
    assert res["indeterminate"] is True and res["ok"] is False


def test_cli_fail_exit1(tmp_path):
    inp = _inputs_with(tmp_path, "anifrolumab 300 mg SC")
    ap = tmp_path / "model_artifact.yaml"
    ap.write_text("dosing: []\n", encoding="utf-8")
    r = subprocess.run([PY, GATE, "--artifact", str(ap), "--inputs-dir", str(inp), "--json"],
                       capture_output=True, text=True)
    assert r.returncode == 1, r.stderr
    payload = json.loads(r.stdout)
    assert payload["failures"][0]["class"] == "dosing"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `"$PY" -m pytest tools/tests/test_dispatch_completeness.py -k "section or indeterminate or cli" -v`
Expected: FAIL — `AttributeError: ... has no attribute 'check_completeness'`.

- [ ] **Step 3: Implement the gate + CLI**

Append to `tools/dispatch_completeness.py`:

```python
def _section_empty(artifact: dict, section: str) -> bool:
    return not artifact.get(section)


def check_completeness(artifact: dict, inputs_dir) -> dict:
    """For each covered class, fail iff its section is empty AND the source shows
    its signal above threshold. Indeterminate if no source text could be read."""
    text, ok, failed = read_inputs_text(inputs_dir)
    if not ok:
        return {"ok": False, "indeterminate": True, "failures": [],
                "read": ok, "failed_reads": failed}
    failures = []
    for cls, cfg in CLASSES.items():
        if _section_empty(artifact, cfg["section"]) and class_has_signal(text, cfg):
            failures.append({"class": cls, "section": cfg["section"],
                             "signal": scan_signals(text, cfg["signals"])})
    return {"ok": not failures, "indeterminate": False, "failures": failures,
            "read": ok, "failed_reads": failed}


def _load_yaml(path: str):
    import yaml
    try:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    except UnicodeDecodeError:
        print(f"Warning: {path}: non-UTF-8 byte(s) replaced on load", file=sys.stderr)
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return yaml.safe_load(f)


def main() -> int:
    ap = argparse.ArgumentParser(description="Dispatch-completeness gate")
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--inputs-dir", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        artifact = _load_yaml(args.artifact)
    except Exception as e:
        print(f"Error: could not load artifact {args.artifact}: {e}", file=sys.stderr)
        return 2
    if not isinstance(artifact, dict):
        print(f"Error: artifact {args.artifact} did not parse to a mapping", file=sys.stderr)
        return 2

    res = check_completeness(artifact, args.inputs_dir)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        if res["indeterminate"]:
            print("INDETERMINATE: no source text could be read from inputs-dir")
        elif res["ok"]:
            print(f"OK: all covered classes complete or legitimately empty "
                  f"({len(res['read'])} input files scanned)")
        else:
            for f in res["failures"]:
                print(f"MISSING\t{f['class']}\tsection empty but source signal present: {f['signal']}")
    if res["indeterminate"]:
        return 2
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `"$PY" -m pytest tools/tests/test_dispatch_completeness.py -v`
Expected: PASS (13 passed).

- [ ] **Step 5: Validate on the two real runs + gold (deterministic, no pipeline run)**

The gold has `dosing = 8` (non-empty) → PASS. Run 135403 had `dosing = 0` and the raw Hurez source has doses → FAIL. Run this check manually and confirm:

```bash
PY="C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe"
SRC="../papers/hurez"   # raw Hurez inputs (labels ignored by the gate)
# gold artifact (dosing=8) -> exit 0
"$PY" tools/dispatch_completeness.py --artifact ../papers/hurez/model_artifact.yaml --inputs-dir "$SRC"; echo "exit=$?  (expect 0)"
# failed run artifact (dosing=0) -> exit 1
"$PY" tools/dispatch_completeness.py --artifact "C:/Users/L140197/tda_workspace/run_all4_20260716_135403/out/hurez/plugin/output/hurez/model_artifact.yaml" --inputs-dir "$SRC"; echo "exit=$?  (expect 1)"
```
Expected: first `exit=0`, second `exit=1` printing `MISSING dosing`.

- [ ] **Step 6: Commit**

```bash
git add tools/dispatch_completeness.py tools/tests/test_dispatch_completeness.py
git commit -m "feat(dispatch-gate): completeness check + CLI (exit 0/1/2)"
```

---

### Task 4: Wire into the supervisor (Stage 7 + bounded re-dispatch)

**Files:**
- Modify: `qsp-recreate-plugin/agents/qsp-supervisor.md` (Stage 7: Final validation)

**Interfaces:**
- Consumes: the `dispatch_completeness.py` CLI.
- Produces: no code interface — a wiring instruction + a bounded re-dispatch/escalate rule.

- [ ] **Step 1: Add the Stage-7 wiring**

In `qsp-supervisor.md`, **Stage 7: Final validation**, after the observable-guard step (`2b`) and before the symbol-resolution gate (step 3), add:

```markdown
2c. **Run the dispatch-completeness gate.** A whole extractor class can be
    silently skipped (observed: the dosing-extractor produced 0 entries on one
    Hurez run while the paper plainly states doses). This gate scans the RAW
    input documents and fails if a section is empty while the source shows that
    class's signal:
    ```bash
    python tools/dispatch_completeness.py --artifact {output_dir}/model_artifact.yaml --inputs-dir {docs_path}
    ```
    - **Exit 0** → proceed.
    - **Exit 1** (prints `MISSING <class> ...`) → for each named class, dispatch
      that extractor through the normal N=2 fan-out (exactly as in Stages 4-6),
      merge, and re-run this gate. **At most ONE re-dispatch attempt per class.**
      If the class is still empty after a genuine re-dispatch and the signal
      persists, record a `gaps[]` entry ("source shows <class> but none
      extracted") and surface it to the user (escalation trigger 2). Do NOT loop.
    - **Exit 2** (indeterminate — no source text read) → note it in
      `extraction_log.md` and proceed; do not treat as a failure.
    Record the gate result and any re-dispatch in `extraction_log.md`.
```

- [ ] **Step 2: Verify the wiring text**

Run: `grep -n "dispatch_completeness.py" agents/qsp-supervisor.md`
Expected: exactly 1 match, an invocation on `{output_dir}/model_artifact.yaml` with `--inputs-dir {docs_path}`.

- [ ] **Step 3: Full test suite**

Run: `"$PY" -m pytest tools/tests/test_dispatch_completeness.py -v`
Expected: 13 passed. (Pre-existing unrelated failures elsewhere in `tools/tests/` are out of scope — a markdown edit cannot affect them.)

- [ ] **Step 4: Commit**

```bash
git add agents/qsp-supervisor.md
git commit -m "feat(supervisor): wire dispatch-completeness gate into Stage 7"
```

---

## Self-Review

**Spec coverage:**
- §4.1 rule (empty + signal → fail; empty + no signal → pass) → Task 3 `check_completeness` + tests. ✓
- §4.2 dosing signals + threshold (amount + corroborator) → Task 1 `DOSING_SIGNALS` / `_dosing_threshold` + tests. ✓
- §4.3 format-general extraction (PDF/DOCX/XLSX) → Task 2 `extract_file_text` + per-format tests. ✓
- §4.4 CLI contract (exit 0/1/2, --json) → Task 3 `main` + CLI test. ✓
- §4.5 wiring + bounded re-dispatch/escalate → Task 4. ✓
- §5 testing (rule cases, format coverage, gold-survival, real-run validation) → Tasks 1-3 + Task 3 Step 5. ✓
- Non-goals (figure-only, gates=0, non-dosing classes) → not implemented, as intended. ✓

**Placeholder scan:** No TBD/TODO; every code step shows complete code; every command has an expected result. ✓

**Type consistency:** `check_completeness` returns `{ok, indeterminate, failures, read, failed_reads}` used consistently in the CLI and tests; `read_inputs_text` returns `(text, ok, failed)` consumed by `check_completeness`; `CLASSES["dosing"]` shape (`section`/`signals`/`threshold`) used by `class_has_signal` and `check_completeness`. ✓

## Execution Handoff

Plan complete and saved to `qsp-recreate-plugin/docs/superpowers/plans/2026-07-20-dispatch-completeness.md`.
