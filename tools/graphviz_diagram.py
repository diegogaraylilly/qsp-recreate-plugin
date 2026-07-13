"""Auto-generate a topology diagram from extracted ODE states and fluxes.

Returns a base64-encoded PNG, or None if the graphviz binary is unavailable.

Usage:
    from tools.graphviz_diagram import build_topology_diagram
    b64 = build_topology_diagram(odes)
"""
from __future__ import annotations

import base64
import re
import tempfile
from pathlib import Path
from typing import Optional


def _parse_state_connections(
    state: str,
    rhs: str,
    all_states: list[str],
) -> list[str]:
    """Return the states that appear in this ODE's RHS (excluding self)."""
    tokens = set(re.findall(r"[A-Za-z_]\w*", rhs))
    return [s for s in all_states if s in tokens and s != state]


def build_topology_diagram(odes: list[dict]) -> Optional[str]:
    """Build a graphviz topology diagram from a list of ODE dicts.

    Each ODE dict must have 'state' and 'rhs' keys.

    Returns:
        Base64-encoded PNG string, or None if graphviz is unavailable.
    """
    if not odes:
        return None

    try:
        import graphviz  # noqa: F401
    except ImportError:
        return None

    try:
        import graphviz as gv

        all_states = [o["state"] for o in odes]
        dot = gv.Digraph(
            comment="Model Topology",
            graph_attr={"rankdir": "LR", "bgcolor": "white", "fontsize": "12"},
            node_attr={
                "shape": "box",
                "style": "filled",
                "fillcolor": "#dbeafe",
                "fontsize": "11",
                "fontname": "Helvetica",
            },
            edge_attr={"fontsize": "10", "fontname": "Helvetica"},
        )

        for state in all_states:
            dot.node(state, state)

        for ode in odes:
            sources = _parse_state_connections(ode["state"], ode["rhs"], all_states)
            for src in sources:
                dot.edge(src, ode["state"])

        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = str(Path(tmpdir) / "topology")
            rendered = dot.render(out_path, format="png", cleanup=True)
            png_bytes = Path(rendered).read_bytes()
            return base64.b64encode(png_bytes).decode("ascii")

    except Exception:
        return None
