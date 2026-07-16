---
name: qsp-gap-handling
description: When the paper is silent on a required model detail, register a gap — never invent values
whenToUse: When a required model field (parameter, IC, rate constant) cannot be found in any source PDF after thorough search
---

## Rule

When the paper does not provide a required value, you MUST register a gap. Never invent, assume, or fill in a "typical" value. Gaps are resolved by the user or in later phases — your job is to surface them clearly.

## How to apply

1. Confirm the value is truly absent: check main text, supplementary materials, tables, figure legends, and appendices.
2. Create a `gaps[]` entry with: `field` (the missing param/state name), `reason` (where you looked and what you found instead), and `suggested_action` (e.g., "ask user", "check reference [X]", "default to typical if user approves").
3. Do NOT populate the corresponding `params[]` or `states[]` entry with a placeholder number.

## A symbol referenced by an equation may NOT be left silently dangling

A symbol that an ODE rhs (or an observable `expr`) references must be **RESOLVED** before the
artifact is complete — it may not be left dangling. A term that references an undefined symbol
leaves the model non-self-consistent and non-implementable. But "resolve" NEVER means invent a
value: there are exactly two legitimate remedies, and a placeholder value the source does not
state is not one of them.

- **Not referenced by any equation** → registering a gap is correct (surface it; do not invent).
- **Referenced by an equation** (compartment-volume divisor, master switch, steroid term,
  Hill `Emax`/`EC50`, partition coefficient, etc.) → resolve it by ONE of:
  1. **Re-extraction from source** — dispatch the extractor fan-out to find and define the
     symbol from the paper's parameter / compartment reference sheet at its stated reference
     value. This is the first resort and clears every symbol the source actually defines.
  2. **Escalation to the user as a gap** — if a genuine re-extraction attempt confirms the
     symbol has NO source definition anywhere, register it as a documented gap and surface it
     to the user (supervisor escalation trigger 2). Do NOT delete the term and do NOT leave the
     symbol undefined; the user supplies or confirms it.

**NEVER enter a value the source does not state** — no "documented placeholder", no "sourced
placeholder", no value pulled from memory or general pharmacology, for ANY symbol including
equation-referenced ones. The remedy for a source-absent symbol is extract-or-escalate, never
an invented number. This is the same never-invent rule stated at the top of this skill — it is
not weakened for equation-referenced symbols.

## What violation looks like

- A param with `value: 0.1` and `confidence: low` where the paper never states 0.1.
- A gap entry with vague `reason` like "not found" (must describe where you looked).
- Filling a value "from general pharmacology knowledge" without user approval.

Self-check: if you cannot quote the sentence or cell that provides the number, register a gap.
