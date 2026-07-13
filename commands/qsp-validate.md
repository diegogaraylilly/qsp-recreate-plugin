---
name: qsp-validate
description: Run the full extraction pipeline on a paper, then have a senior QSP scientist review the results
argument: "[docs_path] — path to folder containing paper PDFs (default: ./docs/)"
---

# /qsp-validate

End-to-end validation of the qsp-recreate plugin. Runs the extraction pipeline on a paper and then dispatches a senior QSP scientist to review the results.

## What happens

1. **Extraction** — The `/qsp-recreate` pipeline runs on the paper (either via agent orchestration or headless mode).
2. **Review** — A `qsp-senior-reviewer` agent reads the source paper AND the extraction output, then produces a structured review with scores, issues, and recommendations.

## Usage

```
/qsp-validate
/qsp-validate ./docs/
```

## Two-agent protocol

This validation uses two independent agents that cannot communicate:

- **Agent 1 (qsp-supervisor):** Performs the extraction. Knows nothing about the review criteria.
- **Agent 2 (qsp-senior-reviewer):** Reviews the extraction output. Knows nothing about the extraction process — only judges the result against the source.

This separation ensures the reviewer is genuinely independent and not biased by the extraction agent's reasoning.

## When to use

- Before accepting an extraction for Phase 2 (mrgsolve build)
- After modifying extraction logic (skills, tools, or agent prompts)
- When onboarding a new paper type (e.g., first PBPK model, first IO model)
- To benchmark pipeline quality over time

## Interpreting results

| Score | Meaning |
|-------|---------|
| 5/5 | Perfect — no issues found |
| 4/5 | Minor issues that don't block mrgsolve build |
| 3/5 | Notable issues — review before building |
| 2/5 | Significant errors — re-extract or manual correction needed |
| 1/5 | Fundamentally wrong — pipeline failure |

**Overall confidence ≥ 4/5** is the threshold for proceeding to Phase 2.
