#!/usr/bin/env python
"""Persisted channel for values the paper does not state.

Hurez's Central/Peripheral/Blood volumes carry source.file == 'scientist_provided'
and appear in no supplement sheet. No extraction fix can supply them, so they need
a reviewable file that survives re-runs.

Lives at {docs_path}/scientist_inputs.yaml -- an INPUT, alongside the paper, not in
output_dir which Stage-7 cleanup deletes.

Status lifecycle: needed -> proposed -> confirmed. Only `confirmed` merges.
The supervisor writes stubs; a human writes values.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

# Same-directory import (tool is invoked as `python tools/scientist_inputs.py`
# with tools/ on sys.path[0]); reuse symcheck's free-symbol scan so `unreferenced()`
# means exactly what the loop-closure gate means.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from symcheck import _artifact_free_symbols  # noqa: E402

STATUS_NEEDED = "needed"
STATUS_PROPOSED = "proposed"
STATUS_CONFIRMED = "confirmed"
_VALID_STATUS = {STATUS_NEEDED, STATUS_PROPOSED, STATUS_CONFIRMED}

FILENAME = "scientist_inputs.yaml"
PROVENANCE_FILE = "scientist_provided"


class InputsError(Exception):
    """Malformed scientist_inputs.yaml, or an unsafe merge."""


def path_for(docs_path: str) -> str:
    return os.path.join(docs_path, FILENAME)


def _today() -> str:
    """Merge date, stamped into the provenance note.

    The frozen gold's own hand-written convention carries one ("provided by
    scientist 2026-06-25"); a human-injected value with no date cannot be
    audited later. Honours SOURCE_DATE_EPOCH so a reproducible build can pin it.
    """
    import datetime

    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch and epoch.isdigit():
        return datetime.datetime.fromtimestamp(
            int(epoch), datetime.timezone.utc).date().isoformat()
    return datetime.date.today().isoformat()


def load(docs_path: str) -> list[dict]:
    """Return the inputs list. Absent file -> []. Malformed -> InputsError."""
    import yaml

    p = path_for(docs_path)
    if not os.path.exists(p):
        return []
    try:
        with open(p, "r", encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except Exception as e:
        raise InputsError(f"{p}: could not parse: {e}") from e
    if doc is None:
        return []
    if not isinstance(doc, dict):
        raise InputsError(f"{p}: expected a mapping at top level")

    inputs = doc.get("inputs") or []
    if not isinstance(inputs, list):
        raise InputsError(f"{p}: 'inputs' must be a list")

    for row in inputs:
        if not isinstance(row, dict):
            raise InputsError(f"{p}: every inputs[] entry must be a mapping")
        sym = row.get("symbol")
        if not sym:
            raise InputsError(f"{p}: an inputs[] entry has no 'symbol'")
        status = row.get("status")
        if status not in _VALID_STATUS:
            raise InputsError(
                f"{p}: symbol {sym!r} has status {status!r}; expected one of {sorted(_VALID_STATUS)}")
        if status == STATUS_CONFIRMED:
            if row.get("value") is None:
                raise InputsError(
                    f"{p}: symbol {sym!r} is status=confirmed but has value: null -- "
                    f"a confirmed input must carry a value")
            rationale = row.get("rationale")
            if not isinstance(rationale, str) or not rationale.strip():
                raise InputsError(
                    f"{p}: symbol {sym!r} is status=confirmed but 'rationale' is missing or "
                    f"blank -- this channel exists for auditability: an unexplained "
                    f"human-injected value is exactly what it must not allow")
    return inputs


def merge(artifact: dict, inputs: list[dict]) -> dict:
    """Append confirmed inputs to params[]. Idempotent. Collisions are fatal.

    Precondition: `inputs` rows are expected to have already passed `load()`'s
    validation (each row has a 'symbol').
    """
    params = artifact.setdefault("params", [])
    existing = {p.get("name"): p for p in params}

    for row in inputs:
        if row.get("status") != STATUS_CONFIRMED:
            continue
        name = row["symbol"]
        prior = existing.get(name)
        if prior is not None:
            incoming_units = row.get("units") or "dimensionless"
            if (prior.get("source", {}).get("file") == PROVENANCE_FILE
                    and prior.get("value") == row.get("value")
                    and prior.get("units") == incoming_units):
                continue  # true no-op re-merge: value and units both unchanged
            # Either a non-scientist-provided collision, or a stale
            # scientist-provided value that has since been corrected -- both
            # are the same which-one-wins hazard. Never resolve silently.
            raise InputsError(
                f"symbol {name!r} is both extracted and scientist-provided: "
                f"artifact has {prior.get('value')!r} ({prior.get('units')!r}) from "
                f"{prior.get('source', {}).get('file')!r}, "
                f"scientist_inputs.yaml has {row.get('value')!r} ({incoming_units!r}). "
                f"A human must adjudicate; neither value may silently win.")
        # Distinguish a number a human read off a source from one a textbook
        # prior suggested and a human clicked through. A row still carrying
        # `basis` came from propose(); `basis` is the prior's own wording, not a
        # source quote, and must not be presented as one. Without this a
        # physiological default was indistinguishable from a paper value:
        # everything merged as confidence "high" with the prior's text sitting in
        # `verbatim_text`, which reads exactly like a quotation.
        prior_derived = bool(row.get("basis"))
        rationale = (row.get("rationale") or "").strip()
        note = rationale or str(row.get("basis") or "")
        if prior_derived:
            note = f"prior-derived (needs source confirmation): {note}"
        entry = {
            "name": name,
            "value": row["value"],
            "units": row.get("units") or "dimensionless",
            # A prior is a plausible default, not evidence. Only a value a human
            # traced to a source earns "high".
            "confidence": "med" if prior_derived else "high",
            "source": {"file": PROVENANCE_FILE,
                       "verbatim_text": f"{note} [{PROVENANCE_FILE}, merged {_today()}]"},
        }
        params.append(entry)
        existing[name] = entry
    return artifact


def unreferenced(artifact: dict, inputs: list[dict]) -> list[str]:
    """Symbols supplied but used by no ode[].rhs. A warning, never an error.

    Precondition: `inputs` rows are expected to have already passed `load()`'s
    validation (each row has a 'symbol').
    """
    used: set[str] = set()
    for o in artifact.get("ode") or []:
        used |= _artifact_free_symbols(o.get("rhs", ""))
    return [r["symbol"] for r in inputs if r["symbol"] not in used]


def _norm_symbol(s) -> str:
    """Fold a symbol to a comparison key: lowercase, separators stripped.

    `Central`, `central` and `V_Central` are the same compartment as far as a
    priors lookup is concerned; papers spell it whichever way they like.
    """
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def kind_for(symbol: str, artifact: dict | None) -> str | None:
    """Resolve a compartment's `kind` from the artifact's compartments[].

    A prior for a PK volume of distribution is a different number from one for
    an anatomical organ volume, so the lookup needs to know which it is. That
    classification belongs to the model-characterizer, which records it in
    compartments[]; before this it was a string hand-typed into supervisor
    prose, which meant compartments[] was never read by anything.

    Matches either the compartment `name` or its `volume_param`, since the
    unresolved symbol reported by symcheck may be either one.
    """
    target = _norm_symbol(symbol)
    if not target:
        return None
    for c in (artifact or {}).get("compartments") or []:
        if not isinstance(c, dict):
            continue
        for cand in (c.get("name"), c.get("volume_param")):
            if cand and _norm_symbol(cand) == target:
                return c.get("kind")
    return None


def propose(symbol: str, kind: str, priors: dict) -> dict | None:
    """Return a status=proposed row if a prior matches, else None.

    A prior NEVER returns status=confirmed. Human sign-off is the only path in.

    Matching is case- and separator-insensitive, against each entry's key and
    its `aliases` list, so a real artifact symbol (`Central`, `Volume_LN`)
    resolves rather than only an idealized key name.
    """
    table = (priors or {}).get("compartment_volumes", {}).get(kind, {})
    target = _norm_symbol(symbol)
    if not target:
        return None
    for key, hit in (table or {}).items():
        if not isinstance(hit, dict):
            continue
        candidates = [key] + list(hit.get("aliases") or [])
        if any(_norm_symbol(c) == target for c in candidates):
            return {"symbol": symbol, "kind": "compartment_volume",
                    "value": hit["value"], "units": hit.get("units"),
                    "status": STATUS_PROPOSED, "basis": hit.get("basis", "")}
    return None


def write_stubs(docs_path: str, residuals: list[dict], priors: dict,
                artifact: dict | None = None) -> list[dict]:
    """Append a row per unresolved residual. Never touches an existing symbol.

    residuals: [{"symbol": str, "kind": str, "context": str}, ...]
    `kind` is optional: when omitted it is resolved from `artifact`'s
    compartments[] via kind_for(). An explicit `kind` still wins, so a caller
    can override a mis-characterized compartment.
    Returns the rows actually added.

    Raises InputsError if an existing scientist_inputs.yaml cannot be safely
    read: unparseable YAML, a non-mapping top level, or a row that fails
    load()'s own validation. Treating any of those as "file absent" would
    silently discard every row already there, including human-confirmed
    ones -- the exact loss this module exists to prevent. The read is
    delegated to load() so there is exactly one policy for "safe to read,"
    matching what load() itself already enforces.
    """
    import yaml

    p = path_for(docs_path)
    validated_inputs = load(docs_path)  # [] if absent; raises InputsError otherwise

    doc = {"version": 1, "inputs": []}
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)
        # load() above already proved this parses to a dict of valid rows
        # (or raised before we got here) -- an empty file is the only way
        # `raw` lands here as non-dict, and the default `doc` handles that.
        if isinstance(raw, dict):
            doc = raw
    doc["inputs"] = validated_inputs

    have = {r.get("symbol") for r in doc["inputs"]}
    added = []
    for res in residuals:
        sym = res["symbol"]
        if sym in have:
            continue  # never overwrite -- a confirmed value is the human's, not ours
        kind = res.get("kind") or kind_for(sym, artifact) or ""
        row = propose(sym, kind, priors)
        if row is None:
            row = {"symbol": sym, "kind": "compartment_volume", "value": None,
                   "status": STATUS_NEEDED, "context": res.get("context", "")}
        else:
            row["context"] = res.get("context", "")
        doc["inputs"].append(row)
        have.add(sym)
        added.append(row)

    with open(p, "w", encoding="utf-8") as f:
        yaml.safe_dump(doc, f, sort_keys=False, allow_unicode=True)
    return added


def _run_merge(artifact_path: str | None, docs_path: str) -> int:
    """`--merge --artifact <path>` mode: load the artifact, merge confirmed
    scientist_inputs.yaml rows into params[], write it back.

    Outside tests, nothing ever called merge() -- Stage 2 only ran --json
    (which lists statuses), leaving the actual splice into params[] to an
    LLM's prose-described "it enters params[]" claim (final-review Finding
    C3). This gives the supervisor a real command to invoke instead.

    Exit 0 success (including a true no-op re-merge -- merge() is
    idempotent). Exit 1 a merge COLLISION (InputsError from merge() itself --
    an extracted value disagrees with a scientist-provided one, or two
    confirmed rows disagree with each other). Exit 2 a LOAD failure:
    --artifact absent/unparseable/non-mapping, or a malformed
    scientist_inputs.yaml. Mirrors build_check.py/symcheck.py's own 0/1/2
    convention (0 clean, 1 violations, 2 tooling/load failure).
    """
    import yaml

    if not artifact_path:
        print("Error: --merge requires --artifact", file=sys.stderr)
        return 2

    try:
        with open(artifact_path, "r", encoding="utf-8") as f:
            artifact = yaml.safe_load(f)
        if not isinstance(artifact, dict):
            raise ValueError("artifact did not parse to a mapping")
    except Exception as e:
        print(f"Error: could not load {artifact_path}: {e}", file=sys.stderr)
        return 2

    try:
        inputs = load(docs_path)
    except InputsError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2

    try:
        merge(artifact, inputs)
    except InputsError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    with open(artifact_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(artifact, f, sort_keys=False, allow_unicode=True)

    confirmed = [r["symbol"] for r in inputs if r.get("status") == STATUS_CONFIRMED]
    print(f"Merged {len(confirmed)} confirmed scientist input(s) into {artifact_path}"
          + (f": {', '.join(confirmed)}" if confirmed else " (none to merge)"))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Load/validate/merge scientist_inputs.yaml")
    ap.add_argument("--docs-path", required=True)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--merge", action="store_true",
                     help="merge confirmed rows into --artifact's params[] and write it back")
    ap.add_argument("--artifact", help="model_artifact.yaml path; required with --merge")
    args = ap.parse_args()

    if args.merge:
        return _run_merge(args.artifact, args.docs_path)

    try:
        inputs = load(args.docs_path)
    except InputsError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    by_status = {s: [r["symbol"] for r in inputs if r.get("status") == s]
                 for s in sorted(_VALID_STATUS)}
    if args.json:
        print(json.dumps({"counts": {k: len(v) for k, v in by_status.items()},
                          "by_status": by_status}, indent=2))
    else:
        for status, syms in by_status.items():
            for s in syms:
                print(f"{status.upper()}\t{s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
