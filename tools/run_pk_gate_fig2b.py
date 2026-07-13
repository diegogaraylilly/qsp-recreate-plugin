#!/usr/bin/env python3
"""run_pk_gate_fig2b.py
PK gate: Figure 2B anifrolumab IV PK (300 mg and 1000 mg Q4W).

1. Preprocess Fig_2B.csv: pair CI rows -> y_lower, y_upper, y (geometric mean)
2. Simulate anifrolumab 300 mg and 1000 mg Q4W IV (16 doses, 65 weeks)
3. Convert sim time hours -> weeks, filter to ANF_conc variable
4. Run check_gate for each dose level
5. Print gate summary and overlay paths
"""

import csv
import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # skillRL/
PLUGIN = ROOT / "qsp-recreate-plugin"
sys.path.insert(0, str(PLUGIN / "tools"))

import mrgsolve_harness as harness


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
MW_ANF = 148.0          # kDa = mg/umol
Fbio_ANF_IV = 0.79      # from model artifact
INFUSION_DURATION_H = 0.5  # 30-min IV infusion
Q4W_INTERVAL_H = 4 * 7 * 24  # 672 h
N_DOSES = 16            # 16 x Q4W = 60 weeks
SIM_END_H = 65 * 7 * 24  # 10920 h
SIM_DELTA_H = 1         # 1-hour time steps

ANF_CENTRAL_CMT = "ANF_central"  # mrgsolve compartment name


# ---------------------------------------------------------------------------
# Step 0: unit conversion helpers
# ---------------------------------------------------------------------------
def mg_to_nmol(mg: float) -> float:
    """Convert mg to nmol for a monoclonal antibody (MW in kDa)."""
    return mg / MW_ANF * 1e3  # mg / (mg/umol) * 1e3 nmol/umol


def effective_dose_nmol(mg: float) -> float:
    return mg_to_nmol(mg) * Fbio_ANF_IV


# ---------------------------------------------------------------------------
# Step 1: preprocess digitized Fig_2B.csv
# ---------------------------------------------------------------------------
def preprocess_fig2b(raw_csv: Path, out_csv: Path) -> None:
    """Pair CI rows into y / y_lower / y_upper.

    For each curve, sort points by x; consecutive rows with |delta_x| < 0.5 weeks
    are treated as a CI pair. Unpaired points keep y_lower = y_upper = y.

    y for a CI pair = geometric mean = sqrt(y_upper * y_lower).
    This is appropriate for log-scale PK data where the 95% CI is symmetric on log.
    """
    rows_by_curve: dict[str, list[tuple[float, float]]] = {}
    with open(raw_csv) as f:
        for row in csv.DictReader(f):
            lbl = row["curve_label"]
            rows_by_curve.setdefault(lbl, []).append(
                (float(row["x"]), float(row["y"]))
            )

    processed: list[dict] = []

    for lbl, pts in rows_by_curve.items():
        pts_sorted = sorted(pts, key=lambda p: p[0])
        used = [False] * len(pts_sorted)

        for i, (xi, yi) in enumerate(pts_sorted):
            if used[i]:
                continue
            # look ahead for a CI partner within 0.5 weeks
            partner_j = None
            for j in range(i + 1, len(pts_sorted)):
                if used[j]:
                    continue
                if abs(pts_sorted[j][0] - xi) < 0.5:
                    partner_j = j
                    break
                elif pts_sorted[j][0] - xi >= 0.5:
                    break

            if partner_j is not None:
                xj, yj = pts_sorted[partner_j]
                used[i] = True
                used[partner_j] = True
                x_mid = (xi + xj) / 2.0
                y_lo = min(yi, yj)
                y_hi = max(yi, yj)
                y_geo = math.sqrt(y_lo * y_hi) if y_lo > 0 else (y_lo + y_hi) / 2.0
                processed.append(
                    {"curve_label": lbl, "x": x_mid,
                     "y": y_geo, "y_lower": y_lo, "y_upper": y_hi}
                )
            else:
                used[i] = True
                processed.append(
                    {"curve_label": lbl, "x": xi,
                     "y": yi, "y_lower": yi, "y_upper": yi}
                )

    processed.sort(key=lambda r: (r["curve_label"], r["x"]))

    with open(out_csv, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["curve_label", "x", "y", "y_lower", "y_upper"])
        writer.writeheader()
        writer.writerows(processed)

    print(f"Preprocessed {len(processed)} rows -> {out_csv}")


# ---------------------------------------------------------------------------
# Step 2: build scenario spec
# ---------------------------------------------------------------------------
def build_scenario(name: str, dose_mg: float) -> dict:
    amt = effective_dose_nmol(dose_mg)
    rate = amt / INFUSION_DURATION_H  # 30-min constant infusion
    return {
        "name": name,
        "doses": {
            "amt": round(amt, 4),
            "cmt": ANF_CENTRAL_CMT,
            "time": 0,
            "rate": round(rate, 4),
            "ii": Q4W_INTERVAL_H,
            "addl": N_DOSES - 1,
            "evid": 1,
        },
        "tgrid": {"start": 0, "end": SIM_END_H, "delta": SIM_DELTA_H},
    }


# ---------------------------------------------------------------------------
# Step 3: filter sim output to ANF_conc and convert time h -> weeks
# ---------------------------------------------------------------------------
def extract_anf_conc_in_weeks(sim_csv: Path, out_csv: Path) -> None:
    rows = []
    with open(sim_csv) as f:
        for row in csv.DictReader(f):
            if row.get("variable") == "ANF_conc":
                t_wk = float(row["time"]) / (7 * 24)
                rows.append({"time": t_wk, "value": float(row["value"])})

    with open(out_csv, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["time", "value"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"Extracted {len(rows)} ANF_conc rows (time in weeks) -> {out_csv}")


# ---------------------------------------------------------------------------
# Step 4: filter digitized CSV to one dose level
# ---------------------------------------------------------------------------
def filter_digitized_by_dose(proc_csv: Path, out_csv: Path, dose_label: str) -> None:
    """Keep only curves whose label contains dose_label (e.g. '300mg')."""
    rows = []
    with open(proc_csv) as f:
        for row in csv.DictReader(f):
            if dose_label in row["curve_label"]:
                rows.append(row)

    with open(out_csv, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["curve_label", "x", "y", "y_lower", "y_upper"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"Filtered to {dose_label}: {len(rows)} rows -> {out_csv}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    artifact_path = str(ROOT / "output" / "model_artifact.yaml")
    cpp_path      = str(ROOT / "output" / "volkova_model.cpp")
    outdir        = str(ROOT / "output")
    sim_outdir    = str(ROOT / "output" / "sim_outputs")
    gate_outdir   = str(ROOT / "output" / "gate_results")
    overlay_dir   = str(ROOT / "output" / "overlays")

    raw_dig = ROOT / "output" / "digitized_data" / "Fig_2B.csv"
    proc_dig = ROOT / "output" / "digitized_data" / "Fig_2B_processed.csv"

    for d in [sim_outdir, gate_outdir, overlay_dir]:
        os.makedirs(d, exist_ok=True)

    # --- dependency check ---
    dep = harness.check_dependencies()
    if dep:
        print("DEPENDENCY ERROR:", dep["message"])
        print(dep["instructions"])
        sys.exit(1)

    # --- preprocess digitized ---
    print("\n=== Preprocessing digitized Fig_2B ===")
    preprocess_fig2b(raw_dig, proc_dig)

    # --- simulate ---
    scenarios = [
        build_scenario("anf_300mg_Q4W_IV", 300.0),
        build_scenario("anf_1000mg_Q4W_IV", 1000.0),
    ]

    print(f"\n=== Simulating ({len(scenarios)} scenarios) ===")
    print(f"  300 mg: effective dose = {effective_dose_nmol(300):.0f} nmol, "
          f"rate = {effective_dose_nmol(300)/INFUSION_DURATION_H:.0f} nmol/h")
    print(f"  1000 mg: effective dose = {effective_dose_nmol(1000):.0f} nmol, "
          f"rate = {effective_dose_nmol(1000)/INFUSION_DURATION_H:.0f} nmol/h")
    print(f"  Duration: 0-{SIM_END_H} h ({SIM_END_H/168:.0f} weeks), delta={SIM_DELTA_H} h")

    sim_result = harness.simulate(
        model_cpp_path=cpp_path,
        scenarios=scenarios,
        outputs=["ANF_conc"],
        outdir=sim_outdir,
    )

    if sim_result.get("status") != "success":
        print("SIMULATION ERROR:")
        print(json.dumps(sim_result, indent=2))
        sys.exit(1)

    print(f"Simulation: {sim_result['n_completed']}/{sim_result['n_scenarios']} scenarios complete")
    if sim_result.get("warnings"):
        print("  Warnings:", sim_result["warnings"])

    # --- gate ---
    gate_criteria_base = {
        "gate_id": "pk_anifrolumab_iv",
        "metric": "AAFE",
        "threshold": 1.5,
    }

    all_results = []

    for dose_mg, scenario_name in [(300, "anf_300mg_Q4W_IV"), (1000, "anf_1000mg_Q4W_IV")]:
        print(f"\n=== Gate: {dose_mg} mg Q4W IV ===")

        # raw sim CSV from simulate_model.R
        raw_sim_csv = Path(sim_outdir) / f"{scenario_name}.csv"
        # converted sim CSV (ANF_conc, time in weeks)
        sim_wk_csv = Path(sim_outdir) / f"{scenario_name}_anf_wk.csv"
        extract_anf_conc_in_weeks(raw_sim_csv, sim_wk_csv)

        # filtered digitized
        dose_label = f"{dose_mg}mg"
        dig_dose_csv = ROOT / "output" / "digitized_data" / f"Fig_2B_{dose_label}.csv"
        filter_digitized_by_dose(proc_dig, dig_dose_csv, dose_label)

        gate_criteria = dict(gate_criteria_base)
        gate_criteria["gate_id"] = f"pk_anifrolumab_iv_{dose_mg}mg"

        gate_result = harness.check_gate(
            sim_csv_path=str(sim_wk_csv),
            digitized_csv_path=str(dig_dose_csv),
            gate_criteria=gate_criteria,
            outdir=gate_outdir,
            overlay_dir=overlay_dir,
        )

        if "status" not in gate_result or gate_result.get("status") in ("error",):
            print("GATE ERROR:")
            print(json.dumps(gate_result, indent=2))
        else:
            print(f"  Status:  {gate_result['status']}  ({gate_result['summary']})")
            for t in gate_result.get("tests", []):
                aafe = t.get("metrics", {}).get("aafe", "—")
                print(f"  [{t['status']}] {t['name']}  AAFE={aafe:.3f}"
                      if isinstance(aafe, float) else f"  [{t['status']}] {t['name']}")
                if t.get("figure_path"):
                    print(f"         overlay -> {t['figure_path']}")

        all_results.append(gate_result)

    # --- overall summary ---
    print("\n=== PK GATE SUMMARY ===")
    n_pass = sum(1 for r in all_results if r.get("status") == "PASS")
    print(f"  {n_pass}/{len(all_results)} dose levels PASS")
    overall = "PASS" if n_pass == len(all_results) else "FAIL"
    print(f"  Overall: {overall}")

    return 0 if overall == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
