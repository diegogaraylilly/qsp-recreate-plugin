"""Tests for tools/dispatch_completeness.py — dispatch-completeness gate.

Convention (matches test_observable_guard.py): pinned venv PY, subprocess for
the CLI, Path(__file__).resolve().parents[1] for tools, importorskip('yaml').
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest
import os
import pathlib

yaml = pytest.importorskip("yaml")

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import dispatch_completeness as dc  # noqa: E402

PY = sys.executable
GATE = str(TOOLS / "dispatch_completeness.py")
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


def test_scan_signals_counts_groups():
    hits = dc.scan_signals("300 mg SC given Q2W", dc.DOSING_SIGNALS)
    assert hits["amount"] >= 1
    assert hits["route"] >= 1
    assert hits["schedule"] >= 1


def test_dosing_signal_true_with_amount_and_corroborator():
    assert dc.class_has_signal("anifrolumab 300 mg SC", dc.CLASSES["dosing"]) is True


def test_dosing_signal_false_without_amount():
    # route/keyword present but NO dose amount -> below threshold
    assert dc.class_has_signal("administered orally to patients", dc.CLASSES["dosing"]) is False


def test_dosing_signal_false_on_pure_pd_text():
    assert dc.class_has_signal("IFN signaling drives keratinocyte differentiation.",
                               dc.CLASSES["dosing"]) is False


def test_extract_docx(tmp_path):
    docx = pytest.importorskip("docx")
    p = tmp_path / "s.docx"
    d = docx.Document()
    d.add_paragraph("Anifrolumab 300 mg SC every 2 weeks.")
    d.save(str(p))
    assert "300 mg" in dc.extract_file_text(p)


def test_extract_xlsx(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    p = tmp_path / "s.xlsx"
    wb = openpyxl.Workbook()
    wb.active["A1"] = "dose"
    wb.active["B1"] = "150 mg SC"
    wb.save(str(p))
    assert "150 mg" in dc.extract_file_text(p)


def test_extract_pdf(tmp_path):
    fitz = pytest.importorskip("fitz")
    p = tmp_path / "s.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "S95021 300 mg SC Q2W")
    doc.save(str(p)); doc.close()
    assert "300 mg" in dc.extract_file_text(p)


def test_read_inputs_text_joins_and_skips_labels(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook(); wb.active["A1"] = "300 mg IV"; wb.save(str(tmp_path / "a.xlsx"))
    (tmp_path / "model_artifact.yaml").write_text("dosing: []\n", encoding="utf-8")  # not an input ext
    text, ok, failed = dc.read_inputs_text(tmp_path)
    assert "300 mg" in text
    assert ok == ["a.xlsx"]      # the .yaml is ignored
    assert failed == []


def _artifact(tmp, dosing):
    return {"dosing": dosing}


def _inputs_with(tmp, text):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook(); wb.active["A1"] = text; wb.save(str(tmp / "src.xlsx"))
    return tmp


def test_empty_section_with_signal_fails(tmp_path):
    art = {"dosing": []}
    inp = _inputs_with(tmp_path, "S95021 300 mg SC Q2W")
    res = dc.check_completeness(art, inp)
    assert res["ok"] is False
    assert [f["class"] for f in res["failures"]] == ["dosing"]


def test_empty_section_no_signal_passes(tmp_path):
    art = {"dosing": []}
    inp = _inputs_with(tmp_path, "IFN drives keratinocyte differentiation")
    res = dc.check_completeness(art, inp)
    assert res["ok"] is True and res["failures"] == []


def test_nonempty_section_passes_regardless(tmp_path):
    art = {"dosing": [{"compartment": "SC", "amt": 300, "units": "mg"}]}
    inp = _inputs_with(tmp_path, "300 mg SC")
    res = dc.check_completeness(art, inp)
    assert res["ok"] is True


def test_no_readable_inputs_is_indeterminate(tmp_path):
    res = dc.check_completeness({"dosing": []}, tmp_path)  # empty dir
    assert res["indeterminate"] is True and res["ok"] is False


def test_cli_fail_exit1(tmp_path):
    inp = _inputs_with(tmp_path, "anifrolumab 300 mg SC")
    ap = tmp_path / "model_artifact.yaml"
    ap.write_text("dosing: []\n", encoding="utf-8")
    r = subprocess.run([PY, GATE, "--artifact", str(ap), "--inputs-dir", str(inp), "--json"],
                       capture_output=True, text=True)
    assert r.returncode == 1, r.stderr
    payload = json.loads(r.stdout)
    assert payload["failures"][0]["class"] == "dosing"


def test_no_false_fail_on_pure_pd_concentration_units():
    # concentration units (mg/L, mg/dL) + Roman-numeral IV must NOT count as dosing
    text = "IL-6 reached 50 mg/L; Type IV collagen; baseline 5 mg/dL"
    assert dc.class_has_signal(text, dc.CLASSES["dosing"]) is False


def test_mg_per_kg_still_counts_as_dose():
    assert dc.class_has_signal("loading dose 10 mg/kg IV", dc.CLASSES["dosing"]) is True


@pytest.mark.skipif(not Path(GOLD).exists(), reason="gold artifact not present")
@requires_gold
def test_gold_survival_passes():
    # The Hurez gold has dosing populated -> must PASS (never false-fail a good artifact).
    with open(GOLD, encoding="utf-8") as f:
        gold = yaml.safe_load(f)
    src = Path(GOLD).parent  # raw Hurez inputs live alongside the gold
    res = dc.check_completeness(gold, src)
    assert res["ok"] is True, res
