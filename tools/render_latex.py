"""Render LaTeX equations to PNG using matplotlib mathtext.

Usage as module:
    from tools.render_latex import render_latex
    render_latex(r"\\frac{CL}{V}", "output.png", dpi=150)

Usage as CLI:
    python -m tools.render_latex --latex "\\frac{CL}{V}" --output eq.png [--dpi 150]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def render_latex(latex: str, output_path: str, dpi: int = 150) -> str:
    """Render a LaTeX string to a PNG file.

    Args:
        latex: LaTeX math expression (without $ delimiters).
        output_path: Where to save the PNG.
        dpi: Resolution in dots per inch.

    Returns:
        The output_path on success.

    Raises:
        ValueError: If latex is empty/whitespace.
    """
    if not latex.strip():
        raise ValueError("latex must be a non-empty string")

    fig, ax = plt.subplots(figsize=(0.01, 0.01))
    ax.axis("off")

    text_obj = ax.text(
        0.5, 0.5,
        f"${latex}$",
        transform=ax.transAxes,
        fontsize=14,
        ha="center",
        va="center",
    )

    # Render to get bounding box, then resize figure to fit
    fig.canvas.draw()
    bbox = text_obj.get_window_extent(renderer=fig.canvas.get_renderer())
    # Convert from display coords to inches
    bbox_inches = bbox.transformed(fig.dpi_scale_trans.inverted())
    # Add small padding
    pad = 0.05
    fig.set_size_inches(
        bbox_inches.width + 2 * pad,
        bbox_inches.height + 2 * pad,
    )

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        output_path,
        dpi=dpi,
        bbox_inches="tight",
        pad_inches=0.05,
        facecolor="white",
    )
    plt.close(fig)
    return output_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Render LaTeX to PNG")
    parser.add_argument("--latex", required=True, help="LaTeX expression")
    parser.add_argument("--output", required=True, help="Output PNG path")
    parser.add_argument("--dpi", type=int, default=150, help="DPI (default 150)")
    args = parser.parse_args()

    try:
        render_latex(args.latex, args.output, dpi=args.dpi)
        print(f"Rendered to {args.output}")
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
