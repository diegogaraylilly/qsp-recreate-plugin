---
name: qsp-provenance-discipline
description: Requires every extracted value to carry a source location and confidence rating
whenToUse: When producing any candidate field destined for model_artifact.yaml — parameters, equations, dosing, observables, or states
---

## Rule

No value enters the artifact without a `source` object and a `confidence` rating. If you cannot point to a specific location in the PDF, the value does not exist — register a gap instead.

## How to apply

1. For every extracted value, populate `source` with the exact location: `{file, page, table|equation|paragraph|section, row?}`.
2. Assign `confidence`: **high** = value is unambiguous and directly stated; **med** = value requires inference (e.g., derived from two sentences); **low** = value is implied or estimated from context.
3. If confidence would be lower than low (i.e., you are guessing), do NOT extract — invoke `qsp-gap-handling` instead.

## `source.verbatim_text` is a QUOTE, not a comment

**`verbatim_text` must contain text copied literally from the source, and nothing else.**
It is machine-checked: `tools/text_verify.py` searches the source files for it, so an
explanation put there reads as evidence that cannot be found — indistinguishable from
a value whose evidence was invented.

Copy the cell, row, or sentence as it appears. Do not paraphrase, do not reformat, do
not append your reasoning. If a spreadsheet row reads `k_clear ⟨tab⟩ 0.0036 ⟨tab⟩ 1/hr`,
quote that; `"k_clear = 0.0036 1/hr"` is a reconstruction, and while the checker
tolerates it, a literal copy is always safer.

### When the value is not quotable

Some values are legitimately not stated anywhere in the paper. Do not manufacture a
quote for them and do not put prose in `verbatim_text`. Instead set `source.file` to
the marker that says why, and put your reasoning in `note` (params) or the relevant
evidence field:

| `source.file` | Use when | Example |
|---|---|---|
| `by_definition` | Logically entailed, not a choice | a pre-dose drug or drug-complex state has IC = 0 — no drug exists before the first dose |
| `derived` | Computed from other artifact values | an IC fixed by a steady-state constraint (`prod_rate == clear_rate`); a partition observable `Central × coefficient` |
| `scenario` | A simulation setting, not a paper value | `Steroid_LN = 0` because this run has no steroid |
| `scientist_provided` | A human supplied it (see `scientist_inputs.yaml`) | a compartment volume the paper never prints |

`text_verify` exempts all four, so a marked value is honest rather than a false alarm.
An `unlocated` finding then means what it should: the evidence genuinely cannot be
traced.

## What violation looks like

- An entry with `source: {}` or missing `source` entirely.
- A `confidence` field set without justification (always include a mental note of why).
- Extracting a value you "think is probably right" without any textual anchor in the paper.
- **`verbatim_text` holding a comment rather than a quote** — `"pre-dose drug/complex
  state, IC=0"`, `"SS derivation: clearance_k = prod_k*(1+...)"`. Both are true and
  useful; neither is a quote. They belong in `note`, with `source.file` set to
  `by_definition` and `derived` respectively.

Self-check: for every output object, confirm `source.file` and `source.page` are populated and `confidence` is one of high/med/low. Then read your `verbatim_text` back and ask: could I find this string in the source file? If not, it is not a quote.
