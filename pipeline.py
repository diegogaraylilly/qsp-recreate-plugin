"""Programmatic extraction pipeline — headless mode for testing.

This module replicates what the qsp-supervisor agent does, but as a callable
Python function that doesn't require Claude Code's Agent tool. It uses the
same Python tools (pdf_index, schema, symcheck, unitcheck, render_latex,
ssim_diff) to:

1. Index PDFs
2. Extract equations, parameters, dosing, and observables using heuristic parsing
3. Validate the assembled artifact against the pydantic schema
4. Write model_artifact.yaml and extraction_log.md

The heuristic extractors here are SIMPLER than what the LLM-powered agents do.
They use regex/pattern matching on the indexed text to find known patterns in
the mock paper. For real papers, the Claude Code agent pipeline is needed.

Usage:
    from pipeline import run_extraction_pipeline
    run_extraction_pipeline(docs_path="./docs", output_dir="./output")
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Optional

import yaml

# Ensure tools are importable
_TOOLS_DIR = Path(__file__).parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from tools.pdf_index import build_index  # noqa: E402
from tools.schema import (  # noqa: E402
    ModelArtifact,
    Meta,
    State,
    Param,
    ODE,
    Observable,
    DosingEntry,
    Gap,
    ProvenanceSummary,
    Source,
)
from tools.report import update_section, render
from tools.graphviz_diagram import build_topology_diagram


# --- Heuristic extractors (pattern-matching for known mock paper structures) ---


def _extract_equations_from_text(text: str, filename: str, page_num: int) -> list[dict]:
    """Extract ODE-like expressions from text using regex heuristics."""
    equations = []

    # Pattern: dX/dt = ... (common ODE format)
    ode_pattern = re.compile(
        r"d([A-Za-z_]\w*)/dt\s*=\s*(.+?)(?:\s+\(Equation|\s*$)",
        re.MULTILINE,
    )
    for match in ode_pattern.finditer(text):
        state_name = match.group(1).strip()
        rhs = match.group(2).strip()
        # Clean up HTML entities from reportlab
        rhs = rhs.replace("&nbsp;", "").strip()
        equations.append({
            "state": state_name,
            "rhs": rhs,
            "source": {"file": filename, "page": page_num},
        })

    return equations


def _extract_params_from_text(text: str, filename: str, page_num: int) -> list[dict]:
    """Extract parameters from table-like structures in text."""
    params = []

    # Look for table rows: Name | Value | Units | Description
    # Pattern matches: CL    1.2    L/h    Clearance
    table_row_pattern = re.compile(
        r"^([A-Za-z_]\w*)\s+([\d.]+(?:[eE][+-]?\d+)?)\s+([A-Za-z/\d]+(?:/[A-Za-z]+)?)\s+(.+)$",
        re.MULTILINE,
    )
    for match in table_row_pattern.finditer(text):
        name = match.group(1).strip()
        value_str = match.group(2).strip()
        units = match.group(3).strip()
        description = match.group(4).strip()

        # Skip header rows
        if name.lower() in ("parameter", "name", "symbol", "variable"):
            continue

        try:
            value = float(value_str)
        except ValueError:
            continue

        params.append({
            "name": name,
            "value": value,
            "units": units,
            "description": description,
            "source": {"file": filename, "page": page_num, "table": 1, "row": name},
        })

    # Fallback: look for "X = Y unit" patterns in running text
    inline_pattern = re.compile(
        r"([A-Za-z_]\w*)\s*(?:=|is)\s*([\d.]+)\s*([A-Za-z/]+)"
    )
    for match in inline_pattern.finditer(text):
        name = match.group(1).strip()
        value_str = match.group(2).strip()
        units = match.group(3).strip()

        # Skip if already found in table
        if any(p["name"] == name for p in params):
            continue
        # Skip common words that look like params
        if name.lower() in ("the", "a", "is", "in", "of", "at", "to"):
            continue

        try:
            value = float(value_str)
        except ValueError:
            continue

        params.append({
            "name": name,
            "value": value,
            "units": units,
            "description": "",
            "source": {"file": filename, "page": page_num, "paragraph": 1},
        })

    return params


def _extract_dosing_from_text(
    text: str, filename: str, page_num: int, known_states: list[str]
) -> list[dict]:
    """Extract dosing information from text."""
    dosing = []

    # Collect (amt, units, route_text) tuples from regex matches
    dose_hits = []

    # Pattern 1: "X mg" dose with route keywords AFTER the dose
    dose_pattern = re.compile(
        r"(\d+(?:\.\d+)?)\s*(mg|ug|g)\s+.*?"
        r"(intravenous|IV|oral|PO|subcutaneous|SC|bolus)",
        re.IGNORECASE,
    )
    for match in dose_pattern.finditer(text):
        dose_hits.append((float(match.group(1)), match.group(2), match.group(3).lower()))

    # Pattern 2: route keywords BEFORE the dose ("intravenous bolus dose of 100 mg")
    if not dose_hits:
        dose_pattern_rev = re.compile(
            r"(intravenous|IV|oral|PO|subcutaneous|SC|bolus)\s+.*?"
            r"(\d+(?:\.\d+)?)\s*(mg|ug|g)",
            re.IGNORECASE,
        )
        for match in dose_pattern_rev.finditer(text):
            dose_hits.append((float(match.group(2)), match.group(3), match.group(1).lower()))

    for amt, units, route_text in dose_hits:
        # Map route
        if route_text in ("intravenous", "iv", "bolus"):
            route = "IV"
            compartment = next(
                (s for s in known_states if "central" in s.lower() or s == "A"),
                known_states[0] if known_states else "A_central",
            )
        elif route_text in ("oral", "po"):
            route = "PO"
            compartment = next(
                (s for s in known_states if "depot" in s.lower() or "gut" in s.lower()),
                "A_depot",
            )
        else:
            route = "SC"
            compartment = known_states[0] if known_states else "A_central"

        # Determine schedule
        schedule = "single dose"
        if re.search(r"(daily|QD|BID|TID|weekly|QW)", text, re.IGNORECASE):
            sched_match = re.search(
                r"(daily|QD|BID|TID|weekly|QW|Q2W)", text, re.IGNORECASE
            )
            if sched_match:
                schedule = sched_match.group(1)

        dosing.append({
            "compartment": compartment,
            "amt": amt,
            "units": units,
            "route": route,
            "schedule": schedule,
            "source": {"file": filename, "page": page_num, "section": "Dosing"},
        })

    return dosing


def _extract_observables_from_text(
    text: str,
    filename: str,
    page_num: int,
    known_states: list[str],
    known_params: list[str],
) -> list[dict]:
    """Extract observable definitions from text."""
    observables = []

    # Pattern: Name = expr (unit) or "Name = expr"
    obs_pattern = re.compile(
        r"([A-Za-z_]\w*)\s*=\s*([A-Za-z_]\w*\s*/\s*[A-Za-z_]\w*(?:\s*[+\-*/]\s*[A-Za-z_]\w*)*)"
    )
    for match in obs_pattern.finditer(text):
        name = match.group(1).strip()
        expr = match.group(2).strip()

        # Skip if this looks like an ODE (has d/dt on the line)
        line_start = text.rfind("\n", 0, match.start()) + 1
        line = text[line_start : text.find("\n", match.end())]
        if "d" + name + "/dt" in line or "dA/dt" in line:
            continue

        # Skip if the name is a known state (states aren't observables)
        if name in known_states:
            continue

        # Try to determine units from surrounding text
        units = "ug/L"  # default for concentrations
        units_match = re.search(
            rf"{name}.*?(?:in|units?[:\s]+)\s*([A-Za-z/]+)", text[match.start():]
        )
        if units_match:
            units = units_match.group(1)

        observables.append({
            "name": name,
            "expr": expr,
            "units": units,
            "source": {"file": filename, "page": page_num, "paragraph": 1},
        })

    return observables


# --- Pipeline orchestrator ---


def run_extraction_pipeline(
    docs_path: str,
    output_dir: str,
    use_marker: bool = False,
) -> dict:
    """Run the full extraction pipeline on PDFs in docs_path.

    This is the programmatic (non-agent) version of the supervisor pipeline.
    It uses heuristic extractors instead of LLM-powered agents.

    Args:
        docs_path: Path to directory containing PDF files.
        output_dir: Path to write model_artifact.yaml and extraction_log.md.
        use_marker: Whether to use Marker for PDF parsing (default: False = pymupdf only).

    Returns:
        Dict with extraction summary statistics.
    """
    docs_dir = Path(docs_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    log_entries = []

    def log(msg: str):
        log_entries.append(msg)

    # --- Stage 1: Index documents (PDFs + DOCX) ---
    supported_exts = [".pdf", ".docx"]
    doc_files = sorted(
        f for f in docs_dir.iterdir()
        if f.suffix.lower() in supported_exts
    )
    if not doc_files:
        raise FileNotFoundError(f"No PDF or DOCX files found in {docs_path}")

    log(f"[INDEXING] Found {len(doc_files)} document(s): {[f.name for f in doc_files]}")

    index_path = out_dir / "index.json"
    index = build_index(
        pdf_paths=[str(f) for f in doc_files],
        output_path=str(index_path),
        use_marker=use_marker,
    )
    log(f"[INDEXING] Index written to {index_path}")

    # --- Stage 2: Extract from indexed content ---
    all_equations = []
    all_params = []
    all_dosing = []
    all_observables = []
    known_states = []
    known_param_names = []

    for filename, pages in index.items():
        if not isinstance(pages, list) or filename == "entries":
            continue
        for page_entry in pages:
            page_num = page_entry["page"]
            text = page_entry["text"]

            # Extract equations
            eqs = _extract_equations_from_text(text, filename, page_num)
            for eq in eqs:
                all_equations.append(eq)
                if eq["state"] not in known_states:
                    known_states.append(eq["state"])
                log(f"[EQUATION] Found ODE for state '{eq['state']}' on page {page_num}")

            # Extract parameters
            params = _extract_params_from_text(text, filename, page_num)
            for p in params:
                if p["name"] not in known_param_names:
                    all_params.append(p)
                    known_param_names.append(p["name"])
                    log(f"[PARAMETER] Found '{p['name']}' = {p['value']} {p['units']} on page {page_num}")

    # Second pass for dosing and observables (need states/params populated)
    for filename, pages in index.items():
        if not isinstance(pages, list) or filename == "entries":
            continue
        for page_entry in pages:
            page_num = page_entry["page"]
            text = page_entry["text"]

            # Extract dosing
            doses = _extract_dosing_from_text(text, filename, page_num, known_states)
            for d in doses:
                all_dosing.append(d)
                log(f"[DOSING] Found {d['amt']} {d['units']} {d['route']} to '{d['compartment']}' on page {page_num}")

            # Extract observables
            obs = _extract_observables_from_text(
                text, filename, page_num, known_states, known_param_names
            )
            for o in obs:
                all_observables.append(o)
                log(f"[OBSERVABLE] Found '{o['name']}' = {o['expr']} on page {page_num}")

    # --- Stage 3: Assemble artifact ---
    # Build the first document filename for meta
    first_pdf = doc_files[0].name

    states = []
    for eq in all_equations:
        states.append(State(
            name=eq["state"],
            initial=0.0,
            units="ug",
            source=Source(
                file=eq["source"]["file"],
                page=eq["source"]["page"],
            ),
        ))

    params = []
    for p in all_params:
        source_kwargs = {"file": p["source"]["file"], "page": p["source"].get("page")}
        if "table" in p["source"]:
            source_kwargs["table"] = p["source"]["table"]
        if "row" in p["source"]:
            source_kwargs["row"] = p["source"]["row"]

        params.append(Param(
            name=p["name"],
            value=p["value"],
            units=p["units"],
            source=Source(**source_kwargs),
            confidence="high",
        ))

    odes = []
    for eq in all_equations:
        # Generate a simple LaTeX from the rhs
        latex = eq["rhs"].replace("*", r" \cdot ").replace("/", r"/")
        odes.append(ODE(
            state=eq["state"],
            rhs=eq["rhs"],
            latex=latex,
            source=Source(
                file=eq["source"]["file"],
                page=eq["source"]["page"],
            ),
        ))

    observables = []
    for o in all_observables:
        observables.append(Observable(
            name=o["name"],
            expr=o["expr"],
            units=o["units"],
            source=Source(
                file=o["source"]["file"],
                page=o["source"]["page"],
            ),
        ))

    dosing = []
    for d in all_dosing:
        dosing.append(DosingEntry(
            compartment=d["compartment"],
            amt=d["amt"],
            units=d["units"],
            route=d["route"],
            schedule=d["schedule"],
            source=Source(
                file=d["source"]["file"],
                page=d["source"].get("page"),
                section=d["source"].get("section"),
            ),
        ))

    # Identify gaps
    gaps = []
    # Check if all ODE symbols are resolved
    for eq in all_equations:
        rhs = eq["rhs"]
        # Simple symbol extraction (not as robust as sympy)
        symbols_in_rhs = set(re.findall(r"[A-Za-z_]\w*", rhs))
        symbols_in_rhs -= {"dt", "exp", "log", "sin", "cos", "pow"}
        for sym in symbols_in_rhs:
            if sym not in known_states and sym not in known_param_names:
                gaps.append(Gap(
                    field=sym,
                    reason=f"Symbol '{sym}' in ODE for {eq['state']} not found in extracted params or states",
                    suggested_action="ask user",
                ))
                log(f"[GAP] Unresolved symbol '{sym}' in ODE for state '{eq['state']}'")

    # Provenance summary
    provenance = ProvenanceSummary(
        total_params=len(params),
        high_confidence=sum(1 for p in params if p.confidence.value == "high"),
        med_confidence=sum(1 for p in params if p.confidence.value == "med"),
        low_confidence=sum(1 for p in params if p.confidence.value == "low"),
        round_trip_verified=0,  # No round-trip in headless mode
    )

    # Build artifact
    artifact = ModelArtifact(
        meta=Meta(
            paper_title="Extracted Model",
            doi="unknown",
            model_name="extracted_model",
            extraction_date=str(date.today()),
            pdf_files=[f.name for f in doc_files],
        ),
        states=states,
        params=params,
        ode=odes,
        observables=observables,
        dosing=dosing,
        gaps=gaps,
        provenance_summary=provenance,
    )

    # --- Stage 4: Write outputs ---
    artifact_path = out_dir / "model_artifact.yaml"
    artifact_dict = artifact.model_dump()
    # Convert enums to strings for YAML serialization
    for p in artifact_dict.get("params", []):
        if hasattr(p.get("confidence"), "value"):
            p["confidence"] = p["confidence"].value

    with open(artifact_path, "w") as f:
        yaml.dump(artifact_dict, f, sort_keys=False, default_flow_style=False)

    log(f"[OUTPUT] Artifact written to {artifact_path}")

    # Write extraction log
    log_path = out_dir / "extraction_log.md"
    log_content = "# Extraction Log\n\n"
    log_content += f"Date: {date.today()}\n\n"
    log_content += f"## Summary\n\n"
    log_content += f"- States: {len(states)}\n"
    log_content += f"- Parameters: {len(params)}\n"
    log_content += f"- ODEs: {len(odes)}\n"
    log_content += f"- Observables: {len(observables)}\n"
    log_content += f"- Dosing entries: {len(dosing)}\n"
    log_content += f"- Gaps: {len(gaps)}\n\n"
    log_content += "## Events\n\n"
    for entry in log_entries:
        log_content += f"- {entry}\n"

    with open(log_path, "w") as f:
        f.write(log_content)

    log(f"[OUTPUT] Log written to {log_path}")

    # --- Stage 5: Write Phase 1 HTML scaffold ---
    _ode_dicts = [
        {
            "state": o.state,
            "rhs": o.rhs,
            "latex": o.latex,
            "source": o.source.model_dump(exclude_none=True),
            "ssim_score": None,
            "latex_b64": None,
        }
        for o in artifact.ode
    ]
    _param_dicts = [
        {
            "name": p.name,
            "value": p.value,
            "units": p.units,
            "confidence": p.confidence.value if hasattr(p.confidence, "value") else p.confidence,
            "source": p.source.model_dump(exclude_none=True),
            "lower_bound": p.lower_bound,
            "upper_bound": p.upper_bound,
        }
        for p in artifact.params
    ]
    _gap_dicts = [
        {
            "field": g.field,
            "reason": g.reason,
            "suggested_action": g.suggested_action,
        }
        for g in artifact.gaps
    ]

    _graphviz_b64 = build_topology_diagram(
        [{"state": o.state, "rhs": o.rhs} for o in artifact.ode]
    )

    update_section(str(out_dir), "meta", "info", {
        "paper_title": artifact.meta.paper_title,
        "doi": artifact.meta.doi,
        "phases_complete": 1,
    })
    update_section(str(out_dir), "phase1", "odes", _ode_dicts)
    update_section(str(out_dir), "phase1", "parameters", _param_dicts)
    update_section(str(out_dir), "phase1", "gaps", _gap_dicts)
    update_section(str(out_dir), "phase1", "model_schematic", {
        "paper_crop_b64": None,
        "graphviz_b64": _graphviz_b64,
    })

    html_path = render(str(out_dir))
    log(f"[OUTPUT] HTML scaffold written to {html_path}")

    return {
        "states": len(states),
        "params": len(params),
        "odes": len(odes),
        "observables": len(observables),
        "dosing": len(dosing),
        "gaps": len(gaps),
        "artifact_path": str(artifact_path),
        "log_path": str(log_path),
        "html_path": str(html_path),
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Run the QSP extraction pipeline (headless mode)"
    )
    parser.add_argument(
        "--docs", default="./docs",
        help="Path to directory containing PDF files",
    )
    parser.add_argument(
        "--output", default=None,
        help="Path to write output files (default: output/<paper_name> derived from --docs)",
    )
    parser.add_argument(
        "--marker", action="store_true",
        help="Use Marker for PDF parsing (requires marker-pdf)",
    )
    args = parser.parse_args()

    output_dir = args.output if args.output else f"./output/{Path(args.docs).name}"

    result = run_extraction_pipeline(
        docs_path=args.docs,
        output_dir=output_dir,
        use_marker=args.marker,
    )
    print(f"\nExtraction complete:")
    print(f"  States:      {result['states']}")
    print(f"  Parameters:  {result['params']}")
    print(f"  ODEs:        {result['odes']}")
    print(f"  Observables: {result['observables']}")
    print(f"  Dosing:      {result['dosing']}")
    print(f"  Gaps:        {result['gaps']}")
    print(f"\n  Artifact: {result['artifact_path']}")
    print(f"  Log:      {result['log_path']}")
