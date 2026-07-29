#!/usr/bin/env bash
# setup_r.sh — Verify R and the R packages required by the mrgsolve pipeline.
#
# Usage:
#   bash qsp-recreate-plugin/setup_r.sh
#
# On posit004 / Lilly HPC: R is provided via the environment module system.
# This script loads the module if needed, installs any missing R packages,
# and runs a smoke test.  Re-running is safe — already-installed packages
# are skipped.

set -euo pipefail

# ── 1. Ensure Rscript is available ────────────────────────────────────────────

if ! command -v Rscript &>/dev/null; then
    # Try the environment module system (Lilly HPC / posit servers)
    if command -v module &>/dev/null; then
        echo "[setup_r] Loading R via module system..."
        # shellcheck disable=SC1091
        source /etc/profile.d/modules.sh 2>/dev/null || true
        module load R
    fi
fi

if ! command -v Rscript &>/dev/null; then
    echo "[setup_r] ERROR: Rscript not found."
    echo "  On Lilly HPC / posit servers, add this to your ~/.bashrc:"
    echo "    module load R"
    echo "  Then open a new shell and re-run this script."
    exit 1
fi

echo "[setup_r] R found: $(Rscript --version 2>&1 | head -1)"

# ── 2. Install any missing R packages ─────────────────────────────────────────

echo "[setup_r] Checking R packages: mrgsolve, jsonlite, yaml, dplyr, ggplot2, tidyr"

Rscript - <<'REOF'
pkgs <- c("mrgsolve", "jsonlite", "yaml", "dplyr", "ggplot2", "tidyr")
missing <- pkgs[!sapply(pkgs, requireNamespace, quietly = TRUE)]
if (length(missing) == 0) {
    cat("[setup_r] All packages already installed.\n")
} else {
    cat(sprintf("[setup_r] Installing: %s\n", paste(missing, collapse = ", ")))
    if ("mrgsolve" %in% missing) {
        cat("[setup_r] Note: mrgsolve compiles from source — this may take 5-10 minutes.\n")
    }
    install.packages(missing, repos = "https://cloud.r-project.org",
                     Ncpus = max(1L, parallel::detectCores() - 1L))
    failed <- missing[!sapply(missing, requireNamespace, quietly = TRUE)]
    if (length(failed) > 0) {
        cat(sprintf("[setup_r] ERROR: Failed to install: %s\n", paste(failed, collapse = ", ")))
        quit(status = 1)
    }
    cat("[setup_r] All packages installed successfully.\n")
}
REOF

# ── 3. Smoke test ──────────────────────────────────────────────────────────────

echo "[setup_r] Smoke-testing mrgsolve..."
Rscript - <<'REOF'
suppressPackageStartupMessages(library(mrgsolve))
code <- '
$PARAM CL=1, V=10
$CMT CENT
$ODE
dxdt_CENT = -CL/V*CENT;
'
mod <- mcode("smoke", code, quiet = TRUE)
out <- mrgsim(mod, ev(amt = 100, cmt = 1), end = 24, delta = 1)
stopifnot(nrow(out) > 0)
cat("[setup_r] mrgsolve smoke test PASSED.\n")
REOF

echo "[setup_r] Setup complete. You can now run /qsp-recreate."
echo ""
echo "  If 'Rscript' is not found in new shells, add to ~/.bashrc:"
echo "    module load R"

# ── 4. build_model.R deps (yaml, jsonlite) ────────────────────────────────────
# build_model.R requires these to read model_artifact.yaml and emit its status JSON.
Rscript -e 'pkgs <- c("yaml","jsonlite"); miss <- pkgs[!pkgs %in% rownames(installed.packages())]; if (length(miss)) install.packages(miss, repos="https://cloud.r-project.org")'
Rscript -e 'library(yaml); library(jsonlite); cat("R_DEPS_OK\n")'
