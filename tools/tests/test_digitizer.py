"""Tests for digitizer.py."""
import csv
from pathlib import Path

import pytest

from tools.digitizer import (
    validate_csv,
    write_digitized_csv,
    read_digitized_csv,
    plot_digitized,
    update_digitization_panel,
    safe_label_to_filename,
)


def test_write_and_read_csv(tmp_path):
    points = [
        {"curve_label": "Cp", "x": 0.0, "y": 10.0},
        {"curve_label": "Cp", "x": 1.0, "y": 8.5},
        {"curve_label": "Cp", "x": 2.0, "y": 7.2},
    ]
    csv_path = str(tmp_path / "Fig_1A.csv")
    write_digitized_csv(points, csv_path)
    assert Path(csv_path).exists()
    loaded = read_digitized_csv(csv_path)
    assert len(loaded) == 3
    assert loaded[0]["curve_label"] == "Cp"
    assert float(loaded[0]["x"]) == pytest.approx(0.0)
    assert float(loaded[0]["y"]) == pytest.approx(10.0)


def test_write_csv_creates_parent_dirs(tmp_path):
    points = [{"curve_label": "C", "x": 0.0, "y": 1.0}]
    csv_path = str(tmp_path / "sub" / "deep" / "data.csv")
    write_digitized_csv(points, csv_path)
    assert Path(csv_path).exists()


def test_plot_digitized_returns_base64(tmp_path):
    points = [
        {"curve_label": "Cp", "x": 0.0, "y": 10.0},
        {"curve_label": "Cp", "x": 1.0, "y": 7.0},
    ]
    csv_path = str(tmp_path / "test.csv")
    write_digitized_csv(points, csv_path)
    b64 = plot_digitized(
        csv_path,
        x_label="Time (h)",
        y_label="Conc (ug/L)",
        title="Fig. 1A",
    )
    import base64
    decoded = base64.b64decode(b64)
    assert decoded[:8] == b'\x89PNG\r\n\x1a\n'


def test_safe_label_to_filename():
    assert safe_label_to_filename("Fig. 1A") == "Fig_1A"
    assert safe_label_to_filename("Table 2B") == "Table_2B"
    assert safe_label_to_filename("Fig. 3 (inset)") == "Fig_3_inset_"


def test_validate_csv_valid(tmp_path):
    points = [{"curve_label": "Drug A", "x": str(i), "y": str(10 - i)} for i in range(15)]
    csv_path = str(tmp_path / "test.csv")
    write_digitized_csv(points, csv_path)
    result = validate_csv(csv_path)
    assert result["valid"] is True
    assert result["stats"]["curves"] == 1
    assert result["stats"]["points_per_curve"]["Drug A"] == 15


def test_validate_csv_missing_file(tmp_path):
    result = validate_csv(str(tmp_path / "nonexistent.csv"))
    assert result["valid"] is False
    assert any("not found" in issue for issue in result["issues"])


def test_validate_csv_missing_columns(tmp_path):
    csv_path = str(tmp_path / "bad.csv")
    with open(csv_path, "w") as f:
        f.write("x,y\n1,2\n")
    result = validate_csv(csv_path)
    assert result["valid"] is False
    assert any("curve_label" in issue for issue in result["issues"])


def test_validate_csv_too_few_points_warns(tmp_path):
    points = [{"curve_label": "A", "x": str(i), "y": str(i)} for i in range(3)]
    csv_path = str(tmp_path / "sparse.csv")
    write_digitized_csv(points, csv_path)
    result = validate_csv(csv_path)
    assert result["valid"] is True  # not invalid, just a warning
    assert any("only 3 points" in issue for issue in result["issues"])


def test_validate_csv_expected_curves_mismatch(tmp_path):
    points = [{"curve_label": "Drug A", "x": str(i), "y": str(i)} for i in range(10)]
    csv_path = str(tmp_path / "test.csv")
    write_digitized_csv(points, csv_path)
    result = validate_csv(csv_path, expected_curves=["Drug A", "Drug B"])
    assert result["valid"] is True
    assert any("Drug B" in issue for issue in result["issues"])


def test_validate_csv_x_range_violation(tmp_path):
    points = [{"curve_label": "A", "x": str(i * 100), "y": str(i)} for i in range(10)]
    csv_path = str(tmp_path / "test.csv")
    write_digitized_csv(points, csv_path)
    result = validate_csv(csv_path, x_range=(0.0, 10.0))
    assert result["valid"] is True  # warning, not invalid
    assert any("x-values fall outside" in issue for issue in result["issues"])


def test_validate_csv_empty(tmp_path):
    csv_path = str(tmp_path / "empty.csv")
    with open(csv_path, "w") as f:
        f.write("curve_label,x,y\n")
    result = validate_csv(csv_path)
    assert result["valid"] is False


def test_update_digitization_panel_writes_report(tmp_path):
    from tools.report import load_review_data
    output_dir = str(tmp_path)
    update_digitization_panel(
        output_dir=output_dir,
        figure_label="Fig. 1A",
        classification="reproducible-now",
        paper_crop_b64=None,
        digitized_plot_b64=None,
        digitization_status="done",
        csv_path="digitized_data/Fig_1A.csv",
    )
    data = load_review_data(output_dir)
    figs = data["phase2"]["figures"]
    assert any(f["label"] == "Fig. 1A" for f in figs)
    fig = next(f for f in figs if f["label"] == "Fig. 1A")
    assert fig["digitization_status"] == "done"
    assert "confidence" not in fig


def test_crop_figure_produces_png(tmp_path):
    import fitz
    from tools.digitizer import crop_figure

    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.draw_rect(fitz.Rect(50, 50, 150, 150), color=(1, 0, 0), fill=(0, 0, 1))
    pdf_path = str(tmp_path / "test.pdf")
    doc.save(pdf_path)
    doc.close()

    out = crop_figure(pdf_path, page_num=1, coords=[40, 40, 160, 160], output_dir=str(tmp_path))
    assert Path(out).exists()
    assert Path(out).suffix == ".png"
    assert Path(out).read_bytes()[:8] == b'\x89PNG\r\n\x1a\n'
