---
name: extracting-parameters
description: Guides the parameter-extractor subagent to produce parameter candidates with values, units, and provenance from tables or text
whenToUse: When the parameter-extractor subagent is dispatched to extract parameters from a table or parameter-listing region
---

## Input

You receive from the supervisor:
- One table region (bbox + markdown content from index.json) OR a parameter-listing text block
- The current list of parameter names expected (from already-extracted ODEs)

## Output

Return an array of parameter candidate objects matching the `params[]` schema:
- `name`: string — identifier matching ODE free symbols
- `value`: number — the numeric value (converted to canonical units: time in h)
- `units`: string — canonical units (h, L, ug/L per `qsp-units-discipline`)
- `source`: object — `{file, page, table, row}` locator
- `confidence`: string — high|med|low per `qsp-provenance-discipline`
- `lower_bound`, `upper_bound`, `bound_source`, `variability_note`: as available

## Critical: Row identity — never collapse two rows into one

When index.json reports structured table rows (`tables[].rows`), **each row is a separate extraction unit.** Never assign one value token to two distinct parameter rows.

The Rtotss1/Rtotss2 failure pattern: two rows share a sub-type prefix; the extractor scans left-to-right and writes the last value seen to both rows. This produces a 5× silent error.

Rules:
- Extract each `rows[i]` as an independent candidate. Use `rows[i][0]` (the parameter-name cell) as the row-identity anchor.
- If two rows share a parameter name prefix (e.g. `Rtotss1`, `Rtotss2`), treat them as **distinct parameters** — each with its own value, units, and CV%.
- If `tables[].source == "y_cluster"` (flat-text fallback), the parameter-name token in the first column is the row anchor. Still one candidate per row.
- If row identity is genuinely ambiguous (no name token, merged cells, illegible cell), emit **both** candidates flagged `confidence: low` and `notes: "row identity ambiguous — supervisor must resolve"`. Do NOT silently pick one.



**Do NOT rely on table descriptions alone.** Verify against the ODE structure:
- k12 = rate OUT of central (central→peripheral) in standard PK convention
- k21 = rate INTO central (peripheral→central) in standard PK convention
- If the table description says "peripheral to central" for a value, that is k21
- ALWAYS cross-check: in the ODE `dCentral/dt`, `-k12*Central + k21*Peripheral`

## Critical: Unit conversion

Rate constants in 1/d → divide by 24 for 1/h. Volumes stay in L. Concentrations in ug/L.
**Document the conversion** in the source or variability_note field.

See `details/table-parsing.md` for table-parsing heuristics.

## Failure modes to avoid

- **Swapping k12/k21.** Table descriptions are often inconsistent with equations — trust the ODE.
- **Confusing rows.** Multi-row tables with merged cells — match param to its own row.
- **Ignoring footnotes.** Footnotes often contain unit corrections or alternate values.
- **Wrong unit conversion factor.** pg/mL = ng/L ≠ ug/L. Check carefully.
