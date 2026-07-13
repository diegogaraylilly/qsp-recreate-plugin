# yaml_to_cpp.R
# Converts model artifact ODE RHS expressions to valid C++ for mrgsolve

#' Convert a single RHS expression string to C++ syntax
#' @param rhs Character string with algebraic expression (from artifact YAML)
#' @return Character string with valid C++ expression
rhs_to_cpp <- function(rhs) {
  expr <- rhs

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
