#!/usr/bin/env Rscript
# build_model.R
# Reads model_artifact.yaml (or .json), generates a valid mrgsolve .cpp file.
# Usage: Rscript build_model.R --artifact <path> --output <path.cpp>
#
# Stdout JSON:
#   success:       {"status":"success","cpp_path":"...","n_params":N,"n_states":N,"n_ode":N,"warnings":[...]}
#   compile_error: {"status":"compile_error","cpp_path":"...","message":"...","warnings":[...]}
#   error:         {"status":"error","message":"..."}

suppressPackageStartupMessages({
  library(jsonlite)
  library(yaml)
})

source(file.path(dirname(sub("--file=", "", commandArgs(trailingOnly=FALSE)[grep("--file=", commandArgs(trailingOnly=FALSE))])), "utils", "yaml_to_cpp.R"))

# ---------------------------------------------------------------------------
# CLI args
# ---------------------------------------------------------------------------
args <- commandArgs(trailingOnly = TRUE)
artifact_path <- NULL
output_path   <- NULL

i <- 1
while (i <= length(args)) {
  if (args[i] == "--artifact") {
    artifact_path <- args[i + 1]; i <- i + 2
  } else if (args[i] == "--output") {
    output_path <- args[i + 1]; i <- i + 2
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
`%||%` <- function(a, b) if (!is.null(a)) a else b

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
# ---------------------------------------------------------------------------
param_lines <- vapply(artifact$params, function(p) {
  sprintf("%-25s = %s", p$name, format(p$value, scientific = FALSE))
}, character(1))
param_block <- paste0("$PARAM\n", paste(param_lines, collapse = "\n"), "\n")

# ---------------------------------------------------------------------------
# Build $INIT
# ---------------------------------------------------------------------------
init_lines <- vapply(artifact$states, function(s) {
  sprintf("%-25s = %s", s$name, format(s$initial, scientific = TRUE))
}, character(1))
init_block <- paste0("$INIT\n", paste(init_lines, collapse = "\n"), "\n")

# ---------------------------------------------------------------------------
# Build $MAIN — derived concentrations used in ODEs
# Cc_* are amount/volume intermediates referenced in the ODE RHS.
#   Cc_ANF [nmol/L]  = ANF_central / Vc
#   Cc_SIF [nmol/L]  = SIF_central / Vc
#   Cc_DAX [nM=nmol/L] = DAX_central / Vc
#   Cc_LIT [ug/L]    = LIT_central / Vc  (LIT_central in ug, Vc in L)
# ---------------------------------------------------------------------------
main_block <- paste0(
  "$MAIN\n",
  "double Cc_ANF = ANF_central / Vc;\n",
  "double Cc_SIF = SIF_central / Vc;\n",
  "double Cc_DAX = DAX_central / Vc;\n",
  "double Cc_LIT = LIT_central / Vc;\n"
)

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
# ---------------------------------------------------------------------------
table_lines <- vapply(artifact$observables, function(obs) {
  cpp_expr <- rhs_to_cpp(obs$expr)
  sprintf("double %s = %s;", obs$name, cpp_expr)
}, character(1))
capture_names <- vapply(artifact$observables, function(obs) obs$name, character(1))
table_block   <- paste0("$TABLE\n", paste(table_lines, collapse = "\n"), "\n")
capture_block <- paste0("$CAPTURE\n", paste(capture_names, collapse = " "), "\n")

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
    n_params = length(artifact$params),
    n_states = length(artifact$states),
    n_ode    = length(artifact$ode),
    warnings = character(0)
  )
}, error = function(e) {
  list(
    status   = "compile_error",
    cpp_path = normalizePath(output_path),
    message  = conditionMessage(e),
    warnings = character(0)
  )
})

cat(toJSON(result, auto_unbox = TRUE, pretty = FALSE))
cat("\n")
