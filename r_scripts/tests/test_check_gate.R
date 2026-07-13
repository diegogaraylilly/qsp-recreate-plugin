#!/usr/bin/env Rscript
# test_check_gate.R — unit tests for gate_metrics.R
# Run: Rscript r_scripts/tests/test_check_gate.R
#
# Tests every exported function in gate_metrics.R using synthetic data.
# No mrgsolve dependency — only base R and dplyr are needed.

source(file.path(dirname(sys.frame(1)$ofile), "..", "utils", "gate_metrics.R"))

pass_count <- 0
fail_count <- 0

.test <- function(label, expr) {
  result <- tryCatch({
    force(expr)
    TRUE
  }, error = function(e) {
    message("FAIL: ", label, "\n  ", conditionMessage(e))
    FALSE
  })
  if (result) {
    cat("PASS:", label, "\n")
    pass_count <<- pass_count + 1
  } else {
    fail_count <<- fail_count + 1
  }
}

# ============================================================
# compute_aafe
# ============================================================

.test("compute_aafe: perfect match returns 1.0", {
  aafe <- compute_aafe(c(10, 20, 30), c(10, 20, 30))
  stopifnot(abs(aafe - 1.0) < 1e-10)
})

.test("compute_aafe: 2-fold high returns 2.0", {
  aafe <- compute_aafe(c(20, 40, 60), c(10, 20, 30))
  stopifnot(abs(aafe - 2.0) < 1e-10)
})

.test("compute_aafe: 2-fold low returns 2.0", {
  # Half of observed — same absolute log10 fold
  aafe <- compute_aafe(c(5, 10, 15), c(10, 20, 30))
  stopifnot(abs(aafe - 2.0) < 1e-10)
})

.test("compute_aafe: mixed deviations returns value > 1", {
  # 2-fold high and 2-fold low → AAFE = 2
  aafe <- compute_aafe(c(10, 40), c(20, 20))
  stopifnot(aafe > 1.0)
})

.test("compute_aafe: all zeros in sim returns Inf", {
  aafe <- compute_aafe(c(0, 0, 0), c(10, 20, 30))
  stopifnot(is.infinite(aafe))
})

.test("compute_aafe: all zeros in obs returns Inf", {
  aafe <- compute_aafe(c(10, 20, 30), c(0, 0, 0))
  stopifnot(is.infinite(aafe))
})

.test("compute_aafe: mixed zeros — valid subset used", {
  # Only the pair (20, 20) is valid; AAFE should be 1.0
  aafe <- compute_aafe(c(0, 20), c(0, 20))
  stopifnot(abs(aafe - 1.0) < 1e-10)
})

# ============================================================
# check_within_band
# ============================================================

.test("check_within_band: 3/4 within reports pct_within = 75 and pass = FALSE", {
  res <- check_within_band(
    sim_values = c(9, 10, 11, 15),
    obs_values = c(10, 10, 10, 10),
    obs_lower  = c(8, 8, 8, 8),
    obs_upper  = c(12, 12, 12, 12)
  )
  stopifnot(res$n_within == 3)
  stopifnot(abs(res$pct_within - 75) < 1e-10)
  stopifnot(res$pass == FALSE)
})

.test("check_within_band: all within reports pass = TRUE", {
  res <- check_within_band(
    sim_values = c(9, 10, 11, 11),
    obs_values = c(10, 10, 10, 10),
    obs_lower  = c(8, 8, 8, 8),
    obs_upper  = c(12, 12, 12, 12)
  )
  stopifnot(res$n_within == 4)
  stopifnot(res$pass == TRUE)
})

.test("check_within_band: exactly 80% within reports pass = TRUE", {
  # 4 out of 5 = 80%
  res <- check_within_band(
    sim_values = c(9, 10, 11, 10, 20),
    obs_values = c(10, 10, 10, 10, 10),
    obs_lower  = c(8, 8, 8, 8, 8),
    obs_upper  = c(12, 12, 12, 12, 12)
  )
  stopifnot(abs(res$pct_within - 80) < 1e-10)
  stopifnot(res$pass == TRUE)
})

.test("check_within_band: n_total matches input length", {
  res <- check_within_band(
    sim_values = c(5, 5, 5),
    obs_values = c(10, 10, 10),
    obs_lower  = c(8, 8, 8),
    obs_upper  = c(12, 12, 12)
  )
  stopifnot(res$n_total == 3)
})

.test("check_within_band: all outside reports pass = FALSE", {
  res <- check_within_band(
    sim_values = c(100, 100, 100),
    obs_values = c(10, 10, 10),
    obs_lower  = c(8, 8, 8),
    obs_upper  = c(12, 12, 12)
  )
  stopifnot(res$n_within == 0)
  stopifnot(res$pass == FALSE)
})

# ============================================================
# check_individual_tolerance
# ============================================================

.test("check_individual_tolerance: all within 10% returns pass = TRUE", {
  res <- check_individual_tolerance(c(10, 11, 9), c(10, 10, 10))
  stopifnot(res$pass == TRUE)
  stopifnot(abs(res$pct_within_10pct - 100) < 1e-10)
})

.test("check_individual_tolerance: 50% deviation returns pass = FALSE", {
  res <- check_individual_tolerance(c(10, 15, 9), c(10, 10, 10))
  stopifnot(res$pass == FALSE)
  stopifnot(abs(res$max_deviation_pct - 50) < 1e-10)
})

.test("check_individual_tolerance: exactly 10% deviation returns pass = TRUE", {
  res <- check_individual_tolerance(c(11), c(10))
  stopifnot(res$pass == TRUE)
  stopifnot(abs(res$max_deviation_pct - 10) < 1e-10)
})

.test("check_individual_tolerance: zero obs_values excluded from calculation", {
  # obs = 0 should be ignored; only the (10, 10) pair is evaluated
  res <- check_individual_tolerance(c(10, 20), c(10, 0))
  stopifnot(res$pass == TRUE)
  stopifnot(abs(res$pct_within_10pct - 100) < 1e-10)
})

# ============================================================
# check_mass_balance
# ============================================================

.test("check_mass_balance: perfect conservation returns max_relative_error = 0", {
  sim_df <- data.frame(time = 0:5, A = c(100, 80, 60, 40, 20, 0), B = c(0, 20, 40, 60, 80, 100))
  res <- check_mass_balance(sim_df, dose_total = 100, drug_compartments = c("A", "B"))
  stopifnot(abs(res$max_relative_error) < 1e-10)
  stopifnot(res$pass == TRUE)
})

.test("check_mass_balance: large error returns pass = FALSE", {
  sim_df <- data.frame(time = 0:2, A = c(100, 50, 10))
  res <- check_mass_balance(sim_df, dose_total = 100, drug_compartments = "A")
  stopifnot(res$pass == FALSE)
})

.test("check_mass_balance: cumulative elimination compartment adds correctly", {
  # A decays, ELIM tracks cumulative; sum should be constant = 100
  sim_df <- data.frame(time = 0:3, A = c(100, 75, 50, 25), ELIM = c(0, 25, 50, 75))
  res <- check_mass_balance(sim_df, dose_total = 100,
                            drug_compartments = "A", elim_cumulative = "ELIM")
  stopifnot(abs(res$max_relative_error) < 1e-10)
  stopifnot(res$pass == TRUE)
})

.test("check_mass_balance: missing elim_cumulative column is ignored gracefully", {
  sim_df <- data.frame(time = 0:2, A = c(100, 100, 100))
  res <- check_mass_balance(sim_df, dose_total = 100,
                            drug_compartments = "A", elim_cumulative = "NOT_PRESENT")
  stopifnot(res$pass == TRUE)
})

# ============================================================
# Summary
# ============================================================

total <- pass_count + fail_count
cat(sprintf("\n%d/%d tests PASS\n", pass_count, total))

if (fail_count > 0) {
  cat(sprintf("%d test(s) FAILED\n", fail_count))
  quit(status = 1)
} else {
  cat("All gate_metrics tests PASS\n")
  quit(status = 0)
}
