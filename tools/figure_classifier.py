"""Classify paper figures into digitization categories.

Classifications:
  reproducible-now    PK/PD time-courses, dose-response curves, observable plots
  needs-calibration   Requires fitted parameters (Phase 2)
  needs-vpop          Shows population spread; not reproducible from one model run
  table               Numerical summary table

Usage:
    from tools.figure_classifier import classify_figure, classify_all_figures
    cls = classify_figure("Fig. 1", "Plasma concentration-time profile", "")
    manifest = classify_all_figures(figure_entries_from_index)
"""
from __future__ import annotations

import re


_VPOP_KEYWORDS = re.compile(
    r"virtual population|vpop|variabilit|prediction interval|\bpi\b|"
    r"population distribution|percentile|population spread",
    re.IGNORECASE,
)

_CALIBRATION_KEYWORDS = re.compile(
    r"calibrat|best.?fit|fitted|optimiz|parameter estimation|"
    r"model fitting|least.?square|maximum likelihood",
    re.IGNORECASE,
)

_TABLE_PATTERN = re.compile(r"^\s*(table|tab\.)\s", re.IGNORECASE)


def classify_figure(label: str, caption: str, surrounding_text: str) -> str:
    """Classify a single figure into a digitization category.

    Args:
        label: Figure label e.g. "Fig. 1A", "Table 2".
        caption: Figure/table caption text.
        surrounding_text: Text surrounding the figure in the paper.

    Returns:
        One of: 'reproducible-now', 'needs-calibration', 'needs-vpop', 'table'
    """
    combined = (caption or "") + " " + (surrounding_text or "")

    if _TABLE_PATTERN.match(label):
        return "table"

    if _VPOP_KEYWORDS.search(combined):
        return "needs-vpop"

    if _CALIBRATION_KEYWORDS.search(combined):
        return "needs-calibration"

    return "reproducible-now"


def classify_all_figures(figure_entries: list[dict]) -> dict:
    """Classify all figures from index.json figure entries.

    Each entry should have: label, page, crop_coords, caption, surrounding_text.

    Returns:
        FigureManifest-shaped dict with 'figures' list.
    """
    figures = []
    for entry in figure_entries:
        label = entry.get("label", "")
        caption = entry.get("caption", "")
        surrounding = entry.get("surrounding_text", "")
        classification = classify_figure(label, caption, surrounding)
        figures.append({
            "label": label,
            "page": entry.get("page"),
            "crop_coords": entry.get("crop_coords"),
            "classification": classification,
            "digitization_status": "pending",
            "confidence": None,
            "csv_path": None,
            "manual_fallback_triggered": False,
        })
    return {"figures": figures}
