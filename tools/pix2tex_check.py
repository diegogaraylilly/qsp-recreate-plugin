"""Independent equation OCR via pix2tex for 2nd-opinion verification.

Usage as module:
    from tools.pix2tex_check import ocr_equation, compare_latex
    ocr_latex = ocr_equation("crop.png")
    result = compare_latex(agent_latex, ocr_latex)

Usage as CLI:
    python -m tools.pix2tex_check --image crop.png --expected "\\frac{CL}{V}"
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from PIL import Image


_MODEL = None


def _get_model():
    """Lazy-load the pix2tex model (heavy; load once)."""
    global _MODEL
    if _MODEL is None:
        # Check for mock mode (testing without model weights)
        mock_val = os.environ.get("PIX2TEX_MOCK")
        if mock_val is not None:
            class _MockModel:
                def __call__(self, img):
                    return mock_val
            _MODEL = _MockModel()
        else:
            from pix2tex.cli import LatexOCR
            _MODEL = LatexOCR()
    return _MODEL


def ocr_equation(image_path: str) -> str:
    """Run pix2tex OCR on an equation image.

    Args:
        image_path: Path to the equation crop (PNG/JPG).

    Returns:
        Predicted LaTeX string.

    Raises:
        FileNotFoundError: If image_path does not exist.
    """
    if not Path(image_path).exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    img = Image.open(image_path).convert("RGB")
    model = _get_model()
    return model(img)


def _normalize_latex(s: str) -> str:
    """Normalize LaTeX for comparison: strip whitespace, braces around single chars."""
    s = s.strip()
    s = re.sub(r"\s+", "", s)
    # Remove braces around single characters: {x} -> x
    s = re.sub(r"\{(\w)\}", r"\1", s)
    return s


def compare_latex(expected: str, ocr_result: str) -> dict:
    """Compare agent's LaTeX with pix2tex OCR result.

    Args:
        expected: The agent-extracted LaTeX.
        ocr_result: The pix2tex-predicted LaTeX.

    Returns:
        Dict with keys: match (bool), similarity (float 0-1),
        expected_norm, ocr_norm.
    """
    if not ocr_result.strip():
        return {
            "match": False,
            "similarity": 0.0,
            "expected_norm": _normalize_latex(expected),
            "ocr_norm": "",
        }

    exp_norm = _normalize_latex(expected)
    ocr_norm = _normalize_latex(ocr_result)

    if exp_norm == ocr_norm:
        return {
            "match": True,
            "similarity": 1.0,
            "expected_norm": exp_norm,
            "ocr_norm": ocr_norm,
        }

    # Character-level similarity (Jaccard on character bigrams)
    def bigrams(s):
        return set(s[i:i+2] for i in range(len(s) - 1)) if len(s) >= 2 else {s}

    bg_exp = bigrams(exp_norm)
    bg_ocr = bigrams(ocr_norm)
    if not bg_exp and not bg_ocr:
        similarity = 1.0
    elif not bg_exp or not bg_ocr:
        similarity = 0.0
    else:
        similarity = len(bg_exp & bg_ocr) / len(bg_exp | bg_ocr)

    return {
        "match": similarity >= 0.9,
        "similarity": round(similarity, 4),
        "expected_norm": exp_norm,
        "ocr_norm": ocr_norm,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="pix2tex equation OCR check")
    parser.add_argument("--image", required=True, help="Equation image path")
    parser.add_argument("--expected", required=True, help="Expected LaTeX")
    args = parser.parse_args()

    try:
        ocr_result = ocr_equation(args.image)
        result = compare_latex(args.expected, ocr_result)
        result["ocr_raw"] = ocr_result
        print(json.dumps(result, indent=2))
        return 0 if result["match"] else 1
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    except Exception as e:
        print(f"Error (pix2tex may not be installed): {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
