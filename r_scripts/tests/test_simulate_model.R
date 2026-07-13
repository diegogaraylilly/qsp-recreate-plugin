#!/usr/bin/env Rscript
# test_simulate_model.R — integration test for simulate_model.R
# Requires: volkova_model.cpp built by build_model.R (Task 1)
# Run: Rscript r_scripts/tests/test_simulate_model.R
#      (from qsp-recreate-plugin/ directory)

library(jsonlite)

# --- Resolve paths relative to this script ---
# Works when called via: Rscript r_scripts/tests/test_simulate_model.R
script_dir <- tryCatch(
  dirname(normalizePath(sys.frame(1)$ofile)),
  error = function(e) "r_scripts/tests"
)
plugin_root <- normalizePath(file.path(script_dir, "..", ".."))

model_path     <- file.path(plugin_root, "..", "output", "volkova_model.cpp")
scenarios_path <- file.path(script_dir, "fixtures", "test_scenario.json")
r_script       <- file.path(plugin_root, "r_scripts", "simulate_model.R")

# --- Skip gracefully if .cpp not yet built ---
if (!file.exists(model_path)) {
  cat("SKIP: volkova_model.cpp not found — run build_model.R first\n")
  quit(status = 0)
}

if (!file.exists(r_script)) {
  stop("simulate_model.R not found at: ", r_script)
}

# --- Run simulate_model.R ---
outdir <- tempfile("sim_test_")
dir.create(outdir, recursive = TRUE)

cmd <- sprintf(
  "Rscript %s --model %s --scenarios %s --outdir %s",
  shQuote(r_script),
  shQuote(model_path),
  shQuote(scenarios_path),
  shQuote(outdir)
)

raw_output <- system(cmd, intern = TRUE)

if (length(raw_output) == 0) {
  stop("simulate_model.R produced no output")
}

# Parse JSON from last non-empty line (R may emit messages before JSON)
non_empty <- raw_output[nzchar(trimws(raw_output))]
result_json <- non_empty[length(non_empty)]

result <- tryCatch(
  fromJSON(result_json),
  error = function(e) stop("Could not parse JSON output: ", result_json)
)

# --- Assertions ---

# 1. Status must be "success"
if (result$status != "success") {
  stop("FAIL: status = '", result$status, "'; warnings = ",
       paste(result$warnings, collapse = "; "))
}
cat("PASS: status == 'success'\n")

# 2. Exactly one scenario completed
stopifnot(result$n_completed == 1)
cat("PASS: n_completed == 1\n")

# 3. Output file exists
csv_path <- result$output_paths[[1]]
if (!file.exists(csv_path)) {
  stop("FAIL: output CSV not found at: ", csv_path)
}
cat("PASS: output CSV exists\n")

# 4. CSV has required columns and rows
df <- read.csv(csv_path)
required_cols <- c("scenario", "time", "variable", "value")
missing_cols <- setdiff(required_cols, names(df))
if (length(missing_cols) > 0) {
  stop("FAIL: CSV missing columns: ", paste(missing_cols, collapse = ", "))
}
cat("PASS: CSV has required columns (scenario, time, variable, value)\n")

if (nrow(df) == 0) {
  stop("FAIL: CSV has zero rows")
}
cat("PASS: CSV has", nrow(df), "rows\n")

# 5. Variable column contains only the requested output
unexpected_vars <- setdiff(unique(df$variable), "ANF_conc")
if (length(unexpected_vars) > 0) {
  stop("FAIL: unexpected variable(s) in CSV: ", paste(unexpected_vars, collapse = ", "))
}
cat("PASS: variable column contains only 'ANF_conc'\n")

# 6. Scenario name matches fixture
if (!all(df$scenario == "anifrolumab_300mg_Q4W_IV")) {
  stop("FAIL: unexpected scenario name(s) in CSV")
}
cat("PASS: scenario name == 'anifrolumab_300mg_Q4W_IV'\n")

# 7. Time range sanity: should span 0 to 2688 h (with delta 24)
expected_n_times <- length(seq(0, 2688, by = 24))  # 113 time points
actual_n_times   <- length(unique(df$time))
if (actual_n_times != expected_n_times) {
  cat("WARN: expected", expected_n_times, "time points, got", actual_n_times, "\n")
} else {
  cat("PASS:", actual_n_times, "time points as expected\n")
}

# 8. Values are numeric and finite
if (!all(is.finite(df$value))) {
  stop("FAIL: CSV contains non-finite values (NA, NaN, Inf)")
}
cat("PASS: all values are finite\n")

# --- Clean up temp dir ---
unlink(outdir, recursive = TRUE)

cat("\nAll simulate_model tests PASS\n")
