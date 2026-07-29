"""Tests for schema v2 — new sections plus the gold-survival migration."""
import subprocess
import sys
from pathlib import Path

import pytest
import os
import pathlib

yaml = pytest.importorskip("yaml")

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import schema  # noqa: E402

PY = sys.executable
# --- portability -------------------------------------------------------------
# These were absolute paths on one developer's machine, so the whole file failed
# for anyone else instead of skipping. `papers/` is a SIBLING of this repo, not
# part of it, so its absence is normal and must skip rather than fail.
_TDA_ROOT = pathlib.Path(os.environ.get("TDA_ROOT",
                                        pathlib.Path(__file__).resolve().parents[3]))

GOLD = str(_TDA_ROOT / "papers" / "hurez" / "model_artifact.yaml")

requires_gold = pytest.mark.skipif(
    not pathlib.Path(GOLD).exists(),
    reason="Hurez gold not present -- papers/ is a sibling of this repo, not part of it")


@requires_gold
def test_gold_validates_unchanged():
    """The Hurez gold must load under v2 with no edits to the gold itself."""
    data = yaml.safe_load(open(GOLD, encoding="utf-8"))
    schema.ModelArtifact(**data)  # raises ValidationError on failure


def test_confidence_accepts_medium_and_med():
    assert schema.Confidence("medium") is schema.Confidence.medium
    assert schema.Confidence("med") is schema.Confidence.med


def test_state_initial_accepts_expression():
    s = schema.State(name="KC_Activity_Scaling", initial="KC_Activity",
                     units="cells/mm2-hr", source={"file": "x"})
    assert s.initial == "KC_Activity"


def test_state_initial_still_accepts_float():
    s = schema.State(name="A", initial=3.5, units="nmol", source={"file": "x"})
    assert s.initial == 3.5


def test_param_note_is_declared():
    p = schema.Param(name="p", value=1.0, units="L", confidence="high",
                     source={"file": "x"}, note="a note")
    assert p.note == "a note"


def test_source_sheet_is_declared():
    src = schema.Source(file="mmc3.xlsx", sheet="Parameters Reference VP", row="271")
    assert src.sheet == "Parameters Reference VP"


def test_extra_field_is_rejected():
    with pytest.raises(Exception):
        schema.Source(file="x.xlsx", nonsense_field="boom")


def test_compartment_pk_requires_volume_param():
    with pytest.raises(Exception):
        schema.Compartment(name="Central", kind="pk", volume_param=None)


def test_compartment_depot_forbids_volume_param():
    with pytest.raises(Exception):
        schema.Compartment(name="Anifrolumab_SC", kind="depot", volume_param="Central")


def test_compartment_depot_valid_with_null_volume():
    c = schema.Compartment(name="Anifrolumab_SC", kind="depot", volume_param=None)
    assert c.kind is schema.CompartmentKind.depot


def test_derived_intermediate_rejects_blank_expr():
    with pytest.raises(Exception):
        schema.DerivedIntermediate(name="X", expr="   ")


@requires_gold
def test_new_sections_default_to_empty():
    data = yaml.safe_load(open(GOLD, encoding="utf-8"))
    art = schema.ModelArtifact(**data)
    assert art.compartments == []
    assert art.derived_intermediates == []
