"""pdf_crop.py — rasterize a PDF page bbox region to PNG.

Usage as module:
    from tools.pdf_crop import extract_region
    extract_region(pdf_path="paper.pdf", page_num=0,
                   bbox=[72, 100, 400, 200], output_png="/tmp/crop.png", dpi=150)

Usage as CLI:
    python tools/pdf_crop.py --pdf paper.pdf --page 0 --bbox 72,100,400,200 \\
        --output /tmp/crop.png [--dpi 150]

Returns JSON to stdout: {"status": "ok", "path": "<output_png>"}
Exit: 0 = ok, 1 = error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import fitz  # pymupdf


def extract_region(
    pdf_path: str,
    page_num: int,
    bbox: "list[float] | None" = None,
    output_png: str | None = None,
    dpi: int = 150,
) -> str:
    """Rasterize a PDF page to PNG. Full page when bbox is None, else the bbox clip.

    Args:
        pdf_path:   Path to the PDF.
        page_num:   0-based page index.
        bbox:       [x0, y0, x1, y1] in PDF user-space units (points), or None for full page.
        output_png: Destination PNG file path (created or overwritten). Required.
        dpi:        Render resolution. 150 is default; use 72 for tests.

    Returns:
        The output_png path (same as input, for convenience).

    Raises:
        FileNotFoundError: if pdf_path does not exist.
        ValueError: if page_num is out of range or output_png is None.
    """
    pdf_path = str(pdf_path)
    if output_png is None:
        raise ValueError("output_png is required")
    if not Path(pdf_path).exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    doc = fitz.open(pdf_path)
    try:
        if page_num < 0 or page_num >= len(doc):
            raise ValueError(
                f"page_num={page_num} out of range for {len(doc)}-page PDF"
            )
        page = doc[page_num]
        zoom = dpi / 72.0  # pymupdf's default is 72 dpi
        mat = fitz.Matrix(zoom, zoom)
        if bbox is None:
            pix = page.get_pixmap(matrix=mat)                       # FULL page
        else:
            x0, y0, x1, y1 = bbox
            pix = page.get_pixmap(matrix=mat, clip=fitz.Rect(x0, y0, x1, y1))
        Path(output_png).parent.mkdir(parents=True, exist_ok=True)
        pix.save(output_png)
    finally:
        doc.close()

    return output_png


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Rasterize a PDF page bbox region to PNG."
    )
    parser.add_argument("--pdf",    required=True, help="Path to PDF")
    parser.add_argument("--page",   required=True, type=int,
                        help="0-based page number")
    parser.add_argument("--bbox",   default=None,
                        help="Comma-separated x0,y0,x1,y1 (omit for full page)")
    parser.add_argument("--output", required=True, help="Output PNG path")
    parser.add_argument("--dpi",    type=int, default=150,
                        help="Render DPI (default: 150)")
    args = parser.parse_args()

    try:
        bbox = None
        if args.bbox is not None:
            bbox = [float(v) for v in args.bbox.split(",")]
            if len(bbox) != 4:
                raise ValueError(f"bbox must have 4 values, got {len(bbox)}")
        path = extract_region(args.pdf, args.page, bbox, args.output, args.dpi)
        print(json.dumps({"status": "ok", "path": path}))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "message": str(exc)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
