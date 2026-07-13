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

## What violation looks like

- An entry with `source: {}` or missing `source` entirely.
- A `confidence` field set without justification (always include a mental note of why).
- Extracting a value you "think is probably right" without any textual anchor in the paper.

Self-check: for every output object, confirm `source.file` and `source.page` are populated and `confidence` is one of high/med/low.
