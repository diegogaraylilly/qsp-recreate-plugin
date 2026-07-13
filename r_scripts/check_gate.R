#!/usr/bin/env Rscript
# check_gate.R
# Compares simulated output against digitized data, computes gate metrics,
# generates overlay plots, and writes a gate_result.json.
#
# Usage:
#   Rscript check_gate.R \
#     --sim       <sim.csv>              (long format: scenario, time, variable, value)
#     --digitized <digitized.csv>        (curve_label, x, y [, y_lower, y_upper])
#     --gate      <gate_criteria.json>   (gate_id, metric, threshold, figures)
#     --outdir    <output_dir>           (required)
#     --overlay-dir <overlay_dir>        (required)
#
# Stdout: JSON gate result for Python orchestrator
# Writes: <outdir>/<gate_id>.json + overlay PNGs in <overlay_dir>

suppressPackageStartupMessages({
  library(jsonlite)
  library(dplyr)
  library(ggplot2)
})

source(file.path(dirname(sub("--file=", "", commandArgs(trailingOnly=FALSE)[grep("--file=", commandArgs(trailingOnly=FALSE))])), "utils", "gate_metrics.R"))

# --- CLI args ---
args <- commandArgs(trailingOnly = TRUE)
sim_path      <- NULL
digitized_path <- NULL
gate_path     <- NULL
outdir        <- NULL   # required — must be passed via --outdir
overlay_dir   <- NULL   # required — must be passed via --overlay-dir

i <- 1
while (i <= length(args)) {
  if      (args[i] == "--sim")         { sim_path       <- args[i + 1]; i <- i + 2 }
  else if (args[i] == "--digitized")   { digitized_path <- args[i + 1]; i <- i + 2 }
  else if (args[i] == "--gate")        { gate_path      <- args[i + 1]; i <- i + 2 }
  else if (args[i] == "--outdir")      { outdir         <- args[i + 1]; i <- i + 2 }
  else if (args[i] == "--overlay-dir") { overlay_dir    <- args[i + 1]; i <- i + 2 }
  else                                 { i <- i + 1 }
}

if (is.null(sim_path) || is.null(digitized_path) || is.null(gate_path) || is.null(outdir) || is.null(overlay_dir)) {
  cat(toJSON(list(
    status  = "error",
    message = "--sim, --digitized, --gate, --outdir, and --overlay-dir are all required"
  ), auto_unbox = TRUE))
  quit(status = 1)
}

dir.create(outdir,      recursive = TRUE, showWarnings = FALSE)
dir.create(overlay_dir, recursive = TRUE, showWarnings = FALSE)

# --- Load data ---
sim_df <- read.csv(sim_path)
dig_df <- read.csv(digitized_path)
gate   <- fromJSON(gate_path, simplifyVector = FALSE)

# Validate required columns
required_sim <- c("time", "value")
missing_sim  <- setdiff(required_sim, names(sim_df))
if (length(missing_sim) > 0) {
  cat(toJSON(list(
    status  = "error",
    message = paste("sim CSV missing columns:", paste(missing_sim, collapse = ", "))
  ), auto_unbox = TRUE))
  quit(status = 1)
}

required_dig <- c("curve_label", "x", "y")
missing_dig  <- setdiff(required_dig, names(dig_df))
if (length(missing_dig) > 0) {
  cat(toJSON(list(
    status  = "error",
    message = paste("digitized CSV missing columns:", paste(missing_dig, collapse = ", "))
  ), auto_unbox = TRUE))
  quit(status = 1)
}

# --- Per-curve comparison ---
curves       <- unique(dig_df$curve_label)
test_results <- list()

for (curve in curves) {
  dig_curve <- dig_df %>% filter(curve_label == curve)

  # Select sim rows that overlap the digitized time range.
  # If the sim CSV has a variable column, use all rows (caller should pre-filter
  # to the relevant variable); otherwise use the whole sim_df.
  time_min <- min(dig_curve$x)
  time_max <- max(dig_curve$x)

  sim_curve <- sim_df %>%
    filter(time >= time_min & time <= time_max)

  if (nrow(sim_curve) == 0) {
    test_results <- c(test_results, list(list(
      name        = paste0("figure_overlay_", curve),
      status      = "FAIL",
      metrics     = list(reason = "No matching simulation data in time range"),
      figure_path = NULL
    )))
    next
  }

  # Interpolate sim to digitized x values
  sim_interp <- approx(sim_curve$time, sim_curve$value, xout = dig_curve$x, rule = 2)$y

  # --- Compute metric ---
  if (gate$metric == "AAFE") {
    aafe_val <- compute_aafe(sim_interp, dig_curve$y)
    pass     <- is.finite(aafe_val) && aafe_val < gate$threshold
    metrics  <- list(aafe = aafe_val, threshold = gate$threshold)
    subtitle_text <- sprintf("AAFE = %.3f (threshold < %.1f)", aafe_val, gate$threshold)

  } else if (gate$metric == "within_band") {
    has_bands <- all(c("y_lower", "y_upper") %in% names(dig_curve))

    if (has_bands) {
      band_result   <- check_within_band(sim_interp, dig_curve$y, dig_curve$y_lower, dig_curve$y_upper)
      pass          <- band_result$pass
      metrics       <- band_result
      subtitle_text <- sprintf("Within band: %.1f%% (threshold >= 80%%)", band_result$pct_within)
    } else {
      # Fallback: ±10% individual tolerance
      tol_result    <- check_individual_tolerance(sim_interp, dig_curve$y)
      pass          <- tol_result$pass
      metrics       <- tol_result
      subtitle_text <- sprintf("Max deviation: %.1f%% (threshold <= 10%%)", tol_result$max_deviation_pct)
    }

  } else {
    cat(toJSON(list(
      status  = "error",
      message = paste("Unknown gate metric:", gate$metric)
    ), auto_unbox = TRUE))
    quit(status = 1)
  }

  # --- Overlay plot ---
  safe_curve_name <- gsub("[^a-zA-Z0-9_]", "_", curve)
  overlay_path    <- file.path(overlay_dir, paste0("overlay_", safe_curve_name, ".png"))

  # Build plot — use log10 y-axis only when all positive values
  all_positive <- all(dig_curve$y > 0, na.rm = TRUE) && all(sim_curve$value > 0, na.rm = TRUE)

  p <- ggplot() +
    geom_line(
      data = sim_curve,
      aes(x = time, y = value),
      color = "#1B6CA8", linewidth = 0.9
    ) +
    geom_point(
      data = dig_curve,
      aes(x = x, y = y),
      color = "black", size = 2.5
    )

  # Add SD/CI band if available
  if (all(c("y_lower", "y_upper") %in% names(dig_curve))) {
    p <- p + geom_ribbon(
      data = dig_curve,
      aes(x = x, ymin = y_lower, ymax = y_upper),
      fill = "grey60", alpha = 0.3
    )
  }

  if (all_positive) {
    p <- p + scale_y_log10()
  }

  p <- p +
    labs(
      title    = paste0(curve, "  —  ", ifelse(pass, "PASS", "FAIL")),
      subtitle = subtitle_text,
      x        = "Time (h)",
      y        = "Concentration",
      caption  = paste0("Gate: ", gate$gate_id, "  |  Metric: ", gate$metric)
    ) +
    theme_minimal(base_size = 13) +
    theme(
      plot.title    = element_text(face = "bold", size = 14),
      plot.subtitle = element_text(size = 11),
      axis.title    = element_text(size = 12),
      axis.text     = element_text(size = 11),
      plot.caption  = element_text(size = 9, color = "grey50"),
      plot.margin   = margin(10, 15, 10, 10)
    )

  ggsave(overlay_path, p, width = 8, height = 5, dpi = 150)

  test_results <- c(test_results, list(list(
    name        = paste0("figure_overlay_", curve),
    status      = ifelse(pass, "PASS", "FAIL"),
    metrics     = metrics,
    figure_path = overlay_path
  )))
}

# --- Aggregate ---
n_pass    <- sum(vapply(test_results, function(t) t$status == "PASS", logical(1)))
n_total   <- length(test_results)
overall   <- ifelse(n_pass == n_total && n_total > 0, "PASS", "FAIL")

gate_result <- list(
  gate    = gate$gate_id,
  status  = overall,
  tests   = test_results,
  summary = sprintf("%d/%d PASS", n_pass, n_total)
)

# Write gate result JSON
gate_out_path <- file.path(outdir, paste0(gate$gate_id, ".json"))
write(toJSON(gate_result, auto_unbox = TRUE, pretty = TRUE), gate_out_path)

# Stdout for Python orchestrator (compact, single line)
cat(toJSON(gate_result, auto_unbox = TRUE, pretty = FALSE))
cat("\n")
