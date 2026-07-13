#!/usr/bin/env Rscript
# test_build_model.R — unit tests for yaml_to_cpp.R
# Run: Rscript qsp-recreate-plugin/r_scripts/tests/test_build_model.R

source(file.path(dirname(sys.frame(1)$ofile), "..", "utils", "yaml_to_cpp.R"))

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
