# gate_metrics.R
# Metric functions for PK/PD gate checking

suppressPackageStartupMessages({
  library(dplyr)
})

#' Compute Average Absolute Fold Error (AAFE)
#' @param sim_values Numeric vector of simulated values at digitized time points
#' @param obs_values Numeric vector of observed (digitized) values
#' @return Numeric AAFE value (>=1.0; 1.0 = perfect match)
compute_aafe <- function(sim_values, obs_values) {
  # AAFE = 10^(mean(|log10(sim/obs)|))
  # Filter out zeros to avoid log issues
  valid <- sim_values > 0 & obs_values > 0
  if (sum(valid) == 0) return(Inf)

  log_fold <- abs(log10(sim_values[valid] / obs_values[valid]))
  aafe <- 10^(mean(log_fold))
  return(aafe)
}

#' Check if simulated values fall within observed SD/CI bands
#' @param sim_values Numeric vector of simulated values
#' @param obs_values Numeric vector of observed central tendency
#' @param obs_lower Numeric vector of lower bound (mean-SD or CI lower)
#' @param obs_upper Numeric vector of upper bound (mean+SD or CI upper)
#' @return List with pct_within, max_deviation_pct, details, pass
check_within_band <- function(sim_values, obs_values, obs_lower, obs_upper) {
  n <- length(sim_values)
  within <- sim_values >= obs_lower & sim_values <= obs_upper
  pct_within <- sum(within) / n * 100

  # Max deviation as % of observed range
  deviations <- pmax(
    pmax(0, obs_lower - sim_values),  # below lower
    pmax(0, sim_values - obs_upper)   # above upper
  )
  max_dev_pct <- if (max(obs_values) > 0) {
    max(deviations) / max(obs_values) * 100
  } else 0

  list(
    pct_within = pct_within,
    n_within = sum(within),
    n_total = n,
    max_deviation_pct = max_dev_pct,
    pass = pct_within >= 80  # >=80% within band per gate spec
  )
}

#' Check individual profile tolerance (±10%)
#' @param sim_values Numeric vector
#' @param obs_values Numeric vector
#' @return List with pct_within_10pct, max_deviation_pct, pass
check_individual_tolerance <- function(sim_values, obs_values) {
  valid <- obs_values > 0
  pct_dev <- abs(sim_values[valid] - obs_values[valid]) / obs_values[valid] * 100

  list(
    pct_within_10pct = sum(pct_dev <= 10) / sum(valid) * 100,
    max_deviation_pct = max(pct_dev),
    pass = all(pct_dev <= 10)
  )
}

#' Compute mass balance error
#' @param sim_df Data frame with columns: time, and all compartment amounts
#' @param dose_total Total dose administered
#' @param drug_compartments Character vector of compartment names containing drug
#' @param elim_cumulative Name of cumulative elimination compartment (if tracked)
#' @return List with max_relative_error, pass
check_mass_balance <- function(sim_df, dose_total, drug_compartments, elim_cumulative = NULL) {
  # Sum drug across all compartments at each time
  drug_total <- rowSums(sim_df[, drug_compartments, drop = FALSE])

  if (!is.null(elim_cumulative) && elim_cumulative %in% names(sim_df)) {
    drug_total <- drug_total + sim_df[[elim_cumulative]]
  }

  # Mass balance: total should equal dose (after absorption complete)
  rel_error <- abs(drug_total - dose_total) / dose_total
  max_rel_error <- max(rel_error, na.rm = TRUE)

  list(
    max_relative_error = max_rel_error,
    pass = max_rel_error < 1e-6
  )
}

#' Estimate terminal half-life from a single-dose simulation and compare to
#' an expected range.
#'
#' Method: fit log-linear regression to the terminal phase (last 30% of time
#' points where concentration is still above lloq).  HL = ln(2)/lambda_z.
#' This is the metric used to detect ODE bugs that produce a spurious multiplier on the
#' elimination term, compressing the terminal HL to a fraction of the expected range.
#'
#' @param time_vec   Numeric vector of simulation times (hr)
#' @param conc_vec   Numeric vector of drug concentrations (same time points)
#' @param hl_min_hr  Minimum acceptable terminal HL (hr); default 240 hr (10 d)
#' @param hl_max_hr  Maximum acceptable terminal HL (hr); default 720 hr (30 d)
#' @param lloq       Lower limit of quantification (concentration units)
#' @return List with hl_hr, lambda_z, pass, reason
check_terminal_hl <- function(time_vec, conc_vec,
                               hl_min_hr = 240, hl_max_hr = 720,
                               lloq = 1e-6) {
  # Keep only quantifiable, positive concentrations
  valid <- conc_vec > lloq & is.finite(conc_vec)
  if (sum(valid) < 4) {
    return(list(hl_hr = NA_real_, lambda_z = NA_real_, pass = FALSE,
                reason = paste0("fewer than 4 points above lloq=", lloq,
                                "; cannot estimate HL")))
  }
  t_v <- time_vec[valid]
  c_v <- conc_vec[valid]

  # Terminal phase = last 30% of quantifiable time range
  t_range   <- range(t_v)
  t_term_lo <- t_range[1] + 0.70 * diff(t_range)
  term_mask <- t_v >= t_term_lo
  if (sum(term_mask) < 3) {
    return(list(hl_hr = NA_real_, lambda_z = NA_real_, pass = FALSE,
                reason = "fewer than 3 points in terminal phase"))
  }
  t_term <- t_v[term_mask]
  c_term <- c_v[term_mask]

  # Log-linear regression: log(C) = intercept - lambda_z * t
  fit       <- lm(log(c_term) ~ t_term)
  lambda_z  <- -coef(fit)[["t_term"]]

  if (!is.finite(lambda_z) || lambda_z <= 0) {
    return(list(hl_hr = NA_real_, lambda_z = lambda_z, pass = FALSE,
                reason = "non-positive lambda_z: concentration is not declining in terminal phase"))
  }
  hl_hr <- log(2) / lambda_z
  pass  <- hl_hr >= hl_min_hr & hl_hr <= hl_max_hr
  reason <- if (pass) {
    sprintf("HL = %.1f hr (%.1f d) within [%.0f, %.0f] hr", hl_hr, hl_hr/24,
            hl_min_hr, hl_max_hr)
  } else if (hl_hr < hl_min_hr) {
    sprintf("HL = %.1f hr (%.1f d) BELOW minimum %.0f hr — check for spurious multipliers on elimination terms (baseline: ×Central bug produced HL %.0f hr instead of %.0f hr)",
            hl_hr, hl_hr/24, hl_min_hr, hl_min_hr * 0.17, hl_min_hr)
  } else {
    sprintf("HL = %.1f hr (%.1f d) ABOVE maximum %.0f hr — check for missing elimination terms",
            hl_hr, hl_hr/24, hl_max_hr)
  }
  list(hl_hr = hl_hr, lambda_z = lambda_z, pass = pass, reason = reason)
}


#' Check limiting behavior (washout, zero-init, zero-dose)
#' @param mod mrgsolve model object
#' @param drug_compartments Character vector of drug compartment names
#' @param terminal_half_life_h Terminal half-life in hours
#' @return List with washout_pass, zero_init_pass, zero_dose_pass, pass
check_limiting_behavior <- function(mod, drug_compartments, terminal_half_life_h) {
  suppressPackageStartupMessages(library(mrgsolve))

  # Test 1: Washout — simulate 10x t½ after last dose
  washout_time <- 10 * terminal_half_life_h
  ev_single <- ev(amt = 100, cmt = 1, time = 0)
  out_wash <- mrgsim(mod, events = ev_single, end = washout_time, delta = washout_time / 10)
  final_vals <- as.data.frame(out_wash) %>% slice_tail(n = 1)
  washout_pass <- all(abs(final_vals[drug_compartments]) < 1e-10)

  # Test 2: Zero initialization — all drug compartments start at 0, no dose
  out_zero <- mrgsim(mod, end = 100, delta = 10)
  zero_vals <- as.data.frame(out_zero)
  zero_init_pass <- all(abs(unlist(zero_vals[drug_compartments])) < 1e-10)

  # Test 3: Zero dose
  ev_zero <- ev(amt = 0, cmt = 1, time = 0)
  out_zerodose <- mrgsim(mod, events = ev_zero, end = 1000, delta = 100)
  zerodose_vals <- as.data.frame(out_zerodose)
  zero_dose_pass <- all(abs(unlist(zerodose_vals[drug_compartments])) < 1e-10)

  list(
    washout_pass = washout_pass,
    zero_init_pass = zero_init_pass,
    zero_dose_pass = zero_dose_pass,
    pass = washout_pass && zero_init_pass && zero_dose_pass
  )
}
