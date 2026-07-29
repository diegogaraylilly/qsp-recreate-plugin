#!/usr/bin/env Rscript
# test_build_model.R — unit tests for yaml_to_cpp.R
# Run: Rscript qsp-recreate-plugin/r_scripts/tests/test_build_model.R

# Resolve this script's own directory the same way build_model.R does (via the
# --file= CLI arg rather than sys.frame(1)$ofile, which errors "not that many
# frames on the stack" when this file is run directly via Rscript).
.test_args0 <- commandArgs(trailingOnly = FALSE)
.test_this_file <- sub("^--file=", "", .test_args0[grep("^--file=", .test_args0)])
source(file.path(dirname(.test_this_file), "..", "utils", "yaml_to_cpp.R"))

pass_count <- 0
fail_count <- 0

assert_eq <- function(label, got, expected) {
  if (identical(got, expected)) {
    cat(sprintf("PASS  %s\n", label))
    pass_count <<- pass_count + 1
  } else {
    cat(sprintf("FAIL  %s\n  expected: %s\n  got:      %s\n", label, expected, got))
    fail_count <<- fail_count + 1
  }
}

assert_match <- function(label, got, pattern) {
  if (grepl(pattern, got, perl = TRUE)) {
    cat(sprintf("PASS  %s\n", label))
    pass_count <<- pass_count + 1
  } else {
    cat(sprintf("FAIL  %s\n  pattern:  %s\n  got:      %s\n", label, pattern, got))
    fail_count <<- fail_count + 1
  }
}

# ---------------------------------------------------------------------------
# rhs_to_cpp tests
# ---------------------------------------------------------------------------

# Test 1: Simple integer exponent
assert_eq("rhs_to_cpp: x^2",
          rhs_to_cpp("x^2"),
          "pow(x, 2)")

# Test 2: Variable exponent (both sides are identifiers)
assert_eq("rhs_to_cpp: Cc_LIT^Hill_LIT",
          rhs_to_cpp("Cc_LIT^Hill_LIT"),
          "pow(Cc_LIT, Hill_LIT)")

# Test 3: Complex expression with multiple ^ (the actual IFNa ODE fragment)
res3 <- rhs_to_cpp("Imax_LIT * Cc_LIT^Hill_LIT / (IC50_LIT^Hill_LIT + Cc_LIT^Hill_LIT)")
assert_match("rhs_to_cpp: multi-exponent Cc_LIT^Hill_LIT present",
             res3, "pow\\(Cc_LIT, Hill_LIT\\)")
assert_match("rhs_to_cpp: multi-exponent IC50_LIT^Hill_LIT present",
             res3, "pow\\(IC50_LIT, Hill_LIT\\)")

# Test 4: Expression without exponentiation passes through unchanged
assert_eq("rhs_to_cpp: no-exponent passthrough",
          rhs_to_cpp("kin_IC - kout_IC * IC"),
          "kin_IC - kout_IC * IC")

# Test 5: ln() -> log()
res5 <- rhs_to_cpp("kin_IFNGS * ln(1 + kn * x)")
assert_match("rhs_to_cpp: ln -> log",
             res5, "log\\(1 \\+ kn \\* x\\)")

# Test 6: log() stays as log() (already C++ compatible)
assert_eq("rhs_to_cpp: log() unchanged",
          rhs_to_cpp("log(1 + x)"),
          "log(1 + x)")

# Test 7: No spurious change to variable names that contain 'ln'
# e.g., "ln_factor" must not become "log_factor"
assert_eq("rhs_to_cpp: ln prefix in identifier not replaced",
          rhs_to_cpp("ln_factor * x"),
          "ln_factor * x")

# Test 8: Decimal-exponent base — e.g., 1.5^2
assert_eq("rhs_to_cpp: decimal base^int",
          rhs_to_cpp("1.5^2"),
          "pow(1.5, 2)")

# Test 9: Full IC ODE RHS from artifact (no ^ present — passthrough)
ic_rhs <- "kin_IC - kout_IC * (IFNGS / IFNGS_BL) * (1 + Emax_DAX * Cc_DAX / (EC50_DAX + Cc_DAX)) * IC"
assert_eq("rhs_to_cpp: IC ODE RHS passthrough",
          rhs_to_cpp(ic_rhs),
          ic_rhs)

# Test 10: IFNa ODE RHS — ^ converted, rest preserved
ifna_rhs <- "kin_IFNa * IC * (IFNGS / IFNGS_BL) * (1 - Imax_LIT * Cc_LIT^Hill_LIT / (IC50_LIT^Hill_LIT + Cc_LIT^Hill_LIT)) - kout_IFNa * IFNa - kon_IFNa * IFNa * IFNAR1 / Vc + koff_IFNa * IFNa_IFNAR1 - kon_SIF * Cc_SIF * IFNa + koff_SIF * SIF_IFNa"
res10 <- rhs_to_cpp(ifna_rhs)
assert_match("rhs_to_cpp: IFNa ODE — Cc_LIT^Hill_LIT converted",
             res10, "pow\\(Cc_LIT, Hill_LIT\\)")
assert_match("rhs_to_cpp: IFNa ODE — IC50_LIT^Hill_LIT converted",
             res10, "pow\\(IC50_LIT, Hill_LIT\\)")
# No remaining ^ should exist
if (!grepl("\\^", res10)) {
  cat("PASS  rhs_to_cpp: IFNa ODE — no remaining ^\n")
  pass_count <- pass_count + 1
} else {
  cat(sprintf("FAIL  rhs_to_cpp: IFNa ODE — remaining ^ found in: %s\n", res10))
  fail_count <- fail_count + 1
}

# ---------------------------------------------------------------------------
# latex_to_cpp tests
# ---------------------------------------------------------------------------

# Test 11: Simple \frac{a}{b}
res11 <- latex_to_cpp("\\frac{a}{b}")
assert_match("latex_to_cpp: \\frac{a}{b} -> (a)/(b)",
             res11, "\\(a\\)/\\(b\\)")

# Test 12: \cdot becomes *
res12 <- latex_to_cpp("k_{out} \\cdot x")
assert_match("latex_to_cpp: \\cdot -> *",
             res12, "\\*")

# Test 13: \frac with ^ inside
res13 <- latex_to_cpp("\\frac{C^n}{K^n + C^n}")
assert_match("latex_to_cpp: frac with ^ -> pow",
             res13, "pow\\(C, n\\)")

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
total <- pass_count + fail_count
cat(sprintf("\n%d/%d tests passed\n", pass_count, total))

if (fail_count > 0) {
  quit(status = 1)
}

# ---------------------------------------------------------------------------
# build_main_block / build_init_block tests (Task 3: $MAIN generation)
# ---------------------------------------------------------------------------

# --- $MAIN generation from derived_intermediates -----------------------------
art <- list(
  meta = list(paper_title = "t", model_name = "m"),
  params = list(list(name = "k", value = 2)),
  states = list(
    list(name = "X", initial = 1.0),
    list(name = "S", initial = "Cc")          # expression-valued IC
  ),
  derived_intermediates = list(
    list(name = "Cc2", expr = "Cc * 2"),      # deliberately out of order
    list(name = "Cc",  expr = "X / k")
  ),
  ode = list(list(state = "X", rhs = "-k*X")),
  observables = list()
)
main <- build_main_block(art, main_order = c("Cc", "Cc2"))
stopifnot(grepl("double Cc = X / k;", main, fixed = TRUE))
stopifnot(grepl("double Cc2 = Cc \\* 2;", main))
# dependency order: Cc must be emitted before Cc2
stopifnot(regexpr("double Cc =", main, fixed = TRUE) <
          regexpr("double Cc2 =", main, fixed = TRUE))
# expression IC emitted as <state>_0
stopifnot(grepl("S_0 = Cc;", main, fixed = TRUE))
# the Hurez hardcode must be gone
stopifnot(!grepl("Cc_ANF", main, fixed = TRUE))
cat("PASS: build_main_block generates $MAIN from the artifact\n")

# --- $MAIN resolves observables promoted via build_check's main_order -------
# build_check.py's fallback promotes an ODE-referenced observable into $MAIN
# when it has no derived_intermediates[] entry (the real Hurez gold case:
# KC_Activity/KC_Diff_Rate are observables[], not derived_intermediates[], yet
# build_check's main_order lists them). That name still arrives through
# --order-file's main_order, so build_main_block must resolve it against
# artifact$observables too, not only artifact$derived_intermediates.
art_promoted <- list(
  meta = list(paper_title = "t", model_name = "m"),
  params = list(list(name = "k", value = 2)),
  states = list(list(name = "X", initial = 1.0)),
  derived_intermediates = list(),
  ode = list(list(state = "X", rhs = "-k*X + Obs")),
  observables = list(list(name = "Obs", expr = "X * k"))
)
main_promoted <- build_main_block(art_promoted, main_order = c("Obs"))
stopifnot(grepl("double Obs = X \\* k;", main_promoted))
cat("PASS: build_main_block resolves an observable promoted via build_check's main_order\n")

# --- $INIT: numeric IC unaffected by the build_init_block extraction --------
init_numeric <- build_init_block(art)
stopifnot(grepl("X                         = 1e\\+00", init_numeric))
cat("PASS: build_init_block still formats a numeric IC\n")

# --- $INIT: expression-valued IC gets a numeric placeholder -----------------
init <- build_init_block(art)   # if $INIT is inline rather than a function, assert on the
                                # assembled .cpp text instead
stopifnot(grepl("S                         = 0", init))
stopifnot(!grepl("S .*= Cc", init))
cat("PASS: expression IC gets a numeric $INIT placeholder\n")

# ---------------------------------------------------------------------------
# build_param_block: de-duplicate $PARAM by name (Task 3 extension)
#
# The real Hurez gold has 'Steroid_LN' and 'Steroid_Skin' each declared twice
# in params[] -- mrgsolve rejects this outright ("Duplicated model names").
# The artifact is read-only, so build_model.R must absorb it: keep the first
# occurrence, drop the rest, and always say so via a warning (a silent dedupe
# would hide a real upstream data problem).
# ---------------------------------------------------------------------------

# --- Test 1: duplicated param name, same value -> emitted once, warning names it
art_dup_param <- list(
  meta   = list(paper_title = "t", model_name = "m"),
  params = list(
    list(name = "Steroid_LN", value = 0),
    list(name = "Steroid_LN", value = 0)
  ),
  states      = list(),
  observables = list()
)
res_dup <- build_param_block(art_dup_param)
# emitted once: exactly one "Steroid_LN" line in the assembled $PARAM text
stopifnot(length(gregexpr("Steroid_LN", res_dup$text, fixed = TRUE)[[1]]) == 1)
stopifnot(length(res_dup$warnings) == 1)
stopifnot(grepl("Steroid_LN", res_dup$warnings[1], fixed = TRUE))
cat("PASS: build_param_block drops a same-value duplicate param, warns once naming it\n")

# --- Test 2: duplicated name with DIFFERING values -> emitted once (the
#     first), warning carries BOTH values and says plainly they differed
art_dup_diff <- list(
  meta   = list(paper_title = "t", model_name = "m"),
  params = list(
    list(name = "K", value = 1),
    list(name = "K", value = 2)
  ),
  states      = list(),
  observables = list()
)
res_diff <- build_param_block(art_dup_diff)
stopifnot(grepl("K\\s+= 1", res_diff$text, perl = TRUE))    # kept the FIRST value
stopifnot(!grepl("K\\s+= 2", res_diff$text, perl = TRUE))   # dropped value not emitted
stopifnot(length(res_diff$warnings) == 1)
stopifnot(grepl("1", res_diff$warnings[1], fixed = TRUE))
stopifnot(grepl("2", res_diff$warnings[1], fixed = TRUE))
stopifnot(grepl("differ", res_diff$warnings[1], ignore.case = TRUE))
cat("PASS: build_param_block on a differing-value duplicate keeps the first, warns with both values\n")

# --- Test 5 (kept with the $PARAM group): a param appearing once -> still
#     emitted, no warning
art_single_param <- list(
  meta   = list(paper_title = "t", model_name = "m"),
  params = list(list(name = "OnlyOne", value = 5)),
  states      = list(),
  observables = list()
)
res_single <- build_param_block(art_single_param)
stopifnot(grepl("OnlyOne", res_single$text, fixed = TRUE))
stopifnot(length(res_single$warnings) == 0)
cat("PASS: build_param_block emits a non-duplicated param untouched, no warning\n")

# ---------------------------------------------------------------------------
# build_init_block / build_table_block: a state whose name collides with an
# observable of the same name splits into TWO DIFFERENT cases (final-review
# Finding C1). Conflating them was the bug: it silently froze a clinical
# score at its $INIT value forever while reporting status: success.
#
#   1. ALGEBRAIC STATE (no ode[].state entry for this name): nothing
#      integrates it -- the observable's expression IS its only definition.
#      tools/symcheck.py::check_bijection already defines an algebraic state
#      exactly this way (a no-ODE state whose name is also in
#      observables[].name is EXEMPT from the no-ODE advisory) -- this file
#      must agree with that definition, not invent a second one. Fix: drop
#      it from $INIT entirely (nothing to hold at a fixed value) and emit
#      the observable NORMALLY into $TABLE/$CAPTURE -- no exclusion, no
#      warning, because there is nothing wrong here. This is a legitimate,
#      common QSP pattern: the real Hurez gold's Erythema/Scaling/Alopecia/
#      Dyspigmentation are all algebraic clinical scores defined this way,
#      and CLASI_A -- the paper's primary endpoint -- sums four of them.
#      Getting this case wrong (excluding it, the C1 bug) freezes the
#      "state" at its $INIT value forever, silently: CLASI_A came out a flat
#      constant instead of tracking the model.
#   2. GENUINE CONFLICT (an ode[].state entry DOES integrate this name): the
#      integrated compartment is the ground truth -- re-declaring
#      `double NAME = ...;` in $TABLE would both redefine it AND silently
#      prefer the wrong value. Unchanged from before: still excluded from
#      $TABLE/$CAPTURE, still warned (a real data problem in the artifact
#      someone must eventually fix upstream). Hurez has no real instance of
#      this case, so this fixture is constructed.
# ---------------------------------------------------------------------------

# --- Test: ALGEBRAIC state (no ODE) -- observable is NOT excluded, NOT
#     warned, present in $TABLE/$CAPTURE; the state is DROPPED from $INIT
art_algebraic <- list(
  meta   = list(paper_title = "t", model_name = "m"),
  params = list(),
  states = list(list(name = "Erythema", initial = 8.0)),
  ode    = list(),                                        # no ODE for Erythema
  derived_intermediates = list(),
  observables = list(list(name = "Erythema", expr = "1+1"))
)
res_algebraic_table <- build_table_block(art_algebraic)
stopifnot(grepl("double Erythema = 1\\+1;", res_algebraic_table$table, perl = TRUE))
stopifnot(grepl("\\bErythema\\b", res_algebraic_table$capture, perl = TRUE))
stopifnot(length(res_algebraic_table$warnings) == 0)
init_algebraic <- build_init_block(art_algebraic)
stopifnot(!grepl("Erythema", init_algebraic, fixed = TRUE))
cat("PASS: algebraic (no-ODE) state/observable collision -- $TABLE/$CAPTURE keep it, $INIT drops it, no warning\n")

# --- Test: GENUINE CONFLICT (state HAS an ODE) -- original behavior is
#     unchanged: excluded from $TABLE/$CAPTURE, warned, and (since it really
#     is an integrated compartment) remains in $INIT
art_conflict <- list(
  meta   = list(paper_title = "t", model_name = "m"),
  params = list(list(name = "k", value = 1)),
  states = list(list(name = "Erythema", initial = 8.0)),
  ode    = list(list(state = "Erythema", rhs = "-k*Erythema")),  # DOES have an ODE
  derived_intermediates = list(),
  observables = list(list(name = "Erythema", expr = "1+1"))
)
res_conflict_table <- build_table_block(art_conflict)
stopifnot(!grepl("double Erythema =", res_conflict_table$table, fixed = TRUE))
stopifnot(!grepl("Erythema", res_conflict_table$capture, fixed = TRUE))
stopifnot(length(res_conflict_table$warnings) == 1)
stopifnot(grepl("Erythema", res_conflict_table$warnings[1], fixed = TRUE))
init_conflict <- build_init_block(art_conflict)
stopifnot(grepl("Erythema", init_conflict, fixed = TRUE))    # still a real compartment
cat("PASS: genuine conflict (state WITH an ODE) -- $TABLE/$CAPTURE still exclude+warn, $INIT keeps it (unchanged behavior)\n")

# --- Test: over-suppression guard, genuine-conflict variant -- a fixture
#     with BOTH a genuinely-conflicting observable and a non-colliding one,
#     so a bug that drops every observable (not just the conflicting one)
#     fails this test.
art_conflict_and_plain <- list(
  meta   = list(paper_title = "t", model_name = "m"),
  params = list(list(name = "k", value = 1)),
  states = list(list(name = "Erythema", initial = 8.0)),
  ode    = list(list(state = "Erythema", rhs = "-k*Erythema")),
  derived_intermediates = list(),
  observables = list(
    list(name = "Erythema", expr = "1+1"),          # genuine conflict -- must be skipped
    list(name = "CLASI",    expr = "Erythema + 2")  # does not collide -- must survive
  )
)
res_conflict_and_plain <- build_table_block(art_conflict_and_plain)
stopifnot(grepl("double CLASI = ", res_conflict_and_plain$table, fixed = TRUE))
stopifnot(grepl("CLASI", res_conflict_and_plain$capture, fixed = TRUE))
# exactly one warning (Erythema) -- CLASI must not also trigger one
stopifnot(length(res_conflict_and_plain$warnings) == 1)
stopifnot(grepl("Erythema", res_conflict_and_plain$warnings[1], fixed = TRUE))
cat("PASS: build_table_block keeps a non-colliding observable in $TABLE/$CAPTURE (over-suppression guard, genuine-conflict variant)\n")

# ---------------------------------------------------------------------------
# rhs_to_cpp: SimBiology bracket notation -- [Some Name] -> Some_Name
#
# The real Hurez gold has 17 ode[].rhs entries containing literal text like
# "1/[Lymph Node]*(...)" -- SimBiology's bracket notation for a compartment
# name with an embedded space. rhs_to_cpp passed this through verbatim,
# producing a C++ syntax error (`[`/`]` are not valid identifier characters).
# This must mirror tools/symcheck.py's _artifact_canon_rhs bracket regex
# exactly (bracket stripped, internal whitespace -> underscore) so the R
# builder and the Python gate tokenize the same symbol identically:
#   s = _ARTIFACT_BRACKET_RE.sub(lambda m: m.group(1).strip().replace(" ", "_"), str(rhs))
# Deliberately NOT hardcoded to "Volume_LN" (the human hand-fix recorded in
# papers/hurez/hurez_model (2).cpp's "Manual fixes" comment) -- Lymph_Node is
# the canonical token; a same-named param arrives separately, via
# scientist_inputs.yaml, in a later task. Hardcoding Volume_LN here would
# reintroduce exactly the paper-specific coupling this feature removes.
# ---------------------------------------------------------------------------

# --- Test 1: single bracketed token with an embedded space -> Some_Name,
#     and no `[`/`]` survive anywhere in the result
res_bracket <- rhs_to_cpp("1/[Lymph Node]*(a - b)")
stopifnot(grepl("1/Lymph_Node*(a - b)", res_bracket, fixed = TRUE))
stopifnot(!grepl("[", res_bracket, fixed = TRUE))
stopifnot(!grepl("]", res_bracket, fixed = TRUE))
cat("PASS: rhs_to_cpp converts [Lymph Node] -> Lymph_Node with no brackets remaining\n")

# --- Test 2: multiple distinct bracketed tokens in one expression -> all
#     converted, not just the first
res_multi <- rhs_to_cpp("[Lymph Node] + [Some Other]")
stopifnot(grepl("Lymph_Node", res_multi, fixed = TRUE))
stopifnot(grepl("Some_Other", res_multi, fixed = TRUE))
stopifnot(!grepl("[", res_multi, fixed = TRUE))
stopifnot(!grepl("]", res_multi, fixed = TRUE))
cat("PASS: rhs_to_cpp converts multiple distinct bracketed tokens in one expression\n")

# --- Test 3: leading/trailing whitespace inside the brackets is dropped
#     entirely (trimws/.strip()), but INTERNAL whitespace is replaced ONE
#     CHARACTER AT A TIME, not collapsed to a single underscore -- this is
#     deliberate byte-for-byte parity with tools/symcheck.py's
#     _artifact_canon_rhs, which the R builder is required to mirror exactly:
#       s = _ARTIFACT_BRACKET_RE.sub(lambda m: m.group(1).strip().replace(" ", "_"), str(rhs))
#     Python's literal per-character .replace(" ", "_") turns TWO internal
#     spaces into TWO underscores ("Lymph__Node"), not one. A prior version
#     of canon_bracket_tokens used gsub("\\s+", "_", ...) here (collapsing
#     any whitespace run to a single underscore), which silently diverged
#     from Python on exactly this input -- a genuine gate/builder
#     tokenization mismatch (code review Finding 2, task-3 review). Harmless
#     on today's Hurez data (all 17 real tokens have a single internal
#     space, so both behaviors agree there) but live for any future paper
#     with messier extraction.
#     DO NOT "fix" this assertion back to "Lymph_Node" (single underscore) --
#     the double underscore is correct and intentional. Reverting it would
#     silently reintroduce the mismatch with symcheck._artifact_canon_rhs.
res_ws <- rhs_to_cpp("[ Lymph  Node ]")
stopifnot(identical(res_ws, "Lymph__Node"))
cat("PASS: rhs_to_cpp mirrors Python's per-character space replace (double internal space -> double underscore, parity with symcheck._artifact_canon_rhs)\n")

# --- Test 4: an expression with no brackets is byte-identical (regression
#     guard -- the transform must not disturb ordinary expressions, e.g. by
#     collapsing whitespace outside of any bracket token)
no_bracket_rhs <- "kin_IC - kout_IC * (IFNGS / IFNGS_BL) * IC"
stopifnot(identical(rhs_to_cpp(no_bracket_rhs), no_bracket_rhs))
cat("PASS: rhs_to_cpp leaves a bracket-free expression byte-identical\n")

# ---------------------------------------------------------------------------
# rhs_to_cpp: max(...)/min(...) -> std::max<double>(...)/std::min<double>(...)
# (final-review Finding C1 fallout)
#
# A bare `max(a, b)` is NOT valid, portable C++ here: mrgsolve's generated
# model file has no `using namespace std`, so unqualified `max` is not in
# scope at all, and even `std::max` needs an explicit template argument to
# unify a double expression with a bare int literal (exactly the real Hurez
# Scaling observable's shape: "...,0)"). EMPIRICALLY VERIFIED with a
# standalone mrgsolve probe model: bare `max(X * 3.5, 0)` fails to compile
# ("'max' was not declared in this scope; did you mean 'std::max'?"), while
# `std::max<double>(X * 3.5, 0)` compiles and simulates correctly WITHOUT
# rewriting the `0` -- so only the function-name qualification needs fixing,
# never the artifact's own numeric literal.
#
# This codepath was NEVER exercised before the C1 fix above: Scaling is the
# only max()/min() use in the entire Hurez artifact, and it lived inside the
# one observable C1's bug excluded from $TABLE entirely -- so it silently
# never compiled until the C1 fix started emitting it for real.
# ---------------------------------------------------------------------------
res_max <- rhs_to_cpp("max(a, 0)")
stopifnot(identical(res_max, "std::max<double>(a, 0)"))
cat("PASS: rhs_to_cpp converts max(...) -> std::max<double>(...)\n")

res_min <- rhs_to_cpp("min(a, b)")
stopifnot(identical(res_min, "std::min<double>(a, b)"))
cat("PASS: rhs_to_cpp converts min(...) -> std::min<double>(...)\n")

# --- identifiers merely CONTAINING "max"/"min" must not be corrupted
# (word-boundary regression guard)
res_max_ident <- rhs_to_cpp("Maximum_Rate - kmin_x + kminimum")
stopifnot(identical(res_max_ident, "Maximum_Rate - kmin_x + kminimum"))
cat("PASS: rhs_to_cpp leaves identifiers merely containing max/min untouched\n")

# --- the real Hurez Scaling expression, verbatim -- end-to-end regression
# guard for the exact expression this fix exists for
scaling_expr <- "max(CC_Skin_Scaling_Emax*(CC_Skin-CC_Skin_Healthy)/((CC_Skin-CC_Skin_Healthy)+CC_Skin_Scaling_EC50)*KC_Activity_Scaling_Emax*(KC_Activity_Scaling-KC_Activity_Healthy)/((KC_Activity_Scaling-KC_Activity_Healthy)+KC_Activity_Scaling_EC50),0)"
res_scaling <- rhs_to_cpp(scaling_expr)
stopifnot(grepl("^std::max<double>\\(", res_scaling, perl = TRUE))
stopifnot(!grepl("\\bmax\\(", res_scaling, perl = TRUE))   # no bare max( remains
cat("PASS: rhs_to_cpp converts the real Hurez Scaling max(...) expression\n")

# ---------------------------------------------------------------------------
# build_table_block: a main-promoted observable must still reach $CAPTURE
# (code review Finding 1, task-3 review)
#
# build_table_block correctly excludes a main-promoted observable from
# $TABLE's `double NAME = ...;` lines -- build_main_block already declared
# `double NAME = ...;` for it in $MAIN, so a second declaration in $TABLE
# would be a C++ redefinition. But the same exclusion had ALSO been applied
# to $CAPTURE, which silently drops the quantity from simulation output
# entirely (verified against the real Hurez gold: all 9 real main_promoted
# names -- KC_Activity, Total_Pigmentation, KC_Diff_Rate, the four
# drug-partition terms, both IFNAR_Bound_* -- vanished from $CAPTURE and from
# mrgsim()'s actual output columns, with a clean compile, no warning).
#
# Empirically verified (probe_capture_scope.R, a minimal mcode() model) that
# mrgsolve's $MAIN and $TABLE share generated-code scope: a `double` declared
# in $MAIN is directly nameable from $CAPTURE with zero redeclaration, and
# attempting to also redeclare it in $TABLE is what actually produces
# "redefinition of 'double {anonymous}::NAME'" at compile time. So the fix is
# simply: keep main-promoted names OUT of $TABLE's assignment lines, but
# fold them back INTO $CAPTURE. No $GLOBAL bridge needed -- attempt (a) from
# the task, not attempt (b), compiled cleanly (see task-3-report.md for the
# verbatim compiler output of the (b) attempt this ruled out).
# ---------------------------------------------------------------------------

# --- Test: main-promoted observable is captured but not re-declared in $TABLE
art_main_promoted_capture <- list(
  meta   = list(paper_title = "t", model_name = "m"),
  params = list(),
  states = list(list(name = "X", initial = 1.0)),
  derived_intermediates = list(),
  observables = list(
    list(name = "Promoted", expr = "X * 2"),   # promoted into $MAIN
    list(name = "Plain",    expr = "X + 1")    # ordinary $TABLE observable
  )
)
res_promoted_capture <- build_table_block(art_main_promoted_capture, main_order = c("Promoted"))
# NOT re-declared in $TABLE (that would redefine $MAIN's own `double Promoted`)
stopifnot(!grepl("double Promoted =", res_promoted_capture$table, fixed = TRUE))
# but it MUST still appear in $CAPTURE, or the quantity vanishes from output
stopifnot(grepl("\\bPromoted\\b", res_promoted_capture$capture, perl = TRUE))
# the ordinary (non-promoted) observable is unaffected: in both $TABLE and $CAPTURE
stopifnot(grepl("double Plain = ", res_promoted_capture$table, fixed = TRUE))
stopifnot(grepl("\\bPlain\\b", res_promoted_capture$capture, perl = TRUE))
cat("PASS: build_table_block: main-promoted observable reaches $CAPTURE without a $TABLE redeclaration\n")

# --- Test: the OTHER exclusion class -- a GENUINE conflict (state HAS an
#     ODE) -- must stay excluded from $CAPTURE too. Finding 1 only changes
#     the main-promotion class. mrgsolve already exposes a compartment's
#     trajectory under its own name regardless of $CAPTURE, so this one
#     really is safe to drop. (The algebraic, no-ODE case is deliberately
#     the OPPOSITE now -- see the C1 fix tests earlier in this file, which
#     assert that case DOES reach $CAPTURE.)
art_conflict_capture <- list(
  meta   = list(paper_title = "t", model_name = "m"),
  params = list(list(name = "k", value = 1)),
  states = list(list(name = "Erythema", initial = 8.0)),
  ode    = list(list(state = "Erythema", rhs = "-k*Erythema")),
  derived_intermediates = list(),
  observables = list(list(name = "Erythema", expr = "1+1"))
)
res_conflict_capture <- build_table_block(art_conflict_capture)
stopifnot(!grepl("Erythema", res_conflict_capture$capture, fixed = TRUE))
cat("PASS: build_table_block: genuine-conflict observable stays out of $CAPTURE (unchanged behavior)\n")

# ---------------------------------------------------------------------------
# needs_main_promotion (final-review Finding C2)
#
# --order-file is optional today, and build_model.R silently falls back to
# artifact declaration order when it is missing. For an artifact that DOES
# need a $MAIN promotion (some ode[].rhs references an observable), that
# fallback can silently build a DIFFERENT model -- different $MAIN
# intermediates, different $TABLE/$CAPTURE contents, different simulated
# values -- while still reporting status: success both ways. build_model.R
# uses this predicate to REFUSE to build in that situation instead, rather
# than guess. An artifact that does NOT need a promotion is unaffected --
# it must still build fine with no --order-file at all.
# ---------------------------------------------------------------------------
art_needs_promotion <- list(
  states = list(list(name = "X", initial = 1.0)),
  observables = list(list(name = "Obs", expr = "X * 2")),
  ode = list(list(state = "X", rhs = "-X + Obs"))
)
stopifnot(needs_main_promotion(art_needs_promotion) == TRUE)
cat("PASS: needs_main_promotion detects an ode[].rhs referencing an observable\n")

art_no_promotion <- list(
  states = list(list(name = "X", initial = 1.0)),
  observables = list(list(name = "Obs", expr = "X * 2")),
  ode = list(list(state = "X", rhs = "-X"))   # does not reference Obs
)
stopifnot(needs_main_promotion(art_no_promotion) == FALSE)
cat("PASS: needs_main_promotion is FALSE when no ode[].rhs references an observable\n")

# bracket tokens must be canonicalized before the check, exactly as $ODE/
# $MAIN/$TABLE themselves are (rhs_to_cpp), or a promotion need hiding
# behind "[Some Name]" text would go undetected
art_bracket_promotion <- list(
  states = list(list(name = "X", initial = 1.0)),
  observables = list(list(name = "Lymph_Node", expr = "1")),
  ode = list(list(state = "X", rhs = "-X / [Lymph Node]"))
)
stopifnot(needs_main_promotion(art_bracket_promotion) == TRUE)
cat("PASS: needs_main_promotion canonicalizes bracket tokens before checking\n")

art_no_observables <- list(
  states = list(list(name = "X", initial = 1.0)),
  observables = list(),
  ode = list(list(state = "X", rhs = "-X"))
)
stopifnot(needs_main_promotion(art_no_observables) == FALSE)
cat("PASS: needs_main_promotion is FALSE with no observables at all\n")
