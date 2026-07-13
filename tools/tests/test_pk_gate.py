"""Tests for the terminal-HL check in gate_metrics.R.

Failure-class coverage:
  A spurious multiplier on the elimination term inflates the effective k_el,
  compressing the terminal half-life well below the expected range for the
  drug class.  The model compiles and produces a stable concentration-time
  profile — the error is only detectable by comparing the simulated HL to
  the expected drug-class range.

  - CORRECT 2-compartment mAb-like model → HL check PASS.
  - BROKEN model (inflated k_el via spurious multiplier) → HL check FAIL.
  - Model without elimination → HL check FAIL at the upper bound.

Tests run minimal R simulations directly to avoid any dependency on the full
mrgsolve harness build.  Skipped if R + mrgsolve unavailable.
"""
from __future__ import annotations

import json
import subprocess
import shutil
import sys
import textwrap
import tempfile
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# R availability (shared pattern with test_structural_gate.py)
# ---------------------------------------------------------------------------

def _mrgsolve_available() -> bool:
    if not shutil.which("Rscript"):
        try:
            r = subprocess.run(
                ["bash", "-c", "module load R 2>/dev/null && which Rscript"],
                capture_output=True, text=True, timeout=15,
            )
            if not r.stdout.strip():
                return False
        except Exception:
            return False
    try:
        r = subprocess.run(
            ["bash", "-c",
             "module load R 2>/dev/null && Rscript -e "
             "\"cat(requireNamespace('mrgsolve', quietly=TRUE))\""],
            capture_output=True, text=True, timeout=30,
        )
        return "TRUE" in r.stdout
    except Exception:
        return False


skip_no_r = pytest.mark.skipif(
    not _mrgsolve_available(),
    reason="R + mrgsolve not available"
)

PLUGIN_ROOT = Path(__file__).resolve().parent.parent.parent
GATE_METRICS_R = PLUGIN_ROOT / "r_scripts" / "utils" / "gate_metrics.R"

# ---------------------------------------------------------------------------
# Helper: run a tiny R script that sources gate_metrics.R and returns JSON
# ---------------------------------------------------------------------------

def _run_r(r_code: str) -> dict:
    script = textwrap.dedent(f"""\
        suppressPackageStartupMessages({{
            library(mrgsolve); library(jsonlite); library(dplyr)
        }})
        source("{GATE_METRICS_R}")
        {r_code}
    """)
    import os
    env = dict(os.environ)
    env.pop("R_HOME", None)
    # Prefer module-loaded R
    shell_cmd = f"module load R 2>/dev/null; Rscript --vanilla /dev/stdin <<'REOF'\n{script}\nREOF"
    try:
        r = subprocess.run(
            ["bash", "-c", shell_cmd],
            capture_output=True, text=True, timeout=120, env=env,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("R script timed out")

    lines = [l for l in r.stdout.strip().split("\n") if l.strip()]
    if not lines:
        pytest.fail(f"No R output.\nstderr: {r.stderr[-1000:]}")
    try:
        return json.loads(lines[-1])
    except json.JSONDecodeError:
        pytest.fail(f"Could not parse JSON from R:\n{r.stdout[-500:]}\n{r.stderr[-500:]}")


# ---------------------------------------------------------------------------
# Component 2 tests
# ---------------------------------------------------------------------------

@skip_no_r
def test_correct_pk_hl_passes():
    """A standard 2-cmt mAb with HL ~18 days (432 hr) → HL check PASS.

    Parameters representative of a typical IgG1/IgG4 mAb:
      CL = 0.153 L/day = 0.006375 L/hr
      Vc = 2.93 L  →  k10 = CL/Vc = 0.002176 1/hr
      Q  = 0.937 L/day = 0.039 L/hr
      Vp = 3.30 L
      k12 = Q/Vc = 0.01331 1/hr
      k21 = Q/Vp = 0.01182 1/hr

    Analytical HL for a 2-cmt model:
      λ_z ≈ (k10 + k12 + k21 - sqrt((k10+k12+k21)² - 4*k10*k21)) / 2
           ≈ 0.001616 1/hr  → HL ≈ 429 hr ≈ 17.9 days  (within [240, 720])
    """
    r_code = textwrap.dedent("""\
        mod <- mcode("pk_correct", "
        $PARAM CL=0.006375, Vc=2.93, Q=0.03908, Vp=3.30
        $CMT CENT PERI
        $ODE
            double k10 = CL/Vc;
            double k12 = Q/Vc;
            double k21 = Q/Vp;
            dxdt_CENT = -k10*CENT - k12*CENT + k21*PERI;
            dxdt_PERI =  k12*CENT - k21*PERI;
        $SET delta=1, end=2000, atol=1e-12, rtol=1e-10
        ")
        ev1  <- ev(amt=100, cmt=1, time=0)
        out  <- mrgsim_df(mod, events=ev1, end=2000, delta=1)
        res  <- check_terminal_hl(out$time, out$CENT,
                                   hl_min_hr=240, hl_max_hr=720, lloq=1e-6)
        cat(toJSON(res, auto_unbox=TRUE))
    """)
    result = _run_r(r_code)
    assert result["pass"] is True, (
        f"Correct PK model should PASS HL check; got HL={result.get('hl_hr')} hr\n"
        f"reason: {result.get('reason')}"
    )
    assert 200 < result["hl_hr"] < 800, (
        f"Expected HL ~430 hr; got {result['hl_hr']} hr"
    )


@skip_no_r
def test_spurious_central_multiplier_fails():
    """Spurious fixed multiplier on k_el → short HL → HL check FAIL.

    Failure class: a fixed parameter (volume, count, or other scalar) is
    erroneously written into the elimination rate expression, inflating k_el
    by a constant factor and producing an apparent HL well below the
    drug-class minimum.

    Here spurious_mult=7 gives:
      effective k_el = (CL/Vc) * 7 = 0.01523 1/hr → HL ≈ 45.5 hr = 1.9 days
      well below hl_min_hr=240 hr → FAIL
    """
    # spurious_mult=7 is a generic stand-in for any fixed parameter that gets
    # erroneously multiplied onto the clearance term.
    r_code = textwrap.dedent("""\
        mod_buggy <- mcode("pk_1cmt_buggy", "
        $PARAM CL=0.006375, Vc=2.93, spurious_mult=7.0
        $CMT CENT
        $ODE
            // WRONG: spurious multiplier inflates k_el
            double k_el = (CL/Vc) * spurious_mult;
            dxdt_CENT = -k_el * CENT;
        $SET delta=1, end=2000, atol=1e-12, rtol=1e-10
        ")
        ev1  <- ev(amt=100, cmt=1, time=0)
        out  <- mrgsim_df(mod_buggy, events=ev1, end=500, delta=1)
        res  <- check_terminal_hl(out$time, out$CENT,
                                   hl_min_hr=240, hl_max_hr=720, lloq=1e-6)
        cat(toJSON(res, auto_unbox=TRUE))
    """)
    result = _run_r(r_code)
    assert result["pass"] is False, (
        f"Spurious ×Central should FAIL HL check; got HL={result.get('hl_hr')} hr"
    )
    assert result["hl_hr"] < 240, (
        f"Expected HL < 240 hr (10 days); got {result['hl_hr']} hr"
    )
    # Gate must name the pattern in its reason string
    assert "multiplier" in result["reason"].lower() or "below" in result["reason"].lower(), (
        f"Failure reason should name the pattern; got: {result['reason']}"
    )


@skip_no_r
def test_too_slow_elimination_fails():
    """Missing elimination term (HL >> 30 days) → FAIL at upper bound."""
    r_code = textwrap.dedent("""\
        mod <- mcode("pk_no_elim", "
        $PARAM Q=0.03908, Vc=2.93, Vp=3.30
        $CMT CENT PERI
        $ODE
            // WRONG: no k10 (central elimination missing)
            double k12 = Q/Vc;
            double k21 = Q/Vp;
            dxdt_CENT = -k12*CENT + k21*PERI;
            dxdt_PERI =  k12*CENT - k21*PERI;
        $SET delta=1, end=10000, atol=1e-12, rtol=1e-10
        ")
        ev1  <- ev(amt=100, cmt=1, time=0)
        out  <- mrgsim_df(mod, events=ev1, end=10000, delta=10)
        res  <- check_terminal_hl(out$time, out$CENT,
                                   hl_min_hr=240, hl_max_hr=720, lloq=1e-6)
        cat(toJSON(res, auto_unbox=TRUE))
    """)
    result = _run_r(r_code)
    # Without elimination, drug redistributes but never clears → either
    # lambda_z ≈ 0 (non-positive → error) or HL >> 720 hr → FAIL
    assert result["pass"] is False, (
        f"Model without elimination should FAIL; got {result}"
    )
