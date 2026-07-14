"""Verify parameter provenance claims against actual XLSX cell content.

Usage:
    python tools/xlsx_verify.py --file <path.xlsx> --claim <row>,<value> [--claim ...] [--sheet <name>]

Exit codes:
    0  — all claims PASS
    1  — at least one claim FAIL or ROW_MISSING
    2  — usage / file error

Output (one line per claim, in order):
    PASS   <row>  <value>
    FAIL   <row>  <value>
    ROW_MISSING  <row>  <value>
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _verify_claims(xlsx_path: str, claims: list[tuple[int, str]], sheet: str | None = None) -> list[str]:
    """Verify each (row, value) claim against the xlsx file.

    Returns a list of result strings: 'PASS', 'FAIL', or 'ROW_MISSING'.
    """
    try:
        import openpyxl
    except ImportError:
        print("ERROR: openpyxl is required: pip install openpyxl>=3.1", file=sys.stderr)
        sys.exit(2)

    try:
        wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    except Exception as e:
        print(f"ERROR: Cannot open {xlsx_path}: {e}", file=sys.stderr)
        sys.exit(2)

    # Default: the first/active sheet (parameter tables are always in sheet 1 or the
    # caller specifies the file path — multi-sheet disambiguation is out of scope).
    # If --sheet is given, target that sheet by name instead.
    if sheet:
        try:
            ws = wb[sheet]
        except KeyError:
            print(f"ERROR: Sheet not found: {sheet}", file=sys.stderr)
            sys.exit(2)
    else:
        ws = wb.active
    max_row = ws.max_row

    results = []
    for row_num, value in claims:
        if row_num < 1 or row_num > max_row:
            results.append("ROW_MISSING")
            continue
        row_cells = [str(cell.value) if cell.value is not None else "" for cell in ws[row_num]]
        if any(value in cell_str for cell_str in row_cells):
            results.append("PASS")
        else:
            results.append("FAIL")

    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify source.row provenance claims against XLSX cell content."
    )
    parser.add_argument("--file", required=True, help="Path to the .xlsx file")
    parser.add_argument(
        "--claim",
        action="append",
        dest="claims",
        metavar="ROW,VALUE",
        help="A provenance claim as '<1-based-row>,<value-substring>'. Repeat for multiple claims.",
    )
    parser.add_argument(
        "--sheet",
        default=None,
        help="Name of the sheet to verify against. Defaults to the workbook's active sheet.",
    )
    args = parser.parse_args()

    if not args.claims:
        parser.error("At least one --claim is required.")

    parsed: list[tuple[int, str]] = []
    for claim_str in args.claims:
        parts = claim_str.split(",", 1)
        if len(parts) != 2:
            print(f"ERROR: Invalid claim format '{claim_str}' — expected ROW,VALUE", file=sys.stderr)
            return 2
        try:
            row_num = int(parts[0].strip())
        except ValueError:
            print(f"ERROR: Row must be an integer, got '{parts[0]}'", file=sys.stderr)
            return 2
        parsed.append((row_num, parts[1].strip()))

    if not Path(args.file).exists():
        print(f"ERROR: File not found: {args.file}", file=sys.stderr)
        return 2

    results = _verify_claims(args.file, parsed, sheet=args.sheet)

    all_pass = True
    for (row_num, value), result in zip(parsed, results):
        print(f"{result}\t{row_num}\t{value}")
        if result != "PASS":
            all_pass = False

    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
