"""Shared DOCX text/table extraction via pandoc's JSON AST.

WHY NOT python-docx
--------------------
`python-docx`'s `cell.text` / `paragraph.text` return an EMPTY STRING for any
table cell or paragraph that contains an embedded equation (docx OMML) --
equations are not text runs. On park's `CTS-18-e70146-s003.docx` this silently
dropped all 53 equations from the 10 supplement tables; the only surviving
content was the equation-number markers ("(1)" ... "(53)") that happened to
sit in their own cell alongside the (now-empty) equation cell.

A prior workaround converted the DOCX to PDF via LibreOffice and read that
instead. This was WORSE: LibreOffice's PDF re-flow corrupts OMML math --
verified on this same file to drop superscripts (`CD8T^pre` -> `CD8Tpre`) and
replace whole terms (`(1-Eff_CD8+)`) with unrenderable glyphs. PDF page layout
is not a math-preserving format; never round-trip DOCX math through a
rendered/paginated intermediate.

`pandoc <file>.docx -t json` parses OMML into LaTeX directly. Verified
byte-faithful against the DOCX's raw `<m:oMath>` XML for all 53 equations in
the file above.

Every caller that needs DOCX text/table content should use this module, not
`python-docx`, so this fix does not need to be re-discovered per call site.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


class PandocMissingError(RuntimeError):
    """Raised when the `pandoc` binary is not on PATH."""


def require_pandoc() -> None:
    """Fail fast with a clear message if `pandoc` is not installed.

    Call this before any DOCX processing, not just on first use inside a
    try/except -- a missing binary should stop the run immediately, not
    surface as a bare FileNotFoundError from deep inside subprocess.run after
    other work has already started.
    """
    if shutil.which("pandoc") is None:
        raise PandocMissingError(
            "pandoc is required to read DOCX supplement files (equations "
            "embedded in DOCX tables cannot be read any other way -- see "
            "tools/_docx_pandoc.py for why). Install with "
            "'sudo apt install pandoc' (Debian/Ubuntu) or "
            "'brew install pandoc' (macOS)."
        )


def pandoc_ast(path: Path) -> dict:
    """Parse one .docx file into pandoc's JSON AST."""
    require_pandoc()
    result = subprocess.run(
        ["pandoc", str(path), "-t", "json"],
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)


def inline_to_str(inline: dict) -> str:
    """Render one pandoc AST inline element as plain text/LaTeX."""
    t = inline.get("t")
    c = inline.get("c")
    if t == "Str":
        return c
    if t in ("Space", "SoftBreak"):
        return " "
    if t == "LineBreak":
        return "\n"
    if t == "Math":
        # c = [{"t": "InlineMath"|"DisplayMath"}, "<latex>"]
        return c[1]
    if t == "Superscript":
        return "^{" + "".join(inline_to_str(i) for i in c) + "}"
    if t == "Subscript":
        return "_{" + "".join(inline_to_str(i) for i in c) + "}"
    if isinstance(c, list) and c and isinstance(c[0], dict) and "t" in c[0]:
        # Emph, Strong, SmallCaps, etc. -- unwrap formatting, keep the text.
        return "".join(inline_to_str(i) for i in c)
    return ""


def blocks_to_str(blocks: list) -> str:
    """Render a list of pandoc AST blocks (Plain/Para) to one text string."""
    parts = []
    for b in blocks:
        if b.get("t") in ("Plain", "Para"):
            parts.append("".join(inline_to_str(i) for i in b.get("c", [])))
    return " ".join(p for p in parts if p).strip()


def table_rows(table_block: dict) -> list[list[str]]:
    """Extract cell text for every row of a pandoc AST `Table` block."""
    # Table = Attr Caption [ColSpec] TableHead [TableBody] TableFoot
    _, _, _, head, bodies, _ = table_block["c"]
    all_rows = list(head[1])  # TableHead = Attr [Row]
    for body in bodies:
        # TableBody = Attr RowHeadColumns [Row] [Row] (intermediate head, body rows)
        _, _, intermediate_head, body_rows = body
        all_rows += intermediate_head
        all_rows += body_rows

    rows = []
    for row in all_rows:
        # Row = Attr [Cell]; Cell = Attr Alignment RowSpan ColSpan [Block]
        cells = [blocks_to_str(cell[4]) for cell in row[1]]
        if any(c.strip() for c in cells):
            rows.append(cells)
    return rows


def extract_docx(path: Path) -> tuple[list[list[list[str]]], str]:
    """Extract every table's rows and all prose text from one .docx file.

    Returns `(tables, prose)` where `tables` is a list of row-lists (one per
    table, in document order) and `prose` is every non-table block joined
    into a single string.
    """
    ast = pandoc_ast(path)
    tables: list[list[list[str]]] = []
    prose_parts: list[str] = []
    for block in ast["blocks"]:
        if block.get("t") == "Table":
            rows = table_rows(block)
            if rows:
                tables.append(rows)
        else:
            text = blocks_to_str([block])
            if text:
                prose_parts.append(text)
    return tables, "\n".join(prose_parts)
