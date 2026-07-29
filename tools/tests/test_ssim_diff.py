"""Tests for ssim_diff.py — SSIM image comparison."""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import pathlib
# Repo root derived from this file. Was a hardcoded Linux path from a
# different machine, so every CLI test raised NotADirectoryError and had
# never run on this host -- which is how `unitcheck --artifact` stayed
# broken for months with a green-looking suite.
PLUGIN_ROOT = str(pathlib.Path(__file__).resolve().parents[2])
from PIL import Image

from tools.ssim_diff import compare_ssim


def _make_test_image(path: Path, text: str = "hello", color: tuple = (255, 255, 255)):
    """Helper: create a simple test PNG."""
    img = Image.new("RGB", (200, 60), color=color)
    img.save(str(path))
    return path


class TestCompareSSIM:
    """Unit tests for compare_ssim function."""

    def test_identical_images_score_1(self, tmp_path):
        img_a = _make_test_image(tmp_path / "a.png")
        # Copy same image
        img_b = tmp_path / "b.png"
        Image.open(img_a).save(str(img_b))
        score = compare_ssim(str(img_a), str(img_b))
        assert score >= 0.99

    def test_different_images_score_below_1(self, tmp_path):
        img_a = _make_test_image(tmp_path / "a.png", color=(255, 255, 255))
        img_b = _make_test_image(tmp_path / "b.png", color=(0, 0, 0))
        score = compare_ssim(str(img_a), str(img_b))
        assert score < 0.5

    def test_returns_float_between_0_and_1(self, tmp_path):
        img_a = _make_test_image(tmp_path / "a.png", color=(200, 200, 200))
        img_b = _make_test_image(tmp_path / "b.png", color=(180, 180, 180))
        score = compare_ssim(str(img_a), str(img_b))
        assert 0.0 <= score <= 1.0

    def test_threshold_pass(self, tmp_path):
        img_a = _make_test_image(tmp_path / "a.png")
        img_b = tmp_path / "b.png"
        Image.open(img_a).save(str(img_b))
        score = compare_ssim(str(img_a), str(img_b), threshold=0.85)
        assert score >= 0.85

    def test_nonexistent_file_raises(self):
        with pytest.raises(FileNotFoundError):
            compare_ssim("/tmp/nonexistent_a.png", "/tmp/nonexistent_b.png")


class TestCLI:
    """CLI interface tests."""

    def test_cli_outputs_score(self, tmp_path):
        img_a = _make_test_image(tmp_path / "a.png")
        img_b = tmp_path / "b.png"
        Image.open(img_a).save(str(img_b))
        result = subprocess.run(
            [
                sys.executable, "-m", "tools.ssim_diff",
                "--image-a", str(img_a),
                "--image-b", str(img_b),
                "--threshold", "0.85",
            ],
            capture_output=True,
            text=True,
            cwd=PLUGIN_ROOT,
        )
        assert result.returncode == 0, result.stderr
        assert "ssim" in result.stdout.lower() or "PASS" in result.stdout
