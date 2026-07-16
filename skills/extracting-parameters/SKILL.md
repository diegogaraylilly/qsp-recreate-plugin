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

## Critical: Completeness — every non-state symbol in an ODE must be a defined param

An ODE right-hand side is only implementable if **every free symbol resolves.** Any
symbol that appears in an ODE rhs (or observable expr) but is NOT a state variable MUST
be defined as a parameter — you may not leave it dangling and the term that uses it may
not be dropped. Extract each of the following as a param:

- **(a) Compartment volumes used as divisors.** A `1/<Name>` factor or a `[<Name>]`
  bracket in the rhs (e.g. `1/[Lymph Node]`) is a compartment-volume parameter. The
  bracketed/named volume is a param, not a state — define it.

  **Name it as the canonical token, not the sheet's display name.** A bracketed divisor
  canonicalizes to a single underscore-joined token: `1/[Lymph Node]` becomes the symbol
  `Lymph_Node`. When you define the param that resolves such a divisor, its name MUST equal
  that canonical token exactly — `Lymph_Node` (underscore) — NOT the sheet's display name
  ("Lymph Node", "Volume_LN", "V_LN"). If the name does not match the canonical token, the
  symbol stays unresolved even after you define it. This is a deliberate carve-out of the
  "keep the source name exactly" fidelity rule, and it applies specifically to
  compartment-volume divisors (and any symbol the loop-closure gate reports as unresolved):
  match the param name to the gate's token. Keep the VALUE and units faithful to the source —
  only the NAME follows the canonical token.
- **(b) Non-state scalar constants.** Master switches (e.g. `Activation_LN_master`,
  `IFN_prod_master`), therapy on/off switches, steroid terms (`Steroid_*`), inhibition
  and multiplier factors, and Hill terms (`Emax`, `EC50`, `Imax`, `IC50`) are all params
  even when they read like structural flags. Define each one.

**Source every one from the paper's parameter / compartment reference sheet at its
stated reference value.** These reference sheets (the supplementary parameter/compartment
listing) carry the switch defaults, compartment volumes, and Hill constants that the ODEs
reference by name — look there first.

**Never invent the value.** This is a completeness obligation, not a license to fabricate:
if the reference sheet gives the value, extract it. If it genuinely is not on the sheet, a
symbol that an equation references may NOT simply be dropped or left silently dangling — but
the remedy is NEVER an invented placeholder value. Per `qsp-gap-handling` (its dangling-symbol
rule), such a symbol is resolved ONLY by (1) re-extraction from source via the extractor
fan-out, or (2) escalation to the user as a documented gap (supervisor trigger 2). Do NOT enter
any value the source does not state.

## Critical: Unit conversion

Rate constants in 1/d → divide by 24 for 1/h. Volumes stay in L. Concentrations in ug/L.
**Document the conversion** in the source or variability_note field.

See `details/table-parsing.md` for table-parsing heuristics.

## Failure modes to avoid

- **Swapping k12/k21.** Table descriptions are often inconsistent with equations — trust the ODE.
- **Confusing rows.** Multi-row tables with merged cells — match param to its own row.
- **Ignoring footnotes.** Footnotes often contain unit corrections or alternate values.
- **Wrong unit conversion factor.** pg/mL = ng/L ≠ ug/L. Check carefully.
