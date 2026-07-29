"""Contract tests for the supervisor agent definition and pipeline behavior.

These tests verify specific constraints and invariants that must hold for the
supervisor orchestration to work correctly.
"""

import re
import sys
import pytest
from pathlib import Path


def test_n3_fanout_is_pre_merge_not_post_merge():
    """N=3 fan-out must fire BEFORE merge, not after all of Stage 3/4 completes.

    This is a contract test: it reads the supervisor agent definition and verifies
    the instruction text encodes the correct ordering constraint.
    """
    supervisor_path = Path(__file__).resolve().parent.parent.parent / "agents" / "qsp-supervisor.md"
    # Explicit utf-8: the default on Windows is cp1252, which raises
    # UnicodeDecodeError on the em-dashes and smart quotes in the agent prose,
    # silently turning this contract test into a permanent error.
    text = supervisor_path.read_text(encoding="utf-8")

    # The old (wrong) language: fan-out triggers "after Stage 4" or "after Stages 3 and 4"
    old_pattern = re.compile(r"after Stages? [34].*fan.out|fan.out.*after Stages? [34]", re.IGNORECASE)
    assert not old_pattern.search(text), (
        "N=3 fan-out must NOT be described as running after Stage 3 or 4 completes. "
        "It must run per-item before merge. Found forbidden pattern in qsp-supervisor.md."
    )

    # The new (correct) language: fan-out is inline in the per-item pipeline
    assert "BEFORE merging" in text or "before merge" in text.lower(), (
        "qsp-supervisor.md must explicitly state that N=3 fan-out runs BEFORE merging "
        "the item into the artifact."
    )


def test_pipeline_headless_emits_expected_fields():
    """Headless pipeline output includes all required artifact fields."""
    import yaml
    import tempfile
    import shutil
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

    # Use the existing mock fixtures
    fixtures_dir = Path(__file__).resolve().parent.parent.parent / "tests" / "fixtures"
    if not fixtures_dir.exists():
        pytest.skip("Fixtures directory not found")

    from pipeline import run_extraction_pipeline

    pdf_files = list(fixtures_dir.glob("*.pdf"))
    if not pdf_files:
        pytest.skip("No mock PDF fixtures found")

    with tempfile.TemporaryDirectory() as tmp:
        # Copy mock PDF to a docs dir
        docs = Path(tmp) / "docs"
        docs.mkdir()
        for f in pdf_files[:1]:
            shutil.copy(f, docs)
        out = Path(tmp) / "output"

        result = run_extraction_pipeline(str(docs), str(out))

        artifact_path = Path(result["artifact_path"])
        assert artifact_path.exists()
        with open(artifact_path, encoding="utf-8") as f:
            art = yaml.safe_load(f)

        required_top_level = ["meta", "states", "params", "ode", "observables",
                               "dosing", "gaps", "provenance_summary"]
        for key in required_top_level:
            assert key in art, f"artifact missing required key: {key}"
