# Dosing Schedule Patterns

## Common schedule notations and their mrgsolve ev() mapping

| Paper notation | Meaning | mrgsolve ev() |
|---|---|---|
| "single dose" | One dose at t=0 | `ev(amt=X, cmt=Y)` |
| "QD" / "once daily" | Every 24h | `ev(amt=X, cmt=Y, ii=24, addl=N-1)` |
| "BID" / "twice daily" | Every 12h | `ev(amt=X, cmt=Y, ii=12, addl=2N-1)` |
| "TID" | Every 8h | `ev(amt=X, cmt=Y, ii=8, addl=3N-1)` |
| "QW" / "once weekly" | Every 168h | `ev(amt=X, cmt=Y, ii=168, addl=N-1)` |
| "Q2W" / "every 2 weeks" | Every 336h | `ev(amt=X, cmt=Y, ii=336, addl=N-1)` |
| "loading + maintenance" | Higher first dose | Two ev() rows with different `amt` |

Where `N` = number of doses (compute from duration / interval).

## Route-to-compartment mapping

| Route | Typical compartment | Notes |
|---|---|---|
| PO (oral) | `A_depot` or `A_gut` | Requires absorption rate ka |
| IV bolus | `A_central` | Direct, no absorption phase |
| IV infusion | `A_central` | Use `rate=amt/duration` in ev() |
| SC (subcutaneous) | `A_sc` or `A_depot` | Often modeled with absorption compartment |
| IM (intramuscular) | `A_im` or `A_depot` | Similar to SC |

## Weight-based dosing

If the paper states "X mg/kg":
- Check if a reference body weight is given (e.g., "70 kg adult")
- If yes: compute absolute dose = X × BW, record BW assumption in source
- If no: register a gap for body weight, record dose as "X mg/kg" with a note

## Multiple arms / dose escalation

For papers with multiple dose groups:
- Extract EACH arm as a separate `dosing[]` entry
- Use `schedule` field to differentiate (e.g., "Arm A: 100 mg QD", "Arm B: 200 mg QD")
- The supervisor will decide which arm(s) to simulate
