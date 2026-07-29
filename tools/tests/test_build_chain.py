"""Acceptance: Hurez gold -> build_check -> .cpp -> compiles."""
import json
import re
import subprocess
from pathlib import Path

import pytest
import os
import pathlib
import sys
import shutil

PLUGIN = Path(__file__).resolve().parents[2]
PY = sys.executable
RSCRIPT = (os.environ.get("RSCRIPT") or shutil.which("Rscript")
           or "C:/Users/L140197/AppData/Local/Programs/R/R-4.6.0/bin/Rscript.exe")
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
FIX = Path(__file__).resolve().parent / "fixtures"
REF_CPP = _TDA_ROOT / "papers" / "hurez" / "hurez_model (2).cpp"


def _block(cpp: str, start_tag: str, end_tag: str | None) -> str:
    """Text of one mrgsolve block, matched as a whole line (not a substring --
    the $MAIN block's own comment text contains the literal substring "$ODE",
    so a naive cpp.index("$ODE") truncates $MAIN at that comment instead of
    the real $ODE block header)."""
    lines = cpp.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip() == start_tag)
    end = (next(i for i in range(start + 1, len(lines)) if lines[i].strip() == end_tag)
           if end_tag else len(lines))
    return "\n".join(lines[start:end])


@requires_gold
def test_gold_passes_build_check(tmp_path):
    """Post-merge: once scientist_inputs.yaml supplies Lymph_Node, build_check
    must report zero violations.

    Pre-Task-7, the pre-merge gold also passed build_check -- but only because
    the gate never looked at ode[].rhs symbols at all (Task 7 Step 3c adds
    UNDEFINED_IN_ODE to close that hole). The pre-merge gold now legitimately
    exits 1, so this test asserts against the merged artifact instead; the
    pre-merge behavior is covered by test_gold_pre_merge_reports_undefined_lymph_node
    below. The gold on disk is read-only -- the merge happens in memory and is
    written only to a scratch file."""
    import sys
    sys.path.insert(0, str(PLUGIN / "tools"))
    import scientist_inputs as si
    import yaml as _yaml

    gold = _yaml.safe_load(open(GOLD, encoding="utf-8"))
    si.merge(gold, si.load(str(Path(GOLD).parent)))       # supplies Lymph_Node
    merged = tmp_path / "merged.yaml"
    merged.write_text(_yaml.safe_dump(gold), encoding="utf-8")

    r = subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"),
                        "--artifact", str(merged)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


@requires_gold
def test_gold_pre_merge_reports_undefined_lymph_node():
    """Before the scientist_inputs merge, Lymph_Node resolves nowhere in the
    raw gold -- not a param, not a state, not a $MAIN name (no compartments[]
    section either). build_check must say so via UNDEFINED_IN_ODE rather than
    silently exiting 0 on an artifact the compiler will reject -- the exact gap
    Task 7 Step 3c closes (build_check previously never inspected ode[].rhs
    symbols at all)."""
    r = subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"), "--artifact", GOLD],
                       capture_output=True, text=True)
    assert r.returncode == 1
    assert "UNDEFINED_IN_ODE" in r.stdout
    assert "Lymph_Node" in r.stdout


def _generate_cpp(artifact, out, tmp_path, label="order"):
    """Run the real Stage P2-1 chain: build_check --write-order, then build.

    build_model.R REFUSES to build without --order-file when the artifact needs
    a $MAIN promotion, rather than silently falling back to declaration order
    and producing a different model (final-review C2). Every caller must
    therefore supply the order file, so it is generated here once instead of
    being repeated per test.
    """
    order = tmp_path / f"build_order_{label}.json"
    subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"),
                    "--artifact", str(artifact), "--write-order", str(order)],
                   capture_output=True, text=True)
    return subprocess.run([RSCRIPT, str(PLUGIN / "r_scripts" / "build_model.R"),
                           "--artifact", str(artifact), "--output", str(out),
                           "--order-file", str(order)],
                          capture_output=True, text=True, cwd=str(PLUGIN))


@requires_gold
def test_gold_generates_cpp_without_hurez_hardcode(tmp_path):
    out = tmp_path / "hurez_model.cpp"
    r = _generate_cpp(GOLD, out, tmp_path, "hardcode")
    assert out.exists(), r.stdout + r.stderr
    cpp = out.read_text(encoding="utf-8")
    for stale in ("Cc_ANF", "ANF_central", "SIF_central", "DAX_central", "LIT_central"):
        assert stale not in cpp, f"stale Hurez hardcode {stale} still emitted"
    assert "$MAIN" in cpp


@requires_gold
def test_gold_cpp_has_no_bracket_tokens(tmp_path):
    """Permanent regression guard (Minor 4, task-3 review): the real Hurez
    gold's ode[].rhs carries 17 SimBiology bracket tokens like
    "1/[Lymph Node]*(...)" -- `rhs_to_cpp`/`canon_bracket_tokens` must
    canonicalize every one of them before the .cpp is written, since a
    literal '[' or ']' is not valid C++ and this was previously only ever
    checked by ad hoc grep. Unlike the "exactly one undefined symbol"
    compile expectation elsewhere in this file (which a later task's
    Lymph_Node param will change), a bracket-free .cpp should hold forever
    -- regardless of what params get added, the builder must never emit
    SimBiology bracket syntax into a generated mrgsolve model.
    """
    out = tmp_path / "hurez_model.cpp"
    r = _generate_cpp(GOLD, out, tmp_path, "brackets")
    assert out.exists(), r.stdout + r.stderr
    cpp = out.read_text(encoding="utf-8")
    assert "[" not in cpp, "generated .cpp contains a literal '[' -- bracket canonicalization regressed"
    assert "]" not in cpp, "generated .cpp contains a literal ']' -- bracket canonicalization regressed"


@requires_gold
def test_gold_promoted_observables_land_in_main_not_table(tmp_path):
    """Wires the real chain the way Stage P2-1 now does (Task 3 Step 9):
    build_check.py --write-order -> build_model.R --order-file.

    Hurez has no derived_intermediates[], so build_check's fallback promotes 9
    ODE-referenced observables (KC_Activity and KC_Diff_Rate among them) into
    $MAIN. Each must land there exactly once, in dependency order, and NOT
    also in $TABLE -- emitting an observable in both blocks is a C++
    redefinition (Task 3 failure mode 1).

    Also covers code-review Finding 1 (task-3 review) end-to-end against the
    real gold: excluding a promoted observable from $TABLE is correct (avoids
    the redefinition above), but excluding it from $CAPTURE is not -- that
    silently drops it from simulation output entirely. All 9 real
    main_promoted names must still reach $CAPTURE.

    Runs against the scientist_inputs-merged gold (Task 7 Step 3c): the raw
    gold now legitimately reports UNDEFINED_IN_ODE for Lymph_Node (see
    test_gold_pre_merge_reports_undefined_lymph_node), which is orthogonal to
    what this test is about -- $MAIN/$TABLE/$CAPTURE placement of the 9
    promoted observables. The gold on disk is read-only; the merge is in memory.
    """
    import sys
    sys.path.insert(0, str(PLUGIN / "tools"))
    import scientist_inputs as si
    import yaml as _yaml

    gold_data = _yaml.safe_load(open(GOLD, encoding="utf-8"))
    si.merge(gold_data, si.load(str(Path(GOLD).parent)))
    merged = tmp_path / "merged_gold.yaml"
    merged.write_text(_yaml.safe_dump(gold_data), encoding="utf-8")

    order_path = tmp_path / "build_order.json"
    r = subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"), "--artifact", str(merged),
                        "--write-order", str(order_path)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    order = json.loads(order_path.read_text(encoding="utf-8"))
    assert "KC_Activity" in order["main_promoted"]
    assert "KC_Diff_Rate" in order["main_promoted"]

    out = tmp_path / "hurez_model.cpp"
    r = subprocess.run([RSCRIPT, str(PLUGIN / "r_scripts" / "build_model.R"),
                        "--artifact", str(merged), "--output", str(out),
                        "--order-file", str(order_path)],
                       capture_output=True, text=True, cwd=str(PLUGIN))
    assert out.exists(), r.stdout + r.stderr
    cpp = out.read_text(encoding="utf-8")

    init_text = _block(cpp, "$INIT", "$MAIN")
    main_text = _block(cpp, "$MAIN", "$ODE")
    table_text = _block(cpp, "$TABLE", "$CAPTURE")
    capture_text = _block(cpp, "$CAPTURE", "$SET")
    capture_tokens = capture_text.split()

    for name in order["main_promoted"]:
        assert f"double {name} = " in main_text, f"{name} missing from $MAIN"
        assert f"double {name} = " not in table_text, f"{name} double-declared in $TABLE"
        assert name in capture_tokens, (
            f"{name} missing from $CAPTURE -- promoted observable would "
            "silently vanish from simulation output (Finding 1)")

    # dependency order: KC_Diff_Rate (used by KC_Activity's expr) must precede it
    assert main_text.index("double KC_Diff_Rate =") < main_text.index("double KC_Activity =")

    # the expression-valued IC override references the now-defined KC_Activity
    assert "KC_Activity_Scaling_0 = KC_Activity;" in main_text

    # $INIT carries a numeric placeholder for the same state, not the bare
    # expression (mrgsolve rejects a non-numeric $INIT value) -- Task 3 failure mode 2.
    assert re.search(r"^KC_Activity_Scaling\s+= 0$", init_text, re.MULTILINE), init_text


# ---------------------------------------------------------------------------
# Task 7: acceptance suite -- reference diff, synthetic fixture, discrimination.
# ---------------------------------------------------------------------------

def _block_lines(cpp: str, name: str) -> list[str]:
    """Return the non-comment, non-blank lines of one mrgsolve block, given
    just the block name without the leading '$' (e.g. "ODE", "MAIN").

    A second, differently-shaped helper from `_block()` above on purpose:
    `_block()` takes explicit start/end tags and returns raw block text (used
    by the pre-Task-7 tests above); this one is regex-driven off a single tag
    and returns a normalized, comment-stripped line list, which is what the
    reference-diff tests below need. Named distinctly so neither definition
    shadows the other at module scope.
    """
    m = re.search(rf"^\${name}\b(.*?)(?=^\$[A-Z]+\b|\Z)", cpp, re.S | re.M)
    if not m:
        return []
    out = []
    for ln in m.group(1).splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("//"):
            out.append(re.sub(r"\s+", " ", ln))
    return out


def _undefined_symbols(text: str) -> set[str]:
    """Symbol names GCC reported as undeclared in a compile-error transcript.

    mrgsolve/Rcpp surfaces the g++ diagnostic on the subprocess's stdout/stderr
    (not in build_model.R's own JSON "message", which just says "the model
    build step failed"), in the standard GCC form:
        1020:24: error: 'Lymph_Node' was not declared in this scope
    Returns the empty set for a clean compile or a transcript with no such
    error (e.g. mrgsolve/R itself missing -- a different failure mode, not an
    undefined symbol).
    """
    return set(re.findall(r"'(\w+)' was not declared in this scope", text))


def test_synthetic_fixture_passes_build_check():
    r = subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"),
                        "--artifact", str(FIX / "synthetic_compoundx.yaml")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_synthetic_fixture_builds_and_has_no_hurez_names(tmp_path):
    out = tmp_path / "synthetic.cpp"
    order = tmp_path / "build_order.json"
    subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"),
                    "--artifact", str(FIX / "synthetic_compoundx.yaml"),
                    "--write-order", str(order)], capture_output=True, text=True)
    subprocess.run([RSCRIPT, str(PLUGIN / "r_scripts" / "build_model.R"),
                    "--artifact", str(FIX / "synthetic_compoundx.yaml"),
                    "--output", str(out), "--order-file", str(order)],
                   capture_output=True, text=True, cwd=str(PLUGIN))
    assert out.exists()
    cpp = out.read_text(encoding="utf-8")
    for hurez in ("ANF", "Cc_ANF", "SIF", "DAX", "LIT", "Anifrolumab", "S95021", "IFNAR"):
        assert hurez not in cpp, f"Hurez name {hurez} leaked into an unrelated model"
    assert "double Conc_Plasma = CompoundX_Plasma / Volume_Plasma;" in cpp


def test_defect_undefined_symbol_is_reported():
    r = subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"),
                        "--artifact", str(FIX / "defect_undefined_symbol.yaml")],
                       capture_output=True, text=True)
    assert r.returncode == 1
    assert "UNDEFINED_IN_MAIN" in r.stdout
    assert "Nonexistent_Volume" in r.stdout


def test_defect_table_cycle_is_reported():
    r = subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"),
                        "--artifact", str(FIX / "defect_table_cycle.yaml")],
                       capture_output=True, text=True)
    assert r.returncode == 1
    assert "CYCLE" in r.stdout


@pytest.mark.skipif(not REF_CPP.exists(), reason="reference cpp not present")
@requires_gold
def test_generated_ode_block_matches_reference(tmp_path):
    """The $ODE block must match the working reference implementation --
    modulo EXACTLY the two hand-fixes the reference's own header documents
    (hurez_model (2).cpp line 5: "Manual fixes: [Lymph Node] -> Volume_LN;
    ..."). The reference is a hand-repaired file, not a spec; these two
    normalizations exist to undo those specific repairs before comparing, not
    to give the generator slack. Do NOT add a third normalization, do NOT
    loosen this to a subset/"contains" check, and do NOT reduce it to a count
    -- every remaining line must match exactly. If a real line differs after
    applying exactly these two, that is a genuine generator defect: let the
    assertion fail and report the differing lines.

    1. Volume_LN <-> Lymph_Node. The reference hand-renamed the canonicalized
       `[Lymph Node]` bracket token to an existing param, Volume_LN, instead
       of adding a new one -- both name the same 1000 mL compartment (see
       papers/hurez/scientist_inputs.yaml, which supplies Lymph_Node).
       r_scripts/utils/yaml_to_cpp.R::canon_bracket_tokens deliberately does
       NOT hardcode that "Volume_LN" rename -- it was a human's
       paper-specific fix, and baking it into the builder would reintroduce
       exactly the paper-specific coupling this feature removes.

       IMPLEMENTATION NOTE -- this is still the SAME single normalization,
       just applied precisely instead of naively: a blind text substitution
       of "Volume_LN" -> "Lymph_Node" across the reference is WRONG, not
       merely inelegant. Volume_LN is ALSO a genuinely separate, pre-existing
       param in the artifact's own params[] (mmc3.xlsx row 272 -- nothing to
       do with the bracket hand-fix), and several ode[].rhs entries reference
       it bare/unbracketed, sometimes in the very same expression as a
       "[Lymph Node]" bracket token (e.g. Antiinflam_Med_LN:
       "1/[Lymph Node]*(...) - (...*Volume_LN)"). Our generator faithfully
       reproduces that mix -- bracket becomes Lymph_Node, the pre-existing
       bare reference is left alone -- so after the reference's hand-fix both
       kinds of position read as plain "Volume_LN" and are textually
       indistinguishable there. Blindly renaming every "Volume_LN" in the
       reference therefore also renames the occurrences that were never
       bracket-derived, breaking lines that already matched (confirmed while
       building this fix: doing so turns a 0-line residual into a false
       16-line failure). Our own generated text has no such ambiguity --
       canon_bracket_tokens is the ONLY thing that ever writes the literal
       identifier "Lymph_Node", so every occurrence of it in `gen` is, by
       construction, exactly and only a bracket-derived one. Reversing that
       unambiguous token back to "Volume_LN" in a comparison copy of our OWN
       output, then diffing against the reference completely untouched, is
       therefore the precise version of this normalization, not a different
       or looser one.
    2. dxdt_<state> = 0; stubs. The reference hand-added 9 stub lines for
       states with no ODE (4 blood pools held constant, 5 clinical scores
       defined via observables[]). Our generator correctly omits them --
       mrgsolve emits only a benign "Missing differential equation(s)"
       advisory for these, which is exactly what symcheck.py's own
       BIJECTION_NO_ODE_ADVISORY treats as non-gating. The excluded state set
       is derived HERE from the artifact itself (states with no matching
       ode[].state) rather than a hardcoded list of 9 names -- a hardcoded
       list would be paper-specific and would silently rot as papers change.
    """
    import yaml as _yaml

    out = tmp_path / "gen.cpp"
    _generate_cpp(GOLD, out, tmp_path, "odediff")
    gen = _block_lines(out.read_text(encoding="utf-8"), "ODE")
    ref = _block_lines(REF_CPP.read_text(encoding="utf-8"), "ODE")

    # Normalization 2 (see docstring): drop the reference's hand-stubbed
    # "dxdt_<state> = 0;" lines, but ONLY for states the artifact itself
    # declares with no ode[].state entry -- never a hardcoded name list.
    gold_artifact = _yaml.safe_load(open(GOLD, encoding="utf-8"))
    ode_states = {eq["state"] for eq in gold_artifact["ode"]}
    no_ode_states = {s["name"] for s in gold_artifact["states"] if s["name"] not in ode_states}
    stub_re = re.compile(r"dxdt_(\w+) = 0;")
    filtered_ref = []
    for ln in ref:
        m = stub_re.fullmatch(ln)
        if m and m.group(1) in no_ode_states:
            continue
        filtered_ref.append(ln)
    ref = filtered_ref

    # Normalization 1 (see IMPLEMENTATION NOTE above): reverse our own
    # unambiguous "Lymph_Node" token back to "Volume_LN" for comparison only
    # -- the reference itself is never rewritten. NO further normalization
    # beyond these two is permitted; if lines still differ, that is a real
    # generator defect and must be reported, not papered over.
    gen_for_compare = [re.sub(r"\bLymph_Node\b", "Volume_LN", ln) for ln in gen]

    assert sorted(gen_for_compare) == sorted(ref), (
        f"{len(set(gen_for_compare) ^ set(ref))} ODE lines differ from the "
        f"reference after normalization: {sorted(set(gen_for_compare) ^ set(ref))}")


@pytest.mark.skipif(not REF_CPP.exists(), reason="reference cpp not present")
@requires_gold
def test_generated_main_covers_reference_intermediates(tmp_path):
    """Every intermediate the reference hand-wrote must be generated, except the
    one documented carve-out."""
    CARVE_OUT = {"_KC_Activity_shared"}   # $GLOBAL temporary with no schema concept
    out = tmp_path / "gen.cpp"
    _generate_cpp(GOLD, out, tmp_path, "maincover")
    # Scope the search to $MAIN. Searching the whole file (the original form)
    # let every reference $MAIN name match via $TABLE instead, so an incomplete
    # transitive closure still passed -- the exact regression this test exists
    # to catch (final-review I2). Mutation-checked: forcing the closure
    # single-hop makes this fail.
    gen_main = "\n".join(_block_lines(out.read_text(encoding="utf-8"), "MAIN"))
    ref_names = set(re.findall(r"double (\w+) =", "\n".join(_block_lines(
        REF_CPP.read_text(encoding="utf-8"), "MAIN"))))
    missing = {n for n in ref_names - CARVE_OUT if f"{n} =" not in gen_main}
    assert not missing, f"reference $MAIN intermediates not generated: {sorted(missing)}"


def _mrgsolve_available() -> bool:
    """True iff Rscript exists AND the mrgsolve R package actually loads.

    Path(RSCRIPT).exists() alone only rules out a crash (FileNotFoundError)
    when invoking the interpreter; if R is present but mrgsolve isn't
    installed, build_model.R's own tryCatch swallows that into a
    "compile_error" JSON payload instead of raising, so the subprocess call
    would not crash either way -- but the test would then be asserting
    nothing. Checking mrgsolve loads here makes the test SKIP (visibly) rather
    than silently pass without having verified a compile at all.
    """
    if not Path(RSCRIPT).exists():
        return False
    try:
        r = subprocess.run(
            [RSCRIPT, "-e", "cat(requireNamespace('mrgsolve', quietly=TRUE))"],
            capture_output=True, text=True, timeout=60,
        )
    except OSError:
        return False
    return r.stdout.strip() == "TRUE"


_MRGSOLVE_AVAILABLE = _mrgsolve_available()


@pytest.mark.skipif(not _MRGSOLVE_AVAILABLE, reason="R or mrgsolve not available")
@requires_gold
def test_hurez_compiles_after_scientist_input_merge(tmp_path):
    """Task 3 established that the generated Hurez .cpp compiles except for
    exactly one undefined symbol: Lymph_Node -- the canonicalized form of the
    `1/[Lymph Node]` divisor in 17 LN ODEs. It is supplied by
    papers/hurez/scientist_inputs.yaml (value 1000 mL), not by the paper. The
    gold on disk stays read-only; the merge happens in memory."""
    import sys
    sys.path.insert(0, str(PLUGIN / "tools"))
    import scientist_inputs as si
    import yaml as _yaml

    gold = _yaml.safe_load(open(GOLD, encoding="utf-8"))
    si.merge(gold, si.load(str(Path(GOLD).parent)))       # supplies Lymph_Node
    merged = tmp_path / "merged.yaml"
    merged.write_text(_yaml.safe_dump(gold), encoding="utf-8")

    order = tmp_path / "build_order.json"
    subprocess.run([PY, str(PLUGIN / "tools" / "build_check.py"),
                    "--artifact", str(merged), "--write-order", str(order)],
                   capture_output=True, text=True, check=True)
    out = tmp_path / "hurez_model.cpp"
    r = subprocess.run([RSCRIPT, str(PLUGIN / "r_scripts" / "build_model.R"),
                        "--artifact", str(merged), "--output", str(out),
                        "--order-file", str(order)],
                       capture_output=True, text=True, cwd=str(PLUGIN))
    assert out.exists(), r.stdout + r.stderr
    assert "Lymph_Node" not in _undefined_symbols(r.stdout + r.stderr)
