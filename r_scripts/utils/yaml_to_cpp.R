# yaml_to_cpp.R
# Converts model artifact expressions (ODE RHS, LaTeX, SimBiology bracket
# notation) to valid C++ for mrgsolve, and assembles the generated model's
# $PARAM/$INIT/$MAIN/$TABLE/$CAPTURE blocks from the artifact -- ordered by
# tools/build_check.py's --write-order dependency sort, deduplicating
# $PARAM by name, and keeping $MAIN/$TABLE/$CAPTURE free of the C++
# redefinitions a naive assembly would produce (main-promoted observables,
# state-name collisions).

# ---------------------------------------------------------------------------
# canon_bracket_tokens -- SimBiology bracket notation -> a valid identifier.
#
# The real Hurez gold has 17 ode[].rhs entries carrying literal text like
# "1/[Lymph Node]*(...)" -- SimBiology's bracket notation for a compartment
# name containing a space. Passed through verbatim, `[`/`]` are not valid
# C++ identifier characters, so the generated .cpp is a syntax error. This
# is a builder defect, not an artifact defect -- the artifact faithfully
# records what the paper published.
#
# Mirrors tools/symcheck.py::_artifact_canon_rhs's bracket regex EXACTLY --
# byte-for-byte, including on pathological multi-space input -- so the R
# builder and the Python gate always tokenize the same symbol identically:
#   s = _ARTIFACT_BRACKET_RE.sub(lambda m: m.group(1).strip().replace(" ", "_"), str(rhs))
# i.e. "[Lymph Node]" -> "Lymph_Node", "[ Spleen ]" -> "Spleen", and
# "[Some  Name]" (two internal spaces) -> "Some__Name" (two underscores).
# Python's `.replace(" ", "_")` is a literal PER-CHARACTER space replace, not
# a whitespace-run collapse -- an earlier version of this function used
# gsub("\\s+", "_", ...) here, which collapsed any whitespace run to a
# single underscore and silently diverged from Python on exactly this input
# (code review Finding 2, task-3 review: a genuine gate/builder tokenization
# mismatch, the bug class this mirroring requirement exists to prevent).
# Harmless on today's Hurez data (all 17 real tokens have a single internal
# space, so old and new behavior agree there), but live for any future paper
# with messier extraction.
#
# Deliberately NOT a hardcoded "[Lymph Node]" -> "Volume_LN" substitution --
# that was a human's paper-specific hand-fix (see the "Manual fixes" comment
# in papers/hurez/hurez_model (2).cpp). Lymph_Node is the canonical token; a
# same-named param is supplied separately (scientist_inputs.yaml, a later
# task). Hardcoding Volume_LN here would reintroduce exactly the
# paper-specific coupling this feature removes.
#' @param expr Character string, possibly containing "[...]" tokens
#' @return Character string with every "[...]" token replaced by its
#'   canonical underscore-joined identifier; unchanged (identical) if `expr`
#'   contains no bracketed token at all.
canon_bracket_tokens <- function(expr) {
  m <- gregexpr("\\[[^\\]]+\\]", expr, perl = TRUE)
  matches <- regmatches(expr, m)[[1]]
  if (length(matches) == 0) return(expr)

  canon <- vapply(matches, function(tok) {
    inner <- substr(tok, 2, nchar(tok) - 1)         # strip the outer [ and ]
    gsub(" ", "_", trimws(inner), fixed = TRUE)     # per-character space replace --
                                                     # parity with symcheck's
                                                     # literal .replace(" ", "_")
  }, character(1), USE.NAMES = FALSE)

  regmatches(expr, m) <- list(canon)
  expr
}

#' Convert a single RHS expression string to C++ syntax
#' @param rhs Character string with algebraic expression (from artifact YAML)
#' @return Character string with valid C++ expression
rhs_to_cpp <- function(rhs) {
  expr <- rhs

  # Canonicalize SimBiology bracket notation first -- [Some Name] -> Some_Name.
  # Runs before every other rewrite below: a bracketed token is invalid
  # syntax the ^/ln() rewrites don't need to reason about, and every
  # consumer of rhs_to_cpp ($ODE, $MAIN via build_main_block, $TABLE via
  # build_table_block) picks this up uniformly since they all call
  # rhs_to_cpp rather than duplicating the transform themselves.
  expr <- canon_bracket_tokens(expr)

  # Replace ^ with pow() — handle nested cases
  # Pattern: base^exponent where base/exponent can be variable, number, or (...)
  # Strategy: iteratively replace innermost x^y patterns
  max_iter <- 20
  for (i in seq_len(max_iter)) {
    # Atom: variable name, number (including decimals/scientific), or parenthesized group
    atom <- "(?:[A-Za-z_][A-Za-z0-9_]*|[0-9]+\\.?[0-9]*(?:[eE][+-]?[0-9]+)?|\\([^()]*\\))"
    pattern <- paste0("(", atom, ")\\^(", atom, ")")
    if (!grepl(pattern, expr, perl = TRUE)) break
    expr <- sub(pattern, "pow(\\1, \\2)", expr, perl = TRUE)
  }

  # Replace ln() with log() (C++ uses log() for natural log)
  expr <- gsub("\\bln\\(", "log(", expr)

  # log() is already valid C++ — no change needed

  # Qualify max(/min( calls -- a bare `max`/`min` is not in scope in
  # mrgsolve's generated C++ (no `using namespace std`), and even
  # `std::max`/`std::min` need an explicit template argument to unify a
  # double expression with a bare integer literal -- exactly the real Hurez
  # Scaling observable's shape, "...,0)". EMPIRICALLY VERIFIED with a
  # standalone mrgsolve probe model: bare `max(X * 3.5, 0)` fails to compile
  # ("'max' was not declared in this scope; did you mean 'std::max'?"),
  # while `std::max<double>(X * 3.5, 0)` compiles and simulates correctly
  # WITHOUT rewriting the `0` -- so only the qualification below is needed,
  # never the artifact's own numeric literal.
  #
  # This codepath was NEVER exercised before the C1 fix to build_table_block
  # (below): Scaling is the only max()/min() use in the entire Hurez
  # artifact, and it lived inside the one observable C1's bug excluded from
  # $TABLE entirely -- so it silently never compiled until that fix started
  # emitting it for real.
  expr <- gsub("\\bmax\\(", "std::max<double>(", expr)
  expr <- gsub("\\bmin\\(", "std::min<double>(", expr)

  return(expr)
}

#' Convert LaTeX expression to C++ (fallback if rhs field is missing)
#' @param latex Character string with LaTeX ODE expression
#' @return Character string with C++ expression
latex_to_cpp <- function(latex) {
  expr <- latex

  # Strip \frac{a}{b} -> (a)/(b), iterative for nested fracs
  max_iter <- 20
  for (i in seq_len(max_iter)) {
    if (!grepl("\\\\frac\\{", expr)) break
    expr <- sub("\\\\frac\\{([^}]*)\\}\\{([^}]*)\\}", "(\\1)/(\\2)", expr)
  }

  # \cdot -> *
  expr <- gsub("\\\\cdot", "*", expr)

  # Strip \left and \right with optional bracket character
  expr <- gsub("\\\\left[(.\\[]?", "", expr)
  expr <- gsub("\\\\right[.)\\]]?", "", expr)

  # Strip remaining backslashes (Greek letters become param names via mapping)
  expr <- gsub("\\\\", "", expr)

  # Apply rhs_to_cpp for ^ handling and ln->log
  expr <- rhs_to_cpp(expr)

  return(expr)
}

# ---------------------------------------------------------------------------
# %||% — null-coalescing helper shared by build_model.R and the builders below.
# ---------------------------------------------------------------------------
`%||%` <- function(a, b) if (!is.null(a)) a else b

# ---------------------------------------------------------------------------
# ode_state_names / algebraic_state_names -- shared vocabulary for "does this
# declared state have its own ODE" and "is this declared state actually
# algebraic" (defined by an observables[] expression, not integrated).
# build_init_block and build_table_block both need this split and must agree
# on it (final-review Finding C1) -- see build_table_block below for the
# full rationale of the bug this fixes.
#
# Mirrors tools/symcheck.py::check_bijection's own definition of an
# algebraically-defined state EXACTLY: a name that also appears in
# observables[].name is exempt from the no-ODE advisory there, because an
# observable expression -- not an ODE -- defines it. Do not redefine this
# independently; the two must always agree on which states are algebraic.
#' @param artifact Parsed model artifact (list)
#' @return Character vector of state names that own at least one ode[] entry
ode_state_names <- function(artifact) {
  vapply(artifact$ode %||% list(), function(e) e$state, character(1))
}

#' @param artifact Parsed model artifact (list)
#' @return Character vector of declared state names that have NO ode[] entry
#'   AND are also declared as an observable of the same name -- i.e. states
#'   that are algebraically, not differentially, defined.
algebraic_state_names <- function(artifact) {
  has_ode     <- ode_state_names(artifact)
  obs_names   <- vapply(artifact$observables %||% list(), function(o) o$name, character(1))
  state_names <- vapply(artifact$states %||% list(), function(s) s$name, character(1))
  state_names[!(state_names %in% has_ode) & (state_names %in% obs_names)]
}

# ---------------------------------------------------------------------------
# needs_main_promotion -- TRUE iff some ode[].rhs references an observable
# (final-review Finding C2).
#
# tools/build_check.py's --write-order promotes such observables (and their
# transitive dependencies) into $MAIN and emits main_order/table_order so
# $MAIN/$TABLE come out in dependency order. Without that file, build_model.R
# falls back to artifact declaration order -- which, when a promotion is
# actually needed, can silently assemble a DIFFERENT model (different $MAIN
# intermediates, different $TABLE/$CAPTURE contents, different simulated
# values), while both ways report status: success. build_model.R uses this
# predicate to refuse to build in that situation instead of guessing; see
# its own call site for the exact error.
#
# This is a text-level approximation of build_check.py's own sympy-based
# _promote_closure (which this R script cannot reuse -- no sympy in R, and
# tools/symcheck.py must not be modified) -- good enough for a yes/no gating
# decision: canonicalize bracket tokens exactly as rhs_to_cpp does (so
# "[Some Name]" is checked as "Some_Name", never as literal bracket text),
# then look for the observable's name as a whole word. A false positive here
# only means erring toward requiring --order-file, which is the safe
# direction; an artifact where this is FALSE must still build with no flag
# at all (see build_model.R's own boundary test).
#' @param artifact Parsed model artifact (list)
#' @return TRUE iff at least one ode[].rhs references a declared observable
needs_main_promotion <- function(artifact) {
  obs_names <- vapply(artifact$observables %||% list(), function(o) o$name, character(1))
  if (!length(obs_names)) return(FALSE)
  for (eq in artifact$ode %||% list()) {
    rhs_canon <- canon_bracket_tokens(eq$rhs %||% "")
    for (nm in obs_names) {
      if (grepl(paste0("\\b", nm, "\\b"), rhs_canon, perl = TRUE)) return(TRUE)
    }
  }
  FALSE
}

# ---------------------------------------------------------------------------
# Build $MAIN — derived intermediates in dependency order, then expression ICs.
# Order comes from tools/build_check.py (main_order); this script never infers it.
#
# main_order (from build_check.py --write-order) can name two kinds of entry:
#   * a declared artifact$derived_intermediates[] item, or
#   * an observable that build_check's fallback promoted into $MAIN because an
#     ODE references it and it has no derived_intermediates[] entry (the real
#     Hurez gold: KC_Activity / KC_Diff_Rate are observables[], not
#     derived_intermediates[]). Both must resolve here, or the promoted name is
#     silently dropped from $MAIN and the ODE that needs it won't compile.
#' @param artifact Parsed model artifact (list)
#' @param main_order Character vector of names in dependency order, or NULL
#' @return Character string: the assembled $MAIN block
build_main_block <- function(artifact, main_order = NULL) {
  dis <- artifact$derived_intermediates %||% list()
  by_name <- list()
  for (d in dis) by_name[[d$name]] <- d
  # Fallback: build_check.py promotes ODE-referenced observables into $MAIN
  # when they have no derived_intermediates[] entry. A declared intermediate
  # always wins over an observable of the same name.
  for (o in artifact$observables %||% list()) {
    if (is.null(by_name[[o$name]])) by_name[[o$name]] <- o
  }

  names_in_order <- if (!is.null(main_order)) main_order else vapply(dis, function(d) d$name, character(1))

  lines <- c("$MAIN", "// Derived intermediates (visible to $ODE)")
  for (nm in names_in_order) {
    d <- by_name[[nm]]
    if (is.null(d)) {
      # Do NOT skip silently. main_order comes from build_check.py, which keys
      # by _artifact_canon_name (whitespace runs collapsed, unicode hyphens
      # normalized) while by_name is keyed by the raw artifact name. A name
      # containing a double space, an en-dash, or leading whitespace fails this
      # lookup -- and dropping the line then makes the $ODE that needs it fail
      # to compile with an unrelated-looking "not declared in this scope"
      # somewhere else entirely. Clean on today's inputs; a live trap for any
      # paper whose extraction is messier.
      stop(sprintf(
        paste0("build_main_block: '%s' is in main_order but not in the artifact's ",
               "derived_intermediates/observables. This is a name-canonicalization ",
               "mismatch between build_check.py and the artifact, not a missing ",
               "entry -- compare the raw name against its canonical form rather ",
               "than adding it. Available: %s"),
        nm, paste(names(by_name), collapse = ", ")))
    }
    lines <- c(lines, sprintf("double %s = %s;", d$name, rhs_to_cpp(d$expr)))
  }

  # Expression-valued initial conditions: mrgsolve sets <state>_0 in $MAIN.
  ic_lines <- character(0)
  for (s in artifact$states %||% list()) {
    if (is.character(s$initial)) {
      ic_lines <- c(ic_lines, sprintf("%s_0 = %s;", s$name, rhs_to_cpp(s$initial)))
    }
  }
  if (length(ic_lines)) {
    lines <- c(lines, "", "// Expression-valued initial conditions", ic_lines)
  }

  paste0(paste(lines, collapse = "\n"), "\n")
}

# ---------------------------------------------------------------------------
# Build $INIT — numeric ICs format directly. An expression-valued IC (Task 1's
# states[].initial: float | str) gets a numeric 0 placeholder here, because
# mrgsolve requires $INIT values to be numeric; build_main_block's
# "<state>_0 = <expr>;" line overrides the placeholder at t=0.
#
# ALGEBRAIC states (final-review Finding C1) are dropped entirely, not just
# zeroed: a state with no ode[] entry whose name is ALSO an observables[]
# name is not a compartment mrgsolve integrates at all -- its only
# definition is that observable's expression, emitted normally into
# $TABLE/$CAPTURE by build_table_block. Giving it an $INIT entry would freeze
# it at that fixed value for the entire simulation while its real definition
# sits unused (the real bug: the real Hurez gold's Erythema/Scaling/
# Alopecia/Dyspigmentation are declared this way, and CLASI_A -- the paper's
# primary clinical endpoint -- sums four of them, so it came out a flat
# constant instead of tracking the model). See algebraic_state_names() above
# and build_table_block below for the other half of this fix and the
# genuine-conflict case that is deliberately NOT touched.
#' @param artifact Parsed model artifact (list)
#' @return Character string: the assembled $INIT block
build_init_block <- function(artifact) {
  algebraic <- algebraic_state_names(artifact)
  integrated_states <- Filter(function(s) !(s$name %in% algebraic),
                               artifact$states %||% list())
  init_lines <- vapply(integrated_states, function(s) {
    # An expression-valued IC is computed in $MAIN as <state>_0; $INIT needs a
    # number, so emit 0 as a placeholder that $MAIN immediately overwrites.
    val <- if (is.character(s$initial)) "0" else format(s$initial, scientific = TRUE)
    sprintf("%-25s = %s", s$name, val)
  }, character(1))
  paste0("$INIT\n", paste(init_lines, collapse = "\n"), "\n")
}

# ---------------------------------------------------------------------------
# values_equal -- numeric-safe equality used by build_param_block's dedupe.
# identical() would flag e.g. 0L vs 0.0 as "differing" purely on storage type,
# which is not the question a dedupe warning should answer.
# ---------------------------------------------------------------------------
values_equal <- function(a, b) {
  isTRUE(all.equal(a, b))
}

# ---------------------------------------------------------------------------
# Build $PARAM -- de-duplicate by name, keep the first occurrence.
#
# The real Hurez gold declares 'Steroid_LN' and 'Steroid_Skin' each TWICE in
# params[] (once from a scientist-provided note, once from mmc6.xlsx) --
# mrgsolve rejects this outright ("Duplicated model names"). The artifact is
# read-only, so this absorbs the duplication rather than failing, but never
# silently: every dropped entry produces a warning naming it, because a silent
# dedupe would hide a real upstream data problem. If the duplicate entries
# disagree on value, that's a harder problem than a dedupe -- the warning
# says so explicitly and carries both values.
#' @param artifact Parsed model artifact (list)
#' @return list(text = assembled $PARAM block, warnings = character vector)
build_param_block <- function(artifact) {
  params <- artifact$params %||% list()
  kept_by_name <- list()   # name -> the kept (first-seen) param entry
  kept <- list()
  warnings <- character(0)

  for (p in params) {
    nm <- p$name
    prior <- kept_by_name[[nm]]
    if (is.null(prior)) {
      kept_by_name[[nm]] <- p
      kept[[length(kept) + 1]] <- p
    } else if (values_equal(prior$value, p$value)) {
      warnings <- c(warnings, sprintf(
        "$PARAM: duplicate param '%s' (value=%s) dropped, kept first occurrence",
        nm, format(p$value, scientific = FALSE)))
    } else {
      warnings <- c(warnings, sprintf(
        paste0("$PARAM: duplicate param '%s' has DIFFERING values across occurrences ",
               "(kept first=%s, dropped=%s) -- kept the first, values differed"),
        nm, format(prior$value, scientific = FALSE), format(p$value, scientific = FALSE)))
    }
  }

  param_lines <- vapply(kept, function(p) {
    sprintf("%-25s = %s", p$name, format(p$value, scientific = FALSE))
  }, character(1))

  list(
    text     = paste0("$PARAM\n", paste(param_lines, collapse = "\n"), "\n"),
    warnings = warnings,
    # Count of params ACTUALLY emitted (post-dedupe) -- build_model.R's
    # n_params JSON field must report this, not length(artifact$params), or
    # it overstates what the .cpp actually declares whenever a duplicate was
    # dropped (Minor, final review: 327 reported when 2 were dropped).
    n        = length(kept)
  )
}

# ---------------------------------------------------------------------------
# Build $TABLE + $CAPTURE.
#
# Two exclusion classes gate an observable out of $TABLE's `double NAME = ...;`
# lines (and nothing else does):
#   1. Already promoted to $MAIN (build_check.py's main_order, or the declared
#      derived_intermediates[] when no order file was supplied) -- see
#      build_main_block. A second `double NAME = ...;` here would redefine
#      $MAIN's own declaration, so it must stay out of $TABLE. It must NOT
#      stay out of $CAPTURE, though: dropping it there was a bug (code review
#      Finding 1) that silently vanished all 9 real Hurez promoted names --
#      KC_Activity, Total_Pigmentation, KC_Diff_Rate, the four drug-partition
#      terms, both IFNAR_Bound_* -- from simulation output with a clean
#      compile and no warning. Verified empirically (probe_capture_scope.R, a
#      minimal mcode() model; see task report for the transcript) that
#      mrgsolve's $MAIN and $TABLE share generated-code scope: a $MAIN-local
#      `double` is directly nameable from $CAPTURE with zero redeclaration.
#      Attempting to *also* redeclare it in $TABLE is what actually produces
#      a compile error ("redefinition of 'double {anonymous}::NAME'"), which
#      is exactly why exclusion from $TABLE (but not $CAPTURE) is correct.
#      Not warned here: build_check.py already reports the promotion itself.
#   2. Name collides with a declared state THAT HAS ITS OWN ode[] entry -- a
#      GENUINE CONFLICT (final-review Finding C1 narrowed this from "any
#      same-named state" to specifically this case). mrgsolve already
#      exposes the integrated compartment under that name, so re-declaring
#      `double NAME = ...` in $TABLE is a redefinition ("compartment should
#      not be in $CAPTURE") -- and mrgsolve captures a compartment's
#      trajectory regardless of $CAPTURE, so unlike class 1, dropping this
#      class from $CAPTURE too is safe and correct; it stays excluded from
#      both. Warned, since this really is a data problem in the artifact
#      someone must eventually fix upstream: an artifact should not declare
#      an ODE-integrated compartment and an observable under the identical
#      name. Hurez has no real instance of this case.
#
#      The OTHER same-name case -- the state has NO ode[] entry -- is an
#      ALGEBRAIC state (see algebraic_state_names() above), NOT a genuine
#      conflict: its only definition IS this observable's expression, so it
#      is NOT excluded here at all (build_init_block, above, drops it from
#      $INIT instead, since nothing integrates it). Conflating the two was
#      the C1 bug: excluding a no-ODE algebraic state's observable here
#      silently froze it at its $INIT value forever (the real Hurez gold's
#      Erythema/Scaling/Alopecia/Dyspigmentation, all no-ODE), so CLASI_A --
#      the paper's primary clinical endpoint, which sums four of them --
#      came out a flat constant instead of tracking the model, with a clean
#      compile and no warning.
# An observable that is neither still goes to $TABLE/$CAPTURE untouched.
#' @param artifact Parsed model artifact (list)
#' @param main_order Character vector of names already emitted in $MAIN, or NULL
#' @param table_order Character vector of dependency order for $TABLE, or NULL
#' @return list(table = "$TABLE\n...\n", capture = "$CAPTURE\n...\n", warnings = character vector)
build_table_block <- function(artifact, main_order = NULL, table_order = NULL) {
  warnings <- character(0)

  # Exclusion class 1: already in $MAIN (mirrors build_main_block's own
  # fallback so $TABLE and $MAIN never disagree about what $MAIN contains).
  main_names <- if (!is.null(main_order) && length(main_order)) {
    main_order
  } else {
    vapply(artifact$derived_intermediates %||% list(), function(d) d$name, character(1))
  }
  all_obs <- artifact$observables %||% list()
  obs_names <- vapply(all_obs, function(o) o$name, character(1))
  # The promoted-OBSERVABLE subset of main_names, dependency-ordered (a
  # declared derived_intermediates[] name in main_names is never itself an
  # observable, so intersecting against obs_names already isolates exactly
  # the names this function is responsible for still capturing).
  promoted_obs_names <- intersect(main_names, obs_names)
  obs <- Filter(function(o) !(o$name %in% main_names), all_obs)

  # Exclusion class 2: name collides with a declared state THAT HAS ITS OWN
  # ODE -- a genuine conflict. A same-named state with NO ode[] entry is
  # algebraic (see algebraic_state_names() above) and is deliberately NOT
  # excluded here -- see the block comment above for the full C1 rationale.
  has_ode <- ode_state_names(artifact)
  all_state_names <- vapply(artifact$states %||% list(), function(s) s$name, character(1))
  conflict_state_names <- all_state_names[all_state_names %in% has_ode]
  table_obs <- list()
  for (o in obs) {
    if (o$name %in% conflict_state_names) {
      warnings <- c(warnings, sprintf(
        paste0("$TABLE: observable '%s' skipped -- name collides with a declared ",
               "state (compartment) of the same name that has its own ODE"),
        o$name))
    } else {
      table_obs[[length(table_obs) + 1]] <- o
    }
  }

  # Apply the dependency order from build_check.py when we have it.
  if (!is.null(table_order) && length(table_order)) {
    by_nm <- setNames(table_obs, vapply(table_obs, function(o) o$name, character(1)))
    ordered <- by_nm[table_order[table_order %in% names(by_nm)]]
    leftover <- by_nm[setdiff(names(by_nm), table_order)]
    table_obs <- c(ordered, leftover)
  }

  table_lines <- vapply(table_obs, function(obs) {
    sprintf("double %s = %s;", obs$name, rhs_to_cpp(obs$expr))
  }, character(1))
  table_capture_names <- vapply(table_obs, function(obs) obs$name, character(1))
  # $CAPTURE gets both: class-1 (main-promoted) names WITHOUT a $TABLE
  # redeclaration, plus every ordinary $TABLE observable. Class 2
  # (state-collision) names are, correctly, in neither.
  capture_names <- c(promoted_obs_names, table_capture_names)

  list(
    table    = paste0("$TABLE\n", paste(table_lines, collapse = "\n"), "\n"),
    capture  = paste0("$CAPTURE\n", paste(capture_names, collapse = " "), "\n"),
    warnings = warnings
  )
}
