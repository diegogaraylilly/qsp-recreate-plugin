"""Pytest configuration and shared fixtures for integration tests."""

from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session", autouse=True)
def generate_mock_pdf():
    """Generate the mock paper PDF before any tests run."""
    import sys as _sys
    _sys.path.insert(0, str(FIXTURES_DIR))
    from generate_mock_pdf import build_pdf  # noqa: PLC0415
    pdf_path = FIXTURES_DIR / "mock_paper.pdf"
    build_pdf()
    assert pdf_path.exists(), f"Mock PDF was not generated at {pdf_path}"
    return pdf_path


@pytest.fixture
def docs_dir(tmp_path, generate_mock_pdf):
    """Create a temporary docs/ directory with the mock PDF copied in."""
    import shutil

    docs = tmp_path / "docs"
    docs.mkdir()
    shutil.copy(generate_mock_pdf, docs / "mock_paper.pdf")
    return docs


@pytest.fixture
def work_dir(tmp_path, docs_dir):
    """Return tmp_path as the working directory (docs/ already inside)."""
    return tmp_path
