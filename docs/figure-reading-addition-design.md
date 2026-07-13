# Plugin Addition — Figure Reading for Phase-1 Extraction — Design

**Date:** 2026-07-12
**Status:** Proposed (expert-directed addition; awaiting expert review before implementation).
**Context:** The isolation re-baseline proved the `dosing-extractor`, *given a rendered page image*, recovers
all 8 Hurez doses including the figure-only 600/1000 mg (from Figure 2A's legend). The real pipeline scores
2/8 because the Phase-1 extractors read **PDF text only** — they never render or read figures. This addition
wires figure-reading into the extraction path so the real plugin can recover figure-borne values.
**Governed by:** `../../tda-harness/docs/design-principles.md` — Layer-B extractor agents + `extracting-*`
skills are mutable; a new tool/capability is an **expert-directed ADDITION** (allowed, reviewed); Layer-A
behavior (supervisor, verifier, gates) is otherwise unchanged; the reward is untouched.

## 1. Verified starting point

- The plugin already has a poppler-free `fitz` renderer: `tools/pdf_crop.py::extract_region(pdf, page, bbox,
  out, dpi)`. It is used by `round-trip-verifier` (equation crops) and Phase-2 `digitizer` — **but requires a
  `bbox`** and no Phase-1 extractor calls it.
- `skills/extracting-dosing` and `agents/dosing-extractor.md` are **text-only** (verbatim quotes from body
  text; no render/Read-image step).
- Runtime constraint: the `fitz` renderer needs `Bash` + the venv `python`. It works in a real terminal run;
  it does **not** work in the agent-driven sandbox (no `Bash`). The isolation harness works around this by
  pre-rendering images itself and supplying them. So the addition must support **both** input paths.

## 2. Locked decisions (expert brainstorming, 2026-07-12)

- **(a) Wire into the existing extractor** (Layer-B) — no new agent. Teach `dosing-extractor` /
  `extracting-dosing` to render + read its cited pages. Matches the probe (the extractor itself read the page
  → 8/8) and stays in the optimizer-tunable layer.
- **(b) Full-page render** — render the whole cited page (figure + legend + text), not a figure-only bbox
  (no fragile figure-bbox detection).
- **(c) Dosing-only first** — validate on dosing, then generalize to params/observables.
- **(d) Reuse `pdf_crop.py`** (extended for full-page) rather than a new tool file; **dual-path** prompt:
  read pre-rendered images if the harness supplies them, else render via `pdf_crop.py`.

## 3. Components

### 3.1 `tools/pdf_crop.py` — make `--bbox` optional (frozen-infra addition)
Backward-compatible change: `extract_region(..., bbox=None, ...)` renders the **full page** when `bbox is
None` (`get_pixmap(matrix=mat)` with no `clip`); the CLI `--bbox` becomes optional. Existing callers
(`round-trip-verifier` with a bbox) are byte-for-byte unaffected. This gives a poppler-free **full-page
render**: `python tools/pdf_crop.py --pdf <pdf> --page <n> --output <png> [--dpi 150]`.

### 3.2 `skills/extracting-dosing/SKILL.md` (+ a `details/` note) — Layer-B, mutable
Add a mandatory **"read the page as an image"** step before/alongside the text pass:
- If pre-rendered page image(s) are supplied in the dispatch (`source_image(s)`), **Read those**.
- Otherwise, for each cited page, render it full-page via `python tools/pdf_crop.py --pdf <pdf> --page <n>
  --output <out>/page_<n>.png` and **Read the PNG**.
- **Extract dose levels visible in figures** — dose-ranging panels, curve legends, and figure captions —
  not only body text. (This is the general skill: "enumerate every dose level shown, including those that
  appear only in a figure legend or dose-ranging panel; cite the figure/panel.") No specific values are
  written into the prompt (the generality/anti-injection guard still applies).
- Keep the existing verbatim-quote + CoVe discipline: a figure-derived dose cites the figure/legend as its
  source; still convert mg→nmol per units discipline.

### 3.3 `agents/dosing-extractor.md` — Layer-B, mutable
Change the input/instruction block from "read the source PDF pages directly using the Read tool" to
"read the cited pages **as images** (pre-rendered `source_image(s)` if provided, else render via
`tools/pdf_crop.py`), because body text alone omits figure-borne dose levels." Keep everything else.

## 4. Freeze / pristine-base handling (d)

The canonical plugin gains §3.1–§3.3 and **becomes the new pristine base** the harness ports from. The
freeze **whitelist stays Layer-B-only** (`agents/dosing-extractor.md`, `skills/extracting-dosing/**`);
`tools/pdf_crop.py` remains frozen infra (not optimizer-tunable) — correct, it's a utility, and since it's
in the new base, `genome == base` → no freeze violation. The generality linter continues to lint the
Layer-B diff (the new baseline prompt is general — no injected gold values — so it passes; once it's the
base, the optimizer's future diffs are measured against it).

## 5. Dual-path correctness (both environments work)

- **Real pipeline (Bash terminal):** no `source_image` supplied → the extractor renders each cited page via
  `pdf_crop.py` and reads the PNG → sees Figure 2A → recovers the dose grid.
- **Isolation harness (agent-driven, no Bash):** the harness pre-renders and supplies `source_image(s)` →
  the extractor reads those → same result. (The `pdf_crop` branch is never hit here, which is fine.)

One prompt, two input paths; the extractor prefers supplied images and falls back to rendering.

## 6. Testing / verification

- **Offline ($0):** unit-test the `pdf_crop.py` full-page path (`bbox=None` renders a non-empty PNG of the
  right page; the existing bbox path is unchanged). Confirm the Layer-B prompt edits pass the generality
  linter and keep the freeze gate green (genome == new base).
- **Isolation (agent-driven, ~$4):** re-run faithful mode — the extractor reads the supplied images (the
  `source_image` branch) and should still score 8/8, now driven by the **plugin's own** baseline prompt
  rather than the harness's ad-hoc driver instruction.
- **End-to-end (your terminal, Bash):** run the real pipeline (or just the dosing dispatch) so the extractor
  exercises the `pdf_crop` render branch and reads the figure unaided; confirm dosing rises from 2/8. This
  step is **yours to run** — the agent sandbox has no `Bash`. I prepare the exact command.

## 7. Strategic note (honest)

Adding figure-reading is itself the fix that should move the real pipeline's dosing from 2/8 toward 8/8 — a
direct baseline capability, not an optimizer run. Since the dosing extractor's *enumeration* is already
saturated (8/8 given images), the reward-driven **optimizer's remaining dosing headroom is minimal**; its
value going forward is (i) refining this figure-reading phrasing under the reward, and (ii) modules that
still have Layer-B headroom (params/observables) — to be assessed with the same isolation harness.

## 8. Out of scope
- Generalizing figure-reading to params/observables/equations (after dosing validates).
- A dedicated image-reader agent (rejected: fork (a) → wire the existing extractor).
- Any reward-composite or frozen-Layer-A behavior change beyond the sanctioned `pdf_crop` full-page option.
- Installing poppler (an alternative env fix; orthogonal — this addition is poppler-free via `fitz`).

## 9. Sequencing
`pdf_crop.py` full-page option (+ its unit test) → `extracting-dosing` skill figure-reading step →
`dosing-extractor.md` instruction → re-port as new base + confirm freeze/generality/faithful → prepare the
terminal end-to-end verification command. Each step TDD/reviewed; the canonical plugin edit is the sensitive
one (must not regress the verifier's bbox usage or the frozen gates).
