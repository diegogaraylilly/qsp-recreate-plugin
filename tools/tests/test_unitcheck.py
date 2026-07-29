"""Tests for unitcheck.py — pint dimensional analysis for ODE terms."""
import subprocess
import sys
from pathlib import Path

import pytest

import pathlib
# Repo root derived from this file. Was a hardcoded Linux path from a
# different machine, so every CLI test raised NotADirectoryError and had
# never run on this host -- which is how `unitcheck --artifact` stayed
# broken for months with a green-looking suite.
PLUGIN_ROOT = str(pathlib.Path(__file__).resolve().parents[2])

from tools.unitcheck import check_ode_units, check_artifact_units, check_hill_units, check_params_no_duplicates, check_biological_ic_zero, check_observable_units


class TestCheckODEUnits:
    """Unit tests for check_ode_units."""

    def test_consistent_units_pass(self):
        # dA_central/dt has units ug/h
        # A_central in ug, CL in L/h, V in L -> CL/V * A = (L/h / L) * ug = ug/h
        result = check_ode_units(
            state_name="A_central",
            state_units="ug",
            rhs_terms=[
                {"expr": "CL / V_central * A_central", "sign": "-"},
            ],
            param_units={"CL": "L/h", "V_central": "L", "A_central": "ug"},
            time_units="h",
        )
        assert result["pass"] is True

    def test_inconsistent_units_fail(self):
        # If CL is in L/day but time is in hours -> mismatch
        result = check_ode_units(
            state_name="A_central",
            state_units="ug",
            rhs_terms=[
                {"expr": "CL / V * A", "sign": "-"},
            ],
            param_units={"CL": "L/day", "V": "L", "A": "ug"},
            time_units="h",
        )
        assert result["pass"] is False
        assert len(result["errors"]) > 0

    def test_dimensionless_rate_constant(self):
        # ka in 1/h, A_depot in ug -> ka * A_depot = ug/h
        result = check_ode_units(
            state_name="A_depot",
            state_units="ug",
            rhs_terms=[
                {"expr": "ka * A_depot", "sign": "-"},
            ],
            param_units={"ka": "1/h", "A_depot": "ug"},
            time_units="h",
        )
        assert result["pass"] is True

    def test_returns_expected_units(self):
        result = check_ode_units(
            state_name="A_central",
            state_units="ug",
            rhs_terms=[
                {"expr": "CL / V * A_central", "sign": "-"},
            ],
            param_units={"CL": "L/h", "V": "L", "A_central": "ug"},
            time_units="h",
        )
        assert "expected_units" in result
        assert result["expected_units"] == "ug/h"


class TestCheckArtifactUnits:
    """Integration test using artifact-like data."""

    def test_full_artifact_check(self):
        artifact_data = {
            "states": [
                {"name": "A_central", "units": "ug"},
                {"name": "A_depot", "units": "ug"},
            ],
            "params": [
                {"name": "CL", "units": "L/h"},
                {"name": "V_central", "units": "L"},
                {"name": "ka", "units": "1/h"},
            ],
            "ode": [
                {
                    "state": "A_central",
                    "rhs": "-CL/V_central * A_central + ka*A_depot",
                },
                {
                    "state": "A_depot",
                    "rhs": "-ka * A_depot",
                },
            ],
        }
        result = check_artifact_units(artifact_data, time_units="h")
        assert result["pass"] is True
        assert result["checked"] == 2


class TestCLI:
    """CLI interface tests."""

    def test_cli_single_ode(self):
        result = subprocess.run(
            [
                sys.executable, "-m", "tools.unitcheck",
                "--state", "A_central",
                "--state-units", "ug",
                "--rhs-term", "CL / V * A_central",
                "--param-units", "CL=L/h", "V=L", "A_central=ug",
                "--time-units", "h",
            ],
            capture_output=True,
            text=True,
            cwd=PLUGIN_ROOT,
        )
        assert result.returncode == 0
        assert "PASS" in result.stdout


class TestCheckHillUnits:
    """Tests for check_hill_units — baseline error 3 (IFNAR_Bound unit mismatch).

    From workflow-log 2026-06-03: driving variable IFNAR_Bound was in pM but
    EC50 was calibrated in copies/cell (~10^5–10^8).  The Hill fraction was
    permanently saturated at 99.9998%; drug couldn't move it.
    """

    def test_same_units_pass(self):
        result = check_hill_units("pM", "pM")
        assert result["pass"] is True

    def test_same_concentration_different_notation_pass(self):
        # nmol/L and nM are the same dimension
        result = check_hill_units("nmol/L", "nM")
        assert result["pass"] is True

    def test_pM_vs_copies_per_cell_fails(self):
        """IFNAR_Bound in pM, EC50 in copies/cell → FAIL.

        This is the exact baseline failure (workflow-log 2026-06-03).
        copies/cell is dimensionless; pM is [substance]/[volume].
        """
        result = check_hill_units("pM", "dimensionless",
                                  param_name="IFNAR_Bound_EC50")
        assert result["pass"] is False, (
            f"pM vs dimensionless should FAIL; got {result}"
        )
        assert "mismatch" in result["diagnosis"].lower() or \
               "dimension" in result["diagnosis"].lower()

    def test_message_names_baseline_case(self):
        result = check_hill_units("pM", "dimensionless",
                                  param_name="IFNAR_Bound_EC50")
        assert "saturation" in result["diagnosis"].lower() or \
               "ifnar" in result["diagnosis"].lower(), (
            f"Diagnosis should mention saturation or IFNAR; got: {result['diagnosis'][:200]}"
        )

    def test_unparseable_unit_returns_none(self):
        result = check_hill_units("??invalid??", "pM")
        assert result["pass"] is None  # indeterminate, not False


class TestCheckParamsNoDuplicates:
    """Tests for duplicate-name guard — baseline error 6 (deframe() first-occurrence bug).

    From workflow-log 2026-06-17:
      input_params.csv had two S95021 PK param sets with identical names.
      deframe() loaded Set 1 (animal-derived) silently, ignoring Set 2 (human).
    """

    def _art(self, params):
        return {"params": params}

    def test_no_duplicates_pass(self):
        result = check_params_no_duplicates(self._art([
            {"name": "CL", "value": 0.006, "units": "L/hr"},
            {"name": "Vc", "value": 2.93,  "units": "L"},
        ]))
        assert result["pass"] is True
        assert result["n_duplicates"] == 0

    def test_duplicate_name_fails(self):
        """Two params named 'ka' → FAIL with both indices reported."""
        result = check_params_no_duplicates(self._art([
            {"name": "ka", "value": 0.029, "units": "1/hr"},  # Set 1
            {"name": "Vc", "value": 2.93,  "units": "L"},
            {"name": "ka", "value": 0.012, "units": "1/hr"},  # Set 2 (human)
        ]))
        assert result["pass"] is False
        assert result["n_duplicates"] == 1
        dup = result["duplicates"][0]
        assert dup["name"] == "ka"
        assert dup["count"] == 2
        assert 0 in dup["indices"] and 2 in dup["indices"]

    def test_multiple_duplicates_detected(self):
        """All duplicate pairs reported, not just first."""
        result = check_params_no_duplicates(self._art([
            {"name": "ka",  "value": 0.029, "units": "1/hr"},
            {"name": "ka",  "value": 0.012, "units": "1/hr"},
            {"name": "k12", "value": 0.01,  "units": "1/hr"},
            {"name": "k12", "value": 0.02,  "units": "1/hr"},
        ]))
        assert result["n_duplicates"] == 2

    def test_empty_params_pass(self):
        result = check_params_no_duplicates(self._art([]))
        assert result["pass"] is True


class TestCheckObservableUnits:
    """Gate: observable expr must produce units matching the declared units field."""

    def _make_artifact(self, observables, states=None, params=None):
        return {
            "states":  states  or [],
            "params":  params  or [],
            "ode":     [],
            "observables": observables,
        }

    def test_correct_concentration_observable_passes(self):
        """Cp = A_central / Vc: (nmol) / (L) = nmol/L. Declared units: nmol/L. PASS."""
        artifact = self._make_artifact(
            observables=[{"name": "Cp", "expr": "A_central / Vc", "units": "nmol/L",
                          "source": {"file": "t.pdf"}}],
            states=[{"name": "A_central", "units": "nmol", "initial": 1.0, "source": {"file": "t.pdf"}}],
            params=[{"name": "Vc", "value": 3.0, "units": "L", "source": {"file": "t.pdf"}, "confidence": "high"}],
        )
        result = check_observable_units(artifact)
        assert result["pass"] is True
        assert result["checked"] == 1

    def test_dimensionless_observable_passes(self):
        """IFNGS = IFNGS_state (dimensionless ratio). No conversion needed."""
        artifact = self._make_artifact(
            observables=[{"name": "IFNGS_obs", "expr": "IFNGS", "units": "dimensionless",
                          "source": {"file": "t.pdf"}}],
            states=[{"name": "IFNGS", "units": "dimensionless", "initial": 6.37, "source": {"file": "t.pdf"}}],
        )
        result = check_observable_units(artifact)
        assert result["pass"] is True

    def test_missing_symbol_reported_not_crashed(self):
        """Observable with unresolved symbol should report error but not crash."""
        artifact = self._make_artifact(
            observables=[{"name": "Bad", "expr": "A_missing / V_missing", "units": "nmol/L",
                          "source": {"file": "t.pdf"}}],
        )
        result = check_observable_units(artifact)
        assert "results" in result
        assert len(result["results"]) == 1
        assert result["results"][0]["pass"] is None
        assert len(result["results"][0]["errors"]) >= 1

    def test_dimension_mismatch_flagged(self):
        """Observable declared as nmol/L but expr is just nmol (missing /Vc) — dimension mismatch."""
        artifact = self._make_artifact(
            observables=[{"name": "Wrong", "expr": "A_central", "units": "nmol/L",
                          "source": {"file": "t.pdf"}}],
            states=[{"name": "A_central", "units": "nmol", "initial": 1.0, "source": {"file": "t.pdf"}}],
        )
        result = check_observable_units(artifact)
        assert result["pass"] is False
        assert result["results"][0]["pass"] is False
        assert len(result["results"][0]["errors"]) >= 1

    def test_empty_observables_passes(self):
        artifact = self._make_artifact(observables=[])
        result = check_observable_units(artifact)
        assert result["pass"] is True
        assert result["checked"] == 0

class TestCheckBiologicalICZero:
    """Gate: biological states (endogenous_protein, cell_population) must not have IC=0."""

    def _make_artifact(self, states):
        return {"states": states, "params": [], "ode": []}

    def test_endogenous_protein_ic_zero_flagged(self):
        artifact = self._make_artifact([
            {"name": "IFNa", "initial": 0.0, "units": "nmol",
             "entity_type": "endogenous_protein",
             "source": {"file": "test.pdf"}},
        ])
        result = check_biological_ic_zero(artifact)
        assert result["pass"] is False
        assert result["n_flagged"] == 1
        assert result["flagged"][0]["name"] == "IFNa"

    def test_cell_population_ic_zero_flagged(self):
        artifact = self._make_artifact([
            {"name": "IC", "initial": 0.0, "units": "cells",
             "entity_type": "cell_population",
             "source": {"file": "test.pdf"}},
        ])
        result = check_biological_ic_zero(artifact)
        assert result["pass"] is False
        assert result["n_flagged"] == 1

    def test_drug_compartment_ic_zero_not_flagged(self):
        artifact = self._make_artifact([
            {"name": "ANF_central", "initial": 0.0, "units": "nmol",
             "entity_type": "monoclonal_antibody",
             "source": {"file": "test.pdf"}},
        ])
        result = check_biological_ic_zero(artifact)
        assert result["pass"] is True
        assert result["n_flagged"] == 0

    def test_biological_state_nonzero_passes(self):
        artifact = self._make_artifact([
            {"name": "IFNa", "initial": 9.701e-4, "units": "nmol",
             "entity_type": "endogenous_protein",
             "source": {"file": "test.pdf"}},
        ])
        result = check_biological_ic_zero(artifact)
        assert result["pass"] is True

    def test_no_entity_type_not_flagged(self):
        artifact = self._make_artifact([
            {"name": "X", "initial": 0.0, "units": "nmol",
             "source": {"file": "test.pdf"}},
        ])
        result = check_biological_ic_zero(artifact)
        assert result["pass"] is True
        assert result["n_flagged"] == 0

    def test_mixed_returns_correct_count(self):
        artifact = self._make_artifact([
            {"name": "IFNa",      "initial": 0.0,     "units": "nmol",  "entity_type": "endogenous_protein", "source": {"file": "t.pdf"}},
            {"name": "IC",        "initial": 0.0,     "units": "cells", "entity_type": "cell_population",    "source": {"file": "t.pdf"}},
            {"name": "ANF_depot", "initial": 0.0,     "units": "nmol",  "entity_type": "monoclonal_antibody","source": {"file": "t.pdf"}},
            {"name": "IFNAR1",    "initial": 1.23e-3, "units": "nmol",  "entity_type": "endogenous_protein", "source": {"file": "t.pdf"}},
        ])
        result = check_biological_ic_zero(artifact)
        assert result["pass"] is False
        assert result["n_flagged"] == 2
        flagged_names = {f["name"] for f in result["flagged"]}
        assert flagged_names == {"IFNa", "IC"}

