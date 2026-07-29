#!/usr/bin/env Rscript
# build_model.R
# Reads model_artifact.yaml (or .json), generates a valid mrgsolve .cpp file.
# Usage: Rscript build_model.R --artifact <path> --output <path.cpp>
#
# Stdout JSON:
#   success:       {"status":"success","cpp_path":"...","n_params":N,"n_states":N,"n_ode":N,"warnings":[...]}
#   compile_error: {"status":"compile_error","cpp_path":"...","message":"...","warnings":[...]}
#   error:         {"status":"error","message":"..."}

.missing <- setdiff(c("jsonlite", "yaml"), rownames(installed.packages()))
if (length(.missing)) {
  cat(sprintf(
    '{"status":"error","message":"missing R packages: %s. Run setup_r.sh, or: Rscript -e \\"install.packages(c(%s))\\""}\n',
    paste(.missing, collapse = ", "),
    paste(sprintf("'%s'", .missing), collapse = ", ")))
  quit(status = 1)
}
suppressPackageStartupMessages({
  library(jsonlite)
  library(yaml)
})

source(file.path(dirname(sub("--file=", "", commandArgs(trailingOnly=FALSE)[grep("--file=", commandArgs(trailingOnly=FALSE))])), "utils", "yaml_to_cpp.R"))

# ---------------------------------------------------------------------------
# CLI args
# ---------------------------------------------------------------------------
args <- commandArgs(trailingOnly = TRUE)
artifact_path   <- NULL
output_path     <- NULL
order_file      <- NULL
main_order_arg  <- NULL
table_order_arg <- NULL

i <- 1
while (i <= length(args)) {
  if (args[i] == "--artifact") {
    artifact_path <- args[i + 1]; i <- i + 2
  } else if (args[i] == "--output") {
    output_path <- args[i + 1]; i <- i + 2
  } else if (args[i] == "--order-file") {
    order_file <- args[i + 1]; i <- i + 2
  } else {
    i <- i + 1
  }
}

if (is.null(artifact_path) || is.null(output_path)) {
  cat(toJSON(list(status = "error",
                  message = "--artifact and --output are required"),
             auto_unbox = TRUE))
  cat("\n")
  quit(status = 1)
}

# ---------------------------------------------------------------------------
# Read artifact (YAML or JSON)
# ---------------------------------------------------------------------------
if (grepl("\\.ya?ml$", artifact_path, ignore.case = TRUE)) {
  artifact <- yaml::read_yaml(artifact_path)
} else {
  artifact <- jsonlite::fromJSON(artifact_path, simplifyVector = FALSE)
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
# %||% is defined in utils/yaml_to_cpp.R (sourced above) so build_main_block
# and build_init_block can share it too.

# ---------------------------------------------------------------------------
# Build $PROB
# ---------------------------------------------------------------------------
paper_title <- artifact$meta$paper_title %||% artifact$meta$title %||% "(unknown)"
model_name  <- artifact$meta$model_name  %||% "(unknown)"

prob_block <- paste0(
  "$PROB\n",
  "// ", paper_title, "\n",
  "// Model: ", model_name, "\n",
  "// Generated: ", Sys.Date(), "\n"
)

# ---------------------------------------------------------------------------
# Build $PARAM
# De-duplicates by name (keep first occurrence) via build_param_block --
# mrgsolve rejects a repeated name outright ("Duplicated model names"), and
# the real Hurez gold declares 'Steroid_LN'/'Steroid_Skin' twice each.
# ---------------------------------------------------------------------------
all_warnings <- character(0)

param_result <- build_param_block(artifact)
param_block  <- param_result$text
all_warnings <- c(all_warnings, param_result$warnings)

# ---------------------------------------------------------------------------
# Build $INIT
# ---------------------------------------------------------------------------
init_block <- build_init_block(artifact)
# Count of states ACTUALLY emitted into $INIT (algebraic no-ODE states, C1,
# are dropped entirely -- see build_init_block). n_states below must report
# this, not length(artifact$states), or it overstates what the .cpp actually
# declares (Minor, final review).
n_states_emitted <- length(artifact$states %||% list()) - length(algebraic_state_names(artifact))

# ---------------------------------------------------------------------------
# Build $MAIN — derived intermediates in dependency order, then expression ICs.
# Order comes from tools/build_check.py (main_order); this script never infers it.
# ---------------------------------------------------------------------------
if (!is.null(order_file) && file.exists(order_file)) {
  ord <- jsonlite::fromJSON(order_file, simplifyVector = TRUE)
  main_order_arg  <- as.character(ord$main_order)
  table_order_arg <- as.character(ord$table_order)
}

# ---------------------------------------------------------------------------
# Guard (final-review Finding C2) -- refuse to guess when a $MAIN promotion is
# needed and no order file resolved (--order-file omitted, pointing at a
# missing file, or missing main_order inside it -- main_order_arg stays NULL
# in all three cases). See needs_main_promotion() in utils/yaml_to_cpp.R for
# the full rationale: silently falling back to artifact declaration order
# here can assemble a materially DIFFERENT model -- different $MAIN
# intermediates, different $TABLE/$CAPTURE contents, different simulated
# values (KC_Activity 287.04 vs 259.31 at t=50 on the real Hurez gold) --
# while both ways report status: success. An artifact that does NOT need a
# promotion is unaffected: needs_main_promotion() is FALSE and this guard
# never fires, so it still builds fine with no --order-file at all.
# ---------------------------------------------------------------------------
if (is.null(main_order_arg) && needs_main_promotion(artifact)) {
  cat(toJSON(list(
    status  = "error",
    message = paste(
      "artifact needs a $MAIN promotion (some ode[].rhs references an observable)",
      "but no usable --order-file was resolved -- refusing to fall back to artifact",
      "declaration order, which can silently build a different model. Run:",
      "python tools/build_check.py --artifact <artifact> --write-order <order.json>,",
      "then re-run build_model.R with --order-file <order.json>."
    )
  ), auto_unbox = TRUE))
  cat("\n")
  quit(status = 1)
}

main_block <- build_main_block(artifact, main_order_arg)

# ---------------------------------------------------------------------------
# Build $ODE
# ---------------------------------------------------------------------------
ode_lines <- vapply(artifact$ode, function(eq) {
  cpp_rhs <- rhs_to_cpp(eq$rhs)
  sprintf("dxdt_%s = %s;", eq$state, cpp_rhs)
}, character(1))
ode_block <- paste0("$ODE\n", paste(ode_lines, collapse = "\n"), "\n")

# ---------------------------------------------------------------------------
# Build $TABLE + $CAPTURE
# $TABLE holds only observables NOT promoted to $MAIN and NOT colliding with a
# declared state, in dependency order. See build_table_block for both
# exclusion classes; the state-collision class is warned (main_names is not --
# build_check.py already reports that promotion itself).
# ---------------------------------------------------------------------------
table_result  <- build_table_block(artifact, main_order_arg, table_order_arg)
table_block   <- table_result$table
capture_block <- table_result$capture
all_warnings  <- c(all_warnings, table_result$warnings)

# ---------------------------------------------------------------------------
# Build $SET  (solver tolerances per project spec)
# ---------------------------------------------------------------------------
set_block <- "$SET\natol = 1e-10, rtol = 1e-10, maxsteps = 50000\n"

# ---------------------------------------------------------------------------
# Assemble .cpp
# ---------------------------------------------------------------------------
cpp_content <- paste(
  prob_block,
  param_block,
  init_block,
  main_block,
  ode_block,
  table_block,
  capture_block,
  set_block,
  sep = "\n"
)

# Ensure output directory exists
out_dir <- dirname(output_path)
if (!dir.exists(out_dir)) dir.create(out_dir, recursive = TRUE)
writeLines(cpp_content, output_path)

# ---------------------------------------------------------------------------
# Validate compilation (optional — skipped gracefully if mrgsolve absent)
# ---------------------------------------------------------------------------
result <- tryCatch({
  suppressPackageStartupMessages(library(mrgsolve))
  mod <- mread(
    model   = tools::file_path_sans_ext(basename(output_path)),
    project = dirname(normalizePath(output_path)),
    file    = basename(output_path),
    compile = TRUE
  )
  # Trivial simulation (t=0) to confirm model loads without runtime errors
  mrgsim(mod, end = 0, delta = 1)

  list(
    status   = "success",
    cpp_path = normalizePath(output_path),
    n_params = param_result$n,
    n_states = n_states_emitted,
    n_ode    = length(artifact$ode),
    warnings = as.list(all_warnings)
  )
}, error = function(e) {
  list(
    status   = "compile_error",
    cpp_path = normalizePath(output_path),
    message  = conditionMessage(e),
    warnings = as.list(all_warnings)
  )
})

cat(toJSON(result, auto_unbox = TRUE, pretty = FALSE))
cat("\n")
