---
name: extracting-dosing
description: Guides the dosing-extractor subagent to produce dosing regimen candidates from methods/clinical sections
whenToUse: When the dosing-extractor subagent is dispatched to extract dosing information from methods or clinical protocol sections
---

## Input

You receive from the supervisor:
- Methods and/or dosing-related text sections (from index.json page classification)
- The current list of `states[].name` entries (to identify target compartments)

## Output

Return an array of dosing candidate objects matching the `dosing[]` schema:
- `compartment`: string — target state name (e.g., `A_depot`, `A_central`)
- `amt`: number — dose amount in canonical units
- `units`: string — dose units (apply `qsp-units-discipline`)
- `route`: string — PO|IV|SC|IM|other
- `schedule`: string — human-readable schedule (e.g., "100 mg QD x 14 days")
- `source`: object — `{file, page, section}` locator with `verbatim_text`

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

## Step 0: Verbatim quotes FIRST (mandatory — do not skip)

Before recording any dosing entry, copy the exact sentence or table row from the
source that states the dose, route, and schedule:

```
VERBATIM_QUOTES:
- "300 mg anifrolumab SC Q4W for 52 weeks" [paper.pdf, page 4, Methods]
- "S95021 administered as a single SC injection of 100, 300, or 600 mg" [paper.pdf, page 5]
```

**Every `amt`, `route`, `schedule`, and `compartment` in your output must trace to
one of these quotes. If you cannot find a verbatim anchor, do NOT fill the field —
register a gap instead.**

## CoVe self-verification (mandatory before returning)

After producing all candidates, run a Chain-of-Verification pass:

For each candidate, generate a specific question and re-read the source WITHOUT
looking at your candidate:
- "I said the dose is 300 mg SC Q4W — re-read the page and confirm the exact dose, route, and schedule."
- "I said the compartment is Anifrolumab_SC — does that state exist in the current states list, and is SC the correct route for that compartment?"

If your re-read disagrees → correct the candidate and note the correction.
Do not return any candidate you have not re-verified.

## Critical: Route → compartment mapping

This is the #1 dosing error:
- **IV bolus/infusion → `*_central`** (drug enters systemic circulation directly)
- **SC injection → `*_depo` or `*_SC`** (drug absorbs via first-order ka)
- **PO oral → `*_depot` or `*_gut`** (drug absorbs via first-order ka)
- **NEVER route IV to a depot compartment**

Also note: dose units (mg) differ from state units (nmol for mAbs). Document the
required conversion: `dose_nmol = dose_mg / MW_kDa * 1e6`.

## Verification checklist (before returning to supervisor)

- `compartment` matches an existing `states[].name`
- `amt` is positive and numeric
- `route` is consistent with `compartment`
- `units` is explicit and canonical
- `source.verbatim_text` is populated with the quoted paper text

## Failure modes to avoid

- **IV dose to depot compartment.** IV bypasses absorption — it MUST enter central.
- **Confusing dose with concentration.** "10 mg/kg" is a dose; "10 ug/L" is a concentration.
- **Missing weight-based conversion.** If dose is mg/kg, note assumed body weight or flag as gap.
- **Ignoring multiple arms.** Extract ALL dose groups, not just one.
- **Missing unit conversion note.** If state is in nmol but dose is in mg, document the MW-based conversion.

See `details/schedule-patterns.md` for schedule parsing patterns.
