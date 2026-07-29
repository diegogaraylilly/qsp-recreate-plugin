"""Tests for tools/scientist_inputs.py — the human-supplied value channel."""
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import scientist_inputs as si  # noqa: E402


def _write(tmp_path, doc):
    p = tmp_path / "scientist_inputs.yaml"
    p.write_text(yaml.safe_dump(doc), encoding="utf-8")
    return str(tmp_path)


def test_absent_file_is_not_an_error(tmp_path):
    assert si.load(str(tmp_path)) == []


def test_malformed_yaml_raises(tmp_path):
    (tmp_path / "scientist_inputs.yaml").write_text("inputs: [unclosed", encoding="utf-8")
    with pytest.raises(si.InputsError):
        si.load(str(tmp_path))


def test_confirmed_with_null_value_raises(tmp_path):
    d = _write(tmp_path, {"version": 1, "inputs": [
        {"symbol": "Central", "kind": "compartment_volume",
         "value": None, "status": "confirmed"}]})
    with pytest.raises(si.InputsError):
        si.load(d)


def test_only_confirmed_rows_merge(tmp_path):
    inputs = [
        {"symbol": "Central", "value": 3.0, "units": "L", "status": "confirmed",
         "rationale": "3 L, 70 kg human"},
        {"symbol": "Peripheral", "value": 3.0, "units": "L", "status": "proposed",
         "basis": "prior"},
        {"symbol": "Thymus", "value": None, "status": "needed"},
    ]
    art = {"params": []}
    si.merge(art, inputs)
    assert [p["name"] for p in art["params"]] == ["Central"]
    p = art["params"][0]
    assert p["source"]["file"] == "scientist_provided"
    assert p["value"] == 3.0
    # The human's own wording is preserved verbatim, and a provenance stamp is
    # appended so the value can be audited later -- an unstamped human-injected
    # number was indistinguishable from a paper quote.
    assert "3 L, 70 kg human" in p["source"]["verbatim_text"]
    assert "scientist_provided, merged " in p["source"]["verbatim_text"]
    # Traced to a source by a human, not suggested by a prior.
    assert p["confidence"] == "high"
    assert "prior-derived" not in p["source"]["verbatim_text"]


def test_collision_with_extracted_param_raises():
    art = {"params": [{"name": "Central", "value": 2.5, "units": "L",
                       "confidence": "high", "source": {"file": "mmc3.xlsx"}}]}
    inputs = [{"symbol": "Central", "value": 3.0, "units": "L",
               "status": "confirmed", "rationale": "r"}]
    with pytest.raises(si.InputsError) as ei:
        si.merge(art, inputs)
    assert "2.5" in str(ei.value) and "3.0" in str(ei.value)


def test_merge_is_idempotent(tmp_path):
    inputs = [{"symbol": "Blood", "value": 5.0, "units": "L",
               "status": "confirmed", "rationale": "r"}]
    art = {"params": []}
    si.merge(art, inputs)
    si.merge(art, inputs)
    assert len(art["params"]) == 1


def test_remerge_with_changed_value_raises():
    """An artifact already holding a scientist_provided value from an earlier
    run, re-merged against a scientist_inputs.yaml the scientist has since
    corrected, must not silently keep the stale number."""
    art = {"params": [{"name": "Lymph_Node", "value": 1000.0, "units": "mL",
                       "confidence": "high",
                       "source": {"file": "scientist_provided", "verbatim_text": "old"}}]}
    inputs = [{"symbol": "Lymph_Node", "value": 1200.0, "units": "mL",
               "status": "confirmed", "rationale": "corrected"}]
    with pytest.raises(si.InputsError) as ei:
        si.merge(art, inputs)
    assert "Lymph_Node" in str(ei.value)
    assert "1000.0" in str(ei.value) and "1200.0" in str(ei.value)


def test_remerge_with_unchanged_value_still_noops():
    """Guard against over-correcting: a true re-run with the same value must
    remain a silent no-op, not start raising."""
    art = {"params": [{"name": "Lymph_Node", "value": 1000.0, "units": "mL",
                       "confidence": "high",
                       "source": {"file": "scientist_provided", "verbatim_text": "old"}}]}
    inputs = [{"symbol": "Lymph_Node", "value": 1000.0, "units": "mL",
               "status": "confirmed", "rationale": "unchanged"}]
    si.merge(art, inputs)
    assert len(art["params"]) == 1
    assert art["params"][0]["value"] == 1000.0


def test_duplicate_confirmed_rows_different_values_raises():
    """Two confirmed rows for the same symbol in one file, with different
    values, must not resolve to 'first wins.'"""
    art = {"params": []}
    inputs = [
        {"symbol": "Foo", "value": 10.0, "units": "L", "status": "confirmed", "rationale": "a"},
        {"symbol": "Foo", "value": 99.0, "units": "L", "status": "confirmed", "rationale": "b"},
    ]
    with pytest.raises(si.InputsError) as ei:
        si.merge(art, inputs)
    assert "Foo" in str(ei.value)
    assert "10.0" in str(ei.value) and "99.0" in str(ei.value)


def test_duplicate_confirmed_rows_identical_values_is_noop():
    art = {"params": []}
    inputs = [
        {"symbol": "Foo", "value": 10.0, "units": "L", "status": "confirmed", "rationale": "a"},
        {"symbol": "Foo", "value": 10.0, "units": "L", "status": "confirmed", "rationale": "b"},
    ]
    si.merge(art, inputs)
    assert [p["name"] for p in art["params"]] == ["Foo"]


def test_remerge_with_differing_units_raises():
    """Units are part of the value: the same number under a different unit is
    a real discrepancy, not a no-op."""
    art = {"params": [{"name": "Lymph_Node", "value": 1000.0, "units": "mL",
                       "confidence": "high",
                       "source": {"file": "scientist_provided", "verbatim_text": "old"}}]}
    inputs = [{"symbol": "Lymph_Node", "value": 1000.0, "units": "L",
               "status": "confirmed", "rationale": "unit changed"}]
    with pytest.raises(si.InputsError) as ei:
        si.merge(art, inputs)
    assert "Lymph_Node" in str(ei.value)


def test_unreferenced_symbol_warns_but_does_not_raise():
    """A scientist may pre-supply a value for a later run. Warn, never fail."""
    art = {"params": [], "ode": [{"state": "X", "rhs": "-k*X"}]}
    inputs = [{"symbol": "Unused_Volume", "value": 1.0, "units": "L",
               "status": "confirmed", "rationale": "supplied ahead of time"}]
    warnings = si.unreferenced(art, inputs)
    assert warnings == ["Unused_Volume"]
    si.merge(art, inputs)          # must still merge
    assert [p["name"] for p in art["params"]] == ["Unused_Volume"]


PRIORS = {"compartment_volumes": {
    "physiological": {"Blood": {"value": 5.0, "units": "L", "basis": "70 kg human"}},
    "pk": {"Central_mAb": {"value": 3.0, "units": "L", "basis": "typical mAb Vc"}},
}}


def test_propose_matches_physiological_prior():
    r = si.propose("Blood", "physiological", PRIORS)
    assert r["value"] == 5.0 and r["status"] == si.STATUS_PROPOSED
    assert r["basis"] == "70 kg human"


def test_propose_returns_none_when_no_prior():
    assert si.propose("Volume_Thymus", "physiological", PRIORS) is None


def test_propose_never_returns_confirmed():
    assert si.propose("Blood", "physiological", PRIORS)["status"] != si.STATUS_CONFIRMED


def test_write_stubs_creates_file_and_appends(tmp_path):
    residuals = [{"symbol": "Blood", "kind": "physiological",
                  "context": "divisor 1/Blood in d(Auto_Ab_Bl)/dt"},
                 {"symbol": "Volume_Thymus", "kind": "physiological",
                  "context": "divisor 1/Volume_Thymus"}]
    added = si.write_stubs(str(tmp_path), residuals, PRIORS)
    assert {a["symbol"] for a in added} == {"Blood", "Volume_Thymus"}
    rows = si.load(str(tmp_path))
    by = {r["symbol"]: r for r in rows}
    assert by["Blood"]["status"] == si.STATUS_PROPOSED and by["Blood"]["value"] == 5.0
    assert by["Volume_Thymus"]["status"] == si.STATUS_NEEDED
    assert by["Volume_Thymus"]["value"] is None


def test_write_stubs_never_overwrites_a_confirmed_row(tmp_path):
    (tmp_path / "scientist_inputs.yaml").write_text(yaml.safe_dump({
        "version": 1, "inputs": [{"symbol": "Blood", "value": 4.7, "units": "L",
                                  "status": "confirmed", "rationale": "measured"}]}),
        encoding="utf-8")
    si.write_stubs(str(tmp_path), [{"symbol": "Blood", "kind": "physiological",
                                    "context": "x"}], PRIORS)
    rows = {r["symbol"]: r for r in si.load(str(tmp_path))}
    assert rows["Blood"]["value"] == 4.7
    assert rows["Blood"]["status"] == "confirmed"


def test_write_stubs_raises_on_bare_list_top_level(tmp_path):
    """A hand-edit that collapses the top level to a bare list must not be
    treated as 'no existing file' -- that would silently discard every row,
    including human-confirmed ones, on the very next write_stubs() call."""
    p = tmp_path / "scientist_inputs.yaml"
    p.write_text(yaml.safe_dump(
        [{"symbol": "Blood", "value": 4.7, "units": "L",
          "status": "confirmed", "rationale": "measured"}]), encoding="utf-8")
    before = p.read_bytes()
    with pytest.raises(si.InputsError):
        si.write_stubs(str(tmp_path), [{"symbol": "Volume_Thymus",
                                        "kind": "physiological", "context": "x"}], PRIORS)
    assert p.read_bytes() == before


def test_write_stubs_raises_on_unparseable_yaml(tmp_path):
    """Unparseable YAML must raise InputsError (not some raw yaml.YAMLError,
    and not a silent overwrite) and must leave the file untouched."""
    p = tmp_path / "scientist_inputs.yaml"
    p.write_text("inputs: [unclosed", encoding="utf-8")
    before = p.read_bytes()
    with pytest.raises(si.InputsError):
        si.write_stubs(str(tmp_path), [{"symbol": "Volume_Thymus",
                                        "kind": "physiological", "context": "x"}], PRIORS)
    assert p.read_bytes() == before


def test_write_stubs_still_creates_file_when_genuinely_absent(tmp_path):
    """Regression guard for the fix above: a docs_path with no existing
    scientist_inputs.yaml at all is the normal first-run case and must still
    work -- only an existing-but-unsafe-to-read file should raise."""
    assert not (tmp_path / "scientist_inputs.yaml").exists()
    added = si.write_stubs(str(tmp_path), [{"symbol": "Blood",
                                            "kind": "physiological", "context": "x"}], PRIORS)
    assert {a["symbol"] for a in added} == {"Blood"}
    assert (tmp_path / "scientist_inputs.yaml").exists()


def test_real_qsp_priors_yaml_loads_and_proposes_blood(tmp_path):
    """The other four propose()/write_stubs() tests all use a hand-built
    in-memory PRIORS dict, so a YAML syntax or structural error in the real
    tools/qsp_priors.yaml would never be caught. Load the real file and
    exercise propose() against it. Assert only on the specific keys the code
    depends on, not exact dict equality, so this stays resilient to someone
    later adding more prior entries."""
    import yaml as _yaml

    priors_path = TOOLS / "qsp_priors.yaml"
    with open(priors_path, "r", encoding="utf-8") as f:
        real_priors = _yaml.safe_load(f)

    assert "compartment_volumes" in real_priors
    assert "physiological" in real_priors["compartment_volumes"]
    assert "pk" in real_priors["compartment_volumes"]

    row = si.propose("Blood", "physiological", real_priors)
    assert row is not None
    assert row["status"] == "proposed"
    assert isinstance(row["value"], (int, float))


# --- compartments[]-driven prior lookup (final-review I5/I6) -------------------
# Before this, propose() took `kind` as a string hand-typed into supervisor prose
# and the pk table was keyed `Central_mAb` -- a name no paper uses -- so the whole
# pk tier was unreachable and compartments[] was read by nothing.

_ART_COMPARTMENTS = {"compartments": [
    {"name": "Central", "kind": "pk", "volume_param": "Central", "units": "L"},
    {"name": "Lymph_Node", "kind": "physiological", "volume_param": "Volume_LN", "units": "mL"},
    {"name": "Anifrolumab_SC", "kind": "depot", "volume_param": None},
]}


def _real_priors():
    root = Path(__file__).resolve().parents[1]
    return yaml.safe_load(open(root / "qsp_priors.yaml", encoding="utf-8"))


def test_kind_for_resolves_by_name_and_by_volume_param():
    assert si.kind_for("Central", _ART_COMPARTMENTS) == "pk"
    assert si.kind_for("Lymph_Node", _ART_COMPARTMENTS) == "physiological"
    # symcheck may report either the compartment name or its volume param
    assert si.kind_for("Volume_LN", _ART_COMPARTMENTS) == "physiological"
    assert si.kind_for("Nonexistent", _ART_COMPARTMENTS) is None
    assert si.kind_for("Central", None) is None


def test_pk_prior_tier_is_reachable_with_a_real_symbol_name():
    """Regression for the unreachable pk tier: `Central` must now hit."""
    r = si.propose("Central", "pk", _real_priors())
    assert r is not None and r["status"] == si.STATUS_PROPOSED
    assert isinstance(r["value"], (int, float))


def test_prior_match_is_case_and_separator_insensitive():
    pri = _real_priors()
    for spelling in ("Central", "central", "V_Central", "volume_central"):
        assert si.propose(spelling, "pk", pri) is not None, spelling


def test_kind_must_match_the_prior_family():
    """A physiological symbol must not pick up a pk prior, or vice versa."""
    pri = _real_priors()
    assert si.propose("Blood", "pk", pri) is None
    assert si.propose("Central", "physiological", pri) is None


def test_write_stubs_resolves_kind_from_compartments(tmp_path):
    added = si.write_stubs(
        str(tmp_path),
        [{"symbol": "Central", "context": "1/Central in d(X)/dt"},
         {"symbol": "Volume_Thymus", "context": "1/Volume_Thymus in d(Y)/dt"}],
        _real_priors(),
        artifact=_ART_COMPARTMENTS,
    )
    by = {a["symbol"]: a for a in added}
    # kind came from compartments[], not from a hand-typed string
    assert by["Central"]["status"] == si.STATUS_PROPOSED
    # no compartment, no prior -> asks the human, suggests nothing
    assert by["Volume_Thymus"]["status"] == si.STATUS_NEEDED
    assert by["Volume_Thymus"]["value"] is None


def test_depot_never_receives_a_volume_prior(tmp_path):
    """A depot is amount-only; suggesting a volume for it would be wrong."""
    added = si.write_stubs(
        str(tmp_path),
        [{"symbol": "Anifrolumab_SC", "context": "dosing target"}],
        _real_priors(), artifact=_ART_COMPARTMENTS)
    assert added[0]["status"] == si.STATUS_NEEDED


def test_explicit_kind_overrides_the_compartment(tmp_path):
    added = si.write_stubs(
        str(tmp_path),
        [{"symbol": "Central", "kind": "physiological", "context": "c"}],
        _real_priors(), artifact=_ART_COMPARTMENTS)
    # forced to the physiological family, where `Central` has no entry
    assert added[0]["status"] == si.STATUS_NEEDED


def test_prior_derived_value_is_marked_and_downgraded():
    """A textbook default a human clicked through must not look like a source
    quote. Before this, everything merged as confidence 'high' with the prior's
    own wording sitting in verbatim_text, reading exactly like a quotation."""
    art = {"params": []}
    si.merge(art, [{"symbol": "Central", "value": 3.0, "units": "L",
                    "status": "confirmed", "rationale": "accepted the default",
                    "basis": "typical mAb central volume"}])
    p = art["params"][0]
    assert p["confidence"] == "med"          # a prior is a default, not evidence
    assert "prior-derived" in p["source"]["verbatim_text"]
    assert "needs source confirmation" in p["source"]["verbatim_text"]


def test_merge_date_is_pinnable_for_reproducible_builds():
    """SOURCE_DATE_EPOCH keeps the stamp deterministic when that matters."""
    import os as _os
    old = _os.environ.get("SOURCE_DATE_EPOCH")
    _os.environ["SOURCE_DATE_EPOCH"] = "1700000000"   # 2023-11-14
    try:
        art = {"params": []}
        si.merge(art, [{"symbol": "Blood", "value": 5.0, "units": "L",
                        "status": "confirmed", "rationale": "Table S4"}])
        assert "2023-11-14" in art["params"][0]["source"]["verbatim_text"]
    finally:
        if old is None:
            _os.environ.pop("SOURCE_DATE_EPOCH", None)
        else:
            _os.environ["SOURCE_DATE_EPOCH"] = old
