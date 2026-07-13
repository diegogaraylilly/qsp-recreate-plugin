"""SSIM image comparison for round-trip verification.

Usage as module:
    from tools.ssim_diff import compare_ssim
    score = compare_ssim("rendered.png", "source_crop.png", threshold=0.85)

Usage as CLI:
    python -m tools.ssim_diff --image-a rendered.png --image-b source.png --threshold 0.85
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from skimage.metrics import structural_similarity


def compare_ssim(
    image_a_path: str,
    image_b_path: str,
    threshold: float = 0.85,
) -> float:
    """Compute SSIM between two images.

    Both images are converted to grayscale and resized to match before
    comparison.

    Args:
        image_a_path: Path to first image (e.g., rendered LaTeX).
        image_b_path: Path to second image (e.g., source crop).
        threshold: Not used in computation, but available for pass/fail logic.

    Returns:
        SSIM score in [0, 1]. Higher = more similar.

    Raises:
        FileNotFoundError: If either image path does not exist.
    """
    if not Path(image_a_path).exists():
        raise FileNotFoundError(f"Image not found: {image_a_path}")
    if not Path(image_b_path).exists():
        raise FileNotFoundError(f"Image not found: {image_b_path}")

    img_a = Image.open(image_a_path).convert("L")
    img_b = Image.open(image_b_path).convert("L")

    # Resize to common dimensions (use larger of the two)
    target_size = (
        max(img_a.width, img_b.width),
        max(img_a.height, img_b.height),
    )
    img_a = img_a.resize(target_size, Image.LANCZOS)
    img_b = img_b.resize(target_size, Image.LANCZOS)

    arr_a = np.array(img_a)
    arr_b = np.array(img_b)

    # Determine appropriate win_size (must be odd and <= smallest dimension)
    min_dim = min(arr_a.shape[0], arr_a.shape[1])
    win_size = min(7, min_dim)
    if win_size % 2 == 0:
        win_size -= 1
    if win_size < 3:
        win_size = 3
        # Pad images if too small
        pad_size = 3 - min_dim + 1
        arr_a = np.pad(arr_a, pad_size, mode="edge")
        arr_b = np.pad(arr_b, pad_size, mode="edge")

    score = structural_similarity(arr_a, arr_b, win_size=win_size)
    return float(score)


def main() -> int:
    parser = argparse.ArgumentParser(description="SSIM image comparison")
    parser.add_argument("--image-a", required=True, help="First image path")
    parser.add_argument("--image-b", required=True, help="Second image path")
    parser.add_argument(
        "--threshold", type=float, default=0.85,
        help="SSIM threshold for PASS/FAIL (default 0.85)",
    )
    args = parser.parse_args()

    try:
        score = compare_ssim(args.image_a, args.image_b, threshold=args.threshold)
        passed = score >= args.threshold
        result = {
            "ssim_score": round(score, 4),
            "threshold": args.threshold,
            "pass": passed,
        }
        print(json.dumps(result, indent=2))
        label = "PASS" if passed else "FAIL"
        print(f"{label}: SSIM = {score:.4f} (threshold = {args.threshold})")
        return 0 if passed else 1
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
