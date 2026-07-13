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

## What violation looks like

- A param with `value: 0.1` and `confidence: low` where the paper never states 0.1.
- A gap entry with vague `reason` like "not found" (must describe where you looked).
- Filling a value "from general pharmacology knowledge" without user approval.

Self-check: if you cannot quote the sentence or cell that provides the number, register a gap.
