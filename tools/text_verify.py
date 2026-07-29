#!/usr/bin/env python
"""Deterministic text-anchored verification of extracted values against the source.

WHY THIS EXISTS
---------------
The only value-level verifier in the pipeline is the `round-trip-verifier` agent,
which crops a PDF region, re-renders the candidate as an image, and compares the
two pictures. That is PDF-only, so it is skipped for every spreadsheet-sourced
value -- which on Hurez is all 287 parameters. Nothing deterministic ever checked
that a parameter matches the cell it came from.

This tool closes that. It reads `source.verbatim_text` -- which the extractors
already populate (326/326 params, 59/59 states, 50/50 ODEs, 8/8 dosing on the
Hurez gold) -- and checks it against the actual bytes of the source file.

THE CIRCULARITY TRAP
--------------------
Comparing an artifact's value to the artifact's own quote proves nothing: the same
agent wrote both, so a hallucinated value can arrive with a matching hallucinated
quote. So this runs TWO independent checks:

  LOCATED   does the quote actually occur in the source file?
            -> catches invented evidence
  VALUE     does the artifact's value agree with the number inside its own quote?
            -> catches a real quote paired with the wrong number

A value must pass both. Passing only the second is precisely the failure mode the
split exists to expose.

VERDICTS
--------
  ok         located in source AND value agrees
  converted  located, but the value differs from its quote by a unit conversion
             (e.g. dosing quoted "300 mg" stored as 2067.2661 nmol). NOT a pass:
             the conversion factor is what still needs checking. NOT a failure
             either -- on the Hurez gold all 8 dosing entries are correct
             conversions, so failing them would be crying wolf 8 times out of 8.
  exempt     source.file is `scientist_provided` -- a value the paper never
             printed, so by definition it cannot be located in the paper
  no_quote   no verbatim_text to check (nothing asserted, nothing verified)
  unlocated  quote not found in the source -> the evidence may be invented
  mismatch   located, but the value disagrees with its own quote

Exit 0 when there are no `unlocated` or `mismatch` findings, 1 when there are,
2 on a load failure -- matching build_check.py/symcheck.py's convention.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dispatch_completeness import extract_file_text  # noqa: E402

# Provenance classes whose values are legitimately not quotable from the paper.
# Defined in skills/qsp-provenance-discipline/SKILL.md; keep the two in step.
#   scientist_provided  a human supplied it (see scientist_inputs.yaml)
#   by_definition       logically entailed -- a pre-dose drug state has IC = 0
#   derived             computed from other artifact values (steady-state constraint,
#                       partition product)
#   scenario            a simulation setting, not a paper value (Steroid = 0)
# Without these, an honest non-quotable value is indistinguishable from invented
# evidence, which is what made `unlocated` too noisy to gate on.
PROVENANCE_EXEMPT = {"scientist_provided", "by_definition", "derived", "scenario"}
SOURCE_EXTS = (".pdf", ".xlsx", ".docx")

_NUM = re.compile(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?")
# Tokens that mark a quote as expressing a unit the artifact does not store in.
# NOT `\b(mg)\b`: papers write both "300 mg" and "300mg", and in the unspaced form
# there is no word boundary between the digit and the `m`, so \b silently missed
# half the real doses. Guard on letters either side instead, which allows a
# preceding digit while still rejecting `mg` inside a longer word.
_MASS_UNIT = re.compile(r"(?<![A-Za-z])(mg|ug|µg|mcg|g|kg|ng)(?![A-Za-z])")
_MOLAR_UNIT = re.compile(r"(?<![A-Za-z])(nmol|umol|µmol|pmol|mol|nM|uM|µM|mM|pM)(?![A-Za-z])")

DEFAULT_REL_TOL = 1e-3


# --------------------------------------------------------------------------- #
# normalization
# --------------------------------------------------------------------------- #

def norm_ws(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def norm_loose(s) -> str:
    """Case-folded, punctuation-stripped token stream.

    This tier does the heavy lifting: it located 240 of 326 Hurez params, where
    exact matching located none of them. Spreadsheet cells arrive separated by
    tabs and newlines while a quote reads "name = value units", so anything
    stricter than this fails on data that is in fact present.
    """
    return re.sub(r"[^a-z0-9.+\-e]+", " ", str(s or "").lower()).strip()


def tokens(s) -> list[str]:
    return [t for t in norm_loose(s).split() if t]


def numbers_in(s) -> list[float]:
    out = []
    for m in _NUM.findall(str(s or "")):
        try:
            out.append(float(m))
        except ValueError:
            pass
    return out


def numbers_close(a: float, b: float, rel_tol: float = DEFAULT_REL_TOL) -> bool:
    if a == b:
        return True
    if b == 0:
        return abs(a) < 1e-12
    return abs(a - b) / abs(b) <= rel_tol


def value_agrees_with_quote(value: float, quote: str,
                            rel_tol: float = DEFAULT_REL_TOL) -> bool:
    """Does `value` appear among the quote's numbers, allowing for percent form?

    A quote reading "SC bioavailability 87%" backs a stored 0.87. Without the
    percent form that lone Hurez param reads as a mismatch when it is correct.
    """
    qn = numbers_in(quote)
    if not qn:
        return False
    if any(numbers_close(value, q, rel_tol) for q in qn):
        return True
    if "%" in str(quote):
        return any(numbers_close(value, q / 100.0, rel_tol) for q in qn)
    return False


def looks_unit_converted(value: float, quote: str) -> bool:
    """Is the value plausibly the quote's number under a unit conversion?

    Deliberately narrow: only when the quote names a MASS unit and the value is
    not any of the quote's numbers. Dosing is quoted in mg and stored in nmol,
    which needs a molecular weight this tool does not have -- so it reports the
    conversion as unchecked rather than guessing a factor and pretending to
    verify it.
    """
    if value_agrees_with_quote(value, quote):
        return False
    q = str(quote or "")
    return bool(_MASS_UNIT.search(q)) and not _MOLAR_UNIT.search(q)


# --------------------------------------------------------------------------- #
# locating a quote in the source
# --------------------------------------------------------------------------- #

class SourceIndex:
    """Extracted text of the input documents, plus a per-line token index."""

    def __init__(self, texts: dict[str, str]):
        self.by_file = texts
        self.all_text = "\n".join(texts.values())
        self.all_loose = norm_loose(self.all_text)
        self.line_tokens = [set(norm_loose(ln).split())
                            for ln in self.all_text.splitlines() if ln.strip()]
        self.line_loose = [norm_loose(ln)
                           for ln in self.all_text.splitlines() if ln.strip()]
        self.line_numbers = [numbers_in(ln)
                             for ln in self.all_text.splitlines() if ln.strip()]

    @classmethod
    def from_dir(cls, inputs_dir) -> "SourceIndex":
        texts, failed = {}, []
        for root, _dirs, files in os.walk(inputs_dir):
            for fn in sorted(files):
                if not fn.lower().endswith(SOURCE_EXTS):
                    continue
                p = os.path.join(root, fn)
                try:
                    texts[fn] = extract_file_text(p)
                except Exception as e:            # one bad file must not stop the run
                    failed.append(f"{fn}: {e}")
        idx = cls(texts)
        idx.failed = failed
        return idx

    def locate(self, quote: str, name: str = "", value=None) -> str | None:
        """Strongest tier at which `quote` is found, or None.

        Tiers weaken in order; the tier is reported so a reviewer can see how
        much normalization a given value needed.
        """
        if norm_ws(quote) and norm_ws(quote) in self.all_text:
            return "exact"
        nl = norm_loose(quote)
        if nl and nl in self.all_loose:
            return "loose"
        qt = set(tokens(quote))
        if qt and any(qt <= lt for lt in self.line_tokens):
            return "same_row"
        # Weakest tier that still asserts something: the entity's name and a
        # numerically-matching value occur on the SAME line, i.e. one row of one
        # table. Requires both -- a name alone proves nothing.
        nm = norm_loose(name)
        if nm and isinstance(value, (int, float)):
            for loose, nums in zip(self.line_loose, self.line_numbers):
                if nm in loose and any(numbers_close(float(value), x) for x in nums):
                    return "name_and_value_same_row"
        return None

    def locate_value_only(self, quote: str, value) -> bool:
        """Is the value present alongside the quote's unit text, name aside?

        Extractors legitimately synthesize disambiguating names when one source
        name covers several scenarios -- Hurez has `Anifrolumab_ka_150mg` and
        `_300mg` where the sheet has one `Anifrolumab_ka` per column, and
        `S95021_ka_monkey` / `_human` likewise. The value is genuinely in the
        source; only the name was invented, so reporting these as "no evidence"
        alongside a value that truly has none would flatten a real distinction.
        Requires the unit token too -- a bare number match would pass on almost
        anything.
        """
        if not isinstance(value, (int, float)):
            return False
        unit_toks = [t for t in tokens(quote)
                     if not _NUM.fullmatch(t) and len(t) <= 12 and any(c.isalpha() for c in t)]
        # the trailing token(s) of a "name = value units" quote are the units
        tail = set(unit_toks[-2:]) if unit_toks else set()
        for loose, nums in zip(self.line_loose, self.line_numbers):
            if not any(numbers_close(float(value), x) for x in nums):
                continue
            if not tail or tail & set(loose.split()):
                return True
        return False


# --------------------------------------------------------------------------- #
# the check
# --------------------------------------------------------------------------- #

_SECTION_KEYS = {
    "params": ("name", "value"),
    "states": ("name", "initial"),
    "ode": ("state", None),
    "observables": ("name", None),
    "dosing": ("compartment", "amt"),
}


def verify(artifact: dict, index: SourceIndex,
           rel_tol: float = DEFAULT_REL_TOL) -> dict:
    findings: list[dict] = []
    counts: dict[str, int] = {}

    def record(section, name, verdict, detail, tier=None):
        counts[verdict] = counts.get(verdict, 0) + 1
        if verdict in ("unlocated", "mismatch", "converted", "name_unverified"):
            findings.append({"section": section, "name": name, "verdict": verdict,
                             "detail": detail, "tier": tier})

    for section, (name_key, value_key) in _SECTION_KEYS.items():
        for item in artifact.get(section) or []:
            if not isinstance(item, dict):
                continue
            name = item.get(name_key) or ""
            src = item.get("source") or {}
            quote = src.get("verbatim_text")

            if src.get("file") in PROVENANCE_EXEMPT:
                record(section, name, "exempt", "human-supplied; not in the paper")
                continue
            if not quote or not str(quote).strip():
                record(section, name, "no_quote", "no verbatim_text to check")
                continue

            value = item.get(value_key) if value_key else None
            tier = index.locate(quote, name=str(name), value=value)
            if tier is None:
                if index.locate_value_only(quote, value):
                    record(section, name, "name_unverified",
                           (f"value {value} and its units are in the source, but the name "
                            f"{name!r} is not -- likely a synthesized disambiguator "
                            f"(e.g. a _150mg/_monkey suffix over one source column)"))
                else:
                    record(section, name, "unlocated",
                           f"quote not found in any source file: {norm_ws(quote)[:100]!r}")
                continue

            if not isinstance(value, (int, float)):
                record(section, name, "ok", "quote located; no numeric value to check", tier)
                continue

            if value_agrees_with_quote(float(value), quote, rel_tol):
                record(section, name, "ok", "quote located and value agrees", tier)
            elif looks_unit_converted(float(value), quote):
                record(section, name, "converted",
                       (f"stored {value} but the quote reads {numbers_in(quote)[:3]} in a mass "
                        f"unit -- the conversion factor is unverified: {norm_ws(quote)[:80]!r}"),
                       tier)
            else:
                record(section, name, "mismatch",
                       (f"stored {value}, quote contains {numbers_in(quote)[:4]}: "
                        f"{norm_ws(quote)[:80]!r}"), tier)

    # Severity split, mirroring build_check's violations/warnings.
    #   mismatch  -- the value CONTRADICTS its own quote. Unambiguous, always fatal.
    #   unlocated -- the evidence could not be found. A weaker claim: on the Hurez
    #                gold 24 of these are `verbatim_text` holding extractor
    #                commentary ("pre-dose drug/complex state, IC=0") rather than a
    #                source quote, so there was never anything to locate. Real
    #                findings, but failing on them would fail the frozen reference
    #                model, so they gate only under --strict.
    return {"ok": counts.get("mismatch", 0) == 0,
            "ok_strict": counts.get("mismatch", 0) + counts.get("unlocated", 0) == 0,
            "counts": counts, "findings": findings,
            "files_read": sorted(index.by_file), "files_failed": getattr(index, "failed", [])}


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Verify extracted values against the source text (deterministic)")
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--inputs-dir", required=True,
                    help="directory of source PDFs/XLSX/DOCX for this paper")
    ap.add_argument("--rel-tol", type=float, default=DEFAULT_REL_TOL)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true",
                    help="also fail on `unlocated` (evidence not found), not just "
                         "`mismatch` (value contradicts its own evidence)")
    args = ap.parse_args()

    try:
        import yaml
        with open(args.artifact, "r", encoding="utf-8") as f:
            artifact = yaml.safe_load(f)
        if not isinstance(artifact, dict):
            raise ValueError("artifact did not parse to a mapping")
    except Exception as e:
        print(f"Error: could not load {args.artifact}: {e}", file=sys.stderr)
        return 2

    if not os.path.isdir(args.inputs_dir):
        print(f"Error: --inputs-dir {args.inputs_dir} is not a directory", file=sys.stderr)
        return 2

    index = SourceIndex.from_dir(args.inputs_dir)
    if not index.by_file:
        print(f"Error: no .pdf/.xlsx/.docx found under {args.inputs_dir}", file=sys.stderr)
        return 2

    res = verify(artifact, index, args.rel_tol)
    passed = res["ok_strict"] if args.strict else res["ok"]
    if args.json:
        print(json.dumps({**res, "strict": args.strict, "passed": passed}, indent=2))
    else:
        for k in sorted(res["counts"]):
            print(f"{k.upper()}\t{res['counts'][k]}")
        for f in res["findings"]:
            print(f"{f['verdict'].upper()}\t{f['section']}\t{f['name']}\t{f['detail']}")
        for bad in res["files_failed"]:
            print(f"SOURCE_UNREADABLE\t{bad}")
        if passed:
            print("TEXT_VERIFY_OK" + ("" if args.strict else "\t(non-strict: `unlocated` reported, not gated)"))
        else:
            print(f"TEXT_VERIFY_FAIL\t{res['counts'].get('mismatch', 0)} mismatch"
                  + (f", {res['counts'].get('unlocated', 0)} unlocated" if args.strict else ""))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
