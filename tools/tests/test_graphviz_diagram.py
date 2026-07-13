"""Tests for graphviz_diagram.py."""
import base64
import pytest
from unittest.mock import patch

from tools.graphviz_diagram import build_topology_diagram, _parse_state_connections


def test_parse_connections_finds_state_in_rhs():
    states = ["A_central", "A_depot"]
    rhs = "-CL/V * A_central + ka * A_depot"
    connections = _parse_state_connections("A_central", rhs, states)
    assert "A_depot" in connections


def test_parse_connections_excludes_self():
    states = ["A_central"]
    connections = _parse_state_connections("A_central", "-CL * A_central", states)
    assert "A_central" not in connections


def test_parse_connections_empty_rhs():
    states = ["A_central", "A_depot"]
    connections = _parse_state_connections("A_central", "", states)
    assert connections == []


def test_build_topology_diagram_returns_base64_or_none():
    odes = [
        {"state": "A_depot", "rhs": "-ka * A_depot"},
        {"state": "A_central", "rhs": "ka * A_depot - CL/V * A_central"},
    ]
    result = build_topology_diagram(odes)
    if result is not None:
        decoded = base64.b64decode(result)
        assert decoded[:8] == b'\x89PNG\r\n\x1a\n'


def test_build_topology_diagram_empty_odes():
    result = build_topology_diagram([])
    assert result is None or isinstance(result, str)


def test_build_topology_diagram_single_state():
    odes = [{"state": "A_central", "rhs": "-k * A_central"}]
    result = build_topology_diagram(odes)
    assert result is None or isinstance(result, str)
