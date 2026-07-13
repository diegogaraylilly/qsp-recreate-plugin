#!/usr/bin/env Rscript
# dxdt_gate.R — continuous structural gate for model_artifact.yaml
#
# Computes finite-difference dxdt at t=0 for every compartment.
# The raw numbers are returned for ALL states; interpretation
# (PASS / FAIL / EXPECTED / SUSPICIOUS / UNCONFIRMED_FLAG) is applied
# by the Python wrapper (structural_gate.py) which reads the artifact's
# steady_state_baseline flags.  This script does not make pass/fail decisions
# based on intent — it computes, the wrapper interprets.
#
# Usage:
#   Rscript dxdt_gate.R \
#     --artifact  <path/to/model_artifact.yaml> \
#     --cpp       <path/to/compiled.cpp>  \
#     --threshold <relative tolerance>    \
#     --outdir    <dir>
#
# Stdout: JSON with per-state dxdt values (no pass/fail — caller decides)
# Exit:   0 always (errors are reported in JSON); caller sets exit code

suppressPackageStartupMessages({
  library(mrgsolve)
  library(jsonlite)
  library(yaml)
})

# ---- CLI parsing ----
args      <- commandArgs(trailingOnly = TRUE)
artifact  <- NULL
cpp_path  <- NULL
threshold <- 1e-4
outdir    <- NULL
dt        <- 0.001   # finite-difference step (hr)

i <- 1L
while (i <= length(args)) {
  switch(args[i],
    "--artifact"  = { artifact  <- args[i + 1L]; i <- i + 2L },
    "--cpp"       = { cpp_path  <- args[i + 1L]; i <- i + 2L },
    "--threshold" = { threshold <- as.numeric(args[i + 1L]); i <- i + 2L },
    "--outdir"    = { outdir    <- args[i + 1L]; i <- i + 2L },
    "--dt"        = { dt        <- as.numeric(args[i + 1L]); i <- i + 2L },
    { i <- i + 1L }
  )
}

fail_json <- function(msg) {
  cat(toJSON(list(status = "error", message = msg), auto_unbox = TRUE))
  cat("\n")
  quit(status = 2L)
}

if (is.null(artifact)) fail_json("--artifact is required")

if (!file.exists(artifact))  fail_json(paste("artifact not found:", artifact))
if (!is.null(cpp_path) && !file.exists(cpp_path))
  fail_json(paste("cpp not found:", cpp_path))

if (is.null(outdir))
  outdir <- dirname(normalizePath(artifact))
dir.create(outdir, recursive = TRUE, showWarnings = FALSE)

# ---- Load artifact ----
art <- tryCatch(yaml.load_file(artifact), error = function(e)
  fail_json(paste("YAML parse error:", conditionMessage(e))))

params_list <- if (!is.null(art$params)) {
  stats::setNames(
    as.numeric(vapply(art$params, `[[`, numeric(1), "value")),
    vapply(art$params, `[[`, character(1), "name")
  )
} else numeric(0)

states_list <- if (!is.null(art$states)) {
  # Use sapply + as.numeric so symbolic ICs (e.g. "KC_Activity") become NA
  # rather than crashing vapply's type check; NAs are later replaced by
  # the compiled model's own IC (from mrgsolve $MAIN / _0 convention).
  raw_ics <- sapply(art$states, function(s) {
    v <- s[["initial"]]
    suppressWarnings(as.numeric(v))
  })
  nms <- vapply(art$states, `[[`, character(1), "name")
  stats::setNames(raw_ics, nms)
} else numeric(0)

# ---- Load / compile model ----
mod <- tryCatch({
  if (!is.null(cpp_path)) {
    mread_cache(
      model   = tools::file_path_sans_ext(basename(cpp_path)),
      project = dirname(normalizePath(cpp_path)),
      file    = basename(cpp_path)
    )
  } else {
    # Build a minimal .cpp on-the-fly from the artifact ODEs
    # This path is used when the full R-builder hasn't run yet.
    build_r <- file.path(dirname(normalizePath(artifact)), "..",
                         "qsp-recreate-plugin", "r_scripts", "build_model.R")
    if (!file.exists(build_r)) {
      # Try relative from this script
      build_r <- file.path(
        dirname(sub("--file=", "",
                    commandArgs(trailingOnly = FALSE)[
                      grep("--file=", commandArgs(trailingOnly = FALSE))])),
        "..", "..", "r_scripts", "build_model.R"
      )
    }
    tmp_cpp <- tempfile(fileext = ".cpp")
    ret <- system2("Rscript",
                   c(normalizePath(build_r, mustWork = FALSE),
                     "--artifact", artifact, "--output", tmp_cpp),
                   stdout = TRUE, stderr = TRUE)
    if (!file.exists(tmp_cpp))
      fail_json(paste("build_model.R failed:", paste(ret, collapse = "\n")))
    mread_cache(
      model   = tools::file_path_sans_ext(basename(tmp_cpp)),
      project = dirname(tmp_cpp),
      file    = basename(tmp_cpp)
    )
  }
}, error = function(e)
  fail_json(paste("model compile error:", conditionMessage(e))))

# Apply params and ICs from artifact
cmt_names <- names(init(mod))
ic_from_artifact <- states_list[names(states_list) %in% cmt_names]
# Drop NA ICs (symbolic, e.g. computed in $MAIN); model uses its own default
ic_from_artifact <- ic_from_artifact[!is.na(ic_from_artifact)]
if (length(params_list) > 0) mod <- mod |> param(params_list)
if (length(ic_from_artifact) > 0) mod <- mod |> init(as.list(ic_from_artifact))

# ---- Finite-difference dxdt ----
sim <- tryCatch(
  mrgsim_df(mod, end = dt, delta = dt,
            atol = 1e-12, rtol = 1e-10,
            hmax = dt / 10, maxsteps = 1e6),
  error = function(e)
    fail_json(paste("simulation error:", conditionMessage(e)))
)

cmt_valid <- intersect(cmt_names, names(sim))
ic_used   <- as.numeric(init(mod)[cmt_valid])
state_dt  <- as.numeric(sim[2L, cmt_valid])  # row 2 = t=dt
state_0   <- ic_used

dxdt       <- (state_dt - state_0) / dt
rel_dxdt   <- ifelse(abs(state_0) > 1e-30, dxdt / state_0, NA_real_)

results <- data.frame(
  state         = cmt_valid,
  IC            = state_0,
  dxdt_per_hr   = dxdt,
  rel_dxdt      = rel_dxdt,
  stringsAsFactors = FALSE
)
# Sort by largest imbalance first
results <- results[order(-abs(results$rel_dxdt), na.last = TRUE), ]

failing <- results[!is.na(results$rel_dxdt) &
                   abs(results$rel_dxdt) > threshold, , drop = FALSE]

# ---- Output ----
# NOTE: this script returns raw per-state dxdt values.
# Pass/fail decisions and intent-based interpretation (PASS / FAIL / EXPECTED /
# SUSPICIOUS / UNCONFIRMED_FLAG) are applied by structural_gate.py, which reads
# the artifact's steady_state_baseline flags.  Never make silent decisions here.

out_csv <- file.path(outdir, "_dxdt_gate.csv")
write.csv(results, out_csv, row.names = FALSE)

gate_result <- list(
  status       = "raw",           # Python wrapper sets the final status
  threshold    = threshold,
  max_rel_dxdt = if (all(is.na(results$rel_dxdt))) NA_real_
                 else max(abs(results$rel_dxdt), na.rm = TRUE),
  n_above_threshold = nrow(failing),
  states_above_threshold = as.list(failing$state),
  per_state = lapply(seq_len(nrow(results)), function(j) list(
    state       = results$state[j],
    IC          = results$IC[j],
    dxdt        = results$dxdt_per_hr[j],
    rel_dxdt    = results$rel_dxdt[j],
    above_threshold = !is.na(results$rel_dxdt[j]) &&
                      abs(results$rel_dxdt[j]) > threshold
  )),
  csv_path     = out_csv
)

cat(toJSON(gate_result, auto_unbox = TRUE, pretty = FALSE))
cat("\n")
quit(status = 0L)  # always 0 — Python wrapper sets exit code
