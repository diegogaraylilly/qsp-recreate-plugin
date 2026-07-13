---
name: qsp-uncertainty-escalation
description: Decision framework for retry vs. log-as-gap vs. escalate-to-user when extraction is uncertain
whenToUse: When an extraction attempt fails verification, when two sources disagree, or when confidence is too low to proceed
---

## Rule

Uncertainty follows a strict escalation ladder. Never skip a rung: retry first, then log, then escalate. Only 3 triggers cause user interruption.

## How to apply

1. **Retry** — if round-trip verification fails, accept the supervisor's corrective prompt and re-extract with the specific feedback. Maximum 2 retries per item.
2. **Log** — if retries are exhausted but the issue is non-blocking (e.g., a supplementary detail), register a gap via `qsp-gap-handling` and continue.
3. **Escalate** — invoke user interruption ONLY when one of these fires:
   - Round-trip fails twice with non-converging suggestions.
   - A required field has no source after full pass.
   - Two extractors disagree on the same value.
   - A value passed round-trip verification and N=3 consensus but the plausibility gate flags it AND independent re-extraction confirms the same suspicious value (i.e., the value is genuinely in the source and genuinely unusual — not an extraction error).

## What violation looks like

- Asking the user a question outside the 3 triggers.
- Silently accepting a failed verification without retry.
- Retrying indefinitely (more than 2 attempts) without escalating or logging.
- Logging a gap for something that IS present (laziness, not uncertainty).

Self-check: am I on the correct rung of the ladder for this situation?
