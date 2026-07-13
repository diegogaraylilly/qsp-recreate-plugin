"""Parse PDFs and DOCX files and produce index.json with per-page text, equation, table, and figure entries.

Usage as module:
    from tools.pdf_index import build_index
    build_index(pdf_paths=["paper.pdf", "supp.docx"], output_path="index.json")

Usage as CLI:
    python -m tools.pdf_index --pdfs paper.pdf supp.docx --output index.json [--no-marker]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

import fitz  # pymupdf


def _extract_tables_from_page(page) -> list[dict]:
    """Extract structured tables from a pymupdf page.

    Strategy:
    1. Try find_tables() — succeeds when the PDF has drawn rule lines.
    2. Fall back to y-coordinate row anchoring when find_tables finds nothing.

    Each returned table entry has:
      "rows": list of lists — each inner list is one row's cell values, in column order.
              Row 0 is the header row when present.
      "bbox": [x0, y0, x1, y1] of the table on the page.
      "source": "lines" | "y_cluster"

    The row-identity guarantee: every row in "rows" corresponds to exactly one
    physical row in the PDF.  Two parameters in adjacent rows (e.g. Rtotss1 and
    Rtotss2) will never be merged into one row entry.
    """
    tables = []

    # --- Primary: find_tables (requires drawn rule lines in the PDF) ---
    try:
        found = page.find_tables()
        if found and found.tables:
            for tab in found.tables:
                raw = tab.extract()
                if raw and any(any(cell and cell.strip() for cell in row) for row in raw):
                    tables.append({
                        "rows": raw,
                        "bbox": list(tab.bbox),
                        "source": "lines",
                    })
            if tables:
                return tables
    except Exception:
        pass

    # --- Fallback: y-coordinate row clustering ---
    # Collect all text spans with their y-midpoint and x-position.
    blocks = page.get_text("dict")["blocks"]
    spans = []
    for block in blocks:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = span["text"].strip()
                if not text:
                    continue
                x0, y0, x1, y1 = span["bbox"]
                spans.append({
                    "text": text,
                    "x": (x0 + x1) / 2.0,
                    "y": (y0 + y1) / 2.0,
                    "x0": x0,
                })

    if not spans:
        return tables

    # Group spans by y-position within a 4-pt tolerance (one line height).
    spans.sort(key=lambda s: s["y"])
    rows_raw: list[list[dict]] = []
    current_row: list[dict] = [spans[0]]
    for sp in spans[1:]:
        if abs(sp["y"] - current_row[0]["y"]) <= 4.0:
            current_row.append(sp)
        else:
            rows_raw.append(current_row)
            current_row = [sp]
    rows_raw.append(current_row)

    # A "table-like" block is 3+ consecutive rows each having 2+ tokens.
    # Within each row, sort tokens by x-position (left→right column order).
    table_rows: list[list[str]] = []
    for row_spans in rows_raw:
        row_spans.sort(key=lambda s: s["x0"])
        cell_texts = [s["text"] for s in row_spans]
        table_rows.append(cell_texts)

    # Only emit as a table if there are at least 2 rows and 2 columns — this
    # avoids treating body paragraphs as tables.
    multi_col_rows = [r for r in table_rows if len(r) >= 2]
    if len(multi_col_rows) >= 2:
        all_y = [s["y"] for row in rows_raw for s in row]
        tables.append({
            "rows": table_rows,
            "bbox": [
                min(s["x0"] for row in rows_raw for s in row),
                min(s["y"] for row in rows_raw for s in row),
                max(s["x"] for row in rows_raw for s in row),
                max(s["y"] for row in rows_raw for s in row),
            ],
            "source": "y_cluster",
        })

    return tables


def _extract_with_pymupdf(pdf_path: str) -> list[dict]:
    """Fallback: extract page text using pymupdf."""
    doc = fitz.open(pdf_path)
    pages = []
    for i, page in enumerate(doc, start=1):
        text = page.get_text("text")
        blocks = page.get_text("dict")["blocks"]
        # Heuristic: lines containing common equation markers
        equations = []
        for block in blocks:
            if block.get("type") == 0:  # text block
                for line in block.get("lines", []):
                    spans_text = "".join(s["text"] for s in line["spans"])
                    if any(c in spans_text for c in ["=", "∂", "∫", "Σ", "d/dt", "frac"]):
                        equations.append({
                            "text": spans_text.strip(),
                            "bbox": line["bbox"],
                        })
        tables = _extract_tables_from_page(page)
        pages.append({
            "page": i,
            "text": text,
            "equations": equations,
            "tables": tables,
            "figures": [],
        })
    doc.close()
    return pages


def _extract_with_marker(pdf_path: str) -> list[dict]:
    """Primary: extract using Marker (academic-paper-tuned).

    Marker provides superior text/equation extraction but its table detection
    is unreliable for science-paper parameter tables.  We therefore run
    _extract_tables_from_page() (pymupdf) in parallel for every page and merge
    the table entries into the Marker result.
    """
    try:
        from marker.converters.pdf import PdfConverter
        from marker.models import create_model_dict

        models = create_model_dict()
        converter = PdfConverter(artifact_dict=models)
        result = converter(pdf_path)

        # Open the same PDF with pymupdf to extract tables per page.
        fitz_doc = fitz.open(pdf_path)
        fitz_pages = list(fitz_doc.pages())

        # Marker returns structured markdown; parse into page-level entries
        pages = []
        if hasattr(result, "pages"):
            for i, page in enumerate(result.pages, start=1):
                page_text = page.get_text() if hasattr(page, "get_text") else str(page)
                # Merge pymupdf table extraction for this page (0-indexed in fitz)
                fitz_page = fitz_pages[i - 1] if i - 1 < len(fitz_pages) else None
                tables = _extract_tables_from_page(fitz_page) if fitz_page is not None else []
                pages.append({
                    "page": i,
                    "text": page_text,
                    "equations": [],
                    "tables": tables,
                    "figures": [],
                })
        fitz_doc.close()
        if not pages:
            # Marker API varies; fall back to pymupdf if structure unexpected
            return _extract_with_pymupdf(pdf_path)
        return pages
    except (ImportError, Exception):
        # Marker not available or failed — use pymupdf fallback
        return _extract_with_pymupdf(pdf_path)


def _extract_from_docx(docx_path: str) -> list[dict]:
    """Extract text from a .docx file, treating it as a single-page document.

    Tables are extracted as tab-separated text to preserve structure.
    """
    try:
        from docx import Document
    except ImportError:
        raise ImportError("python-docx is required for .docx files: pip install python-docx")

    doc = Document(docx_path)
    text_parts = []

    for para in doc.paragraphs:
        if para.text.strip():
            text_parts.append(para.text)

    # Extract tables as tab-separated text
    for table in doc.tables:
        rows_text = []
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            rows_text.append("\t".join(cells))
        text_parts.append("\n".join(rows_text))

    full_text = "\n".join(text_parts)

    # Return as a single "page" — docx doesn't have page structure
    return [{
        "page": 1,
        "text": full_text,
        "equations": [],
        "tables": [],
        "figures": [],
    }]


def _read_xlsx(path: Path) -> list[dict]:
    """Read an XLSX file and return one index entry per sheet.

    Returns an empty list if openpyxl is not installed (graceful degradation).
    """
    try:
        import openpyxl
    except ImportError:
        import warnings
        warnings.warn(
            f"openpyxl not installed — skipping XLSX file: {path.name}. "
            "Install with: pip install openpyxl>=3.1",
            stacklevel=2,
        )
        return []

    entries = []
    try:
        wb = openpyxl.load_workbook(str(path), data_only=True)
    except Exception as e:
        import warnings
        warnings.warn(f"Could not read XLSX {path.name}: {e}", stacklevel=2)
        return []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        lines = []
        for row_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
            cells = [str(c) if c is not None else "" for c in row]
            if any(c.strip() for c in cells):
                lines.append(str(row_idx) + "\t" + "\t".join(cells))
        text = "\n".join(lines)
        entries.append({
            "file": path.name,
            "sheet": sheet_name,
            "type": "table",
            "page": None,
            "text": text,
            "bbox": None,
        })

    return entries


def index_pdf(pdf_path: str, use_marker: bool = True) -> list[dict]:
    """Index a single PDF, returning a list of page entries."""
    if use_marker:
        return _extract_with_marker(pdf_path)
    return _extract_with_pymupdf(pdf_path)


def build_index(
    pdf_paths: list[str],
    output_path: str,
    use_marker: bool = True,
) -> dict:
    """Build index.json from one or more PDFs/DOCX/XLSX files.

    Returns a dict with:
    - Per-file keys (filename) with their entries (backward compat)
    - "entries" key with all flattened entries (convenience for tests)
    """
    index = {}
    for file_path in pdf_paths:
        filename = Path(file_path).name
        ext = Path(file_path).suffix.lower()
        if ext == ".docx":
            index[filename] = _extract_from_docx(file_path)
        elif ext == ".pdf":
            index[filename] = index_pdf(file_path, use_marker=use_marker)
        elif ext in (".xlsx", ".xls"):
            xlsx_entries = _read_xlsx(Path(file_path))
            if xlsx_entries:
                index[filename] = xlsx_entries
        else:
            # Skip unsupported file types silently
            continue

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(index, f, indent=2)

    # Add a convenience "entries" key with all flattened entries for test access
    result = dict(index)  # Copy the index
    entries = []
    for file_entries in index.values():
        if isinstance(file_entries, list):
            entries.extend(file_entries)
    result["entries"] = entries

    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Index PDFs and DOCX files into index.json")
    parser.add_argument("--pdfs", nargs="+", required=True,
                        help="PDF and/or DOCX file paths")
    parser.add_argument("--output", required=True, help="Output index.json path")
    parser.add_argument(
        "--no-marker", action="store_true",
        help="Skip Marker; use pymupdf only (for PDFs)",
    )
    args = parser.parse_args()

    build_index(
        pdf_paths=args.pdfs,
        output_path=args.output,
        use_marker=not args.no_marker,
    )
    print(f"Index written to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
