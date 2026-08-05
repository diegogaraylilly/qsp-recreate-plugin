"""Dispatch-completeness gate: catch an extractor-owned section that is empty
while the RAW source documents clearly contain that class's content.

Scans the raw inputs (PDF via fitz, DOCX via pandoc, XLSX via openpyxl),
never index.json (which varies run-to-run). If a covered class's artifact section
is empty but the source signal meets threshold, the class was silently dropped.

CLI:
    python tools/dispatch_completeness.py --artifact model_artifact.yaml --inputs-dir docs/hurez
    python tools/dispatch_completeness.py --artifact ... --inputs-dir ... --json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Generic pharmacology vocabulary — NO paper-specific values.
DOSING_SIGNALS = {
    "amount":   re.compile(r"\d+(?:\.\d+)?\s*(?:mg/kg|(?:mg|µg|μg|ug|mcg|nmol|iu|mu)(?!\s*/))\b", re.I),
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
        # Uses tools._docx_pandoc, not python-docx directly -- python-docx's
        # `.text` returns an empty string for any cell/paragraph containing
        # an embedded equation, silently dropping signal instead of erroring.
        import _docx_pandoc

        tables, prose = _docx_pandoc.extract_docx(path)
        parts = [prose] if prose else []
        for rows in tables:
            for row in rows:
                parts.append(" ".join(row))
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
