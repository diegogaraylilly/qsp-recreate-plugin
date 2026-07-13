"""Digitizer tool: CSV I/O, validation, plotting, and report updates.

The digitizer.md agent analyzes figures and asks the user to digitize them.
This module handles CSV validation, plotting, and updating the review page.

Usage:
    from tools.digitizer import validate_csv, write_digitized_csv, update_digitization_panel
"""
from __future__ import annotations

import base64
import csv
import io
import re
from pathlib import Path
from typing import Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from tools.report import load_review_data, update_section


def crop_figure(
    pdf_path: str,
    page_num: int,
    coords: list[float],
    dpi: int = 150,
    output_dir: str | None = None,
) -> str:
    """Crop a figure from a PDF page and save as PNG.

    Args:
        pdf_path: Path to PDF file.
        page_num: 1-indexed page number.
        coords: [x0, y0, x1, y1] in PDF points (72 pts/inch).
        dpi: Resolution for rasterization.
        output_dir: Where to save PNG (default: same dir as PDF).

    Returns:
        Absolute path to the written PNG file.
    """
    import fitz

    doc = fitz.open(pdf_path)
    page = doc[page_num - 1]
    clip = fitz.Rect(*coords)
    pix = page.get_pixmap(clip=clip, dpi=dpi)

    if output_dir is None:
        output_dir = str(Path(pdf_path).parent)
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    out_path = str(Path(output_dir) / f"crop_p{page_num}_{int(coords[0])}_{int(coords[1])}.png")
    pix.save(out_path)
    doc.close()
    return str(Path(out_path).resolve())


def safe_label_to_filename(label: str) -> str:
    """Convert a figure label to a safe filename stem."""
    return re.sub(r"_+", "_", re.sub(r"[^a-zA-Z0-9]", "_", label)).lstrip("_")


def validate_csv(
    csv_path: str,
    expected_curves: list[str] | None = None,
    x_range: tuple[float, float] | None = None,
    y_range: tuple[float, float] | None = None,
) -> dict:
    """Validate a user-provided digitized CSV.

    Checks required columns, minimum point density, and plausible axis ranges.

    Args:
        csv_path: Path to the CSV file.
        expected_curves: If provided, warn if curve labels don't match.
        x_range: (min, max) expected x-axis range. Warn if data falls outside.
        y_range: (min, max) expected y-axis range. Warn if data falls outside.

    Returns:
        {
            "valid": bool,
            "issues": [str, ...],
            "stats": {
                "curves": int,
                "points_per_curve": {label: count},
                "x_range": [min, max],
                "y_range": [min, max],
            }
        }
    """
    issues: list[str] = []

    if not Path(csv_path).exists():
        return {"valid": False, "issues": [f"File not found: {csv_path}"], "stats": {}}

    try:
        rows = read_digitized_csv(csv_path)
    except Exception as e:
        return {"valid": False, "issues": [f"Could not read CSV: {e}"], "stats": {}}

    if not rows:
        return {"valid": False, "issues": ["CSV is empty"], "stats": {}}

    # Check required columns
    required = {"curve_label", "x", "y"}
    actual = set(rows[0].keys())
    missing = required - actual
    if missing:
        return {"valid": False, "issues": [f"Missing required columns: {missing}"], "stats": {}}

    # Parse values
    try:
        xs = [float(r["x"]) for r in rows]
        ys = [float(r["y"]) for r in rows]
    except ValueError as e:
        return {"valid": False, "issues": [f"Non-numeric x or y value: {e}"], "stats": {}}

    # Points per curve
    counts: dict[str, int] = {}
    for r in rows:
        lbl = r["curve_label"]
        counts[lbl] = counts.get(lbl, 0) + 1

    # Minimum density
    for lbl, n in counts.items():
        if n < 5:
            issues.append(f"Curve '{lbl}' has only {n} points — aim for at least 10")

    # Curve label check
    if expected_curves:
        found = set(counts.keys())
        expected = set(expected_curves)
        extra = found - expected
        missing_curves = expected - found
        if missing_curves:
            issues.append(f"Expected curves not found: {missing_curves}")
        if extra:
            issues.append(f"Unexpected curve labels: {extra}")

    # Axis range plausibility
    if x_range and xs:
        out_of_range = [v for v in xs if v < x_range[0] or v > x_range[1]]
        if out_of_range:
            issues.append(
                f"{len(out_of_range)} x-values fall outside expected range "
                f"[{x_range[0]}, {x_range[1]}]"
            )
    if y_range and ys:
        out_of_range = [v for v in ys if v < y_range[0] or v > y_range[1]]
        if out_of_range:
            issues.append(
                f"{len(out_of_range)} y-values fall outside expected range "
                f"[{y_range[0]}, {y_range[1]}]"
            )

    stats = {
        "curves": len(counts),
        "points_per_curve": counts,
        "x_range": [min(xs), max(xs)],
        "y_range": [min(ys), max(ys)],
    }
    return {"valid": True, "issues": issues, "stats": stats}


def write_digitized_csv(points: list[dict], csv_path: str) -> None:
    """Write digitized (x, y) data points to a CSV file.

    Each point dict must have 'curve_label', 'x', 'y'.
    """
    Path(csv_path).parent.mkdir(parents=True, exist_ok=True)
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["curve_label", "x", "y"])
        writer.writeheader()
        writer.writerows(points)


def read_digitized_csv(csv_path: str) -> list[dict]:
    """Read a digitized CSV file into a list of dicts."""
    with open(csv_path, "r", newline="") as f:
        return list(csv.DictReader(f))


def plot_digitized(
    csv_path: str,
    x_label: str = "x",
    y_label: str = "y",
    title: str = "",
    x_scale: str = "linear",
    y_scale: str = "linear",
    curve_styles: Optional[dict[str, dict]] = None,
    x_ticks: Optional[list] = None,
    plot_as_scatter: bool = False,
    panel_config: Optional[dict[str, dict]] = None,
) -> str:
    """Plot digitized CSV data and return base64-encoded PNG.

    If the CSV has a 'panel' column, one subplot is created per panel,
    laid out in a single row, matching the paper's facet structure.

    Args:
        curve_styles: Mapping of curve_label → {color, linestyle, marker}.
            - For observed data (circles in paper): set marker='o', linestyle='solid'
            - For simulated lines: set linestyle='solid'/'dashdot', marker=None
        x_ticks: Default x-axis tick positions for all panels, e.g. [0, 16, 32, 48, 64].
        plot_as_scatter: If True, all curves are plotted as scatter (no lines).
        panel_config: Per-panel axis settings. Maps panel_name →
            {y_label, y_ticks, y_lim, x_ticks, title}.
            Overrides global x_ticks and y_label for that panel.
    """
    rows = read_digitized_csv(csv_path)

    # Determine panels — use 'panel' column if present, else single panel
    has_panels = "panel" in (rows[0].keys() if rows else {})
    panel_order: list[str] = []
    panel_curves: dict[str, dict[str, tuple[list, list]]] = {}
    for row in rows:
        panel = row["panel"] if has_panels else "__single__"
        lbl = row["curve_label"]
        if panel not in panel_curves:
            panel_order.append(panel)
            panel_curves[panel] = {}
        if lbl not in panel_curves[panel]:
            panel_curves[panel][lbl] = ([], [])
        panel_curves[panel][lbl][0].append(float(row["x"]))
        panel_curves[panel][lbl][1].append(float(row["y"]))

    n_panels = len(panel_order)
    fig, axes = plt.subplots(
        1, n_panels,
        figsize=(4.5 * n_panels, 3.5),
        dpi=120,
        sharey=False,
    )
    if n_panels == 1:
        axes = [axes]

    for ax, panel_name in zip(axes, panel_order):
        curves = panel_curves[panel_name]
        pc = (panel_config or {}).get(panel_name, {})

        for lbl, (xs, ys) in curves.items():
            style = (curve_styles or {}).get(lbl, {})
            color = style.get("color")
            linestyle = style.get("linestyle", "none" if plot_as_scatter else "solid")
            marker = style.get("marker", "o" if (plot_as_scatter or linestyle == "none") else None)
            pairs = sorted(zip(xs, ys))
            ax.plot(
                [p[0] for p in pairs],
                [p[1] for p in pairs],
                label=lbl.split("_")[-1] + " mg" if lbl.count("_") >= 2 else lbl,
                linewidth=1.2,
                color=color,
                linestyle=linestyle,
                marker=marker,
                markersize=4,
                markerfacecolor="none",
            )

        panel_title = pc.get("title", panel_name.replace("_", " ") if panel_name != "__single__" else "")
        if panel_title:
            ax.set_title(panel_title, fontsize=10)

        ax.set_xlabel(x_label, fontsize=10)
        ax.set_ylabel(pc.get("y_label", y_label), fontsize=10)
        ax.set_xscale(x_scale)
        ax.set_yscale(y_scale)

        ticks_x = pc.get("x_ticks", x_ticks)
        if ticks_x is not None:
            ax.set_xticks(ticks_x)
        ticks_y = pc.get("y_ticks")
        if ticks_y is not None:
            ax.set_yticks(ticks_y)
        y_lim = pc.get("y_lim")
        if y_lim is not None:
            ax.set_ylim(y_lim)

        ax.tick_params(labelsize=9)
        ax.legend(fontsize=8, title="Dose, mg", title_fontsize=8)

    if title:
        fig.suptitle(title, fontsize=10, y=1.01)
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=120, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode("ascii")


def update_digitization_panel(
    output_dir: str,
    figure_label: str,
    classification: str,
    paper_crop_b64: Optional[str],
    digitized_plot_b64: Optional[str],
    digitization_status: str,
    csv_path: Optional[str],
    curve_styles: Optional[dict[str, dict]] = None,
    x_ticks: Optional[list] = None,
    plot_as_scatter: bool = False,
    panel_config: Optional[dict[str, dict]] = None,
) -> None:
    """Upsert a single figure panel into the phase2 section of the report."""
    data = load_review_data(output_dir)
    existing_figures = []
    if "phase2" in data and "figures" in data["phase2"]:
        existing_figures = data["phase2"]["figures"]

    entry = {
        "label": figure_label,
        "classification": classification,
        "digitization_status": digitization_status,
        "csv_path": csv_path,
        "paper_crop_b64": paper_crop_b64,
        "digitized_plot_b64": digitized_plot_b64,
        "curve_styles": curve_styles or {},
        "x_ticks": x_ticks,
        "plot_as_scatter": plot_as_scatter,
        "panel_config": panel_config or {},
    }
    idx = next((i for i, f in enumerate(existing_figures) if f["label"] == figure_label), None)
    if idx is not None:
        existing_figures[idx] = entry
    else:
        existing_figures.append(entry)

    update_section(output_dir, "phase2", "figures", existing_figures)
