"""Tests for tools/text_verify.py — deterministic text-anchored verification.

Follows the test_observable_guard.py convention: pinned interpreter via
sys.executable, subprocess for the CLI, sys.path.insert for the module.
"""
import os
import pathlib
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import text_verify as tv  # noqa: E402

PY = sys.executable
VERIFY = str(TOOLS / "text_verify.py")

_TDA_ROOT = pathlib.Path(os.environ.get("TDA_ROOT",
                                       pathlib.Path(__file__).resolve().parents[3]))
GOLD = str(_TDA_ROOT / "papers" / "hurez" / "model_artifact.yaml")
HUREZ_DIR = str(_TDA_ROOT / "papers" / "hurez")

requires_gold = pytest.mark.skipif(
    not pathlib.Path(GOLD).exists(),
    reason="Hurez gold not present -- papers/ is a sibling of this repo, not part of it")


def _idx(*lines):
    """A SourceIndex over literal source text, no files needed."""
    return tv.SourceIndex({"src.xlsx": "\n".join(lines)})


def _art(section, item):
    return {section: [item]}


def _param(name, value, units, quote, file="mmc3.xlsx"):
    return {"name": name, "value": value, "units": units,
            "source": {"file": file, "verbatim_text": quote}}


# --- the circularity split: the whole point of the tool ----------------------
# Comparing an artifact value to the artifact's OWN quote proves nothing, because
# the same agent wrote both. These two tests are the two halves that must stay
# independent.

def test_quote_located_but_value_contradicts_it_is_a_mismatch():
    """A real quote paired with the wrong number. Caught by check 2."""
    art = _art("params", _param("k", 999.0, "1/hr", "k = 0.0036 1/hr"))
    res = tv.verify(art, _idx("k\t0.0036\t1/hr"))
    assert res["counts"].get("mismatch") == 1
    assert res["ok"] is False


def test_value_right_but_quote_absent_from_source_is_unlocated():
    """Invented evidence. Caught by check 1, which check 2 cannot see."""
    art = _art("params", _param("k", 0.0036, "1/hr", "k = 0.0036 per hour, Table 9"))
    res = tv.verify(art, _idx("something\telse\tentirely"))
    assert res["counts"].get("unlocated") == 1


def test_both_checks_passing_is_ok():
    art = _art("params", _param("k", 0.0036, "1/hr", "k = 0.0036 1/hr"))
    res = tv.verify(art, _idx("k\t0.0036\t1/hr"))
    assert res["counts"].get("ok") == 1
    assert res["ok"] is True


# --- normalization the real data demanded ------------------------------------

def test_percent_form_backs_a_fraction():
    """Hurez: 'SC bioavailability 87%' backs a stored 0.87. Without this, the
    single correct param reads as a mismatch."""
    art = _art("params", _param("F", 0.87, "dimensionless", "SC bioavailability 87%"))
    res = tv.verify(art, _idx("SC bioavailability 87%"))
    assert res["counts"].get("ok") == 1


def test_case_and_punctuation_insensitive_match():
    """Carried 240 of 326 Hurez params; exact matching carried none of them."""
    art = _art("params", _param("k", 1.5, "L", "k = 1.5 L"))
    res = tv.verify(art, _idx("K  =   1.5   l"))
    assert res["counts"].get("ok") == 1


def test_all_tokens_on_one_row_locates_a_spreadsheet_cell():
    art = _art("params", _param("Vc", 3.0, "L", "Vc = 3.0 L"))
    res = tv.verify(art, _idx("unrelated row", "Vc\t3.0\tL\tcentral volume"))
    assert res["counts"].get("ok") == 1


# --- unit conversion gets its own verdict, not a pass and not a fail ---------

@pytest.mark.parametrize("quote", [
    "anifrolumab 300 mg Q2W SC",     # spaced
    "S95021 300mg Q2W SC",           # unspaced -- \bmg\b silently missed this
])
def test_mass_quoted_value_stored_in_moles_is_converted_not_mismatch(quote):
    """All 8 Hurez dosing entries are quoted in mg and stored in nmol. Failing
    them would cry wolf 8 times out of 8; passing them would hide an unchecked
    molecular-weight conversion."""
    art = _art("dosing", {"compartment": "Drug_SC", "amt": 2067.2661, "units": "nmol",
                          "source": {"file": "paper.pdf", "verbatim_text": quote}})
    res = tv.verify(art, _idx(quote))
    assert res["counts"].get("converted") == 1
    assert res["counts"].get("mismatch") is None
    assert res["ok"] is True          # not fatal


def test_a_molar_quote_with_a_wrong_number_is_still_a_mismatch():
    """The conversion carve-out must not swallow a genuine disagreement."""
    art = _art("dosing", {"compartment": "Drug_SC", "amt": 5000.0, "units": "nmol",
                          "source": {"file": "p.pdf", "verbatim_text": "dose 2000 nmol"}})
    res = tv.verify(art, _idx("dose 2000 nmol"))
    assert res["counts"].get("mismatch") == 1


# --- provenance classes that are not verifiable against the paper ------------

def test_scientist_provided_is_exempt_not_unlocated():
    """A value the paper never printed cannot be located in the paper. All 28
    'not found' entries in the first Hurez measurement were exactly this."""
    art = _art("params", _param("Central", 3.0, "L",
                                "Central compartment volume 3 L - provided by scientist",
                                file="scientist_provided"))
    res = tv.verify(art, _idx("nothing relevant"))
    assert res["counts"].get("exempt") == 1
    assert res["counts"].get("unlocated") is None


def test_missing_verbatim_text_is_no_quote():
    art = _art("params", {"name": "k", "value": 1.0, "units": "L",
                          "source": {"file": "mmc3.xlsx"}})
    res = tv.verify(art, _idx("k\t1.0\tL"))
    assert res["counts"].get("no_quote") == 1


def test_synthesized_name_with_real_value_is_name_unverified():
    """Hurez has Anifrolumab_ka_150mg / _300mg over one source column. The value
    is genuinely in the source; only the disambiguating suffix is invented."""
    art = _art("params", _param("Anifrolumab_ka_150mg", 0.0095, "1/hr",
                                "Anifrolumab_ka_150mg = 0.0095 1/hr"))
    res = tv.verify(art, _idx("Anifrolumab_ka\t0.0095\t1/hr"))
    assert res["counts"].get("name_unverified") == 1
    assert res["counts"].get("unlocated") is None


# --- severity split ----------------------------------------------------------

def test_unlocated_gates_only_under_strict():
    art = _art("params", _param("k", 1.0, "L", "k = 1.0 L per the appendix"))
    res = tv.verify(art, _idx("unrelated"))
    assert res["counts"].get("unlocated") == 1
    assert res["ok"] is True            # reported, not gated
    assert res["ok_strict"] is False    # gated under --strict


def test_cli_exit_codes(tmp_path):
    src = tmp_path / "src.xlsx"          # extension only; content read as text fails -> skip
    art_path = tmp_path / "a.yaml"
    art_path.write_text(yaml.safe_dump(
        _art("params", _param("k", 999.0, "1/hr", "k = 0.0036 1/hr"))), encoding="utf-8")
    r = subprocess.run([PY, VERIFY, "--artifact", str(art_path),
                        "--inputs-dir", str(tmp_path)], capture_output=True, text=True)
    # no readable source in tmp_path -> load failure, exit 2
    assert r.returncode == 2, r.stdout + r.stderr

    r = subprocess.run([PY, VERIFY, "--artifact", str(art_path),
                        "--inputs-dir", str(tmp_path / "nope")],
                       capture_output=True, text=True)
    assert r.returncode == 2


# --- against the real thing --------------------------------------------------

@requires_gold
def test_gold_has_no_value_mismatches():
    """Every value in the frozen reference agrees with its own quote, once the
    percent form and the mg->nmol conversions are accounted for."""
    art = yaml.safe_load(open(GOLD, encoding="utf-8"))
    idx = tv.SourceIndex.from_dir(HUREZ_DIR)
    res = tv.verify(art, idx)
    assert res["counts"].get("mismatch", 0) == 0, [
        f for f in res["findings"] if f["verdict"] == "mismatch"]
    assert res["ok"] is True


@requires_gold
def test_gold_locates_the_large_majority_of_values():
    """Guards against a normalization regression silently gutting coverage: if a
    change drops the located count, this fails rather than quietly verifying
    less. 396 ok + 17 name_unverified + 3 converted at the time of writing."""
    art = yaml.safe_load(open(GOLD, encoding="utf-8"))
    res = tv.verify(art, tv.SourceIndex.from_dir(HUREZ_DIR))
    assert res["counts"].get("ok", 0) >= 390
    assert res["counts"].get("unlocated", 0) <= 25


@requires_gold
def test_gold_all_50_odes_locate_exactly():
    """The ODEs live in mmc6.xlsx as plain text, not typeset PDF math -- which is
    why they match at the strictest tier and why render-comparison was never
    needed for this paper's equations."""
    art = yaml.safe_load(open(GOLD, encoding="utf-8"))
    idx = tv.SourceIndex.from_dir(HUREZ_DIR)
    tiers = [idx.locate(o["source"]["verbatim_text"], name=o["state"]) for o in art["ode"]]
    assert tiers.count("exact") == 50, tiers


# --- the non-quotable provenance classes (contract in qsp-provenance-discipline) ---

@pytest.mark.parametrize("marker,quote", [
    ("by_definition", "pre-dose drug/complex state, IC=0"),
    ("derived", "SS derivation: prod_rate == clear_rate forces IC"),
    ("scenario", "= 0 for no-steroid simulations"),
    ("scientist_provided", "compartment volume 3 L - provided by scientist"),
])
def test_non_quotable_provenance_is_exempt(marker, quote):
    """These values are legitimately absent from the paper. Reporting them as
    'evidence not found' made `unlocated` too noisy to gate on, and hid the
    values whose evidence really is missing."""
    art = _art("params", _param("X", 0.0, "nM", quote, file=marker))
    res = tv.verify(art, _idx("nothing relevant here"))
    assert res["counts"].get("exempt") == 1
    assert res["counts"].get("unlocated") is None


def test_exempt_markers_match_the_documented_contract():
    """The skill's table and the tool's set must not drift apart."""
    skill = (TOOLS.parent / "skills" / "qsp-provenance-discipline" / "SKILL.md").read_text(
        encoding="utf-8")
    for marker in tv.PROVENANCE_EXEMPT:
        assert f"`{marker}`" in skill, f"{marker} is exempt in code but undocumented"


def test_an_unmarked_unquotable_value_is_still_reported():
    """The exemption must be opt-in. A value with prose in verbatim_text and no
    marker is exactly the case that should surface."""
    art = _art("params", _param("X", 0.0, "nM", "pre-dose drug state, IC=0",
                                file="mmc3.xlsx"))
    res = tv.verify(art, _idx("nothing relevant here"))
    assert res["counts"].get("unlocated") == 1
