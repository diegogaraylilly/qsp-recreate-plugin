"""merge_index_partials.py — assemble per-page partial index files into one agent index file.

Usage:
    python tools/merge_index_partials.py \
        --manifest output/paper/index_main_pdf_1_manifest.json \
        --output   output/paper/index_main_pdf_1.json

The manifest is a JSON object written by the pdf-indexer agent:
    {
      "agent_id": 1,
      "source_file": "main.pdf",
      "partials": ["index_main_pdf_1_p001.json", ...]   # paths relative to manifest dir
    }

On success: writes the merged index, deletes all partials and the manifest.
On failure: leaves partials and manifest intact so the agent can be re-run.
Exit 0 on success, 1 on error.
"""

import argparse
import json
import sys
from pathlib import Path


def merge(manifest_path: Path, output_path: Path) -> None:
    with open(manifest_path) as f:
        manifest = json.load(f)

    agent_id = manifest.get("agent_id")
    source_file = manifest.get("source_file", "")
    partial_names = manifest.get("partials", [])
    manifest_dir = manifest_path.parent

    if not partial_names:
        raise ValueError("Manifest lists no partials")

    # Verify all partials exist before reading any
    partial_paths = []
    missing = []
    for name in partial_names:
        p = manifest_dir / name
        if not p.exists():
            missing.append(str(p))
        else:
            partial_paths.append(p)

    if missing:
        raise FileNotFoundError(
            f"Missing {len(missing)} partial(s): {missing}"
        )

    # Load and sort by page/chunk order (filename contains _p001, _p002, etc.)
    partials = []
    for p in partial_paths:
        with open(p) as f:
            partials.append(json.load(f))

    partials.sort(key=lambda d: d.get("_partial_seq", 0))

    # Determine output structure from first partial
    first = partials[0]
    uses_rows = "rows" in first and "pages" not in first

    if uses_rows:
        # XLSX sheet: merge row arrays
        all_rows = []
        section_type = first.get("section_type", "supplementary_parameters")
        cove_corrections = []
        total_rows = 0
        cove_questions = 0
        corrections_made = 0

        for part in partials:
            all_rows.extend(part.get("rows", []))
            cove_corrections.extend(part.get("cove_corrections", []))
            cov = part.get("coverage", {})
            total_rows += cov.get("total_rows_read", 0)
            cove_questions += cov.get("cove_questions_answered", 0)
            corrections_made += cov.get("corrections_made", 0)

        merged = {
            "agent_id": agent_id,
            "source_file": source_file,
            "rows": all_rows,
            "section_type": section_type,
            "cove_corrections": cove_corrections,
            "coverage": {
                "total_rows_read": total_rows,
                "parameter_rows_found": len(all_rows),
                "cove_questions_answered": cove_questions,
                "corrections_made": corrections_made,
            },
            "verified": all(p.get("verified", True) for p in partials),
        }
    else:
        # PDF: merge pages arrays
        all_pages = []
        cove_corrections = []
        equations = 0
        tables = 0
        figures = 0
        cove_questions = 0
        corrections_made = 0

        for part in partials:
            all_pages.extend(part.get("pages", []))
            cove_corrections.extend(part.get("cove_corrections", []))
            cov = part.get("coverage", {})
            equations += cov.get("equations_found", 0)
            tables += cov.get("parameter_table_rows_found", 0)
            figures += cov.get("figures_found", 0)
            cove_questions += cov.get("cove_questions_answered", 0)
            corrections_made += cov.get("corrections_made", 0)

        merged = {
            "agent_id": agent_id,
            "source_file": source_file,
            "pages": all_pages,
            "cove_corrections": cove_corrections,
            "coverage": {
                "total_pages_read": len(all_pages),
                "equations_found": equations,
                "parameter_table_rows_found": tables,
                "figures_found": figures,
                "cove_questions_answered": cove_questions,
                "corrections_made": corrections_made,
            },
        }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(merged, f, indent=2)

    # Clean up only after successful write
    for p in partial_paths:
        p.unlink()
    manifest_path.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge per-page index partials into one agent index file")
    parser.add_argument("--manifest", required=True, help="Path to manifest JSON")
    parser.add_argument("--output", required=True, help="Path to write merged index JSON")
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    output_path = Path(args.output)

    if not manifest_path.exists():
        print(f"ERROR: manifest not found: {manifest_path}", file=sys.stderr)
        return 1

    try:
        merge(manifest_path, output_path)
        print(f"Merged index written to {output_path}")
        return 0
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
