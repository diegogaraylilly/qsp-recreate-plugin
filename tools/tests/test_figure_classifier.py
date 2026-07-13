"""Tests for figure_classifier.py."""
import pytest
from tools.figure_classifier import classify_figure, classify_all_figures


def test_classify_table_by_label():
    assert classify_figure("Table 1", "", "") == "table"
    assert classify_figure("Tab. 2", "", "") == "table"
    assert classify_figure("TABLE 3", "", "") == "table"


def test_classify_vpop_by_caption():
    assert classify_figure("Fig. 4", "Virtual population distribution of CL", "") == "needs-vpop"
    assert classify_figure("Fig. 5", "Prediction interval for Cp", "") == "needs-vpop"
    assert classify_figure("Fig. 6", "Population variability in response", "") == "needs-vpop"
    assert classify_figure("Fig. 7", "VPop output distribution", "") == "needs-vpop"


def test_classify_calibration_by_caption():
    assert classify_figure("Fig. 3", "Model calibration against observed data", "") == "needs-calibration"
    assert classify_figure("Fig. 4", "Best fit simulation", "") == "needs-calibration"
    assert classify_figure("Fig. 5", "Parameter estimation results", "") == "needs-calibration"
    assert classify_figure("Fig. 6", "Optimized parameter set", "") == "needs-calibration"
    assert classify_figure("Fig. 7", "Fitted curves", "") == "needs-calibration"


def test_classify_reproducible_now_timecourse():
    assert classify_figure("Fig. 1", "Plasma concentration-time profile", "") == "reproducible-now"
    assert classify_figure("Fig. 2", "PK profile after single IV dose", "") == "reproducible-now"
    assert classify_figure("Fig. 3", "Drug concentration versus time", "") == "reproducible-now"


def test_classify_reproducible_now_dose_response():
    assert classify_figure("Fig. 4", "Dose-response relationship", "") == "reproducible-now"
    assert classify_figure("Fig. 5", "Effect vs. dose", "") == "reproducible-now"


def test_classify_surrounding_text_used():
    # Caption alone doesn't trigger, but surrounding text does
    result = classify_figure("Fig. 8", "Model output", "virtual population prediction interval")
    assert result == "needs-vpop"


def test_classify_all_figures_from_index():
    figures = [
        {"label": "Fig. 1A", "page": 3, "crop_coords": [0, 0, 100, 100],
         "caption": "PK time course", "surrounding_text": ""},
        {"label": "Table 1", "page": 4, "crop_coords": [0, 0, 200, 200],
         "caption": "Parameter values", "surrounding_text": ""},
        {"label": "Fig. 5", "page": 8, "crop_coords": [0, 0, 100, 100],
         "caption": "Virtual population variability", "surrounding_text": ""},
    ]
    manifest = classify_all_figures(figures)
    assert len(manifest["figures"]) == 3
    labels = {f["label"]: f["classification"] for f in manifest["figures"]}
    assert labels["Fig. 1A"] == "reproducible-now"
    assert labels["Table 1"] == "table"
    assert labels["Fig. 5"] == "needs-vpop"


def test_classify_all_figures_sets_pending_status():
    figures = [
        {"label": "Fig. 1", "page": 1, "crop_coords": [0, 0, 100, 100],
         "caption": "PK curve", "surrounding_text": ""}
    ]
    manifest = classify_all_figures(figures)
    assert manifest["figures"][0]["digitization_status"] == "pending"
