#!/usr/bin/env Rscript
# simulate_model.R
# Compiles mrgsolve .cpp and runs dosing scenarios
# Usage: Rscript simulate_model.R --model <path.cpp> --scenarios <scenarios.json> --outdir <output_dir>

suppressPackageStartupMessages({
  library(mrgsolve)
  library(jsonlite)
  library(dplyr)
  library(tidyr)
})

# --- CLI args ---
args <- commandArgs(trailingOnly = TRUE)
model_path <- NULL
scenarios_path <- NULL
outdir <- NULL  # required — must be passed via --outdir

i <- 1
while (i <= length(args)) {
  if (args[i] == "--model") {
    model_path <- args[i + 1]; i <- i + 2
  } else if (args[i] == "--scenarios") {
    scenarios_path <- args[i + 1]; i <- i + 2
  } else if (args[i] == "--outdir") {
    outdir <- args[i + 1]; i <- i + 2
  } else {
    i <- i + 1
  }
}

if (is.null(model_path) || is.null(scenarios_path) || is.null(outdir)) {
  cat(toJSON(list(status = "error", message = "--model, --scenarios, and --outdir are all required"), auto_unbox = TRUE))
  cat("\n")
  quit(status = 1)
}

dir.create(outdir, recursive = TRUE, showWarnings = FALSE)

# --- Load model ---
mod <- tryCatch({
  mread_cache(
    model = tools::file_path_sans_ext(basename(model_path)),
    project = dirname(normalizePath(model_path)),
    file = basename(model_path)
  )
}, error = function(e) {
  cat(toJSON(list(status = "compile_error", message = conditionMessage(e)), auto_unbox = TRUE))
  cat("\n")
  quit(status = 1)
})

# --- Read scenarios ---
spec <- fromJSON(scenarios_path, simplifyVector = FALSE)
outputs_vec <- as.character(unlist(spec$outputs))

output_paths <- character(0)
all_warnings <- character(0)

for (sc in spec$scenarios) {
  # Build event object — time defaults to 0 if not specified
  dose_args <- sc$doses
  if (is.null(dose_args$time)) {
    dose_args$time <- 0
  }
  ev_obj <- do.call(ev, dose_args)

  # Build time grid
  tgrid_obj <- tgrid(
    start = sc$tgrid$start,
    end   = sc$tgrid$end,
    delta = sc$tgrid$delta
  )

  # Simulate — use withCallingHandlers so warnings are captured but result is still returned
  sc_warnings <- character(0)
  sim_result <- tryCatch({
    out_df <- withCallingHandlers({
      out <- mod %>%
        ev(ev_obj) %>%
        mrgsim(tgrid = tgrid_obj)

      # Convert to long format: scenario, time, variable, value
      as.data.frame(out) %>%
        select(time, all_of(outputs_vec)) %>%
        pivot_longer(cols = -time, names_to = "variable", values_to = "value") %>%
        mutate(scenario = sc$name) %>%
        select(scenario, time, variable, value)
    }, warning = function(w) {
      sc_warnings <<- c(sc_warnings, paste0(sc$name, ": ", conditionMessage(w)))
      invokeRestart("muffleWarning")
    })
    out_df
  }, error = function(e) {
    all_warnings <<- c(all_warnings, paste0(sc$name, ": ERROR: ", conditionMessage(e)))
    NULL
  })

  # Append any warnings collected inside withCallingHandlers
  all_warnings <- c(all_warnings, sc_warnings)

  if (!is.null(sim_result)) {
    out_path <- file.path(outdir, paste0(sc$name, ".csv"))
    write.csv(sim_result, out_path, row.names = FALSE)
    output_paths <- c(output_paths, out_path)
  }
}

# --- Report ---
result <- list(
  status       = if (length(output_paths) > 0) "success" else "error",
  output_paths = as.list(output_paths),
  n_scenarios  = length(spec$scenarios),
  n_completed  = length(output_paths),
  warnings     = as.list(all_warnings)
)

cat(toJSON(result, auto_unbox = TRUE, pretty = FALSE))
cat("\n")
