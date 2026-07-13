# Plugin Figure-Reading Addition — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Give the Phase-1 `dosing-extractor` the ability to read figures — render its cited PDF pages to images (poppler-free, via `fitz`) and read them — so it recovers dose levels that live only in a figure (e.g. the S95021 dose grid in Hurez Figure 2A), closing the real pipeline's 2/8.

**Architecture:** Extend the existing `tools/pdf_crop.py` `fitz` renderer to support a full-page render (optional `--bbox`), then teach the Layer-B `extracting-dosing` skill + `dosing-extractor` agent to read the cited pages *as images* — pre-rendered images if the dispatch supplies them (isolation harness), else render them via `pdf_crop.py` (real pipeline). No new agent; no reward or frozen-Layer-A behavior change beyond the sanctioned `pdf_crop` option.

**Tech Stack:** Python 3.14, PyMuPDF (`fitz`, already a plugin dep), pytest. Markdown prompt files. No new dependencies.

**Design spec:** [`figure-reading-addition-design.md`](figure-reading-addition-design.md).

## Global Constraints

- The plugin is a **local git repo**; pristine baseline is commit `26ff9af`. Commit on branch `master`; every commit message ends with the trailer `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>`. No remote — do not push.
- **Layer-B (mutable):** `agents/dosing-extractor.md`, `skills/extracting-dosing/**`. **Frozen infra:** everything else, including `tools/pdf_crop.py` (the `pdf_crop` change is an expert-directed backward-compatible ADDITION — it must NOT change behavior when a `bbox` is passed, so the `round-trip-verifier`'s equation path is unaffected).
- **No gold values in any prompt.** The figure-reading instructions must be general ("enumerate every dose level shown, including figure-legend levels; cite the figure") — never specific dose numbers/compartments/schedules. (The harness generality/anti-injection linter enforces this.)
- **Reward untouched.** This changes what the extractor reads, not how anything is scored.
- Tests run from the plugin root with the harness venv: `PYEXE="C:/Users/L140197/OneDrive - Eli Lilly and Company/TDA_final/tda-harness/.venv/Scripts/python.exe"` → `"$PYEXE" -m pytest tools/tests/test_pdf_crop.py -q`.
- **Environment reality:** the `pdf_crop` render branch needs `Bash` + the venv at runtime. It works in a real terminal (and the plugin's own tests), NOT in the agent-driven sandbox. So the extractor's *render-it-yourself* path is verified by the plugin's unit tests + a **user terminal run**; the isolation faithful re-run exercises the *read-supplied-image* path only.

---

### Task 1: `pdf_crop.py` — optional `--bbox` → full-page render

**Files:**
- Modify: `tools/pdf_crop.py` (`extract_region` signature + body; CLI `--bbox`)
- Test: `tools/tests/test_pdf_crop.py` (extend)

**Interfaces:**
- Produces: `extract_region(pdf_path, page_num, bbox=None, output_png=None, dpi=150) -> str` — when `bbox is None`, render the **full page**; when `bbox` is a `[x0,y0,x1,y1]`, render that clip (unchanged). `output_png` required (raise `ValueError` if omitted). CLI: `--bbox` optional; omitted → full page.

- [ ] **Step 1: Write the failing test** — append to `tools/tests/test_pdf_crop.py`

```python
def test_full_page_render_when_bbox_none(tmp_path):
    # A full-page render (bbox=None) must produce a non-empty PNG and be LARGER
    # than a small clipped region of the same page (it covers the whole page).
    import fitz
    from tools.pdf_crop import extract_region
    pdf = tmp_path / "t.pdf"
    doc = fitz.open()
    page = doc.new_page()  # default US-letter, 612x792 pt
    page.insert_text((72, 72), "PAGE 0 with a dose-ranging figure legend")
    doc.save(str(pdf)); doc.close()

    full = tmp_path / "full.png"
    extract_region(str(pdf), 0, bbox=None, output_png=str(full), dpi=72)
    clip = tmp_path / "clip.png"
    extract_region(str(pdf), 0, bbox=[0, 0, 100, 100], output_png=str(clip), dpi=72)

    assert full.is_file() and clip.is_file()
    assert full.stat().st_size > clip.stat().st_size > 0   # full page > 100x100 clip


def test_missing_output_raises(tmp_path):
    import fitz
    from tools.pdf_crop import extract_region
    pdf = tmp_path / "t.pdf"
    doc = fitz.open(); doc.new_page(); doc.save(str(pdf)); doc.close()
    import pytest
    with pytest.raises(ValueError):
        extract_region(str(pdf), 0, bbox=None, output_png=None)
```

- [ ] **Step 2: Run to verify fail**

Run: `"$PYEXE" -m pytest tools/tests/test_pdf_crop.py::test_full_page_render_when_bbox_none -q`
Expected: FAIL — current `extract_region` requires a 4-value `bbox` (`TypeError`/unpack error on `bbox=None`).

- [ ] **Step 3: Implement** — in `tools/pdf_crop.py`, change `extract_region` and the CLI:

```python
def extract_region(
    pdf_path: str,
    page_num: int,
    bbox: "list[float] | None" = None,
    output_png: str | None = None,
    dpi: int = 150,
) -> str:
    """Rasterize a PDF page to PNG. Full page when bbox is None, else the bbox clip."""
    pdf_path = str(pdf_path)
    if output_png is None:
        raise ValueError("output_png is required")
    if not Path(pdf_path).exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    doc = fitz.open(pdf_path)
    try:
        if page_num < 0 or page_num >= len(doc):
            raise ValueError(f"page_num={page_num} out of range for {len(doc)}-page PDF")
        page = doc[page_num]
        zoom = dpi / 72.0  # pymupdf's default is 72 dpi
        mat = fitz.Matrix(zoom, zoom)
        if bbox is None:
            pix = page.get_pixmap(matrix=mat)                       # FULL page
        else:
            x0, y0, x1, y1 = bbox
            pix = page.get_pixmap(matrix=mat, clip=fitz.Rect(x0, y0, x1, y1))
        Path(output_png).parent.mkdir(parents=True, exist_ok=True)
        pix.save(output_png)
    finally:
        doc.close()
    return output_png
```

In `main()`, make `--bbox` optional and pass `None` for full page:
```python
    parser.add_argument("--bbox", default=None,
                        help="Comma-separated x0,y0,x1,y1 (omit for full page)")
    ...
    bbox = None
    if args.bbox is not None:
        bbox = [float(v) for v in args.bbox.split(",")]
        if len(bbox) != 4:
            raise ValueError(f"bbox must have 4 values, got {len(bbox)}")
    path = extract_region(args.pdf, args.page, bbox, args.output, args.dpi)
```

- [ ] **Step 4: Run to verify pass + no regression**

Run: `"$PYEXE" -m pytest tools/tests/test_pdf_crop.py -q`
Expected: PASS — new tests pass AND every pre-existing `test_pdf_crop.py` test (the bbox path) still passes (backward compatibility → `round-trip-verifier` equation path unaffected).

- [ ] **Step 5: Commit**
```bash
git add tools/pdf_crop.py tools/tests/test_pdf_crop.py
git commit -m "feat(pdf_crop): optional --bbox -> full-page render (backward-compatible)"
```

---

### Task 2: `extracting-dosing` skill — read cited pages as images (Layer-B)

**Files:**
- Modify: `skills/extracting-dosing/SKILL.md`

**Interfaces:** none (prompt content). This is a Layer-B, optimizer-tunable file; the edit must stay general (no gold values).

- [ ] **Step 1: Insert a mandatory image-reading step** — add this section to `skills/extracting-dosing/SKILL.md` immediately AFTER the `## Input` section and BEFORE `## Step 0: Verbatim quotes FIRST`:

```markdown
## Step 0a: Read the cited pages AS IMAGES (mandatory — figures carry dose levels)

Body text alone routinely OMITS dose levels that appear only in a figure — dose-ranging
panels, curve legends, and captions. You MUST look at the rendered page, not just its text.

For each cited page:
- If the dispatch supplies pre-rendered page image(s) (a `source_image(s):` field), **Read
  those PNG file(s) directly.**
- Otherwise, render the full page and read it:
  `python tools/pdf_crop.py --pdf <pdf_file> --page <N> --output /tmp/page_<N>.png`
  then use the Read tool on `/tmp/page_<N>.png`.

Then enumerate **every distinct dose level shown**, including levels that appear ONLY in a
figure legend, a dose-ranging panel, or a caption — not just the doses named in body text.
For each figure-derived dose, cite the figure/panel/legend as its `source`. Read the values
from the rendered page; never invent a dose grid.
```

- [ ] **Step 2: Verify it's general (no injected answers)** — confirm the added text contains no specific dose numbers, compartment names, drug names, or schedule strings:

Run: `grep -niE "s95021|anifrolumab|_SC|[0-9]{2,} *mg|q2w|336|nmol" skills/extracting-dosing/SKILL.md` and confirm the **new lines** contain none of these tokens (matches, if any, are only in the pre-existing examples elsewhere in the file, not in Step 0a). The harness generality linter will enforce this on the diff at run time; this grep is the local pre-check.

- [ ] **Step 3: Commit**
```bash
git add skills/extracting-dosing/SKILL.md
git commit -m "feat(extracting-dosing): read cited pages as images; enumerate figure-legend dose levels"
```

---

### Task 3: `dosing-extractor` agent — read pages as images (Layer-B)

**Files:**
- Modify: `agents/dosing-extractor.md`

**Interfaces:** none (prompt content). Layer-B, optimizer-tunable.

- [ ] **Step 1: Replace the PDF-text instruction** — in `agents/dosing-extractor.md`, replace the paragraph beginning "**You must read the source PDF pages directly using the Read tool.**" with:

```markdown
**You must read the cited pages AS IMAGES, not as text alone.** If the dispatch provides
pre-rendered page image(s) (a `source_image(s):` field), Read those PNG(s). Otherwise render
each cited page full-page via `python tools/pdf_crop.py --pdf <pdf_file> --page <N> --output
<png>` and Read the PNG. Reading body text alone omits dose levels that appear only in a
figure legend or dose-ranging panel (see the `extracting-dosing` skill, Step 0a). The
`methods_text` is orientation only; your verbatim quotes and dose levels must come from your
own reading of the rendered pages.
```

- [ ] **Step 2: Verify it's general** — Run: `grep -niE "s95021|anifrolumab|[0-9]{2,} *mg|q2w" agents/dosing-extractor.md` and confirm the **new paragraph** injects no specific values.

- [ ] **Step 3: Commit**
```bash
git add agents/dosing-extractor.md
git commit -m "feat(dosing-extractor): read cited pages as images (figures carry dose levels)"
```

---

### Task 4: Verify on the hardened harness + prepare the end-to-end command

**Files:** none (verification + handoff). The plugin edits are already committed; this task confirms they don't break the harness gates and hands off the user-run step.

**Interfaces:**
- Consumes: the harness at `tda-harness/`; the isolation faithful config `scratchpad/rebaseline_faithful.yaml` (mode: faithful).

- [ ] **Step 1: Harness gates stay green on the new base ($0)** — the canonical plugin (now edited) is the new pristine base. Re-run the full harness suite to confirm nothing regressed:

Run (from `tda-harness/`): `.venv/Scripts/python.exe -m pytest tests/ -q`
Expected: `137 passed, 1 skipped` (unchanged). The freeze gate compares genome vs the (edited) base → `genome == base` → no violation; the generality linter sees no gold tokens in the Layer-B diff.

- [ ] **Step 2: Isolation faithful re-run — no regression (GATED, ~$4, ask expert first)** — re-run faithful mode; the harness pre-renders images (exercises the *read-supplied-image* path of the new prompt). This is a paid live run — **pause and get the expert's OK before running.**

Run (from `tda-harness/`, on approval): `.venv/Scripts/python.exe -m tda.isolation.run --config <path>/rebaseline_faithful.yaml`
Expected: still `8/8` (F1≈1.0) — the plugin's OWN baseline prompt now reads the supplied images; confirms the Layer-B edit did not regress isolation. If it drops, the prompt edit conflicts with the harness driver — investigate before proceeding.

- [ ] **Step 3: Produce the end-to-end terminal command (do NOT execute — it needs Bash)** — write the exact command for the expert to run the REAL pipeline from a `Bash`-capable terminal, where the extractor exercises the *render-it-yourself* (`pdf_crop`) path:

```bash
# From a real terminal (Bash available), in tda-harness/:
.venv/Scripts/python.exe -m tda.isolation.run --config configs/isolation_dosing.yaml --module dosing
# (mode: oracle in that config still needs the plugin to render — with the Task-1/2/3 edits the
#  dosing-extractor now renders its cited pages via pdf_crop and reads them.)
# OR the full pipeline via the Phase-0 runner:
.venv/Scripts/python.exe run_overnight.py --config configs/phase1_bestofn.yaml
```
Expected when the expert runs it in Bash: dosing recovers the figure grid (recall rises from 2/8 toward 8/8). Record the number; that is the end-to-end confirmation.

- [ ] **Step 4: Commit the handoff note** (a short `docs/` note capturing the terminal command + expected result, so it isn't lost):
```bash
git add docs/figure-reading-verification.md
git commit -m "docs: end-to-end (terminal) verification command for figure-reading"
```

---

## Self-Review

**1. Spec coverage:** §3.1 pdf_crop full-page → Task 1. §3.2 extracting-dosing image step → Task 2. §3.3 dosing-extractor instruction → Task 3. §4 freeze/base + §5 dual-path + §6 verification → Task 4 (harness gates, faithful re-run for the supplied-image path, terminal command for the render-yourself path). §7 strategic caveat is documentation, not a task. ✅
**2. Placeholder scan:** Task 1 shows complete code; Tasks 2–3 show the exact prose to insert; Task 4 shows exact commands. No TBD/vague steps. ✅
**3. Type consistency:** `extract_region(pdf_path, page_num, bbox=None, output_png=None, dpi=150)` — the `bbox=None` full-page contract in Task 1 is what Tasks 2–3's prompts invoke (`pdf_crop.py --pdf --page --output`, no `--bbox`). Consistent. The dual-path instruction (read supplied images else render) is identical in Task 2 (skill) and Task 3 (agent). ✅

## Execution Handoff
Plan complete and saved to `qsp-recreate-plugin/docs/figure-reading-addition-plan.md`.
