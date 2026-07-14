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

def test_blank_interior_cell_fail(tmp_path):
    wb = openpyxl.Workbook(); ws = wb.active
    ws.append(["name","value","units"])
    ws.append(["k2", None, "1/h"])
    p = tmp_path / "s.xlsx"; wb.save(p)
    rc, out = _run(str(p))
    assert rc == 1 and "NOT_CLEAN" in out
