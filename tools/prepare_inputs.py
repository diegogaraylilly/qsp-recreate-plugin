#!/usr/bin/env python
"""Pre-convert source documents into files the indexer agents can actually read.

WHY
---
The indexer is an agent using the Read tool, which cannot parse binary office
formats. Stage 1a therefore pre-converted XLSX to JSON -- but only XLSX. DOCX was
never converted and never appeared in the indexer's dispatch list, so it was
invisible to extraction. Measured on the two unrun papers:

    park      33,210 of 96,653 chars are DOCX  (34%)
    volkova   25,985 of 89,121 chars are DOCX  (29%)

Those are the supplement tables -- `tables1/2/3`, `datas3` -- which is exactly
where parameters live. About a third of each paper would have been skipped
silently.

DESIGN
------
DOCX tables are emitted in the SAME `{file, sheet, rows}` JSON shape as XLSX
sheets, with `sheet` set to `table1`, `table2`, ... That means the extractors need
no change at all: a DOCX table arrives as an `xlsx_region` block with a `rows`
array, which `parameter-extractor` and friends already know how to consume.

DOCX prose goes to a plain `.txt` the indexer can Read directly.

This also replaces the inline python heredoc that used to live in the supervisor
prompt. That block was untested, unversioned, and used `os.listdir`, so it missed
files in nested supplement folders (gadkar has two). This walks recursively.

Chunking behaviour for XLSX is preserved exactly -- same CHUNK_SIZE, same file
names, same JSON keys -- because the supervisor's dispatch rules depend on it.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

# Invoked as `python tools/prepare_inputs.py`, which puts tools/ (not the
# plugin root) at sys.path[0] -- so `from tools import X` fails even when run
# from the plugin root. Same convention as text_verify.py/scientist_inputs.py.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CHUNK_SIZE = 25


def _write_region(out_dir: pathlib.Path, fname: str, sheet: str,
                  rows: list[list[str]]) -> list[str]:
    """Write one region as a full JSON plus chunk JSONs. Returns paths written."""
    written = []
    full = out_dir / f"{fname}__{sheet}.json"
    full.write_text(json.dumps(
        {"file": fname, "sheet": sheet, "total_rows": len(rows),
         "chunk": None, "rows": rows}, indent=2), encoding="utf-8")
    written.append(str(full))

    if len(rows) > CHUNK_SIZE:
        for i, start in enumerate(range(0, len(rows), CHUNK_SIZE)):
            chunk = out_dir / f"{fname}__{sheet}__chunk{i+1}.json"
            chunk.write_text(json.dumps(
                {"file": fname, "sheet": sheet, "total_rows": len(rows),
                 "chunk": i + 1, "chunk_start_row": start,
                 "rows": rows[start:start + CHUNK_SIZE]}, indent=2), encoding="utf-8")
            written.append(str(chunk))
    return written


def prepare_xlsx(path: pathlib.Path, out_dir: pathlib.Path) -> list[str]:
    import openpyxl

    written = []
    wb = openpyxl.load_workbook(path, data_only=True)
    for sheet in wb.sheetnames:
        ws = wb[sheet]
        rows = []
        for row in ws.iter_rows(values_only=True):
            cells = [str(c) if c is not None else "" for c in row]
            if any(c.strip() for c in cells):
                rows.append(cells)
        written += _write_region(out_dir, path.name, sheet, rows)
    return written


def prepare_docx(path: pathlib.Path, out_dir: pathlib.Path) -> list[str]:
    """Tables -> the XLSX row shape; prose -> a .txt the indexer can Read.

    Uses `tools._docx_pandoc` (pandoc's JSON AST), not `python-docx` -- see
    that module's docstring for why: `python-docx` returns an empty string
    for any table cell or paragraph that contains an embedded equation.
    """
    import _docx_pandoc

    written = []
    tables, prose = _docx_pandoc.extract_docx(path)

    for n, rows in enumerate(tables, start=1):
        written += _write_region(out_dir, path.name, f"table{n}", rows)

    if prose:
        txt = out_dir / f"{path.name}__prose.txt"
        txt.write_text(prose, encoding="utf-8")
        written.append(str(txt))
    return written


def _is_junk(path: pathlib.Path) -> bool:
    """Archive noise that is not an input document.

    Supplements downloaded as zips carry macOS AppleDouble resource forks --
    `__MACOSX/._Supplemental model rules.xlsx` -- which share the real file's
    extension but are not workbooks. gadkar has two. Treating them as failures
    would report a conversion error on every gadkar run forever; treating them as
    inputs would hand the indexer garbage. They are neither, so they are skipped.
    Also skips Office lock files (`~$name.docx`).
    """
    if path.name.startswith("~$") or path.name.startswith("._"):
        return True
    return "__MACOSX" in path.parts


def prepare(docs_path: str, output_dir: str) -> dict:
    docs = pathlib.Path(docs_path)
    out_dir = pathlib.Path(output_dir) / "extracted_inputs"
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest: dict = {"pdfs": [], "regions": [], "prose": [], "failed": [],
                      "extracted_dir": str(out_dir)}

    # Recursive: gadkar keeps its supplements in two nested folders, which the
    # previous os.listdir-based version silently skipped.
    all_paths = [p for p in sorted(docs.rglob("*")) if p.is_file() and not _is_junk(p)]

    # Fail fast if any .docx is present and pandoc is missing -- a missing
    # binary should stop the run before converting anything, not surface as
    # a per-file "failed" entry that looks identical to a corrupt document.
    if any(p.suffix.lower() == ".docx" for p in all_paths):
        import _docx_pandoc
        _docx_pandoc.require_pandoc()

    for path in all_paths:
        suf = path.suffix.lower()
        try:
            if suf == ".pdf":
                manifest["pdfs"].append(str(path))       # indexer reads PDFs directly
            elif suf == ".xlsx":
                manifest["regions"] += prepare_xlsx(path, out_dir)
            elif suf == ".docx":
                for w in prepare_docx(path, out_dir):
                    (manifest["prose"] if w.endswith(".txt") else manifest["regions"]).append(w)
        except Exception as e:
            manifest["failed"].append(f"{path.name}: {e}")

    return manifest


def main() -> int:
    # Journal filenames routinely carry a non-breaking hyphen or en-dash
    # (volkova: "IFN‐Mediated", gadkar: "IL‐33"). Printing one to a
    # cp1252 stdout -- the Windows default -- raises UnicodeEncodeError and takes
    # the whole run down before a single file is converted. Same trap that made a
    # contract test permanently dark in this repo.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    ap = argparse.ArgumentParser(
        description="Pre-convert XLSX/DOCX inputs into indexer-readable files")
    ap.add_argument("--docs-path", required=True)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not os.path.isdir(args.docs_path):
        print(f"Error: --docs-path {args.docs_path} is not a directory", file=sys.stderr)
        return 2

    m = prepare(args.docs_path, args.output_dir)

    if args.json:
        print(json.dumps(m, indent=2))
    else:
        for p in m["pdfs"]:
            print(f"PDF\t{p}")
        for p in m["regions"]:
            print(f"REGION\t{p}")
        for p in m["prose"]:
            print(f"PROSE\t{p}")
        for f in m["failed"]:
            print(f"FAILED\t{f}")
        print(f"PREPARED\t{len(m['pdfs'])} pdf, {len(m['regions'])} region, "
              f"{len(m['prose'])} prose, {len(m['failed'])} failed")

    # A file we could not convert is invisible to extraction, which is the exact
    # failure this tool exists to prevent -- so it is an error, not a note.
    return 1 if m["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
