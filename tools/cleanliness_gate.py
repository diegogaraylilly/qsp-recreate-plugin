"""DEPRECATED (2026-07-15): built for the abandoned self-parse-CLEAN path. The plugin now ALWAYS fans out XLSX (never self-parses), so this gate is unused. Do NOT wire it back in. See docs/superpowers/specs/2026-07-15-xlsx-fanout-staged-pivot-design.md.

Deterministic CLEAN/NOT-CLEAN gate for self-parsing a structured sheet.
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

    def add_reason(msg: str) -> None:
        if msg not in reasons:
            reasons.append(msg)

    if ws.merged_cells.ranges:
        add_reason(f"merged cells present ({len(ws.merged_cells.ranges)})")
    rows = []
    for row in ws.iter_rows(values_only=True):
        cells = [("" if c is None else str(c)) for c in row]
        if any("\n" in c for c in cells):
            add_reason("multi-line/continuation cell (newline in a cell)")
        if any(c.strip() for c in cells):
            rows.append(cells)
    if not rows:
        add_reason("no data rows")
        return reasons
    def width(cells):
        w = 0
        for i, c in enumerate(cells):
            if c.strip():
                w = i + 1
        return w
    header_w = width(rows[0])
    for r in rows[1:]:
        blank_interior = any(not (r[i] if i < len(r) else "").strip() for i in range(header_w))
        if blank_interior or width(r) != header_w:
            add_reason("ragged/incomplete row (blank or extra cell vs header)")
    if expected_rows is not None and (len(rows) - 1) != expected_rows:
        add_reason(f"row-count mismatch: {len(rows)-1} data rows != expected {expected_rows} (possible silent truncation)")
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
